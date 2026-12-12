"""Recording T-3's admission signals for the bundle's `336-substitute-admission` row, and reducing the record."""
from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from noema_orin import admission_signals as a
from noema_orin import inference_scheduler

SRC = Path(__file__).resolve().parents[1] / "src"


def row(t, level="GREEN", host="GREEN", reasons=(), **values):
    return json.dumps({"t": t, "level": level, "host_level": host, "reasons": list(reasons), "values": values})


class SummaryTests(unittest.TestCase):
    def test_level_shares_reasons_and_spread(self):
        out = a.summarize([
            row(1, "AMBER", "AMBER", ["not_computable:swap_in_rate"], swap_in_rate=None, mem_available=2000),
            row(2, swap_in_rate=0.0, mem_available=2100),
            row(3, "AMBER", "GREEN", ["memory.events.high:noema-llama-server+7"], swap_in_rate=2.0, mem_available=1900),
            row(4, "AMBER", "GREEN", ["memory.events.high:noema-llama-server+90"], swap_in_rate=4.0, mem_available=1800),
            row(5, swap_in_rate=0.0, mem_available=2200),
        ])
        self.assertEqual((out["samples"], out["status"], out["label"]), (5, "OBSERVED", "TELEMETRY"))
        self.assertEqual(out["level"]["counts"], {"GREEN": 2, "AMBER": 3, "RED": 0})
        self.assertEqual(out["host_level"]["green_share"], 0.8)
        self.assertEqual(out["level"]["longest_not_green_s"], 2.0)
        self.assertEqual(out["host_level"]["longest_not_green_s"], 1.0)
        self.assertEqual(out["reasons"], {"not_computable:swap_in_rate": 1,
                                          "memory.events.high:noema-llama-server": 2})
        self.assertEqual(out["signals"]["mem_available"],
                         {"observed": 5, "not_computable": 0, "min": 1800, "p5": 1800, "p50": 2000, "p95": 2200,
                          "max": 2200})
        self.assertEqual(out["signals"]["swap_in_rate"]["not_computable"], 1)

    def test_a_stretch_still_open_at_the_end_counts(self):
        out = a.summarize([row(0), row(10, "RED", "RED"), row(45, "AMBER", "AMBER")])
        self.assertEqual(out["level"]["longest_not_green_s"], 35.0)
        self.assertEqual(out["longest_gap_s"], 35.0)

    def test_a_cut_off_line_is_skipped_and_counted(self):
        out = a.summarize([row(1, x=1), row(2, x=1)[:20], "", "[]"])
        self.assertEqual((out["samples"], out["skipped_lines"]), (1, 3))

    def test_no_samples_is_not_computable(self):
        self.assertEqual(a.summarize([])["status"], "NOT_COMPUTABLE")

    def test_a_signal_never_read_has_no_spread(self):
        self.assertEqual(a.summarize([row(1, gpu_temp=None)])["signals"]["gpu_temp"],
                         {"observed": 0, "not_computable": 1})


class UnitCgroupTests(unittest.TestCase):
    def test_a_unit_is_found_by_name_in_any_slice_and_a_stopped_one_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "user.slice/user-7.slice/user@7.service/app.slice"
            nested = app / r"app-noema\x2dplayer.slice/noema-player@m01.service"
            nested.mkdir(parents=True)
            self.assertEqual(a.user_unit_cgroup("noema-player@m01", root=Path(tmp), uid=7), str(nested))
            self.assertEqual(a.user_unit_cgroup("noema-llama-server", root=Path(tmp), uid=7),
                             str(app / "noema-llama-server.service"))


