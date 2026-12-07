"""Read-only, non-identifying Jetson Orin Nano sysfs, INA3221 & opt-in PSI telemetry collector (T13/#167, #336).

Uses an injectable read-only probe seam (like `preflight.py`). Never reads credentials,
hostnames, serial numbers, or network interfaces. Missing sysfs paths degrade cleanly
to `"NOT_COMPUTABLE"`; unavailable or anomalous `/proc/pressure/memory` PSI readings fail
closed to `psi_status: "UNKNOWN"`.
"""

from __future__ import annotations

import argparse
import errno
import json
import math
import os
import re
import stat
import time
import zlib
from pathlib import Path
from typing import Any, Callable, Protocol

from .pressure_probe_fixture import Snapshot, StallEvidence, parse_psi_lines, reduce_stalls
from .receipts import SOURCE_SHA

_UNKNOWN = "NOT_COMPUTABLE"
_LIMIT = 4096
_KERNEL_CONFIG_LIMIT = 2 * 1024 * 1024
_PSI_RESOURCES: tuple[tuple[str, bool], ...] = (
    ("cpu", False),
    ("memory", True),
    ("io", True),
)
_CONFIG_PSI_RE = re.compile(r"CONFIG_PSI=([yn])")
_CONFIG_PSI_UNSET_RE = re.compile(r"#\s*CONFIG_PSI is not set")
_CONFIG_PSI_ANY_RE = re.compile(r"(?:#\s*)?CONFIG_PSI(?:\b|=)")
_GPU_LOAD_PATHS = (
    "/sys/devices/platform/bus@0/17000000.ga10b/load",
    "/sys/devices/gpu.0/load",
    "/sys/devices/platform/bus@0/17000000.gpu/load",  # L4T R39
)
# hwmon index is assigned at boot (hwmon0/1 on older L4T, hwmon4 on R39 Orin Nano Super).
_INA_BASE = "/sys/bus/i2c/drivers/ina3221/1-0040/hwmon/hwmon"
_HWMON_RANGE = range(10)
_CPU_TEMP_PATH = "/sys/class/thermal/thermal_zone0/temp"
_GPU_TEMP_PATH = "/sys/class/thermal/thermal_zone1/temp"
_HWMON_ORDER = (1, 0) + tuple(i for i in _HWMON_RANGE if i not in (0, 1))
_INA_VOLT_PATHS = tuple(f"{_INA_BASE}{i}/in1_input" for i in _HWMON_ORDER)
_INA_CURR_PATHS = tuple(f"{_INA_BASE}{i}/curr1_input" for i in _HWMON_ORDER)
_PSI_MEMORY_PATH = "/proc/pressure/memory"
_BOOT_ID_PATH = "/proc/sys/kernel/random/boot_id"


class SysfsProbe(Protocol):
    def read_text(self, path: str) -> str: ...


class LocalSysfsProbe:
    def read_text(self, path: str) -> str:
        with Path(path).open("r", encoding="utf-8", errors="replace") as fh:
            text = fh.read(_LIMIT + 1)
        return text if len(text) <= _LIMIT else ""


def _read_int(probe: SysfsProbe, paths: tuple[str, ...]) -> int | None:
    for p in paths:
        try:
            raw = probe.read_text(p).strip()
            if raw and re.fullmatch(r"-?[0-9]{1,12}", raw):
                return int(raw)
        except Exception:
            continue
    return None


def _parse_mem_avail_mib(probe: SysfsProbe) -> int | None:
    try:
        raw = probe.read_text("/proc/meminfo")
    except Exception:
        return None
    m = re.search(r"^MemAvailable:\s+([0-9]{1,12})\s+kB\s*$", raw, re.MULTILINE)
    if not m:
        return None
    return int(m.group(1)) // 1024


def read_boot_id(probe: SysfsProbe) -> str | None:
    """Read Linux boot_id for same-boot PSI provenance (#336); returns None on non-Linux hosts."""
    try:
        raw = probe.read_text(_BOOT_ID_PATH).strip()
    except Exception:
        return None
    if not raw or len(raw) > 128 or not all(c.isalnum() or c in "-._" for c in raw):
        return None
    return raw


