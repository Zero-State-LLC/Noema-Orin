"""The v1 flag windows and the finalist swap mind themselves (D-178): readings, stop rules, rollback, end."""
from __future__ import annotations

import fnmatch
import gzip
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("v1_window", ROOT / "scripts" / "v1_window.py")
vw = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = vw  # dataclasses look their module up here
SPEC.loader.exec_module(vw)

FLAG2 = vw.WINDOWS["flag2"]
SWAP = vw.WINDOWS["swap"]
BASE = "Qwen2.5-3B-Instruct-Q4_K_M.gguf"
SECRET = "do-not-copy-this-text"
TEGRA = "RAM {used}/7482MB (lfb 30x1MB) SWAP 1022/16384MB CPU [11%@1113] VDD_IN {mw}mW/6219mW/6219mW\n"


class FakeShell:
    """Records every command. Units are (ActiveState, NRestarts, MainPID); a restart of the server gives a new PID
    whose /proc entries name the model the override file (if any) sets."""

    def __init__(self, home: Path, proc: Path):
        self.home, self.proc, self.calls = home, proc, []
        self.units = {u: ("active", 0, 100 + i) for i, u in enumerate(vw.RESIDENTS)}
        self.units[vw.SERVER_UNIT] = ("active", 0, 500)
        self.loaded: list[str] = []
        self.active_timers: list[str] = []
        self.rolling = False
        self.roll_out = "".join(f"[rolling-restart] {u} took a turn; waiting 30s\n" for u in vw.RESIDENTS)
        self.roll_out += "[rolling-restart] done\n"
        self.summary = {"label": "TELEMETRY", "status": "OBSERVED", "classes": {}}
        self.fail: tuple[str, ...] = ()  # argv fragments whose command exits 1
        self.roll_restarts = True        # a roll gives every resident a new process, without a rolled-back flag
        self._serve(500)

    def _serve(self, pid: int) -> None:
        env_file = self.home / ".config" / "noema-orin" / "llama-server.env"
        model = f"{self.home}/models/{BASE}"
        environ = [b"HOME=" + str(self.home).encode()]
        if env_file.exists():
            lines = [l for l in env_file.read_text().splitlines() if l and not l.startswith("#")]
            environ += [l.encode() for l in lines]
            model = dict(l.split("=", 1) for l in lines)["NOEMA_GGUF_MODEL"]
        d = self.proc / str(pid)
        d.mkdir(parents=True, exist_ok=True)
        (d / "cmdline").write_bytes(b"\0".join([b"llama-server", b"--model", model.encode(), b"--port", b"8081"]) + b"\0")
        (d / "environ").write_bytes(b"\0".join(environ) + b"\0")

    def __call__(self, argv, **_kw):
        argv = [str(a) for a in argv]
        line = " ".join(argv)
        self.calls.append(line)
        ok = SimpleNamespace(returncode=0, stdout="", stderr="")
        if any(f in line for f in self.fail):
            return SimpleNamespace(returncode=1, stdout="", stderr="failed")
        if argv[:2] == ["systemctl", "--user"]:
            verb = argv[2]
            if verb == "show":
                active, n, pid = self.units.get(argv[-1], ("inactive", 0, 0))
                return SimpleNamespace(returncode=0, stdout=f"ActiveState={active}\nNRestarts={n}\nMainPID={pid}\n", stderr="")
            if verb == "is-active":
                state = self.units.get(argv[-1], ("inactive",))[0]
                return SimpleNamespace(returncode=0 if state == "active" else 3, stdout=state + "\n", stderr="")
            if verb == "list-units":
                pool = self.active_timers if "--state=active" in argv else self.loaded + self.active_timers
                hits = [u for u in pool if fnmatch.fnmatch(u, argv[-1])]
                return SimpleNamespace(returncode=0, stdout="".join(f"{u} loaded active waiting x\n" for u in hits), stderr="")
            if verb == "restart" and argv[-1] == vw.SERVER_UNIT:
                pid = self.units[vw.SERVER_UNIT][2] + 1
                self.units[vw.SERVER_UNIT] = ("active", 0, pid)
                self._serve(pid)
            return ok
        if argv[0] == "pgrep":
            return SimpleNamespace(returncode=0 if self.rolling else 1, stdout="", stderr="")
        if argv[0] == "bash" and "rolling-restart.sh" in line:
            if self.roll_restarts:
                for unit in vw.RESIDENTS:
                    active, n, pid = self.units[unit]
                    self.units[unit] = (active, n, pid + 1000)
            return SimpleNamespace(returncode=0, stdout=self.roll_out, stderr="")
        if "noema_orin.inference_scheduler" in line:
            return SimpleNamespace(returncode=0, stdout=json.dumps(self.summary), stderr="")
        return ok

    def index(self, text: str) -> int:
        return next(i for i, c in enumerate(self.calls) if text in c)


class WindowCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        proc = Path(tmp.name) / "proc"
        proc.mkdir()
        (proc / "meminfo").write_text("MemTotal: 7802732 kB\nMemAvailable: 2457600 kB\n")
        conf = self.home / ".config" / "noema-orin"
        conf.mkdir(parents=True)
        (conf / "runtime-overrides.env").write_text("NOEMA_INFERENCE_SCHEDULER=1\nNOEMA_SCHED_TURN_DEADLINE_S=5\n")
        logs = self.home / "noema-players" / "logs"
        logs.mkdir(parents=True)
        for u in vw.RESIDENTS:
            (logs / f"{u}.log").write_text("old line before the mark\n")
        (self.home / "noema-players" / "shared").mkdir()
        self.shell = FakeShell(self.home, proc)
        self.healthy = [True]
        self.clock = [1_800_000_000.0]
        self.host = vw.Host(home=self.home, sh=self.shell, healthy=lambda: self.healthy[0], proc=proc,
                            sleep=lambda s: self.clock.__setitem__(0, self.clock[0] + s), now=lambda: self.clock[0])
        self.proc = proc

    def run_quiet(self, fn, *args, **kw):
        with redirect_stdout(io.StringIO()) as out:
            result = fn(*args, **kw)
        return result, out.getvalue()

    def start(self, window=FLAG2):
        rc, out = self.run_quiet(vw.cmd_start, self.host, window, apply=True, script=ROOT / "scripts" / "v1_window.py")
        self.assertEqual(rc, 0, out)
        return out

    def finish_roll(self, window=FLAG2, at=None):
        log = self.host.dir(window) / "roll.log"
        log.write_text(self.shell.roll_out)
        t = at or self.clock[0]
        os.utime(log, (t, t))

    def carry_flag(self, units=vw.RESIDENTS[:6], key="NOEMA_REFLECT_LOCAL_FALLBACK"):
        for unit in units:
            pid = self.shell.units[unit][2]
            (self.proc / str(pid)).mkdir(exist_ok=True)
            (self.proc / str(pid) / "environ").write_bytes(f"A=1\0{key}=1\0".encode())

    def make_db(self, rows):
        con = sqlite3.connect(self.host.db)
        con.execute("CREATE TABLE sched_v1 (member, cls, state, enqueued, started, reason, finished, stall)")
        con.executemany("INSERT INTO sched_v1 VALUES (?, ?, ?, ?, NULL, ?, NULL, NULL)", rows)
        con.commit()
        con.close()


class TheChange(unittest.TestCase):
    def test_flag_on_appends_or_turns_a_rolled_back_line_back_on(self):
        self.assertEqual(vw.flag_on("A=1\n", "K"), "A=1\nK=1\n")
        self.assertEqual(vw.flag_on("", "K"), "K=1\n")
        self.assertEqual(vw.flag_on("A=1\nK=0\nB=2\n", "K"), "A=1\nK=1\nB=2\n")

    def test_flag_on_refuses_a_set_key_a_duplicate_and_a_file_without_a_last_newline(self):
        for text in ("K=1\n", "K=0\nK=0\n", "K=yes\n"):
            with self.assertRaises(vw.WindowError) as caught:
                vw.flag_on(text, "K")
            self.assertNotIn("yes", str(caught.exception))
        with self.assertRaises(vw.WindowError):
            vw.flag_on("A=1", "K")

    def test_flag_off_changes_only_the_exact_on_line_and_is_idempotent(self):
        text, changed = vw.flag_off("KEY=1\nKEY_2=1\nK=1\n", "K")
        self.assertEqual((text, changed), ("KEY=1\nKEY_2=1\nK=0\n", True))
        self.assertEqual(vw.flag_off(text, "K"), (text, False))

    def test_the_swap_file_names_the_finalist_with_t9s_flags(self):
        text = vw.swap_env_text(Path("/home/x"))
        self.assertIn("NOEMA_GGUF_MODEL=/home/x/models/cand/Qwen3-1.7B-Q4_K_M.gguf\n", text)
        self.assertIn("LLAMA_ARG_REASONING=off\n", text)
        self.assertIn("LLAMA_ARG_FLASH_ATTN=on\n", text)


