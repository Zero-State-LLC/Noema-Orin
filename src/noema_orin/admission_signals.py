"""Host admission on signals the stock kernel has (T-3, #396; v1 SPEC R4; #336).

PSI is unavailable on this kernel (`CONFIG_PSI` is not set), so admission reads what exists, without root:
`MemAvailable`, cgroup v2 `memory.events` and `memory.current` per unit, the `pswpin` swap-in rate, and
GPU load and temperature from sysfs. Each signal is reported under its real name with a unit, a status and
the time it was read. Nothing here is PSI and nothing writes a `psi_*` field: PSI stays `NOT_COMPUTABLE`
until a `CONFIG_PSI=y` kernel is qualified.

Levels: GREEN admits every priority class, AMBER stops `reflection` and `batch`, RED admits only `survival`
and `turn`. A signal that cannot be read, or a rate or delta that cannot be computed yet, is
`NOT_COMPUTABLE` and counts as AMBER, never GREEN.

The scheduler (T-2, #395) reads the level behind its own flag and keeps no sample, so nothing it saw can be
checked later. `python3 -m noema_orin.admission_signals sample` records the same signals for a receipt and
`summary` reduces them. Both are read-only TELEMETRY.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import signal
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .jetson_telemetry import _GPU_LOAD_PATHS, _GPU_TEMP_PATH, LocalSysfsProbe, SysfsProbe

GREEN, AMBER, RED = "GREEN", "AMBER", "RED"
OBSERVED, NOT_COMPUTABLE = "OBSERVED", "NOT_COMPUTABLE"

# v1 SPEC R3, highest priority first.
PRIORITY_CLASSES = ("survival", "turn", "goal", "speech", "reflection", "batch")
_ADMITTED = {
    GREEN: frozenset(PRIORITY_CLASSES),
    AMBER: frozenset(("survival", "turn", "goal", "speech")),
    RED: frozenset(("survival", "turn")),
}

_EVENT_KEYS = ("high", "oom", "oom_kill")
_INT = re.compile(r"[0-9]{1,19}")


def admits(level: str, priority_class: str) -> bool:
    """True when `priority_class` may start at `level`."""
    if level not in _ADMITTED:
        raise ValueError(f"unknown admission level: {level!r}")
    if priority_class not in PRIORITY_CLASSES:
        raise ValueError(f"unknown priority class: {priority_class!r}")
    return priority_class in _ADMITTED[level]


@dataclass(frozen=True)
class Thresholds:
    """Where each signal turns AMBER and RED. Defaults follow the receipts' 1,536 MiB steady-state floor."""

    mem_available_amber_mib: int = 1536
    mem_available_red_mib: int = 768
    swap_in_amber_pages_s: float = 64.0
    swap_in_red_pages_s: float = 512.0
    gpu_temp_amber_c: float = 80.0
    gpu_temp_red_c: float = 90.0

    def __post_init__(self) -> None:
        mem = (self.mem_available_amber_mib, self.mem_available_red_mib)
        if any(type(v) is not int or v <= 0 for v in mem) or mem[0] <= mem[1]:
            raise ValueError("MemAvailable thresholds must be positive integers with amber above red")
        for amber, red, what in ((self.swap_in_amber_pages_s, self.swap_in_red_pages_s, "swap-in"),
                                 (self.gpu_temp_amber_c, self.gpu_temp_red_c, "GPU temperature")):
            if (any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in (amber, red))
                    or amber >= red):
                raise ValueError(f"{what} thresholds must be positive and finite with amber below red")

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> "Thresholds":
        """Read overrides from `NOEMA_ADMIT_*`. Anything invalid raises, so a bad config fails at startup."""
        base = cls()
        ints = {"mem_available_amber_mib": "NOEMA_ADMIT_MEM_AMBER_MIB",
                "mem_available_red_mib": "NOEMA_ADMIT_MEM_RED_MIB"}
        floats = {"swap_in_amber_pages_s": "NOEMA_ADMIT_SWAPIN_AMBER",
                  "swap_in_red_pages_s": "NOEMA_ADMIT_SWAPIN_RED",
                  "gpu_temp_amber_c": "NOEMA_ADMIT_GPU_TEMP_AMBER_C",
                  "gpu_temp_red_c": "NOEMA_ADMIT_GPU_TEMP_RED_C"}
        values = {name: getattr(base, name) for name in (*ints, *floats)}
        for name, key in ints.items():
            if key in environ:
                values[name] = int(environ[key].strip())
        for name, key in floats.items():
            if key in environ:
                values[name] = float(environ[key].strip())
        return cls(**values)


