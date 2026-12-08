"""T-3 (#396), v1 SPEC R4: admit inference on signals the stock kernel has, each under its real name.

Fixture probes stand in for /proc, sysfs and cgroupfs. PSI is never one of the signals.
"""
from __future__ import annotations

import unittest

from noema_orin.admission_signals import (
    AMBER,
    GREEN,
    PRIORITY_CLASSES,
    RED,
    AdmissionSampler,
    Thresholds,
    admits,
)

UNIT = "noema-player@m01"
CG = "/sys/fs/cgroup/user.slice/noema-player@m01.service"

MEMINFO = "MemTotal:        7661320 kB\nMemFree:          200000 kB\nMemAvailable:    {avail} kB\n"
VMSTAT = "pgpgin 1\npswpin {pswpin}\npswpout 9\n"
EVENTS = "low 0\nhigh {high}\nmax 0\noom {oom}\noom_kill {oom_kill}\noom_group_kill 0\n"


class FakeProbe:
    """A dict of path -> text. A missing path raises FileNotFoundError, as the real files would."""

    def __init__(self, files: dict[str, str]):
        self.files = dict(files)

    def read_text(self, path: str) -> str:
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]


def healthy(*, avail_kb=1_950_000, pswpin=1000, high=0, oom=0, oom_kill=0, gpu_load="250", gpu_temp="52000"):
    return {
        "/proc/meminfo": MEMINFO.format(avail=avail_kb),
        "/proc/vmstat": VMSTAT.format(pswpin=pswpin),
        f"{CG}/memory.events": EVENTS.format(high=high, oom=oom, oom_kill=oom_kill),
        f"{CG}/memory.current": "62914560\n",
        "/sys/devices/platform/bus@0/17000000.gpu/load": gpu_load + "\n",
        "/sys/class/thermal/thermal_zone1/temp": gpu_temp + "\n",
    }


class Clock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def sampler(files, clock=None, thresholds=None):
    probe = FakeProbe(files)
    return probe, AdmissionSampler(probe=probe, units={UNIT: CG}, thresholds=thresholds or Thresholds(),
                                   clock=clock or Clock())


def by_name(sample):
    return {s.name: s for s in sample.signals}