class WhatAReadingReads(WindowCase):
    def test_tracebacks_are_counted_by_shape_without_their_message(self):
        log = ("Traceback (most recent call last):\n  File \"x.py\", line 1\n"
               "websockets.exceptions.ConnectionClosedError: received 1011 (internal error) keepalive ping timeout\n"
               "Traceback (most recent call last):\n  File \"y.py\", line 2\n\n"
               f"ValueError: {SECRET}\n"
               "Traceback (most recent call last):\n"
               f"{SECRET} with no colon at all\n")
        shapes, inside = vw.traceback_shapes(log)
        self.assertFalse(inside)
        self.assertEqual(shapes, {"websockets.exceptions.ConnectionClosedError 1011-keepalive": 1,
                                  "ValueError other": 1, "unparsed other": 1})
        self.assertNotIn(SECRET, json.dumps(shapes))

    def test_a_traceback_cut_by_a_reading_is_counted_once_in_the_next(self):
        first, inside = vw.traceback_shapes("x\nTraceback (most recent call last):\n  File \"a.py\"\n")
        self.assertEqual((dict(first), inside), ({}, True))
        second, inside = vw.traceback_shapes("  File \"b.py\"\nKeyError: 'k'\n", inside)
        self.assertEqual((dict(second), inside), ({"KeyError other": 1}, False))

    def test_read_new_follows_the_file_and_holds_back_a_line_still_being_written(self):
        log = self.home / "u.log"
        log.write_bytes(b"one\ntwo\nthr")
        data, cur = vw.read_new(log, {"offset": 4, "rotated_mtime": None})
        self.assertEqual((data, cur["offset"]), (b"two\n", 8))
        log.write_bytes(b"one\ntwo\nthree\n")
        data, cur = vw.read_new(log, cur)
        self.assertEqual((data, cur["offset"]), (b"three\n", 14))
        self.assertEqual(vw.read_new(self.home / "missing.log", cur)[0], b"")

    def test_a_rotation_counts_the_rotated_tail_and_all_of_the_new_file_even_past_the_mark(self):
        log, gz = self.home / "u.log", self.home / "u.log.1.gz"
        log.write_bytes(b"a\nb\n")
        data, cur = vw.read_new(log, {"offset": 2, "rotated_mtime": vw.rotated_mtime(log)})
        self.assertEqual(data, b"b\n")
        log.write_bytes(b"a\nb\nc\n")
        with gzip.open(gz, "wb") as fh:  # copy-and-truncate, then the new file grows past the old cursor
            fh.write(b"a\nb\nc\n")
        log.write_bytes(b"d\ne\nf\ng\n")
        data, cur = vw.read_new(log, cur)
        self.assertEqual(data, b"c\nd\ne\nf\ng\n")
        self.assertEqual(cur, {"offset": 8, "rotated_mtime": gz.stat().st_mtime})
        log.write_bytes(b"d\ne\nf\ng\nh\n")
        self.assertEqual(vw.read_new(log, cur)[0], b"h\n")  # the same rotation is not read twice

    def test_a_shorter_file_is_a_rotation_even_when_the_rotated_file_is_unreadable(self):
        log = self.home / "u.log"
        log.write_bytes(b"x\n")
        data, cur = vw.read_new(log, {"offset": 50, "rotated_mtime": None})
        self.assertEqual((data, cur["offset"]), (b"x\n", 2))

    def test_class_counts_leave_embeddings_out_and_reasons_are_labels_only(self):
        self.make_db([("m01", "turn", "DONE", 100.0, None), ("m01", "turn", "DEADLINE_MISSED", 200.0, "late"),
                      ("m02", "reflection", "DEADLINE_MISSED", 200.0, "not_admitted"),
                      ("m02", "reflection", "NO_RESULT", 200.0, f"{SECRET} spaces"),
                      ("m03", "embed", "DONE", 200.0, None), ("m03", "turn", "RUNNING", 200.0, None),
                      ("m04", "turn", "DONE", 50.0, None)])
        counts = vw.class_counts(self.host.db, 100.0)
        self.assertEqual(counts["turn"]["states"], {"DONE": 1, "DEADLINE_MISSED": 1})
        self.assertEqual(counts["reflection"]["reasons"], {"DEADLINE_MISSED not_admitted": 1, "NO_RESULT other": 1})
        self.assertNotIn("embed", counts)
        self.assertNotIn(SECRET, json.dumps(counts))
        self.assertIsNone(vw.class_counts(self.home / "none.db", 0.0))

    def test_tegrastats_gives_min_free_ram_and_peak_power(self):
        path = self.home / "tegrastats"
        path.write_text(TEGRA.format(used=5000, mw=9000) + "noise\n" + TEGRA.format(used=5600, mw=8000))
        self.assertEqual(vw.tegra_extremes(path), {"samples": 2, "min_free_ram_mib": 1882, "peak_vdd_in_mw": 9000})
        self.assertIsNone(vw.tegra_extremes(self.home / "none"))