@dataclass(frozen=True)
class Signal:
    name: str
    value: float | int | None
    unit: str
    status: str
    read_at: float
    reason: str | None = None

    def as_dict(self) -> dict:
        out = {"name": self.name, "value": self.value, "unit": self.unit, "status": self.status,
               "read_at": self.read_at}
        if self.reason is not None:
            out["reason"] = self.reason
        return out


@dataclass(frozen=True)
class Sample:
    signals: tuple[Signal, ...]
    level: str
    reasons: tuple[str, ...]
    read_at: float

    def as_dict(self) -> dict:
        return {"level": self.level, "reasons": list(self.reasons), "read_at": self.read_at,
                "signals": [s.as_dict() for s in self.signals]}


@dataclass
class _Previous:
    read_at: float | None = None
    pswpin: int | None = None
    events: dict[str, dict[str, int]] = field(default_factory=dict)


def _read(probe: SysfsProbe, path: str) -> str | None:
    try:
        return probe.read_text(path)
    except Exception:
        return None


def _mem_available_mib(text: str | None) -> int | None:
    if text is None:
        return None
    m = re.search(r"^MemAvailable:\s+([0-9]{1,12})\s+kB\s*$", text, re.MULTILINE)
    return int(m.group(1)) // 1024 if m else None


def _vmstat_pswpin(text: str | None) -> int | None:
    if text is None:
        return None
    m = re.search(r"^pswpin ([0-9]{1,19})\s*$", text, re.MULTILINE)
    return int(m.group(1)) if m else None


def _memory_events(text: str | None) -> dict[str, int] | None:
    """Strict cgroup v2 `memory.events`: every line `key count`; the counters we use must be present."""
    if text is None:
        return None
    out: dict[str, int] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 2 or not _INT.fullmatch(parts[1]):
            return None
        out[parts[0]] = int(parts[1])
    return out if all(k in out for k in _EVENT_KEYS) else None


def _non_negative_int(text: str | None) -> int | None:
    if text is None:
        return None
    raw = text.strip()
    return int(raw) if _INT.fullmatch(raw) else None


def _first_int(probe: SysfsProbe, paths: tuple[str, ...]) -> int | None:
    for path in paths:
        value = _non_negative_int(_read(probe, path))
        if value is not None:
            return value
    return None


class AdmissionSampler:
    """Reads the signals and classifies them. Keeps the previous sample to turn counters into rates and deltas."""

    def __init__(self, *, probe: SysfsProbe | None = None, units: Mapping[str, str] | None = None,
                 thresholds: Thresholds | None = None, clock: Callable[[], float] = time.time) -> None:
        self._probe = probe if probe is not None else LocalSysfsProbe()
        self._units = dict(units or {})
        self._thresholds = thresholds if thresholds is not None else Thresholds()
        self._clock = clock
        self._prev = _Previous()

    def sample(self) -> Sample:
        now = float(self._clock())
        probe, t = self._probe, self._thresholds
        signals: list[Signal] = []
        red: list[str] = []
        amber: list[str] = []

        def add(name, value, unit, reason_if_none="unreadable"):
            if value is None:
                signals.append(Signal(name, None, unit, NOT_COMPUTABLE, now, reason_if_none))
                amber.append(f"not_computable:{name}")
            else:
                signals.append(Signal(name, value, unit, OBSERVED, now))
            return value

        mem = add("mem_available", _mem_available_mib(_read(probe, "/proc/meminfo")), "MiB")
        if mem is not None:
            if mem < t.mem_available_red_mib:
                red.append(f"mem_available<{t.mem_available_red_mib}MiB")
            elif mem < t.mem_available_amber_mib:
                amber.append(f"mem_available<{t.mem_available_amber_mib}MiB")

        elapsed = None if self._prev.read_at is None else now - self._prev.read_at
        pswpin = _vmstat_pswpin(_read(probe, "/proc/vmstat"))
        rate, why = self._rate(pswpin, self._prev.pswpin, elapsed)
        add("swap_in_rate", rate, "pages/s", why)
        if rate is not None:
            if rate > t.swap_in_red_pages_s:
                red.append(f"swap_in_rate>{t.swap_in_red_pages_s:g}pages/s")
            elif rate > t.swap_in_amber_pages_s:
                amber.append(f"swap_in_rate>{t.swap_in_amber_pages_s:g}pages/s")

        events_now: dict[str, dict[str, int]] = {}
        for unit, cgroup in sorted(self._units.items()):
            events = _memory_events(_read(probe, f"{cgroup}/memory.events"))
            previous = self._prev.events.get(unit)
            for key in _EVENT_KEYS:
                delta, why = self._delta(None if events is None else events[key],
                                         None if previous is None else previous[key],
                                         first=self._prev.read_at is None)
                add(f"memory.events.{key}:{unit}", delta, "count", why)
                if delta:
                    (red if key in ("oom", "oom_kill") else amber).append(f"memory.events.{key}:{unit}+{delta}")
            if events is not None:
                events_now[unit] = events
            add(f"memory.current:{unit}", _non_negative_int(_read(probe, f"{cgroup}/memory.current")), "bytes")

        load = _first_int(probe, _GPU_LOAD_PATHS)
        add("gpu_load", None if load is None else round(load / 10.0, 1), "pct")
        temp = _first_int(probe, (_GPU_TEMP_PATH,))
        temp_c = add("gpu_temp", None if temp is None else round(temp / 1000.0, 1), "C")
        if temp_c is not None:
            if temp_c >= t.gpu_temp_red_c:
                red.append(f"gpu_temp>={t.gpu_temp_red_c:g}C")
            elif temp_c >= t.gpu_temp_amber_c:
                amber.append(f"gpu_temp>={t.gpu_temp_amber_c:g}C")

        self._prev = _Previous(read_at=now, pswpin=pswpin, events=events_now)
        level = RED if red else AMBER if amber else GREEN
        return Sample(tuple(signals), level, tuple(red + amber), now)

    @staticmethod
    def _rate(now_count: int | None, prev_count: int | None, elapsed: float | None) -> tuple[float | None, str]:
        if now_count is None:
            return None, "unreadable"
        if elapsed is None:
            return None, "first_sample"
        if prev_count is None:
            return None, "no_previous_value"
        if elapsed <= 0:
            return None, "no_elapsed_time"
        if now_count < prev_count:
            return None, "counter_reset"
        return round((now_count - prev_count) / elapsed, 3), ""

    @staticmethod
    def _delta(now_count: int | None, prev_count: int | None, *, first: bool) -> tuple[int | None, str]:
        if now_count is None:
            return None, "unreadable"
        if first:
            return None, "first_sample"
        if prev_count is None:
            return None, "no_previous_value"
        if now_count < prev_count:
            return None, "counter_reset"
        return now_count - prev_count, ""