def read_proc_pressure_snapshot(
    probe: SysfsProbe,
    *,
    boot: str | None = None,
    at_us: int | None = None,
) -> Snapshot | None:
    """Read one raw `/proc/pressure/memory` snapshot bound to a verified boot domain (#336)."""
    boot_id = boot if isinstance(boot, str) and boot else read_boot_id(probe)
    if not boot_id:
        return None
    try:
        psi_text = probe.read_text(_PSI_MEMORY_PATH)
    except Exception:
        return None
    if not isinstance(psi_text, str) or not psi_text.strip():
        return None
    ts_us = int(at_us) if at_us is not None else int(time.monotonic_ns() // 1000)
    return Snapshot(boot=boot_id, at_us=ts_us, memory_psi=psi_text)


def classify_psi_level(evidence: StallEvidence) -> str:
    """Classify reduced PSI stall percentages into NORMAL / ELEVATED / HIGH / CRITICAL / UNKNOWN (#336)."""
    if not isinstance(evidence, StallEvidence) or evidence.status != "OBSERVED":
        return "UNKNOWN"
    some = evidence.some_pct
    full = evidence.full_pct
    if (
        type(some) not in (int, float)
        or type(full) not in (int, float)
        or not math.isfinite(some)
        or not math.isfinite(full)
        or not (0.0 <= some <= 100.0 and 0.0 <= full <= 100.0)
    ):
        return "UNKNOWN"
    if full >= 10.0 or some >= 50.0:
        return "CRITICAL"
    if full >= 2.0 or some >= 20.0:
        return "HIGH"
    if full >= 0.5 or some >= 5.0:
        return "ELEVATED"
    return "NORMAL"


class PsiMonitor:
    """Stateful same-boot `/proc/pressure/memory` interval monitor using `pressure_probe_fixture.reduce_stalls` (#336).

    Fails closed to `StallEvidence('UNKNOWN', ...)` on first call (no prior interval), missing
    `/proc/pressure/memory` (macOS or non-PSI Linux kernels), boot changes, or clock/delta anomalies.
    """

    def __init__(
        self,
        *,
        probe: SysfsProbe | None = None,
        max_age_us: int = 5_000_000,
        max_interval_us: int = 30_000_000,
        clock_us: Callable[[], int] | None = None,
    ) -> None:
        self._probe = probe if probe is not None else LocalSysfsProbe()
        self._max_age_us = int(max_age_us)
        self._max_interval_us = int(max_interval_us)
        self._clock_us = clock_us or (lambda: int(time.monotonic_ns() // 1000))
        self._prev: Snapshot | None = None

    def sample(self) -> StallEvidence:
        now = int(self._clock_us())
        snap = read_proc_pressure_snapshot(self._probe, at_us=now)
        if snap is None:
            self._prev = None
            return StallEvidence("UNKNOWN", "psi_unavailable")
        prev = self._prev
        self._prev = snap
        if prev is None:
            return StallEvidence("UNKNOWN", "awaiting_interval_sample")
        return reduce_stalls(
            prev,
            snap,
            boot=snap.boot,
            now_us=now,
            max_age_us=self._max_age_us,
            max_interval_us=self._max_interval_us,
        )


def _psi_fields(evidence: StallEvidence) -> dict[str, Any]:
    level = classify_psi_level(evidence)
    observed = level != "UNKNOWN"
    return {
        "psi_status": "OBSERVED" if observed else "UNKNOWN",
        "psi_reason": evidence.reason if observed or evidence.status != "OBSERVED" else "invalid_psi_percentage",
        "psi_level": level,
        "psi_some_pct": round(float(evidence.some_pct), 2) if observed else _UNKNOWN,
        "psi_full_pct": round(float(evidence.full_pct), 2) if observed else _UNKNOWN,
    }


def collect_jetson_telemetry(
    *,
    probe: SysfsProbe | None = None,
    llama_metrics: dict[str, float] | None = None,
    include_psi: bool = False,
    psi_monitor: PsiMonitor | None = None,
    psi_first: Snapshot | None = None,
    psi_last: Snapshot | None = None,
    psi_boot: str | None = None,
    psi_now_us: int | None = None,
    psi_max_age_us: int = 5_000_000,
    psi_max_interval_us: int = 30_000_000,
) -> dict[str, Any]:
    """Collect a bounded, non-identifying hardware health snapshot (with opt-in #336 PSI)."""
    src = probe if probe is not None else LocalSysfsProbe()
    gpu_raw = _read_int(src, _GPU_LOAD_PATHS)
    cpu_t_raw = _read_int(src, (_CPU_TEMP_PATH,))
    gpu_t_raw = _read_int(src, (_GPU_TEMP_PATH,))
    ina_mv = _read_int(src, _INA_VOLT_PATHS)
    ina_ma = _read_int(src, _INA_CURR_PATHS)
    vdd_in_mw = (ina_mv * ina_ma) // 1000 if (ina_mv is not None and ina_ma is not None) else None
    mem_avail = _parse_mem_avail_mib(src)
    lm = llama_metrics or {}
    tps = lm.get("llamacpp:predicted_tokens_seconds")
    kv = lm.get("llamacpp:kv_cache_usage_ratio")
    sample: dict[str, Any] = {
        "gpu_load_pct": round(gpu_raw / 10.0, 1) if gpu_raw is not None else _UNKNOWN,
        "cpu_temp_c": round(cpu_t_raw / 1000.0, 1) if cpu_t_raw is not None else _UNKNOWN,
        "gpu_temp_c": round(gpu_t_raw / 1000.0, 1) if gpu_t_raw is not None else _UNKNOWN,
        "vdd_in_mw": int(vdd_in_mw) if vdd_in_mw is not None else _UNKNOWN,
        "mem_avail_mib": int(mem_avail) if mem_avail is not None else _UNKNOWN,
        "llama_tps": round(float(tps), 2) if isinstance(tps, (int, float)) else _UNKNOWN,
        "kv_cache_ratio": round(float(kv), 4) if isinstance(kv, (int, float)) else _UNKNOWN,
    }
    if include_psi:
        if psi_monitor is not None:
            evidence = psi_monitor.sample()
        elif psi_first is not None:
            now = int(psi_now_us) if psi_now_us is not None else int(time.monotonic_ns() // 1000)
            # Never stamp a live-read snapshot with caller-supplied psi_boot; always bind to
            # the kernel's actual boot_id so reboots or missing boot_id fail closed.
            last = psi_last if psi_last is not None else read_proc_pressure_snapshot(src, at_us=now)
            if last is None:
                evidence = StallEvidence("UNKNOWN", "psi_unavailable")
            else:
                boot = psi_boot if psi_boot is not None else (read_boot_id(src) or "")
                evidence = reduce_stalls(
                    psi_first,
                    last,
                    boot=boot,
                    now_us=now,
                    max_age_us=psi_max_age_us,
                    max_interval_us=psi_max_interval_us,
                )
        else:
            snap = read_proc_pressure_snapshot(src)
            evidence = (
                StallEvidence("UNKNOWN", "awaiting_interval_sample")
                if snap is not None
                else StallEvidence("UNKNOWN", "psi_unavailable")
            )
        sample.update(_psi_fields(evidence))
    return sample


def _map_open_error(exc: OSError) -> str:
    if isinstance(exc, FileNotFoundError):
        return "missing"
    if isinstance(exc, PermissionError):
        return "permission_denied"
    if isinstance(exc, NotADirectoryError):
        return "not_directory"
    if isinstance(exc, IsADirectoryError) or exc.errno == errno.EISDIR:
        return "not_regular_file"
    if exc.errno == errno.ELOOP:
        return "symlink_rejected"
    return "unreadable"


def _open_dir_step(name: str, *, dir_fd: int | None) -> tuple[int | None, str]:
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        fd = os.open(name, flags) if dir_fd is None else os.open(name, flags, dir_fd=dir_fd)
        return fd, "ok"
    except NotADirectoryError:
        try:
            st = os.lstat(name) if dir_fd is None else os.lstat(name, dir_fd=dir_fd)
            if stat.S_ISLNK(st.st_mode):
                return None, "symlink_rejected"
        except OSError:
            pass
        return None, "not_directory"
    except OSError as exc:
        return None, _map_open_error(exc)


def _open_dir_no_follow(path: Path, *, parent_fd: int | None = None) -> tuple[int | None, str]:
    if ".." in path.parts:
        return None, "invalid_path"
    if parent_fd is not None:
        if path.is_absolute() or len(path.parts) != 1:
            return None, "invalid_path"
        return _open_dir_step(path.parts[0], dir_fd=parent_fd)

    if path.is_absolute():
        cur_fd, reason = _open_dir_step(path.anchor, dir_fd=None)
        parts = path.parts[1:]
    else:
        cur_fd, reason = _open_dir_step(".", dir_fd=None)
        parts = path.parts
    if cur_fd is None:
        return None, reason

    for part in parts:
        next_fd, reason = _open_dir_step(part, dir_fd=cur_fd)
        os.close(cur_fd)
        if next_fd is None:
            return None, reason
        cur_fd = next_fd
    return cur_fd, "ok"


def _read_regular_no_follow(
    name: str,
    *,
    dir_fd: int,
    max_bytes: int = _LIMIT,
) -> tuple[bytes | None, str]:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(name, flags, dir_fd=dir_fd)
    except OSError as exc:
        return None, _map_open_error(exc)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None, "not_regular_file"
        buf = bytearray()
        while len(buf) <= max_bytes:
            chunk = os.read(fd, max_bytes + 1 - len(buf))
            if not chunk:
                break
            buf.extend(chunk)
        if len(buf) > max_bytes:
            return None, "too_large"
        return bytes(buf), "ok"
    except OSError as exc:
        return None, _map_open_error(exc)
    finally:
        os.close(fd)


def _read_path_no_follow(path: Path, *, max_bytes: int = _KERNEL_CONFIG_LIMIT) -> tuple[bytes | None, str]:
    if not path.name or ".." in path.parts:
        return None, "invalid_path"
    dir_fd, reason = _open_dir_no_follow(path.parent)
    if dir_fd is None:
        return None, reason
    try:
        return _read_regular_no_follow(path.name, dir_fd=dir_fd, max_bytes=max_bytes)
    finally:
        os.close(dir_fd)


def _decode_kernel_config(raw: bytes) -> tuple[str | None, str]:
    if raw.startswith(b"\x1f\x8b"):
        out = bytearray()
        remaining = raw
        try:
            while remaining:
                budget = _KERNEL_CONFIG_LIMIT + 1 - len(out)
                dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
                out.extend(dec.decompress(remaining, budget))
                if len(out) <= _KERNEL_CONFIG_LIMIT:
                    out.extend(dec.flush(_KERNEL_CONFIG_LIMIT + 1 - len(out)))
                if len(out) > _KERNEL_CONFIG_LIMIT or dec.unconsumed_tail:
                    return None, "too_large"
                if not dec.eof:
                    return None, "malformed"
                remaining = dec.unused_data
        except zlib.error:
            return None, "malformed"
        raw = bytes(out)
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return None, "malformed"
    if "\x00" in text:
        return None, "malformed"
    return text, "ok"


def _parse_config_psi(text: str) -> tuple[str, str]:
    if type(text) is not str or "\x00" in text or len(text) > _KERNEL_CONFIG_LIMIT:
        return _UNKNOWN, "malformed"
    found: set[str] = set()
    for line in text.splitlines():
        if not _CONFIG_PSI_ANY_RE.match(line):
            continue
        m = _CONFIG_PSI_RE.fullmatch(line)
        if m is not None:
            found.add(m.group(1))
            continue
        if _CONFIG_PSI_UNSET_RE.fullmatch(line):
            found.add("n")
            continue
        return _UNKNOWN, "malformed"
    if not found:
        return _UNKNOWN, "missing"
    if len(found) != 1:
        return _UNKNOWN, "malformed"
    return next(iter(found)), "ok"


def _fail_closed_resource(reason: str) -> dict[str, Any]:
    return {"status": _UNKNOWN, "reason": reason, "some": _UNKNOWN, "full": _UNKNOWN}


def _parse_psi_resource_text(text: str, *, require_full: bool) -> dict[str, Any]:
    rows = parse_psi_lines(text, require_full=require_full)
    if rows is None:
        return _fail_closed_resource("malformed")
    return {
        "status": "OBSERVED",
        "reason": "ok",
        "some": rows["some"],
        "full": rows.get("full", _UNKNOWN),
    }


def _probe_text(probe: SysfsProbe, path: str, *, max_bytes: int) -> tuple[str | None, str]:
    try:
        raw = probe.read_text(path)
    except FileNotFoundError:
        return None, "missing"
    except PermissionError:
        return None, "permission_denied"
    except OSError as exc:
        return None, _map_open_error(exc)
    except Exception:
        return None, "unreadable"
    if type(raw) is not str:
        return None, "malformed"
    if len(raw) > max_bytes:
        return None, "too_large"
    return raw, "ok"


def _read_kernel_config_fs(proc_root: Path, proc_fd: int | None, kernel_config_path: Path | None) -> tuple[str, str]:
    if kernel_config_path is not None:
        raw, reason = _read_path_no_follow(kernel_config_path, max_bytes=_KERNEL_CONFIG_LIMIT)
        if raw is None:
            return _UNKNOWN, reason
        text, dec_reason = _decode_kernel_config(raw)
        return _parse_config_psi(text) if text is not None else (_UNKNOWN, dec_reason)

    if proc_fd is not None:
        for candidate in ("config.gz", "config"):
            raw, reason = _read_regular_no_follow(candidate, dir_fd=proc_fd, max_bytes=_KERNEL_CONFIG_LIMIT)
            if raw is not None:
                text, dec_reason = _decode_kernel_config(raw)
                return _parse_config_psi(text) if text is not None else (_UNKNOWN, dec_reason)
            if reason != "missing":
                return _UNKNOWN, reason

    if proc_root == Path("/proc"):
        release = os.uname().release
        if release and "/" not in release and ".." not in release:
            raw, reason = _read_path_no_follow(Path("/boot") / f"config-{release}", max_bytes=_KERNEL_CONFIG_LIMIT)
            if raw is not None:
                text, dec_reason = _decode_kernel_config(raw)
                return _parse_config_psi(text) if text is not None else (_UNKNOWN, dec_reason)
            return _UNKNOWN, reason
    return _UNKNOWN, "missing"


def qualify_psi_kernel(
    *,
    proc_root: str | Path = "/proc",
    kernel_config_path: str | Path | None = None,
    probe: SysfsProbe | None = None,
) -> dict[str, Any]:
    """Read-only offline PSI kernel qualification probe (`CONFIG_PSI=y` & `/proc/pressure/{cpu,memory,io}`, #336).

    Rejects symlinks, non-regular files, permission errors, missing/malformed inputs,
    negative/NaN/out-of-range numbers, and oversized reads by failing closed to `"NOT_COMPUTABLE"`.
    Emits only allowlisted, non-identifying fields with zero secrets or host paths.
    """
    resources: dict[str, dict[str, Any]] = {}
    cfg_path = Path(kernel_config_path) if kernel_config_path is not None else None

    if probe is not None:
        for name, require_full in _PSI_RESOURCES:
            text, reason = _probe_text(probe, f"/proc/pressure/{name}", max_bytes=_LIMIT)
            resources[name] = (
                _parse_psi_resource_text(text, require_full=require_full)
                if text is not None
                else _fail_closed_resource(reason)
            )
        if cfg_path is not None:
            raw, reason = _read_path_no_follow(cfg_path, max_bytes=_KERNEL_CONFIG_LIMIT)
            if raw is None:
                config_psi, config_reason = _UNKNOWN, reason
            else:
                dec_text, dec_reason = _decode_kernel_config(raw)
                config_psi, config_reason = (
                    _parse_config_psi(dec_text) if dec_text is not None else (_UNKNOWN, dec_reason)
                )
        else:
            config_psi, config_reason = _UNKNOWN, "missing"
            for candidate in ("/proc/config", "/boot/config"):
                cfg_text, reason = _probe_text(probe, candidate, max_bytes=_KERNEL_CONFIG_LIMIT)
                if cfg_text is not None:
                    config_psi, config_reason = _parse_config_psi(cfg_text)
                    break
                if reason != "missing":
                    config_psi, config_reason = _UNKNOWN, reason
                    break
    else:
        root_path = Path(proc_root)
        proc_fd, root_reason = _open_dir_no_follow(root_path)
        try:
            if proc_fd is None:
                for name, _ in _PSI_RESOURCES:
                    resources[name] = _fail_closed_resource(root_reason)
            else:
                pressure_fd, p_reason = _open_dir_no_follow(Path("pressure"), parent_fd=proc_fd)
                if pressure_fd is None:
                    for name, _ in _PSI_RESOURCES:
                        resources[name] = _fail_closed_resource(p_reason)
                else:
                    try:
                        for name, require_full in _PSI_RESOURCES:
                            raw, reason = _read_regular_no_follow(name, dir_fd=pressure_fd, max_bytes=_LIMIT)
                            if raw is None:
                                resources[name] = _fail_closed_resource(reason)
                                continue
                            try:
                                text = raw.decode("utf-8", errors="strict")
                            except UnicodeDecodeError:
                                resources[name] = _fail_closed_resource("malformed")
                                continue
                            resources[name] = _parse_psi_resource_text(text, require_full=require_full)
                    finally:
                        os.close(pressure_fd)
            config_psi, config_reason = _read_kernel_config_fs(root_path, proc_fd, cfg_path)
        finally:
            if proc_fd is not None:
                os.close(proc_fd)

    procfs_observed = all(res["status"] == "OBSERVED" for res in resources.values())
    qualified = procfs_observed and config_psi == "y"
    return {
        "source_sha": SOURCE_SHA,
        "evidence_scope": "OFFLINE_PSI_KERNEL_QUALIFICATION",
        "claim_label": "OBSERVED" if qualified else _UNKNOWN,
        "psi_kernel_qualified": qualified,
        "config_psi": config_psi,
        "config_reason": config_reason,
        "procfs_status": "OBSERVED" if procfs_observed else _UNKNOWN,
        "resources": resources,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read-only offline PSI kernel qualification probe (#336)")
    ap.add_argument("--proc-root", type=Path, default=Path("/proc"))
    ap.add_argument("--kernel-config", type=Path, default=None)
    args = ap.parse_args(argv)
    receipt = qualify_psi_kernel(proc_root=args.proc_root, kernel_config_path=args.kernel_config)
    print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
