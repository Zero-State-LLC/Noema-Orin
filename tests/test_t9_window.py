"""The T-9 bake-off window (#402) as one detached job: whatever happens, the residents it stopped come back."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import shlex
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("t9_window", ROOT / "scripts" / "t9_window.py")
t9 = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = t9  # dataclasses look their module up here
SPEC.loader.exec_module(t9)

TEGRA = ("12-12-2026 02:02:21 RAM {ram}/7482MB (lfb 30x1MB) SWAP 1022/16384MB (cached 85MB) CPU [11%@1113] "
         "GR3D_FREQ 0% tj@50.375C VDD_IN {mw}mW/6219mW/6219mW VDD_CPU_GPU_CV 1107mW/1107mW/1107mW\n")


class FakeHost:
    """Records every command; `active` is the set of running units, `broken` the argv fragments that fail."""

    def __init__(self, active=t9.PAUSED, broken=()):
        self.active, self.broken, self.calls = set(active), tuple(broken), []

    def __call__(self, argv, **_kw):
        line = " ".join(map(str, argv))
        self.calls.append(line)
        if any(b in line for b in self.broken):
            return SimpleNamespace(returncode=1, stdout="", stderr="broken")
        verb = argv[2] if list(argv[:2]) == ["systemctl", "--user"] else None
        if verb == "is-active":
            up = argv[-1] in self.active
            return SimpleNamespace(returncode=0 if up else 3, stdout="active\n" if up else "inactive\n", stderr="")
        if verb == "stop":
            self.active -= set(argv[3:])
        if verb == "start":
            self.active |= set(argv[3:])
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def index(self, text):
        return next(i for i, c in enumerate(self.calls) if text in c)


class WindowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        quiet = mock.patch.object(t9, "_say")
        quiet.start()
        self.addCleanup(quiet.stop)

    def test_systemd_closes_the_window_however_the_run_ends(self):
        argv = t9.launch_command(self.run_dir)
        self.assertEqual(argv[:3], ["systemd-run", "--user", f"--unit={t9.UNIT}"])
        (post,) = [a for a in argv if a.startswith("ExecStopPost=")]
        # Parse it as systemd will: the script path is quoted when it has a space.
        post_argv = shlex.split(post.removeprefix("ExecStopPost="))
        self.assertEqual(Path(post_argv[-3]).name, "t9_window.py")
        self.assertEqual(post_argv[-2:], ["close", str(self.run_dir)])
        self.assertIn(f"RuntimeMaxSec={t9.WINDOW_S}", argv)
        self.assertEqual(t9.WINDOW_S, 7200, "the approved window is 2 h at most")
        self.assertEqual(argv[-2:], ["run", str(self.run_dir)])

    def test_the_stopped_units_are_recorded_before_any_stops(self):
        host = FakeHost()

        def stopping(argv, **kw):
            if "stop" in argv:
                self.assertEqual(json.loads((self.run_dir / "stopped.json").read_text()), list(t9.PAUSED))
            return host(argv, **kw)

        t9.open_window(self.run_dir, sh=stopping)
        self.assertEqual(host.active, set())
        self.assertLess(host.index("jetson_clocks --store"), host.index("systemctl --user stop"))
        self.assertNotIn("noema-embed-server", " ".join(host.calls))

    def test_close_restores_clocks_and_starts_exactly_what_was_stopped(self):
        up = [u for u in t9.PAUSED if u != "noema-player@m05"]  # m05 was already down, on purpose
        host = FakeHost(active=up)
        t9.open_window(self.run_dir, sh=host)
        (self.run_dir / "clocks-before.conf").write_text("x")
        self.assertEqual(t9.close_window(self.run_dir, sh=host, sleep=lambda _s: None), 0)
        self.assertEqual(host.active, set(up))
        self.assertLess(host.index("start noema-llama-server"), host.index("start noema-player@m01"))
        self.assertLess(host.index("jetson_clocks --restore"), host.index("start noema-llama-server"))

    def test_one_failure_in_close_does_not_keep_the_rest_down(self):
        host = FakeHost()
        t9.open_window(self.run_dir, sh=host)
        (self.run_dir / "clocks-before.conf").write_text("x")
        host.broken = ("jetson_clocks --restore", "start noema-player@m02")
        self.assertEqual(t9.close_window(self.run_dir, sh=host, sleep=lambda _s: None), 1)
        self.assertEqual(host.active, set(t9.PAUSED) - {"noema-player@m02"})
        report = json.loads((self.run_dir / "close.json").read_text())
        self.assertEqual((report["clocks_restored"], report["not_active"]), (False, ["noema-player@m02"]))
        self.assertEqual(sum("start noema-player@m02" in c for c in host.calls), 3, "three tries")

    def test_close_without_an_open_window_touches_nothing(self):
        host = FakeHost()
        self.assertEqual(t9.close_window(self.run_dir, sh=host, sleep=lambda _s: None), 0)
        self.assertEqual(host.calls, [])

    def test_close_again_is_harmless(self):
        host = FakeHost()
        t9.open_window(self.run_dir, sh=host)
        for _ in range(2):
            self.assertEqual(t9.close_window(self.run_dir, sh=host, sleep=lambda _s: None), 0)
        self.assertEqual(host.active, set(t9.PAUSED))

    def test_a_failed_run_stops_the_batch(self):
        host, seen = FakeHost(), []

        def run_one(_dir, run, **_kw):
            seen.append(run.name)
            if run.name == "base-fa-off":
                raise t9.WindowError("server not healthy")

        with mock.patch.object(t9, "run_one", run_one), self.assertRaises(t9.WindowError):
            t9.run_window(self.run_dir, sh=host)
        self.assertEqual(seen, ["base-fa-on", "base-fa-off"])

    def test_the_clocks_are_raised_for_one_run_only(self):
        host, at = FakeHost(), {}
        with mock.patch.object(t9, "run_one", lambda _d, run, **_k: at.__setitem__(run.name, len(host.calls))):
            t9.run_window(self.run_dir, sh=host)
        raised = next(i for i, c in enumerate(host.calls) if c.endswith("jetson_clocks"))
        restored = host.index("jetson_clocks --restore")
        self.assertTrue(at["base-fa-off"] <= raised < at["base-clocks-max"] <= restored < at["qwen3-4b"])

    def test_the_batch_is_the_approved_one(self):
        runs = {r.name: r for r in t9.RUNS}
        self.assertEqual(list(runs), ["base-fa-on", "base-fa-off", "base-clocks-max", "qwen3-4b", "qwen3-1.7b", "base-nsys"])
        self.assertEqual([n for n, r in runs.items() if r.goal], ["base-fa-on", "qwen3-4b", "qwen3-1.7b"])
        self.assertEqual({r.gguf.name for r in t9.RUNS} - {t9.BASE.name}, set(t9.APPROVED))
        for name in ("base-fa-on", "base-clocks-max", "qwen3-4b", "qwen3-1.7b", "base-nsys"):
            self.assertEqual(runs[name].flags[:2], ("-fa", "on"))
            self.assertIn("q8_0", runs[name].flags)
        self.assertEqual(runs["base-fa-off"].flags, ("-fa", "off"), "a quantized V cache needs flash attention")
        for name in ("qwen3-4b", "qwen3-1.7b"):
            self.assertEqual(runs[name].flags[-2:], ("--reasoning", "off"), "Qwen3-1.7B thinks by default here")
        self.assertEqual([r.name for r in t9.RUNS if r.nsys], ["base-nsys"])

    def test_the_worst_case_fits_the_window_and_the_server_timeout(self):
        goal_s = t9.MAX_CASES * t9.GOAL_TIMEOUT_S
        self.assertLess(goal_s + t9.LIVE_TIMEOUT_S + t9.HEALTH_S, t9.SERVER_TIMEOUT_S)
        worst = sum(goal_s for r in t9.RUNS if r.goal) + t9.OVERHEAD_S * len(t9.RUNS)
        self.assertLess(worst, t9.WINDOW_S)

    def test_the_commands_never_reach_the_resident_slot(self):
        for run in t9.RUNS:
            line = " ".join(map(str, t9.server_command(self.run_dir, run)))
            self.assertIn("--port 8091", line)
            self.assertIn(f"cand-bake-{run.name}", line)
            self.assertNotIn("8081", line)
        self.assertEqual(" ".join(map(str, t9.server_command(self.run_dir, t9.RUNS[-1]))).count("nsys profile"), 1)
        goal = " ".join(map(str, t9.goal_command(t9.RUNS[0])))
        self.assertIn(f"--max-cases {t9.MAX_CASES}", goal)
        self.assertIn("http://127.0.0.1:8091/v1", goal)

    def test_verify_wants_a_turn_after_the_restart_even_if_the_log_rotated(self):
        logs = self.run_dir / "logs"
        logs.mkdir()
        old = '{"turn": 1}\n' * 50
        (logs / "noema-player@m01.log").write_text(old + '{"turn": 2}\n')
        (logs / "noema-player@m02.log").write_text('{"turn": 2}\n')  # rotated since: now shorter than its mark
        (logs / "noema-player@m03.log").write_text(old)  # no turn since the restart
        units = [f"noema-player@m0{i}" for i in (1, 2, 3)]
        (self.run_dir / "close.json").write_text(json.dumps(
            {"started": ["noema-llama-server", *units], "not_active": [], "log_marks": {u: len(old) for u in units}}))
        show = lambda _argv: SimpleNamespace(returncode=0, stdout="GPU MinFreq=306000000 MaxFreq=1\n")  # noqa: E731
        with mock.patch.object(t9, "LOGS", logs), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(t9.verify(self.run_dir, sh=show, limit_s=0), 1)
            self.assertIn("no turn yet: ['noema-player@m03']", out.getvalue())
            with (logs / "noema-player@m03.log").open("a") as fh:
                fh.write('{"turn": 2}\n')
            self.assertEqual(t9.verify(self.run_dir, sh=show, limit_s=0), 0)

    def test_the_selftest_proves_close_can_do_its_work_after_a_timeout(self):
        host = FakeHost()
        with mock.patch.object(t9.time, "sleep"), redirect_stdout(io.StringIO()):
            self.assertEqual(t9.selftest(base=self.run_dir, sh=host), 1, "no proof file, no pass")
        (line,) = host.calls
        self.assertIn("RuntimeMaxSec=2", line)
        self.assertIn("sudo -n true && systemctl --user is-active noema-llama-server && touch ", line)
        self.assertNotIn("close", line)

    def test_start_prints_the_plan_unless_applied(self):
        host = FakeHost()
        with mock.patch.object(t9, "check", lambda **_k: []), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(t9.start(apply=False, base=self.run_dir, sh=host), 0)
        self.assertIn("dry run", out.getvalue())
        self.assertEqual(host.calls, [])
        with mock.patch.object(t9, "check", lambda **_k: ["port 8091 is in use"]), redirect_stdout(io.StringIO()):
            self.assertEqual(t9.start(apply=True, base=self.run_dir, sh=host), 1)
        self.assertEqual(host.calls, [], "a failed check starts nothing")

    def test_the_summary_is_aggregates_only(self):
        (self.run_dir / "base-fa-on.receipt.json").write_text(json.dumps(
            {"terminal_state": "SIGTERM", "wall_time_ms": 5, "oom_evidence": {"status": "x"},
             "stderr": {"preview": "SECRET-TEXT"}}))
        (self.run_dir / "base-fa-on.json").write_text(json.dumps(
            {"claim_label": "OBSERVED", "backends": {"llama_cpp_cuda": {"metrics": {"sustained_tok_s": 12.5}}},
             "hardware_telemetry_by_backend": {"llama_cpp_cuda": {"vdd_in_mw": 1}}, "preflight": "SECRET-TEXT"}))
        (self.run_dir / "base-fa-on.goal.json").write_text(json.dumps({"goal_proposal_validity": {"value": 0.5}}))
        (self.run_dir / "base-fa-on.tegrastats").write_text(
            TEGRA.format(ram=5242, mw=6813) + TEGRA.format(ram=6000, mw=14000) + "torn RAM")
        (self.run_dir / "base-fa-on.stall.jsonl").write_text(
            json.dumps({"interval_s": 5, "label": "OBSERVED", "runq_wait_share": 0.2}) + "\n{torn")
        out = t9.summarize(self.run_dir)
        run = out["runs"]["base-fa-on"]
        self.assertEqual(run["terminal_state"], "SIGTERM")
        self.assertEqual(run["tegrastats"], {"samples": 2, "min_free_ram_mib": 1482, "peak_vdd_in_mw": 14000})
        self.assertEqual(run["stall"]["runq_wait_share"]["max"], 0.2)
        self.assertEqual(run["goal"]["goal_proposal_validity"]["value"], 0.5)
        self.assertEqual(out["runs"]["qwen3-4b"], {"status": "NOT_COMPUTABLE", "reason": "did not run"})
        self.assertNotIn("SECRET-TEXT", json.dumps(out))


FAKE_SERVER = """#!{python}
import http.server, json, sys
port = int(sys.argv[sys.argv.index("--port") + 1])
class H(http.server.BaseHTTPRequestHandler):
    def _send(self, body):
        data = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers()
        self.wfile.write(data)
    def do_GET(self): self._send({{"status": "ok"}})
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self._send({{"choices": [{{"message": {{"content": "{{\\"choice\\": 1}}"}}}}], "usage": {{"completion_tokens": 4}}}})
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
"""
FAKE_NSYS = """#!{python}
import subprocess, sys, time
out = sys.argv[sys.argv.index("--output") + 1]
if sys.argv[1] == "stats":
    open(out + "_cuda.csv", "w").close(); sys.exit(0)