# -- recording the signals for a receipt (bundle row `336-substitute-admission`) ---------------------------------
def user_unit_cgroup(unit: str, *, root: Path = Path("/sys/fs/cgroup"), uid: int | None = None) -> str:
    """The cgroup directory of one systemd user unit, found by name under this user's manager.

    A unit that is not running has no directory. Its usual place is returned then, so its signals read
    `NOT_COMPUTABLE` (AMBER) rather than being left out.
    """
    name = unit if "." in unit else f"{unit}.service"
    uid = os.getuid() if uid is None else uid
    manager = Path(root) / "user.slice" / f"user-{uid}.slice" / f"user@{uid}.service"
    for base, dirs, _files in os.walk(manager):
        if name in dirs:
            return str(Path(base) / name)
    return str(manager / "app.slice" / name)


# The servers whose memory the model calls share. A resident also reads its own unit.
_DEFAULT_UNITS = ("noema-llama-server", "noema-embed-server")


def _own_unit(text: str | None, uid: int) -> str | None:
    """This process's unit under its user manager, from `/proc/self/cgroup` (cgroup v2), or None."""
    m = re.search(rf"^0::/user\.slice/user-{uid}\.slice/user@{uid}\.service/(?:.*/)?([^/\n]+)\.service$",
                  text or "", re.MULTILINE)
    return m.group(1) if m else None


def admission_units(env: Mapping[str, str], *, root: Path = Path("/sys/fs/cgroup"),
                    own: str | None = None) -> dict[str, str]:
    """The units whose cgroup memory admission reads (R4), as name -> cgroup directory.

    `NOEMA_ADMIT_UNITS` (comma-separated) names them exactly, and an absent one stays in, so it reads AMBER.
    Unset, it is the two model servers and `own`'s unit (the text of `/proc/self/cgroup`), each only if it runs
    here: a host without them keeps the host-wide signals alone.
    """
    raw = env.get("NOEMA_ADMIT_UNITS")
    if raw is not None:
        return {u: user_unit_cgroup(u, root=root) for u in (n.strip() for n in raw.split(",")) if u}
    names = [*_DEFAULT_UNITS, *filter(None, [_own_unit(own, os.getuid())])]
    found = {u: user_unit_cgroup(u, root=root) for u in names}
    return {u: path for u, path in found.items() if os.path.isdir(path)}