def rec(turn=None, nrestarts=0, **extra):
    units = {u: {"nrestarts": nrestarts} for u in vw.RESIDENTS}
    out = {"units": units, "since_change": {"turn": {"states": turn}} if turn else None}
    out.update(extra)
    return out


class StopRules(unittest.TestCase):
    def test_turn_misses_need_twenty_calls_and_more_than_ten_percent(self):
        self.assertIsNone(vw.stop_reason(FLAG2, rec({"DEADLINE_MISSED": 19})))
        self.assertIsNone(vw.stop_reason(FLAG2, rec({"DONE": 18, "DEADLINE_MISSED": 2})))
        self.assertEqual(vw.stop_reason(FLAG2, rec({"DONE": 17, "DEADLINE_MISSED": 3})), "turn_deadline_misses")

    def test_a_restart_loop_in_any_unit_stops_every_window(self):
        r = rec()
        r["units"]["noema-maint-patrol"]["nrestarts"] = 2
        self.assertEqual(vw.stop_reason(FLAG2, r), "restart_loop")
        self.assertIsNone(vw.stop_reason(FLAG2, rec(nrestarts=1)))

    def test_a_flag_whose_roll_failed_is_rolled_back(self):
        self.assertEqual(vw.stop_reason(FLAG2, rec(roll="failed")), "roll_failed")
        self.assertIsNone(vw.stop_reason(FLAG2, rec(roll="running")))

    def test_the_swap_also_stops_on_a_server_restart_or_low_memory(self):
        up = {"active": "active", "nrestarts": 0, "same_pid": True}
        self.assertIsNone(vw.stop_reason(SWAP, rec(server=up, mem_available_mib=1536)))
        for server in ({**up, "same_pid": False}, {**up, "nrestarts": 1}, {**up, "active": "activating"}):
            self.assertEqual(vw.stop_reason(SWAP, rec(server=server, mem_available_mib=2000)), "server_restarted")
        self.assertEqual(vw.stop_reason(SWAP, rec(server=up, mem_available_mib=1535)), "mem_below_floor")
        # Memory and the server's own restarts are the swap's rules only.
        self.assertIsNone(vw.stop_reason(FLAG2, rec(server={**up, "same_pid": False}, mem_available_mib=100)))


class RollbackStates(unittest.TestCase):
    def test_an_incomplete_rollback_is_retried_and_others_start_nothing(self):
        bad = rec({"DEADLINE_MISSED": 30}, nrestarts=5)
        self.assertEqual(vw.stop_reason(FLAG2, {**bad, "rollback": "incomplete"}), "rollback_incomplete")
        for state in ("running", "flag_off", "already_off", "gave_up"):
            self.assertIsNone(vw.stop_reason(FLAG2, {**bad, "rollback": state}))


class Precheck(WindowCase):
    def test_a_clean_host_is_ready(self):
        self.assertEqual(vw.precheck(self.host, FLAG2), [])

    def test_it_refuses_a_roll_another_window_a_set_key_a_used_folder_and_a_stopped_unit(self):
        self.shell.rolling = True
        self.shell.active_timers = ["noema-337-read.timer"]
        self.shell.units["noema-player@m03"] = ("failed", 0, 0)
        self.host.runtime.write_text("NOEMA_REFLECT_LOCAL_FALLBACK=1\n")
        self.host.dir(FLAG2).mkdir()
        problems = " | ".join(vw.precheck(self.host, FLAG2))
        for part in ("rolling restart", "another window", "already set", "exists", "m03 is not active"):
            self.assertIn(part, problems)

    def test_an_elapsed_end_timer_of_a_finished_window_does_not_block_the_next(self):
        self.shell.loaded = ["noema-337-end.timer", "noema-flag2-end.timer"]
        self.assertEqual(vw.precheck(self.host, vw.WINDOWS["flag3"]), [])
        self.assertIn("are loaded", " ".join(vw.precheck(self.host, FLAG2)))

    def test_the_swap_needs_the_approved_file_and_no_override_yet(self):
        cand = self.host.candidate
        cand.parent.mkdir(parents=True)
        cand.write_bytes(b"weights")
        good = (len(b"weights"), hashlib.sha256(b"weights").hexdigest())
        with mock.patch.multiple(vw, SWAP_BYTES=good[0], SWAP_SHA256=good[1]):
            self.assertEqual(vw.precheck(self.host, SWAP), [])
            self.host.swap_env.write_text("X=1\n")
            self.assertIn("already reads an override", " ".join(vw.precheck(self.host, SWAP)))
        self.assertIn("not the approved file", " ".join(vw.precheck(self.host, SWAP)))


