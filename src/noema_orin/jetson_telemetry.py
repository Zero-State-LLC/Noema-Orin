"""Read-only, non-identifying Jetson Orin Nano sysfs, INA3221 & opt-in PSI telemetry collector (T13/#167, #336).

Uses an injectable read-only probe seam (like `preflight.py`). Never reads credentials,
hostnames, serial numbers, or network interfaces. Missing sysfs paths degrade cleanly
to `"NOT_COMPUTABLE"`; unavailable or anomalous `/proc/pressure/memory` PSI readings fail
closed to `psi_status: "UNKNOWN"`.
"""

from __future__ import annotations

import math
import re
import time
from pathlib import Path
from typing import Any, Callable, Protocol

from .pressure_probe_fixture import Snapshot, StallEvidence, reduce_stalls

_UNKNOWN = "NOT_COMPUTABLE"
_LIMIT = 4096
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
            # Never default authoritative boot provenance from psi_first.boot; read the current
            # kernel boot_id when psi_boot is omitted so reboots or missing boot_id fail closed.
            last = psi_last if psi_last is not None else read_proc_pressure_snapshot(src, boot=psi_boot, at_us=now)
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