at = next(i for i, a in enumerate(sys.argv) if a.endswith("llama-server"))
server = subprocess.Popen(sys.argv[at:])
time.sleep(float(next(a for a in sys.argv if a.startswith("--duration=")).split("=")[1]))
server.terminate(); server.wait(); open(out + ".nsys-rep", "w").close()
"""
FAKE_BENCH = """import os, subprocess, sys
done = subprocess.run([sys.executable, {bench!r}, *sys.argv[1:]])
live = sys.argv[sys.argv.index("--mode") + 1] == "live"  # off the Orin a live report is NOT_COMPUTABLE, exit 2
sys.exit(0 if live and done.returncode == 2 else done.returncode)
"""


class RealProcessTests(unittest.TestCase):
    """`run_one` with the real receipt wrapper and benchmark. A bad flag must fail here, not with residents stopped."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()  # the receipt wrapper refuses a path through a symlink
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        self._script(bin_dir / "llama-server", FAKE_SERVER.format(python=sys.executable))
        self._script(bin_dir / "tegrastats", "#!/bin/sh\nexec sleep 60\n")
        self._script(bin_dir / "nsys", FAKE_NSYS.format(python=sys.executable))
        bench = self.dir / "bench.py"
        bench.write_text(FAKE_BENCH.format(bench=str(t9.BENCH)))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        for name, value in (("PY", Path(sys.executable)), ("SERVER", bin_dir / "llama-server"), ("BENCH", bench),
                            ("PORT", port), ("URL", f"http://127.0.0.1:{port}"), ("_say", lambda _t: None),
                            ("NSYS_S", 5)):
            patch = mock.patch.object(t9, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        env = mock.patch.dict(os.environ, {"HOME": str(self.dir), "PATH": f"{bin_dir}:{os.environ['PATH']}"})
        env.start()
        self.addCleanup(env.stop)

    @staticmethod
    def _script(path, text):
        path.write_text(text)
        path.chmod(0o755)

    def test_every_run_works_with_the_real_wrapper_and_benchmark(self):
        for run in t9.RUNS:
            with self.subTest(run=run.name):
                t9.run_one(self.dir, run, health_s=30)
                receipt = json.loads((self.dir / f"{run.name}.receipt.json").read_text())
                self.assertEqual(receipt["candidate_slot"], f"cand-bake-{run.name}")
                self.assertEqual(receipt["stop_requested"], not run.nsys, "a profile ends by itself")
                live = json.loads((self.dir / f"{run.name}.json").read_text())
                self.assertEqual(live["backends"]["llama_cpp_cuda"]["requests_total"], 12)
                self.assertEqual((self.dir / f"{run.name}.goal.json").exists(), run.goal)
                self.assertFalse(t9._port_open(t9.PORT), "the server is gone before the next run")
        goal = json.loads((self.dir / "qwen3-4b.goal.json").read_text())
        self.assertEqual(goal["cases"]["limit"]["max_cases"], t9.MAX_CASES)
        summary = t9.summarize(self.dir)
        self.assertEqual({n: r["terminal_state"] for n, r in summary["runs"].items() if n == "base-nsys"},
                         {"base-nsys": "CLEAN_EXIT"})
        self.assertEqual(summary["nsys_csv"], ["base-nsys_cuda.csv"])

    def test_a_server_that_dies_is_an_error_and_leaves_nothing_running(self):
        self._script(t9.SERVER, "#!/bin/sh\nexit 3\n")
        with self.assertRaisesRegex(t9.WindowError, "ended before it was healthy"):
            t9.run_one(self.dir, t9.RUNS[0], health_s=30)
        self.assertFalse(t9._port_open(t9.PORT))


if __name__ == "__main__":
    unittest.main()
