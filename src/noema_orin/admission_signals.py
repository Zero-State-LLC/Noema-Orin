"""Host admission on signals the stock kernel has (T-3, #396; v1 SPEC R4; #336).

PSI is unavailable on this kernel (`CONFIG_PSI` is not set), so admission reads what exists, without root:
`MemAvailable`, cgroup v2 `memory.events` and `memory.current` per unit, the `pswpin` swap-in rate, and
GPU load and temperature from sysfs. Each signal is reported under its real name with a unit, a status and
the time it was read. Nothing here is PSI and nothing writes a `psi_*` field: PSI stays `NOT_COMPUTABLE`
until a `CONFIG_PSI=y` kernel is qualified.

Levels: GREEN admits every priority class, AMBER stops `reflection` and `batch`, RED admits only `survival`
and `turn`. A signal that cannot be read, or a rate or delta that cannot be computed yet, is
`NOT_COMPUTABLE` and counts as AMBER, never GREEN.

Source only: nothing calls this yet. T-2 (#395) wires it into the scheduler behind its own flag.
"""
from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Mapping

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
