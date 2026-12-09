"""Named stall measures (D-144): counters the stock Orin kernel exposes without root.

The Orin's kernel has no PSI, so nothing here is PSI, and nothing here is named for it. Each measure keeps the name
of the counter it comes from. Everything is read-only, stdlib only, and TELEMETRY: a stall measure says the host was
waiting, not why or whether a call was slow because of it.

Sources: `/proc/schedstat` (run-queue wait), `/proc/vmstat` (direct reclaim, compaction, refaults, major faults,
swap-in), `/proc/diskstats` (disk busy time and queue time), `/proc/<pid>/schedstat` (one process's run-queue wait).
See docs/agency/STALL-MEASURES.md.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import signal
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

LABEL = "TELEMETRY"
NOT_COMPUTABLE = "NOT_COMPUTABLE"
VMSTAT_NAMES = ("allocstall_dma", "allocstall_normal", "allocstall_movable", "allocstall_device",
                "pgscan_direct", "pgsteal_direct", "compact_stall", "workingset_refault_anon",
                "workingset_refault_file", "pgmajfault", "pswpin")
_ALLOCSTALL = tuple(n for n in VMSTAT_NAMES if n.startswith("allocstall_"))
_REFAULT = ("workingset_refault_anon", "workingset_refault_file")
_DISK = re.compile(r"(nvme\d+n\d+|mmcblk\d+)$")
_ROUND = 4


@dataclass(frozen=True)
class Snapshot:
    boot_id: str
    mono_ns: int
    ncpu: int
    cpu_run_ns: int
    cpu_wait_ns: int
    vmstat: dict[str, int] = field(default_factory=dict)
    disks: dict[str, tuple[int, int]] = field(default_factory=dict)  # name -> (io_ticks_ms, time_in_queue_ms)
    pids: dict[int, tuple[int, int]] = field(default_factory=dict)  # pid -> (run_ns, wait_ns)


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="ascii", errors="replace")
    except OSError:
        return None


def _schedstat(root: Path) -> tuple[int, int, int] | None:
    text = _read(root / "schedstat")
    if text is None:
        return None
    ncpu = run = wait = 0
    try:
        for line in text.splitlines():
            parts = line.split()
            if parts and re.fullmatch(r"cpu\d+", parts[0]):
                run += int(parts[7])
                wait += int(parts[8])
                ncpu += 1
    except (ValueError, IndexError):
        return None
    return (ncpu, run, wait) if ncpu else None


def _vmstat(root: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in (_read(root / "vmstat") or "").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] in VMSTAT_NAMES:
            try:
                out[parts[0]] = int(parts[1])
            except ValueError:
                pass
    return out


def _diskstats(root: Path) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for line in (_read(root / "diskstats") or "").splitlines():
        parts = line.split()
        if len(parts) >= 14 and _DISK.fullmatch(parts[2]):
            try:
                out[parts[2]] = (int(parts[12]), int(parts[13]))
            except ValueError:
                pass
    return out


def snapshot(proc_root: Path = Path("/proc"), *, pids=(), clock: Callable[[], int] = time.monotonic_ns
             ) -> Snapshot | None:
    """One read of the counters, or None when `/proc/schedstat` or the boot id is missing or malformed."""
    try:
        root = Path(proc_root)
        boot = (_read(root / "sys/kernel/random/boot_id") or "").strip()
        sched = _schedstat(root)
        if not boot or sched is None:
            return None
        mono = int(clock())
        found: dict[int, tuple[int, int]] = {}
        for pid in pids:
            text = _read(root / str(int(pid)) / "schedstat")
            try:
                run, wait = (int(x) for x in (text or "").split()[:2])
            except ValueError:
                continue  # the process has gone, or the file is not what it was
            found[int(pid)] = (run, wait)
        return Snapshot(boot, mono, sched[0], sched[1], sched[2], _vmstat(root), _diskstats(root), found)
    except Exception:
        return None


def _r(value: float) -> float:
    return round(value, _ROUND)


def reduce(a: Snapshot | None, b: Snapshot | None) -> dict[str, Any]:
    """Shares and per-second rates between two snapshots of the same boot. A reset nulls only its own measure."""
    def bad(reason: str) -> dict[str, Any]:
        return {"label": LABEL, "status": NOT_COMPUTABLE, "reason": reason}

    if a is None or b is None:
        return bad("no_snapshot")
    if a.boot_id != b.boot_id:
        return bad("boot_changed")
    dt = b.mono_ns - a.mono_ns
    if dt <= 0:
        return bad("no_interval")
    dt_s, dt_ms = dt / 1e9, dt / 1e6
    reset: list[str] = []

    def share(name: str, delta: float, denom: float) -> float | None:
        if delta < 0:
            reset.append(name)
            return None
        return _r(delta / denom)

    def rate(name: str, names: tuple[str, ...]) -> float | None:
        common = [n for n in names if n in a.vmstat and n in b.vmstat]
        if not common:
            return None  # absent on this kernel: not a reset
        deltas = [b.vmstat[n] - a.vmstat[n] for n in common]
        return share(name, float(sum(deltas)) if min(deltas) >= 0 else -1.0, dt_s)

    out: dict[str, Any] = {
        "label": LABEL,
        "interval_s": _r(dt_s),
        "runq_wait_share": share("runq_wait_share", b.cpu_wait_ns - a.cpu_wait_ns, dt),
        "cpu_busy_share": share("cpu_busy_share", b.cpu_run_ns - a.cpu_run_ns, dt * max(1, b.ncpu)),
        "allocstall_per_s": rate("allocstall_per_s", _ALLOCSTALL),
        "pgscan_direct_per_s": rate("pgscan_direct_per_s", ("pgscan_direct",)),
        "pgsteal_direct_per_s": rate("pgsteal_direct_per_s", ("pgsteal_direct",)),
        "compact_stall_per_s": rate("compact_stall_per_s", ("compact_stall",)),
        "workingset_refault_per_s": rate("workingset_refault_per_s", _REFAULT),
        "pgmajfault_per_s": rate("pgmajfault_per_s", ("pgmajfault",)),
        "pswpin_per_s": rate("pswpin_per_s", ("pswpin",)),
    }
    disks: dict[str, dict[str, float | None]] = {}
    for name in sorted(set(a.disks) & set(b.disks)):
        disks[name] = {
            "busy_share": share(f"disks.{name}.busy_share", b.disks[name][0] - a.disks[name][0], dt_ms),
            "queue_depth": share(f"disks.{name}.queue_depth", b.disks[name][1] - a.disks[name][1], dt_ms)}
    out["disks"] = disks
    out["pid_wait_share"] = {pid: share(f"pid_wait_share.{pid}", b.pids[pid][1] - a.pids[pid][1], dt)
                             for pid in sorted(set(a.pids) & set(b.pids))}
    out["reset"] = reset
    return out


def default_available(proc_root: Path = Path("/proc")) -> bool:
    return (Path(proc_root) / "schedstat").exists()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="noema_orin.stall_measures")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample", help="print one JSON line per interval")
    s.add_argument("--interval-s", type=float, default=5.0)
    s.add_argument("--count", type=int, default=0, help="intervals to print; 0 runs until SIGTERM or SIGINT")
    s.add_argument("--pid", type=int, action="append", default=[])
    s.add_argument("--proc-root", type=Path, default=Path("/proc"))
    ns = ap.parse_args(argv)
    if not math.isfinite(ns.interval_s) or ns.interval_s <= 0:
        ap.error("--interval-s must be positive")
    stop = threading.Event()
    try:
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
    except ValueError:
        pass  # not the main thread
    prev = snapshot(ns.proc_root, pids=ns.pid)
    n = 0
    while not stop.is_set() and (ns.count <= 0 or n < ns.count):
        if stop.wait(ns.interval_s):
            break
        cur = snapshot(ns.proc_root, pids=ns.pid)
        print(json.dumps({"t": round(time.time(), 3), **reduce(prev, cur)}, sort_keys=True), flush=True)
        prev, n = cur, n + 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