class SignalTests(unittest.TestCase):
    def test_each_signal_is_reported_under_its_real_name_with_unit_status_and_time(self):
        clock = Clock()
        probe, s = sampler(healthy(), clock)
        s.sample()
        clock.t += 10
        probe.files.update(healthy(pswpin=1100))
        sig = by_name(s.sample())
        self.assertEqual(sig["mem_available"].value, 1_950_000 // 1024)
        self.assertEqual(sig["mem_available"].unit, "MiB")
        self.assertEqual(sig["swap_in_rate"].value, 10.0)
        self.assertEqual(sig["swap_in_rate"].unit, "pages/s")
        self.assertEqual(sig[f"memory.current:{UNIT}"].value, 62914560)
        self.assertEqual(sig[f"memory.events.high:{UNIT}"].value, 0)
        self.assertEqual(sig[f"memory.events.oom_kill:{UNIT}"].value, 0)
        self.assertEqual(sig["gpu_load"].value, 25.0)
        self.assertEqual(sig["gpu_temp"].value, 52.0)
        for one in sig.values():
            self.assertEqual(one.status, "OBSERVED", one.name)
            self.assertEqual(one.read_at, 1010.0)

    def test_no_signal_or_report_field_is_labelled_psi(self):
        _, s = sampler(healthy())
        report = s.sample().as_dict()

        def keys(obj):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    yield str(k)
                    yield from keys(v)
            elif isinstance(obj, list):
                for v in obj:
                    yield from keys(v)

        names = [sig["name"] for sig in report["signals"]]
        self.assertFalse([k for k in keys(report) if k.lower().startswith("psi")])
        self.assertFalse([n for n in names if "psi" in n.lower() or "pressure" in n.lower()])

    def test_first_sample_has_no_rates_or_deltas_and_counts_as_amber(self):
        _, s = sampler(healthy())
        first = s.sample()
        sig = by_name(first)
        for name in ("swap_in_rate", f"memory.events.high:{UNIT}", f"memory.events.oom:{UNIT}",
                     f"memory.events.oom_kill:{UNIT}"):
            self.assertEqual(sig[name].status, "NOT_COMPUTABLE", name)
            self.assertIsNone(sig[name].value, name)
            self.assertEqual(sig[name].reason, "first_sample")
        self.assertEqual(first.level, AMBER)

    def test_two_healthy_samples_are_green(self):
        clock = Clock()
        probe, s = sampler(healthy(), clock)
        s.sample()
        clock.t += 5
        self.assertEqual(s.sample().level, GREEN)


class UnreadableTests(unittest.TestCase):
    def test_missing_file_is_not_computable_and_amber_never_green(self):
        clock = Clock()
        files = healthy()
        del files["/sys/class/thermal/thermal_zone1/temp"]
        probe, s = sampler(files, clock)
        s.sample()
        clock.t += 5
        sample = s.sample()
        temp = by_name(sample)["gpu_temp"]
        self.assertEqual((temp.status, temp.value, temp.reason), ("NOT_COMPUTABLE", None, "unreadable"))
        self.assertEqual(sample.level, AMBER)
        self.assertIn("not_computable:gpu_temp", sample.reasons)

    def test_malformed_text_is_not_computable(self):
        clock = Clock()
        files = healthy()
        files["/proc/meminfo"] = "MemAvailable: lots\n"
        files[f"{CG}/memory.events"] = "high x\noom_kill 0\n"
        files[f"{CG}/memory.current"] = "-5\n"
        probe, s = sampler(files, clock)
        s.sample()
        clock.t += 5
        sig = by_name(s.sample())
        self.assertEqual(sig["mem_available"].status, "NOT_COMPUTABLE")
        self.assertEqual(sig[f"memory.events.high:{UNIT}"].status, "NOT_COMPUTABLE")
        self.assertEqual(sig[f"memory.current:{UNIT}"].status, "NOT_COMPUTABLE")

    def test_counter_going_backwards_is_not_computable_not_negative(self):
        clock = Clock()
        probe, s = sampler(healthy(pswpin=5000), clock)
        s.sample()
        clock.t += 5
        probe.files.update(healthy(pswpin=10))  # reboot or counter reset
        rate = by_name(s.sample())["swap_in_rate"]
        self.assertEqual((rate.status, rate.value, rate.reason), ("NOT_COMPUTABLE", None, "counter_reset"))

    def test_non_advancing_clock_is_not_computable(self):
        clock = Clock()
        probe, s = sampler(healthy(), clock)
        s.sample()
        rate = by_name(s.sample())["swap_in_rate"]
        self.assertEqual(rate.status, "NOT_COMPUTABLE")


class LevelTests(unittest.TestCase):
    def two(self, before, after, thresholds=None):
        clock = Clock()
        probe, s = sampler(before, clock, thresholds)
        s.sample()
        clock.t += 10
        probe.files.update(after)
        return s.sample()

    def test_low_mem_available_is_amber_then_red(self):
        self.assertEqual(self.two(healthy(), healthy(avail_kb=1400 * 1024)).level, AMBER)
        red = self.two(healthy(), healthy(avail_kb=700 * 1024))
        self.assertEqual(red.level, RED)
        self.assertIn("mem_available<768MiB", red.reasons)

    def test_swap_in_rate_is_amber_then_red(self):
        self.assertEqual(self.two(healthy(pswpin=0), healthy(pswpin=1000)).level, AMBER)   # 100 pages/s
        self.assertEqual(self.two(healthy(pswpin=0), healthy(pswpin=6000)).level, RED)     # 600 pages/s

    def test_memory_high_event_is_amber_and_oom_events_are_red(self):
        self.assertEqual(self.two(healthy(), healthy(high=3)).level, AMBER)
        self.assertEqual(self.two(healthy(), healthy(oom=1)).level, RED)
        self.assertEqual(self.two(healthy(), healthy(oom_kill=1)).level, RED)

    def test_gpu_temperature_is_amber_then_red(self):
        self.assertEqual(self.two(healthy(), healthy(gpu_temp="82000")).level, AMBER)
        self.assertEqual(self.two(healthy(), healthy(gpu_temp="91000")).level, RED)

    def test_gpu_load_alone_never_blocks(self):
        self.assertEqual(self.two(healthy(), healthy(gpu_load="1000")).level, GREEN)

    def test_red_wins_over_amber(self):
        sample = self.two(healthy(), healthy(avail_kb=700 * 1024, high=2))
        self.assertEqual(sample.level, RED)


class ThresholdTests(unittest.TestCase):
    def test_defaults(self):
        t = Thresholds()
        self.assertEqual((t.mem_available_amber_mib, t.mem_available_red_mib), (1536, 768))
        self.assertEqual((t.swap_in_amber_pages_s, t.swap_in_red_pages_s), (64.0, 512.0))
        self.assertEqual((t.gpu_temp_amber_c, t.gpu_temp_red_c), (80.0, 90.0))

    def test_from_env_reads_overrides(self):
        t = Thresholds.from_env({"NOEMA_ADMIT_MEM_AMBER_MIB": "2048", "NOEMA_ADMIT_MEM_RED_MIB": "1024",
                                 "NOEMA_ADMIT_GPU_TEMP_RED_C": "95"})
        self.assertEqual((t.mem_available_amber_mib, t.mem_available_red_mib, t.gpu_temp_red_c), (2048, 1024, 95.0))

    def test_inconsistent_or_invalid_thresholds_fail_closed(self):
        for env in ({"NOEMA_ADMIT_MEM_AMBER_MIB": "500"},          # amber below red
                    {"NOEMA_ADMIT_SWAPIN_RED": "10"},              # red below amber
                    {"NOEMA_ADMIT_GPU_TEMP_AMBER_C": "nan"},
                    {"NOEMA_ADMIT_MEM_RED_MIB": "-1"},
                    {"NOEMA_ADMIT_MEM_AMBER_MIB": "lots"}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                Thresholds.from_env(env)


class AdmitsTests(unittest.TestCase):
    def test_classes_are_the_spec_classes_in_priority_order(self):
        self.assertEqual(PRIORITY_CLASSES, ("survival", "turn", "goal", "speech", "reflection", "batch"))

    def test_green_admits_everything(self):
        self.assertTrue(all(admits(GREEN, c) for c in PRIORITY_CLASSES))

    def test_amber_stops_reflection_and_batch_only(self):
        self.assertEqual([c for c in PRIORITY_CLASSES if admits(AMBER, c)], ["survival", "turn", "goal", "speech"])

    def test_red_admits_only_survival_and_turn(self):
        self.assertEqual([c for c in PRIORITY_CLASSES if admits(RED, c)], ["survival", "turn"])

    def test_unknown_class_or_level_is_an_error(self):
        with self.assertRaises(ValueError):
            admits(GREEN, "embed-everything")
        with self.assertRaises(ValueError):
            admits("BLUE", "turn")


if __name__ == "__main__":
    unittest.main()
