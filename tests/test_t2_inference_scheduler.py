"""T-2 (#395): one host-wide class scheduler for local model calls (v1 SPEC R3, D-129 option B)."""
from __future__ import annotations

import importlib.util
import os
import sqlite3
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
FAST = {"survival": (5.0, 60), "turn": (5.0, 60), "goal": (5.0, 400), "speech": (5.0, 200),
        "reflection": (5.0, 240), "batch": (5.0, 512)}


def _sched(db, member, *, level="GREEN", limits=None, **kw):
    from noema_orin.inference_scheduler import InferenceScheduler, class_limits

    return InferenceScheduler(db, member=member, admission=lambda: level if not callable(level) else level(),
                              limits=class_limits({}, overrides=limits or FAST), poll_s=0.005, **kw)


class _Holder:
    """Run one call that blocks until released, so other calls queue behind it."""

    def __init__(self, sched, cls="turn"):
        self.started = threading.Event()
        self.release = threading.Event()
        self.result = None
        self.thread = threading.Thread(target=self._run, args=(sched, cls), daemon=True)

    def _run(self, sched, cls):
        def call(timeout, max_tokens):
            self.started.set()
            self.release.wait(10)
            return {"ok": True}
        self.result = sched.run(cls, call, max_tokens=60)

    def __enter__(self):
        self.thread.start()
        assert self.started.wait(5)
        return self

    def __exit__(self, *exc):
        self.release.set()
        self.thread.join(5)