class FlagWindow(WindowCase):
    def test_a_dry_run_changes_nothing(self):
        before = self.host.runtime.read_text()
        rc, out = self.run_quiet(vw.cmd_start, self.host, FLAG2, apply=False, script=ROOT / "scripts" / "v1_window.py")
        self.assertEqual(rc, 0)
        self.assertIn("dry run", out)
        self.assertEqual(self.host.runtime.read_text(), before)
        self.assertFalse(self.host.dir(FLAG2).exists())
        self.assertFalse(any("systemd-run" in c for c in self.shell.calls))

    def test_start_backs_up_turns_the_flag_on_marks_the_logs_and_sets_timers_before_the_roll(self):
        self.start()
        d = self.host.dir(FLAG2)
        self.assertTrue(self.host.runtime.read_text().endswith("NOEMA_REFLECT_LOCAL_FALLBACK=1\n"))
        self.assertEqual(len(list((self.home / "backups").glob("runtime-overrides.*.env"))), 1)
        self.assertTrue((d / "v1_window.py").exists())
        state = json.loads((d / "state.json").read_text())
        self.assertEqual(set(state["marks"]), set(vw.RESIDENTS))
        self.assertTrue(all(v == len("old line before the mark\n") for v in state["marks"].values()))
        roll = self.shell.index("--unit=noema-flag2-roll")
        for unit in ("noema-flag2-tegra", "noema-flag2-read", "noema-flag2-end"):
            self.assertLess(self.shell.index(f"--unit={unit}"), roll)
        read = self.shell.calls[self.shell.index("--unit=noema-flag2-read")]
        self.assertIn(f"{d}/v1_window.py read flag2", read)  # the window runs its own copy
        self.assertIn("--on-unit-active=1h", read)

    def test_a_watcher_that_cannot_be_made_stops_the_start_before_any_change(self):
        before = self.host.runtime.read_text()
        for broken in ("--unit=noema-flag2-tegra", "--unit=noema-flag2-read", "--unit=noema-flag2-end"):
            with self.subTest(broken=broken):
                shutil.rmtree(self.host.dir(FLAG2), ignore_errors=True)
                self.shell.calls.clear()
                self.shell.fail = (broken,)
                rc, out = self.run_quiet(vw.cmd_start, self.host, FLAG2, apply=True, script=ROOT / "scripts" / "v1_window.py")
                self.assertEqual(rc, 1)
                self.assertIn("not started", out)
                self.assertEqual(self.host.runtime.read_text(), before)
                self.assertFalse(any("noema-flag2-roll" in c for c in self.shell.calls))
                self.assertIn("stop noema-flag2-read.timer", " | ".join(self.shell.calls))
                self.assertTrue((self.host.dir(FLAG2) / "start-failed.json").exists())

    def test_a_roll_that_cannot_start_puts_the_file_back(self):
        before = self.host.runtime.read_bytes()
        self.shell.fail = ("--unit=noema-flag2-roll",)
        rc, _ = self.run_quiet(vw.cmd_start, self.host, FLAG2, apply=True, script=ROOT / "scripts" / "v1_window.py")
        self.assertEqual(rc, 1)
        self.assertEqual(self.host.runtime.read_bytes(), before)
        self.assertEqual(json.loads((self.host.dir(FLAG2) / "start-failed.json").read_text())["failed"], "the roll")

    def test_a_reading_counts_from_the_end_of_the_roll_and_holds_only_aggregates(self):
        self.start()
        t0 = self.clock[0]
        self.finish_roll(at=t0 + 500)
        self.clock[0] = t0 + 3600
        log = self.host.logs / "noema-player@m01.log"
        with log.open("a") as fh:
            fh.write(f'{{"reflection_route": "local", "said": "{SECRET}"}}\n{{"reflection_route": "skipped"}}\n')
        for i in range(1, 7):  # the rolled processes carry the line
            pid = self.shell.units[f"noema-player@m0{i}"][2]
            (self.proc / str(pid)).mkdir(exist_ok=True)
            (self.proc / str(pid) / "environ").write_bytes(b"A=1\0NOEMA_REFLECT_LOCAL_FALLBACK=1\0")
        self.make_db([("m01", "turn", "DONE", t0 + 100, None), ("m01", "turn", "DONE", t0 + 600, None),
                      ("m02", "reflection", "DEADLINE_MISSED", t0 + 700, "not_admitted")])
        r = vw.cmd_read(self.host, FLAG2)
        self.assertEqual(r["roll"], "done")
        self.assertEqual(r["since_change_s"], 3100)
        self.assertEqual(r["since_change"]["turn"]["states"], {"DONE": 1})
        self.assertEqual(r["units"]["noema-player@m01"]["session_counts"], {"local": 1, "skipped": 1})
        self.assertTrue(r["units"]["noema-player@m06"]["env_flag_on"])
        self.assertFalse(r["units"]["noema-maint-patrol"]["env_flag_on"] or False)
        self.assertEqual(r["mem_available_mib"], 2400)
        self.assertIsNone(r["stop"])
        text = (self.host.dir(FLAG2) / "readings.jsonl").read_text()
        self.assertEqual(len(text.splitlines()), 1)
        self.assertNotIn(SECRET, text)
        self.assertFalse(any("--unit=noema-flag2-rollback" in c for c in self.shell.calls))

    def test_counts_survive_a_rotation_inside_the_window(self):
        self.start()
        self.finish_roll()
        log = self.host.logs / "noema-player@m02.log"
        with log.open("a") as fh:
            fh.write('{"reflection_route": "local"}\n' * 3)
        self.assertEqual(vw.cmd_read(self.host, FLAG2)["units"]["noema-player@m02"]["session_counts"], {"local": 3})
        with log.open("a") as fh:
            fh.write('{"reflection_route": "local"}\n')
        with gzip.open(log.with_name(log.name + ".1.gz"), "wb") as fh:
            fh.write(log.read_bytes())
        log.write_text('{"reflection_route": "cloud"}\n' * 200)  # regrows past the start's mark
        r = vw.cmd_read(self.host, FLAG2)
        self.assertEqual(r["units"]["noema-player@m02"]["session_counts"], {"cloud": 200, "local": 4})

    def test_a_stop_rule_starts_the_rollback_unit(self):
        self.start()
        t0 = self.clock[0]
        self.finish_roll(at=t0 + 10)
        self.make_db([("m01", "turn", "DEADLINE_MISSED" if i < 5 else "DONE", t0 + 20 + i, "late") for i in range(20)])
        self.clock[0] = t0 + 3600
        r = vw.cmd_read(self.host, FLAG2)
        self.assertEqual(r["stop"], "turn_deadline_misses")
        call = self.shell.calls[self.shell.index("--unit=noema-flag2-rollback")]
        self.assertIn("rollback flag2 --reason turn_deadline_misses", call)

    def test_a_dry_reading_appends_nothing_and_rolls_nothing_back(self):
        self.start()
        self.shell.units["noema-player@m02"] = ("active", 3, 999)
        r, out = self.run_quiet(vw.cmd_read, self.host, FLAG2, dry=True)
        self.assertEqual(r["stop"], "restart_loop")
        self.assertFalse((self.host.dir(FLAG2) / "readings.jsonl").exists())
        self.assertFalse(any("rollback" in c and "is-active" not in c for c in self.shell.calls))
        self.assertIn('"stop": "restart_loop"', out)

    def test_rollback_turns_the_flag_off_rolls_once_and_is_safe_to_repeat(self):
        self.start()
        self.carry_flag()
        rc, _ = self.run_quiet(vw.cmd_rollback, self.host, FLAG2, "turn_deadline_misses")
        self.assertEqual(rc, 0)
        self.assertIn("NOEMA_REFLECT_LOCAL_FALLBACK=0\n", self.host.runtime.read_text())
        self.assertIn("NOEMA_INFERENCE_SCHEDULER=1\n", self.host.runtime.read_text())  # earlier flags stay
        last = json.loads((self.host.dir(FLAG2) / "rollback.json").read_text())["last"]
        self.assertEqual((last["result"], last["took_a_turn"], last["roll_done"], last["still_on"]), ("flag_off", 7, True, 0))
        roll = next(i for i, c in enumerate(self.shell.calls) if c.startswith("bash -c"))
        self.assertGreater(self.shell.index("stop noema-flag2-read.timer"), roll)  # watched until it is all off
        rolls = sum(c.startswith("bash -c") for c in self.shell.calls)
        rc, _ = self.run_quiet(vw.cmd_rollback, self.host, FLAG2, "again")
        self.assertEqual(rc, 0)
        self.assertEqual(sum(c.startswith("bash -c") for c in self.shell.calls), rolls)
        rb = json.loads((self.host.dir(FLAG2) / "rollback.json").read_text())
        self.assertEqual([a["result"] for a in rb["attempts"]], ["flag_off", "already_off"])

    def test_a_rollback_whose_roll_stopped_partway_is_resumed_and_its_record_kept(self):
        self.start()
        self.finish_roll()
        self.carry_flag()
        self.shell.roll_restarts = False  # the roll stops before the later residents
        rc, _ = self.run_quiet(vw.cmd_rollback, self.host, FLAG2, "restart_loop")
        self.assertEqual(rc, 1)
        self.assertFalse(any("stop noema-flag2-read.timer" in c for c in self.shell.calls))  # still watched
        r = vw.cmd_read(self.host, FLAG2)
        self.assertEqual((r["rollback"], r["stop"]), ("incomplete", "rollback_incomplete"))
        self.assertIn("--reason rollback_incomplete", self.shell.calls[self.shell.index("--unit=noema-flag2-rollback")])
        self.shell.roll_restarts = True
        rc, _ = self.run_quiet(vw.cmd_rollback, self.host, FLAG2, "rollback_incomplete")
        self.assertEqual(rc, 0)  # the file was already off; the processes were not, so it rolled again
        rb = json.loads((self.host.dir(FLAG2) / "rollback.json").read_text())
        self.assertEqual([(a["result"], a.get("still_on")) for a in rb["attempts"]], [("incomplete", 6), ("flag_off", 0)])
        self.assertIn("stop noema-flag2-read.timer", " | ".join(self.shell.calls))

    def test_after_three_incomplete_attempts_the_reader_gives_up_and_says_so(self):
        self.start()
        self.finish_roll()
        self.carry_flag()
        self.shell.roll_restarts = False
        for _ in range(vw.MAX_ROLLBACK_ATTEMPTS):
            self.run_quiet(vw.cmd_rollback, self.host, FLAG2, "restart_loop")
        r = vw.cmd_read(self.host, FLAG2)
        self.assertEqual((r["rollback"], r["stop"]), ("gave_up", None))
        self.run_quiet(vw.cmd_end, self.host, FLAG2)
        self.assertEqual(json.loads((self.host.dir(FLAG2) / "end.json").read_text())["change"], "rollback_gave_up")

    def test_rollback_waits_for_a_running_roll(self):
        self.start()
        rolling = iter([True, True, False])
        real = self.shell.__call__

        def shell(argv, **kw):
            if argv[0] == "pgrep":
                return SimpleNamespace(returncode=0 if next(rolling) else 1, stdout="", stderr="")
            return real(argv, **kw)

        self.host.sh = shell
        t = self.clock[0]
        self.run_quiet(vw.cmd_rollback, self.host, FLAG2, "restart_loop")
        self.assertEqual(self.clock[0] - t, 60)

    def test_a_clean_end_keeps_the_flag_on(self):
        self.start()
        self.finish_roll()
        self.run_quiet(vw.cmd_end, self.host, FLAG2)
        end = json.loads((self.host.dir(FLAG2) / "end.json").read_text())
        self.assertEqual((end["stop"], end["change"]), (None, "stays_on"))
        self.assertIn("NOEMA_REFLECT_LOCAL_FALLBACK=1\n", self.host.runtime.read_text())
        self.assertLess(self.shell.index("stop noema-flag2-read.timer"), self.shell.index("noema_orin.inference_scheduler"))
        self.assertTrue(json.loads((self.host.dir(FLAG2) / "readings.jsonl").read_text())["final"])

    def test_an_end_that_trips_a_rule_still_rolls_back(self):
        self.start()
        self.finish_roll()
        self.shell.units["noema-player@m05"] = ("active", 2, 998)
        self.run_quiet(vw.cmd_end, self.host, FLAG2)
        self.assertEqual(json.loads((self.host.dir(FLAG2) / "end.json").read_text())["change"], "rolling_back")
        self.assertIn("--reason restart_loop", self.shell.calls[self.shell.index("--unit=noema-flag2-rollback")])

    def test_a_roll_that_never_finished_is_a_stop(self):
        self.start()
        self.assertEqual(vw.cmd_read(self.host, FLAG2)["stop"], "roll_failed")

    def test_the_summary_condenses_the_readings(self):
        self.start()
        self.finish_roll()
        vw.cmd_read(self.host, FLAG2)
        self.run_quiet(vw.cmd_end, self.host, FLAG2)
        out, printed = self.run_quiet(vw.cmd_summary, self.host, FLAG2)
        self.assertEqual((out["readings"], out["stops"], out["key"]), (2, [], "NOEMA_REFLECT_LOCAL_FALLBACK"))
        self.assertEqual(out["end"]["change"], "stays_on")
        self.assertEqual(json.loads(printed)["window"], "flag2")