class SchedulerUnitsTests(unittest.TestCase):
    """R4: the live scheduler must read each unit's cgroup memory, not only the host's."""

    def _tree(self, tmp, *units):
        app = Path(tmp) / f"user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice"
        for u in units:
            (app / f"{u}.service").mkdir(parents=True)
            (app / f"{u}.service/memory.events").write_text("low 0\nhigh 0\nmax 0\noom 0\noom_kill 0\n")
            (app / f"{u}.service/memory.current").write_text("1\n")
        return app

    def test_the_default_is_the_two_model_servers_and_this_process_s_own_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._tree(tmp, "noema-llama-server", "noema-embed-server", "noema-player@m04")
            own = f"0::/{(app / 'noema-player@m04.service').relative_to(tmp)}\n"
            self.assertEqual(a.admission_units({}, root=Path(tmp), own=own),
                             {u: str(app / f"{u}.service")
                              for u in ("noema-llama-server", "noema-embed-server", "noema-player@m04")})

    def test_a_host_without_those_units_reads_the_host_signals_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            for own in (None, "", "0::/\n", "0::/system.slice/runner.service\n", "garbage"):
                self.assertEqual(a.admission_units({}, root=Path(tmp), own=own), {})

    def test_named_units_are_kept_even_when_absent_so_they_count_as_amber(self):
        with tempfile.TemporaryDirectory() as tmp:
            got = a.admission_units({"NOEMA_ADMIT_UNITS": " noema-llama-server, gone "}, root=Path(tmp), own=None)
            self.assertEqual(list(got), ["noema-llama-server", "gone"])
            s = a.AdmissionSampler(units=got)
            s.sample()
            self.assertEqual(s.sample().level, "AMBER")
            self.assertEqual(a.admission_units({"NOEMA_ADMIT_UNITS": ""}, root=Path(tmp), own=None), {})

    def test_the_scheduler_holds_reflection_while_the_model_server_hits_its_memory_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._tree(tmp, "noema-llama-server")
            units = a.admission_units({}, root=Path(tmp), own=None)
            seen = {}
            host = {"/proc/meminfo": "MemAvailable: 2200000 kB\n", "/proc/vmstat": "pswpin 5\n",
                    a._GPU_LOAD_PATHS[0]: "0\n", a._GPU_TEMP_PATH: "50000\n"}

            class Probe:  # a healthy host, with the unit's own files read for real
                def read_text(self, path):
                    return host[path] if path in host else Path(path).read_text()

            class Spy(a.AdmissionSampler):
                def __init__(self, **kw):
                    seen.update(kw)
                    super().__init__(probe=Probe(), **kw)

            with mock.patch.object(a, "AdmissionSampler", Spy), \
                    mock.patch.object(a, "admission_units", return_value=units):
                level = inference_scheduler._default_admission({})
            self.assertEqual(seen["units"], units)
            level()  # the first sample has no deltas yet, so it is AMBER
            time.sleep(0.01)
            self.assertEqual(level(), "GREEN")
            events = app / "noema-llama-server.service/memory.events"
            events.write_text(events.read_text().replace("high 0", "high 3"))
            held = level()
            self.assertEqual(held, "AMBER")
            self.assertFalse(a.admits(held, "reflection"))
            self.assertTrue(a.admits(held, "turn"))


class RecordTests(unittest.TestCase):
    def test_sample_records_the_units_beside_the_level_the_scheduler_sees(self):
        with tempfile.TemporaryDirectory() as tmp:
            uid = os.getuid()
            unit = Path(tmp) / f"user.slice/user-{uid}.slice/user@{uid}.service/app.slice/noema-llama-server.service"
            unit.mkdir(parents=True)
            (unit / "memory.events").write_text("low 0\nhigh 840\nmax 0\noom 0\noom_kill 0\n")
            (unit / "memory.current").write_text("123\n")
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(a.main(["sample", "--interval-s", "0.01", "--duration-s", "0.05", "--unit",
                                         "noema-llama-server", "--cgroup-root", tmp]), 0)
            rows = [json.loads(line) for line in buf.getvalue().splitlines()]
            self.assertGreaterEqual(len(rows), 2)
            self.assertIsNone(rows[0]["values"]["memory.events.high:noema-llama-server"])
            self.assertEqual(rows[-1]["values"]["memory.events.high:noema-llama-server"], 0)
            self.assertEqual(rows[-1]["values"]["memory.current:noema-llama-server"], 123)
            self.assertNotIn("psi", buf.getvalue().lower())

    def test_sigterm_ends_it_cleanly_and_summary_reads_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "signals.jsonl"
            env = {**os.environ, "PYTHONPATH": str(SRC)}
            with path.open("w") as fh:
                proc = subprocess.Popen([sys.executable, "-m", "noema_orin.admission_signals", "sample",
                                         "--interval-s", "0.05"], stdout=fh, env=env)
                try:
                    end = time.monotonic() + 20
                    while path.read_text().count("\n") < 3 and time.monotonic() < end:
                        time.sleep(0.02)
                    proc.send_signal(signal.SIGTERM)
                    self.assertEqual(proc.wait(20), 0)
                finally:
                    proc.kill()
                    proc.wait()
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(a.main(["summary", str(path)]), 0)
            out = json.loads(buf.getvalue())
            self.assertGreaterEqual(out["samples"], 3)
            self.assertEqual(out["skipped_lines"], 0)

    def test_a_bad_interval_is_refused(self):
        for bad in (["--interval-s", "0"], ["--interval-s", "nan"], ["--duration-s", "-1"]):
            with self.assertRaises(SystemExit), open(os.devnull, "w") as null:
                err, sys.stderr = sys.stderr, null
                try:
                    a.main(["sample", *bad])
                finally:
                    sys.stderr = err


if __name__ == "__main__":
    unittest.main()