def _wait_queued(db, n, timeout=5.0):
    """Block until `n` rows are QUEUED, so thread start order cannot flip the test on a slow runner."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with sqlite3.connect(db) as con:
            if con.execute("SELECT COUNT(*) FROM sched_v1 WHERE state='QUEUED'").fetchone()[0] >= n:
                return
        time.sleep(0.005)
    raise AssertionError(f"{n} rows never queued")


def _rows(db):
    with sqlite3.connect(db) as con:
        return con.execute("SELECT member, cls, state, reason FROM sched_v1 ORDER BY enqueued").fetchall()


class ClassTableTests(unittest.TestCase):
    def test_defaults_match_the_spec_table(self):
        from noema_orin.inference_scheduler import CLASS_ORDER, class_limits

        self.assertEqual(CLASS_ORDER, ("survival", "turn", "goal", "speech", "reflection", "batch"))
        limits = class_limits({})
        self.assertEqual({k: (v.deadline_s, v.max_tokens) for k, v in limits.items()},
                         {"survival": (2.0, 60), "turn": (2.0, 60), "goal": (6.0, 400), "speech": (6.0, 200),
                          "reflection": (30.0, 240), "batch": (120.0, 512)})

    def test_env_overrides_and_fails_closed(self):
        from noema_orin.inference_scheduler import class_limits

        limits = class_limits({"NOEMA_SCHED_TURN_DEADLINE_S": "3.5", "NOEMA_SCHED_TURN_MAX_TOKENS": "80"})
        self.assertEqual((limits["turn"].deadline_s, limits["turn"].max_tokens), (3.5, 80))
        for bad in ({"NOEMA_SCHED_TURN_DEADLINE_S": "0"}, {"NOEMA_SCHED_GOAL_MAX_TOKENS": "-1"},
                    {"NOEMA_SCHED_BATCH_DEADLINE_S": "soon"}):
            with self.subTest(env=bad), self.assertRaises(ValueError):
                class_limits(bad)


class FromEnvTests(unittest.TestCase):
    def test_flag_off_means_no_scheduler(self):
        from noema_orin.inference_scheduler import from_env

        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(from_env({}, member="m01", root=Path(tmp)))
            self.assertIsNone(from_env({"NOEMA_INFERENCE_SCHEDULER": "0"}, member="m01", root=Path(tmp)))

    def test_flag_on_uses_a_host_wide_db_under_shared(self):
        from noema_orin.inference_scheduler import from_env

        with tempfile.TemporaryDirectory() as tmp:
            sched = from_env({"NOEMA_INFERENCE_SCHEDULER": "1"}, member="m01", root=Path(tmp))
            self.assertEqual(sched.db_path, Path(tmp) / "shared" / "inference-scheduler.db")
            self.assertEqual(sched.member, "m01")
            other = from_env({"NOEMA_INFERENCE_SCHEDULER": "1", "NOEMA_INFERENCE_SCHEDULER_DB": str(Path(tmp) / "x.db")},
                             member="m02", root=Path(tmp))
            self.assertEqual(other.db_path, Path(tmp) / "x.db")
            sched.run("turn", lambda timeout, max_tokens: {"ok": 1}, max_tokens=60)
            self.assertEqual(os.stat(sched.db_path).st_mode & 0o777, 0o600)


class RunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "sched.db"

    def test_a_call_gets_the_class_cap_and_a_timeout_within_the_deadline(self):
        seen = {}
        sched = _sched(self.db, "m01", limits={**FAST, "turn": (2.0, 60)})

        def call(timeout, max_tokens):
            seen.update(timeout=timeout, max_tokens=max_tokens)
            return {"choice": 1}

        self.assertEqual(sched.run("turn", call, max_tokens=400), {"choice": 1})
        self.assertEqual(seen["max_tokens"], 60)
        self.assertLessEqual(seen["timeout"], 2.0)
        self.assertGreater(seen["timeout"], 1.0)
        self.assertEqual(_rows(self.db), [("m01", "turn", "DONE", None)])

    def test_unknown_class_is_refused(self):
        with self.assertRaises(ValueError):
            _sched(self.db, "m01").run("chat", lambda timeout, max_tokens: {}, max_tokens=10)

    def test_a_higher_queued_class_starts_first_and_the_running_call_is_not_cancelled(self):
        order = []
        holder_sched = _sched(self.db, "m01")
        low = _sched(self.db, "m02")
        high = _sched(self.db, "m03")
        with _Holder(holder_sched) as holder:
            t_low = threading.Thread(target=lambda: low.run(
                "reflection", lambda timeout, max_tokens: order.append("reflection") or {}, max_tokens=10))
            t_low.start()
            _wait_queued(self.db, 1)  # reflection is queued first
            t_high = threading.Thread(target=lambda: high.run(
                "survival", lambda timeout, max_tokens: order.append("survival") or {}, max_tokens=10))
            t_high.start()
            _wait_queued(self.db, 2)
            self.assertEqual(order, [])  # nothing starts while the holder runs
        t_low.join(5)
        t_high.join(5)
        self.assertEqual(holder.result, {"ok": True})  # the running call finished normally
        self.assertEqual(order, ["survival", "reflection"])

    def test_same_class_is_first_in_first_out(self):
        order = []
        with _Holder(_sched(self.db, "m01")):
            threads = []
            for member in ("m02", "m03", "m04"):
                s = _sched(self.db, member)
                t = threading.Thread(target=lambda s=s, m=member: s.run(
                    "turn", lambda timeout, max_tokens: order.append(m) or {}, max_tokens=10))
                t.start()
                threads.append(t)
                _wait_queued(self.db, len(threads))
        for t in threads:
            t.join(5)
        self.assertEqual(order, ["m02", "m03", "m04"])

    def test_the_stall_probe_never_spends_the_calls_deadline(self):
        """D-144's snapshot is measurement: a slow probe must not turn a call that would run into a miss.

        CI run 48401343294 (2026-12-09) missed a 50 ms deadline once the Linux default probe sat inside it.
        """
        t = [1000.0]

        def probe():
            t[0] += 10.0  # each snapshot takes "10 s", far past the 1 s deadline
            return None

        sched = _sched(self.db, "m01", limits={**FAST, "turn": (1.0, 60)}, clock=lambda: t[0],
                       sleep=lambda s: None, stall_probe=probe)
        self.assertEqual(sched.run("turn", lambda timeout, max_tokens: {"ok": 1}, max_tokens=10), {"ok": 1})
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT state FROM sched_v1").fetchone(), ("DONE",))

    def test_a_queued_deadline_miss_abstains_without_calling(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        called = []
        late = _sched(self.db, "m02", limits={**FAST, "turn": (0.2, 60)})
        with _Holder(_sched(self.db, "m01")):
            with self.assertRaises(SchedulerAbstain) as ctx:
                late.run("turn", lambda timeout, max_tokens: called.append(1) or {}, max_tokens=10)
        self.assertEqual(ctx.exception.reason, "deadline_missed")
        self.assertEqual(called, [])
        self.assertIn(("m02", "turn", "DEADLINE_MISSED", "queued"), _rows(self.db))

    def test_an_answer_after_the_deadline_is_discarded(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        sched = _sched(self.db, "m01", limits={**FAST, "turn": (0.1, 60)})

        def slow(timeout, max_tokens):
            time.sleep(0.2)
            return {"choice": 0}

        with self.assertRaises(SchedulerAbstain) as ctx:
            sched.run("turn", slow, max_tokens=10)
        self.assertEqual(ctx.exception.reason, "deadline_missed")
        self.assertEqual(_rows(self.db), [("m01", "turn", "DEADLINE_MISSED", "late")])

    def test_call_errors_and_empty_results_are_recorded(self):
        sched = _sched(self.db, "m01")

        def boom(timeout, max_tokens):
            raise OSError("connection refused")

        with self.assertRaises(OSError):
            sched.run("turn", boom, max_tokens=10)
        self.assertIsNone(sched.run("turn", lambda timeout, max_tokens: None, max_tokens=10))
        self.assertEqual([r[2] for r in _rows(self.db)], ["CALL_ERROR", "NO_RESULT"])
        # The slot is free again.
        self.assertEqual(sched.run("turn", lambda timeout, max_tokens: {"a": 1}, max_tokens=10), {"a": 1})


class MultiProcessTests(unittest.TestCase):
    CHILD = (
        "import sys, time, json\n"
        "from noema_orin.inference_scheduler import InferenceScheduler, class_limits\n"
        "db, member, log = sys.argv[1:4]\n"
        "s = InferenceScheduler(db, member=member, limits=class_limits({}, overrides={'turn': (10.0, 60)}), poll_s=0.005)\n"
        "def call(timeout, max_tokens):\n"
        "    t0 = time.time(); time.sleep(0.15); t1 = time.time()\n"
        "    open(log, 'a').write(json.dumps([member, t0, t1]) + '\\n')\n"
        "    return {}\n"
        "s.run('turn', call, max_tokens=10)\n"
    )

    def test_separate_processes_never_overlap_on_the_slot(self):
        import json
        import subprocess
        import sys

        with tempfile.TemporaryDirectory() as tmp:
            db, log = Path(tmp) / "s.db", Path(tmp) / "log.jsonl"
            env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
            # All four open a fresh DB at once, as six residents do after a restart.
            procs = [subprocess.Popen([sys.executable, "-c", self.CHILD, str(db), f"m0{i}", str(log)], env=env)
                     for i in range(1, 5)]
            try:
                codes = [proc.wait(30) for proc in procs]
            finally:
                for proc in procs:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
            self.assertEqual(codes, [0, 0, 0, 0])
            spans = sorted((t0, t1) for _m, t0, t1 in map(json.loads, log.read_text().splitlines()))
            self.assertEqual(len(spans), 4)
            for (_a0, a1), (b0, _b1) in zip(spans, spans[1:]):
                self.assertLessEqual(a1, b0)
            self.assertEqual(sorted(r[2] for r in _rows(db)), ["DONE"] * 4)


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "sched.db"

    def test_reflection_and_batch_need_green(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        for level in ("AMBER", "RED"):
            for cls in ("reflection", "batch"):
                with self.subTest(level=level, cls=cls):
                    sched = _sched(self.db, "m01", level=level, limits={**FAST, cls: (0.15, 60)})
                    with self.assertRaises(SchedulerAbstain) as ctx:
                        sched.run(cls, lambda timeout, max_tokens: {}, max_tokens=10)
                    self.assertEqual(ctx.exception.reason, "deadline_missed")
        self.assertTrue(all(r[3] == "not_admitted" for r in _rows(self.db)))

    def test_a_slow_enqueue_still_records_not_admitted(self):
        """The enqueue commit can outlast a short deadline on a loaded host (CI run 48175827065, 2026-12-08).

        The first look at the row must still ask admission, so an AMBER reflection records `not_admitted`, not
        `queued`: it was never waiting behind another call.
        """
        from noema_orin.inference_scheduler import SchedulerAbstain

        ticks = iter([1000.0])  # the first read sets the deadline; every later read is past it

        def clock():
            return next(ticks, 1001.0)

        sched = _sched(self.db, "m01", level="AMBER", limits={**FAST, "reflection": (0.15, 60)}, clock=clock)
        with self.assertRaises(SchedulerAbstain) as ctx:
            sched.run("reflection", lambda timeout, max_tokens: {}, max_tokens=10)
        self.assertEqual(ctx.exception.reason, "deadline_missed")
        self.assertEqual([r[3] for r in _rows(self.db)], ["not_admitted"])

    def test_an_admitted_call_past_its_deadline_records_queued(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        ticks = iter([1000.0])

        def clock():
            return next(ticks, 1001.0)

        sched = _sched(self.db, "m01", level="GREEN", limits={**FAST, "turn": (0.15, 60)}, clock=clock)
        with self.assertRaises(SchedulerAbstain):
            sched.run("turn", lambda timeout, max_tokens: {}, max_tokens=10)
        self.assertEqual([r[2:] for r in _rows(self.db)], [("DEADLINE_MISSED", "queued")])

    def test_red_admits_only_survival_and_turn(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        for cls in ("survival", "turn"):
            self.assertEqual(_sched(self.db, "m01", level="RED").run(cls, lambda timeout, max_tokens: {"x": 1},
                                                                      max_tokens=10), {"x": 1})
        for cls in ("goal", "speech"):
            sched = _sched(self.db, "m01", level="RED", limits={**FAST, cls: (0.15, 60)})
            with self.assertRaises(SchedulerAbstain):
                sched.run(cls, lambda timeout, max_tokens: {}, max_tokens=10)
        self.assertEqual(_sched(self.db, "m01", level="AMBER").run("goal", lambda timeout, max_tokens: {"g": 1},
                                                                   max_tokens=10), {"g": 1})

    def test_reflection_waits_for_an_empty_queue(self):
        order = []
        with _Holder(_sched(self.db, "m01")):
            refl = _sched(self.db, "m02")
            turn = _sched(self.db, "m03")
            t1 = threading.Thread(target=lambda: refl.run(
                "reflection", lambda timeout, max_tokens: order.append("reflection") or {}, max_tokens=10))
            t1.start()
            _wait_queued(self.db, 1)
            t2 = threading.Thread(target=lambda: turn.run(
                "turn", lambda timeout, max_tokens: order.append("turn") or {}, max_tokens=10))
            t2.start()
            _wait_queued(self.db, 2)
        t1.join(5)
        t2.join(5)
        self.assertEqual(order, ["turn", "reflection"])

    def test_an_unreadable_admission_counts_as_amber(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        def broken():
            raise OSError("no sysfs")

        sched = _sched(self.db, "m01", level=broken, limits={**FAST, "reflection": (0.15, 60)})
        with self.assertRaises(SchedulerAbstain):
            sched.run("reflection", lambda timeout, max_tokens: {}, max_tokens=10)
        self.assertEqual(sched.run("goal", lambda timeout, max_tokens: {"g": 1}, max_tokens=10), {"g": 1})


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "sched.db"

    def _plant(self, state, pid, started_ago=0.0, deadline_in=60.0):
        sched = _sched(self.db, "m09")
        sched.run("turn", lambda timeout, max_tokens: {}, max_tokens=1)  # creates the schema
        now = time.time()
        with sqlite3.connect(self.db) as con:
            con.execute("INSERT INTO sched_v1 (id, member, cls, rank, pid, state, enqueued, deadline, started) "
                        "VALUES ('planted', 'm09', 'turn', 1, ?, ?, ?, ?, ?)",
                        (pid, state, now - started_ago, now + deadline_in, now - started_ago if state == "RUNNING" else None))

    def test_a_dead_holder_is_reaped(self):
        for state in ("RUNNING", "QUEUED"):
            with self.subTest(state=state):
                with sqlite3.connect(self.db) as con:
                    con.execute("DELETE FROM sched_v1") if self.db.exists() and con.execute(
                        "SELECT name FROM sqlite_master WHERE name='sched_v1'").fetchone() else None
                self._plant(state, pid=2 ** 22 + 12345)  # no such process
                out = _sched(self.db, "m01", limits={**FAST, "turn": (1.0, 60)}).run(
                    "turn", lambda timeout, max_tokens: {"ok": 1}, max_tokens=10)
                self.assertEqual(out, {"ok": 1})
                with sqlite3.connect(self.db) as con:
                    planted = con.execute("SELECT state, reason FROM sched_v1 WHERE id='planted'").fetchone()
                self.assertEqual(planted, ("ABANDONED", "owner_dead"))

    def test_a_live_holder_past_its_deadline_and_grace_is_reaped(self):
        self._plant("RUNNING", pid=os.getpid(), started_ago=30.0, deadline_in=-20.0)
        out = _sched(self.db, "m01", limits={**FAST, "turn": (1.0, 60)}).run(
            "turn", lambda timeout, max_tokens: {"ok": 1}, max_tokens=10)
        self.assertEqual(out, {"ok": 1})
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT state, reason FROM sched_v1 WHERE id='planted'").fetchone(),
                             ("ABANDONED", "lease_expired"))


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "sched.db"

    def test_summary_reports_classes_states_waits_and_jain(self):
        from noema_orin.inference_scheduler import SchedulerAbstain, summarize

        a = _sched(self.db, "m01")
        b_ok = _sched(self.db, "m02")  # m02's served call gets FAST's deadline: 50 ms flaked on a loaded runner
        b = _sched(self.db, "m02", limits={**FAST, "turn": (0.05, 60)})
        for _ in range(3):
            a.run("turn", lambda timeout, max_tokens: {}, max_tokens=10)
        b_ok.run("turn", lambda timeout, max_tokens: {}, max_tokens=10)

        def slow(timeout, max_tokens):
            time.sleep(0.1)
            return {}

        with self.assertRaises(SchedulerAbstain):
            b.run("turn", slow, max_tokens=10)
        a.record_untimed("embed", duration_ms=12.5, ok=True)
        out = summarize(self.db, window_s=600)
        self.assertEqual(out["label"], "TELEMETRY")
        turn = out["classes"]["turn"]
        self.assertEqual(turn["states"], {"DONE": 4, "DEADLINE_MISSED": 1})
        self.assertEqual(turn["queued"], 0)
        # Service ratio per resident: m01 3/3, m02 1/2 -> Jain = (1 + 0.5)^2 / (2 * (1 + 0.25)) = 0.9
        self.assertEqual(turn["jain_service_ratio"], {"status": "OBSERVED", "value": 0.9, "residents": 2})
        self.assertEqual(out["classes"]["embed"]["states"], {"DONE": 1})
        self.assertEqual(out["classes"]["goal"]["jain_service_ratio"]["status"], "NOT_COMPUTABLE")
        self.assertEqual(out["residents"]["m01"]["requested"], 3)
        self.assertIsNone(out["running"])
        self.assertIn("p95_wait_ms", turn)

    def test_rolling_window_and_pruning(self):
        from noema_orin.inference_scheduler import summarize

        sched = _sched(self.db, "m01", retain_s=3600)
        sched.run("turn", lambda timeout, max_tokens: {}, max_tokens=10)
        old = time.time() - 7200
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE sched_v1 SET enqueued=?, deadline=?, started=?, finished=?", (old, old + 2, old, old))
        self.assertEqual(summarize(self.db, window_s=600)["classes"]["turn"]["states"], {})
        sched.run("turn", lambda timeout, max_tokens: {}, max_tokens=10)  # enqueue prunes rows past retain_s
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM sched_v1").fetchone()[0], 1)

    def test_summary_command_prints_json(self):
        import io
        import json
        from contextlib import redirect_stdout

        from noema_orin.inference_scheduler import main

        _sched(self.db, "m01").run("turn", lambda timeout, max_tokens: {}, max_tokens=10)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["summary", "--db", str(self.db)]), 0)
        self.assertEqual(json.loads(buf.getvalue())["classes"]["turn"]["states"], {"DONE": 1})
        buf = io.StringIO()
        with redirect_stdout(buf):
            main(["summary", "--db", str(self.db) + ".missing"])
        self.assertEqual(json.loads(buf.getvalue())["status"], "NOT_COMPUTABLE")

    def test_embeddings_never_take_the_slot(self):
        sched = _sched(self.db, "m01")
        with _Holder(_sched(self.db, "m02")):
            t0 = time.monotonic()
            sched.record_untimed("embed", duration_ms=3.0, ok=False)
            self.assertLess(time.monotonic() - t0, 0.5)
        with self.assertRaises(ValueError):
            sched.record_untimed("turn", duration_ms=1.0, ok=True)


@unittest.skipUnless(_HAS_CLIENT, "OrinAdapter needs noema_client")
class AdapterWiringTests(unittest.TestCase):
    def _adapter(self):
        from noema_orin.orin_adapter import OrinAdapter

        ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b", timeout=15.0)
        ad.independent_mode = True  # no cloud call in these tests
        return ad

    def test_flag_off_calls_llama_exactly_as_before(self):
        ad = self._adapter()
        calls = []
        with patch.dict(os.environ, {"NOEMA_INFERENCE_MODE": "local_first"}), \
                patch("noema_orin.llm_client.call_llama_server", side_effect=lambda **kw: calls.append(kw) or {"choice": 0}):
            self.assertEqual(ad._chat_unadmitted("s", "u", num_predict=60), {"choice": 0})
        self.assertEqual((calls[0]["max_tokens"], calls[0]["timeout"]), (60, 15.0))

    def test_flag_on_routes_local_calls_through_the_scheduler_with_the_scoped_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            ad = self._adapter()
            ad.inference_scheduler = _sched(Path(tmp) / "s.db", "m01", limits={**FAST, "survival": (1.5, 60)})
            calls = []
            with patch.dict(os.environ, {"NOEMA_INFERENCE_MODE": "local_first"}), \
                    patch("noema_orin.llm_client.call_llama_server", side_effect=lambda **kw: calls.append(kw) or {"choice": 1}):
                with ad.inference_class_scope("survival"):
                    self.assertEqual(ad._chat_unadmitted("s", "u", num_predict=400), {"choice": 1})
            self.assertEqual(calls[0]["max_tokens"], 60)
            self.assertLessEqual(calls[0]["timeout"], 1.5)
            self.assertEqual(_rows(Path(tmp) / "s.db"), [("m01", "survival", "DONE", None)])
            self.assertEqual(getattr(ad, "_inference_class", None), None)  # the scope is reset

    def test_an_abstain_propagates_instead_of_falling_through(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        with tempfile.TemporaryDirectory() as tmp:
            ad = self._adapter()
            ad.inference_scheduler = _sched(Path(tmp) / "s.db", "m01", limits={**FAST, "turn": (0.05, 60)})

            def slow(**kw):
                time.sleep(0.1)
                return {"choice": 0}

            with patch.dict(os.environ, {"NOEMA_INFERENCE_MODE": "local_first"}), \
                    patch("noema_orin.llm_client.call_llama_server", side_effect=slow):
                with self.assertRaises(SchedulerAbstain):
                    ad._chat_unadmitted("s", "u", num_predict=60)

    def test_ask_uses_survival_at_or_below_the_energy_floor(self):
        ad = self._adapter()
        ad.policy_knobs = {"energy_reserve_floor": 3}
        self.assertEqual(ad._turn_class({"resources": {"energy": 2}}), "survival")
        self.assertEqual(ad._turn_class({"resources": {"energy": 3}}), "survival")
        self.assertEqual(ad._turn_class({"resources": {"energy": 9}}), "turn")
        self.assertEqual(ad._turn_class({}), "turn")



class AttachTests(unittest.TestCase):
    def test_players_attach_wraps_the_embedder_only_when_on(self):
        from noema_orin.inference_scheduler import attach

        class _Emb:
            model_name, dim = "e", 1

            def embed(self, text):
                return [0.0]

        with tempfile.TemporaryDirectory() as tmp:
            ad = types.SimpleNamespace()
            emb = _Emb()
            self.assertIs(attach(ad, member="m01", root=Path(tmp), embedder=emb, env={}), emb)
            self.assertIsNone(getattr(ad, "inference_scheduler", None))
            wrapped = attach(ad, member="m01", root=Path(tmp), embedder=emb, env={"NOEMA_INFERENCE_SCHEDULER": "1"})
            self.assertIsNotNone(ad.inference_scheduler)
            self.assertEqual(wrapped.embed("a"), [0.0])
            self.assertEqual((wrapped.model_name, wrapped.dim), ("e", 1))
            self.assertEqual(_rows(ad.inference_scheduler.db_path)[0][:3], ("m01", "embed", "DONE"))
            from noema_orin.embedder import NullEmbedder

            null = NullEmbedder()
            self.assertIs(attach(ad, member="m01", root=Path(tmp), embedder=null,
                                 env={"NOEMA_INFERENCE_SCHEDULER": "1"}), null)
            self.assertIsNone(attach(ad, member="m01", root=Path(tmp), embedder=None,
                                     env={"NOEMA_INFERENCE_SCHEDULER": "1"}))


if __name__ == "__main__":
    unittest.main()