class SwapWindow(WindowCase):
    def setUp(self):
        super().setUp()
        cand = self.host.candidate
        cand.parent.mkdir(parents=True)
        cand.write_bytes(b"weights")
        patch = mock.patch.multiple(vw, SWAP_BYTES=7, SWAP_SHA256=hashlib.sha256(b"weights").hexdigest())
        patch.start()
        self.addCleanup(patch.stop)

    def test_start_writes_the_override_restarts_the_server_and_records_what_it_serves(self):
        self.start(SWAP)
        self.assertEqual(oct(self.host.swap_env.stat().st_mode & 0o777), "0o600")
        state = json.loads((self.host.dir(SWAP) / "state.json").read_text())
        self.assertEqual(state["served_model"], "Qwen3-1.7B-Q4_K_M.gguf")
        self.assertEqual(state["server_pid"], 501)
        self.assertFalse(any("rolling-restart" in c for c in self.shell.calls))  # the residents keep running
        self.clock[0] += 3600
        r = vw.cmd_read(self.host, SWAP)
        self.assertEqual((r["server"]["model"], r["server"]["same_pid"], r["server"]["env_swap"]),
                         ("Qwen3-1.7B-Q4_K_M.gguf", True, True))
        self.assertEqual(r["since_change_s"], 3600)
        self.assertIsNone(r["stop"])

    def test_a_server_restart_inside_the_window_rolls_back_to_the_resident_model(self):
        self.start(SWAP)
        self.shell.units[vw.SERVER_UNIT] = ("active", 1, 777)
        self.assertEqual(vw.cmd_read(self.host, SWAP)["stop"], "server_restarted")
        self.run_quiet(vw.cmd_rollback, self.host, SWAP, "server_restarted")
        self.assertFalse(self.host.swap_env.exists())
        self.assertEqual(len(list(self.host.conf.glob("llama-server.env.rolledback.*"))), 1)
        result = json.loads((self.host.dir(SWAP) / "rollback.json").read_text())["last"]
        self.assertEqual((result["result"], result["model"], result["server_healthy"]), ("server_back", BASE, True))
        self.run_quiet(vw.cmd_rollback, self.host, SWAP, "again")
        self.assertEqual(json.loads((self.host.dir(SWAP) / "rollback.json").read_text())["last"]["result"], "already_off")

    def test_a_server_still_serving_the_finalist_is_restarted_even_with_the_file_gone(self):
        self.start(SWAP)
        self.host.swap_env.unlink()  # moved aside, but the restart never happened
        rc, _ = self.run_quiet(vw.cmd_rollback, self.host, SWAP, "server_restarted")
        self.assertEqual(rc, 0)
        last = json.loads((self.host.dir(SWAP) / "rollback.json").read_text())["last"]
        self.assertEqual((last["result"], last["model"]), ("server_back", BASE))

    def test_a_server_that_never_comes_up_is_rolled_back_at_once(self):
        self.host.healthy = lambda: not self.host.swap_env.exists()  # the finalist never answers; Qwen2.5-3B does
        rc, out = self.run_quiet(vw.cmd_start, self.host, SWAP, apply=True, script=ROOT / "scripts" / "v1_window.py")
        self.assertEqual(rc, 1)
        self.assertIn("rolling back", out)
        self.assertFalse(self.host.swap_env.exists())
        self.assertEqual(json.loads((self.host.dir(SWAP) / "rollback.json").read_text())["last"]["reason"],
                         "swap_not_healthy")

    def test_a_rollback_that_cannot_bring_the_server_back_says_so(self):
        self.healthy[0] = False
        rc, _ = self.run_quiet(vw.cmd_start, self.host, SWAP, apply=True, script=ROOT / "scripts" / "v1_window.py")
        self.assertEqual(rc, 2)
        last = json.loads((self.host.dir(SWAP) / "rollback.json").read_text())["last"]
        self.assertEqual((last["result"], last["server_healthy"]), ("incomplete", False))
        self.assertFalse(any("stop noema-swap-read.timer" in c for c in self.shell.calls))  # the reader retries it

    def test_low_memory_at_a_reading_rolls_the_swap_back(self):
        self.start(SWAP)
        (self.proc / "meminfo").write_text("MemAvailable: 1500000 kB\n")
        self.assertEqual(vw.cmd_read(self.host, SWAP)["stop"], "mem_below_floor")


class Cli(unittest.TestCase):
    def test_only_the_four_windows_exist(self):
        self.assertEqual(sorted(vw.WINDOWS), ["flag2", "flag3", "flag4", "swap"])
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
            vw.main(["start", "flag5"])


if __name__ == "__main__":
    unittest.main()