def _row(full: Sample, host: Sample) -> dict[str, Any]:
    return {"t": round(full.read_at, 3), "level": full.level, "host_level": host.level,
            "reasons": list(full.reasons), "values": {s.name: s.value for s in full.signals}}


def _distribution(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)

    def rank(q: float) -> float:
        return ordered[max(0, math.ceil(q * len(ordered)) - 1)]

    return {"min": ordered[0], "p5": rank(0.05), "p50": rank(0.5), "p95": rank(0.95), "max": ordered[-1]}


def _longest_not_green(rows: list[dict[str, Any]], key: str) -> float:
    """Seconds of the longest stretch no sample was GREEN, up to the GREEN sample that ended it."""
    longest, since = 0.0, None
    for r in rows:
        if r[key] != GREEN:
            since = r["t"] if since is None else since
        if since is not None:
            longest = max(longest, r["t"] - since)
        if r[key] == GREEN:
            since = None
    return round(longest, 1)


def summarize(lines: Iterable[str]) -> dict[str, Any]:
    """Level shares, why a sample was not GREEN, and each signal's spread. A cut-off line is skipped and counted."""
    rows, skipped = [], 0
    for line in lines:
        try:
            row = json.loads(line)
            rows.append({"t": float(row["t"]), "level": row["level"], "host_level": row["host_level"],
                         "reasons": list(row["reasons"]), "values": dict(row["values"])})
        except (ValueError, KeyError, TypeError):
            skipped += 1
    out: dict[str, Any] = {"label": "TELEMETRY", "samples": len(rows), "skipped_lines": skipped}
    if not rows:
        return {**out, "status": NOT_COMPUTABLE, "reason": "no_samples"}
    gaps = [b["t"] - a["t"] for a, b in zip(rows, rows[1:])]
    out.update(status=OBSERVED, first_t=rows[0]["t"], last_t=rows[-1]["t"],
               longest_gap_s=round(max(gaps), 1) if gaps else 0.0)
    for key in ("level", "host_level"):
        seen = Counter(r[key] for r in rows)
        out[key] = {"counts": {lv: seen[lv] for lv in (GREEN, AMBER, RED)},
                    "green_share": round(seen[GREEN] / len(rows), 5),
                    "longest_not_green_s": _longest_not_green(rows, key)}
    out["reasons"] = dict(Counter(re.sub(r"\+[0-9]+$", "", why) for r in rows for why in r["reasons"]))
    out["signals"] = {}
    for name in sorted({n for r in rows for n in r["values"]}):
        got = [r["values"].get(name) for r in rows]
        have = [v for v in got if isinstance(v, (int, float)) and not isinstance(v, bool)]
        out["signals"][name] = {"observed": len(have), "not_computable": len(got) - len(have),
                                **(_distribution(have) if have else {})}
    return out


def _record(ns: argparse.Namespace) -> int:
    units = {u: user_unit_cgroup(u, root=ns.cgroup_root) for u in ns.unit}
    thresholds = Thresholds.from_env(os.environ)
    full, host = AdmissionSampler(units=units, thresholds=thresholds), AdmissionSampler(thresholds=thresholds)
    stop = threading.Event()
    try:
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
    except ValueError:
        pass  # not the main thread
    end = time.monotonic() + ns.duration_s if ns.duration_s else math.inf
    while not stop.is_set():
        print(json.dumps(_row(full.sample(), host.sample()), sort_keys=True, separators=(",", ":")), flush=True)
        if time.monotonic() + ns.interval_s > end:
            break
        stop.wait(ns.interval_s)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="noema_orin.admission_signals")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample", help="print one JSON line per sample; it changes nothing on the host")
    s.add_argument("--interval-s", type=float, default=1.0, help="the scheduler itself samples at most once a second")
    s.add_argument("--duration-s", type=float, default=0.0, help="0 runs until SIGTERM or SIGINT")
    s.add_argument("--unit", action="append", default=[], help="a systemd user unit whose cgroup memory to read")
    s.add_argument("--cgroup-root", type=Path, default=Path("/sys/fs/cgroup"))
    r = sub.add_parser("summary", help="reduce recorded lines to one JSON object")
    r.add_argument("file", type=Path)
    ns = ap.parse_args(argv)
    if ns.command == "summary":
        with ns.file.open(encoding="utf-8") as fh:
            print(json.dumps(summarize(fh), sort_keys=True))
        return 0
    if not (math.isfinite(ns.interval_s) and ns.interval_s > 0 and math.isfinite(ns.duration_s) and ns.duration_s >= 0):
        ap.error("--interval-s must be positive and --duration-s must not be negative")
    return _record(ns)


if __name__ == "__main__":
    raise SystemExit(main())
