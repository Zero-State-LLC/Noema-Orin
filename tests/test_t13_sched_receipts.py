"""T-13 (#411, D-141): #337 terminal receipts for every scheduled local model call.

Real subprocess workers and real local HTTP only; no live service, token or prompt. Behind
`NOEMA_SCHED_RECEIPTS=1`, which is effective only with `NOEMA_INFERENCE_SCHEDULER=1`.
"""
from __future__ import annotations

import http.server
import importlib.util
import io
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from noema_orin.terminal_reservation import (
    _SCHEMA as SCHEMA_V1,
    FixtureReservation,
    TerminalReservationStore,
    WorkKey,
)

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
A = WorkKey("scope-a", "backend-a", "generation-1", "request-a")
B = WorkKey("scope-b", "backend-a", "generation-2", "request-b")
FAST = {"survival": (5.0, 60), "turn": (5.0, 60), "goal": (5.0, 400), "speech": (5.0, 200),
        "reflection": (5.0, 240), "batch": (5.0, 512)}
ENV = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}


def _user_version(path):
    with closing(sqlite3.connect(path)) as con:
        return con.execute("PRAGMA user_version").fetchone()[0]


def _make_v1(path):
    """A schema-1 store exactly as the merged #333 fixture provisioned it before T-13."""
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    con = sqlite3.connect(path)
    con.executescript(SCHEMA_V1)
    con.close()


# -- the normative fixture ----------------------------------------------------------------------------------------
class FailedStateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_new_stores_are_schema_2_and_failed_is_allowed_only_from_running(self):
        for cls in (FixtureReservation, TerminalReservationStore):
            with self.subTest(store=cls.__name__):
                path = self.dir / f"{cls.__name__}.db"
                store = cls.initialize(path)
                self.assertEqual(_user_version(path), 2)
                self.assertTrue(store.supports_failed())
                self.assertTrue(store.reserve(A))
                self.assertFalse(store.record_terminal(A, "FAILED"))  # RESERVED is not RUNNING
                self.assertEqual(store.status(A), "RESERVED")
                self.assertTrue(store.claim(A))
                self.assertFalse(store.reserve(B))  # the one hold
                self.assertTrue(cls(path).record_terminal(A, "FAILED"))
                self.assertEqual(cls(path).status(A), "FAILED")
                self.assertTrue(cls(path).record_terminal(A, "FAILED"))  # idempotent, like every terminal word
                self.assertFalse(store.record_terminal(A, "COMPLETED"))  # terminal is final
                self.assertFalse(store.claim(A))
                self.assertTrue(store.reserve(B))  # FAILED released the hold

    def test_every_receipt_state_and_the_single_hold_across_all_keys(self):
        store = TerminalReservationStore.initialize(self.dir / "r.db")
        keys = [WorkKey("m01", "llama", "g1", f"req-{i}") for i in range(4)]
        outcomes = ["COMPLETED", "CANCELLED_EXECUTION_ENDED", "FAILED", "NEVER_STARTED"]
        for key, outcome in zip(keys, outcomes):
            with self.subTest(outcome=outcome):
                self.assertTrue(store.reserve(key))
                self.assertEqual(store.status(key), "RESERVED")
                other = WorkKey("m02", "other", "g9", "elsewhere-" + key.request_id)
                self.assertFalse(store.reserve(other), "a hold on any key blocks every other key")
                if outcome != "NEVER_STARTED":
                    self.assertTrue(store.claim(key))
                    self.assertEqual(store.status(key), "RUNNING")
                    self.assertFalse(store.reserve(other))
                self.assertTrue(store.record_terminal(key, outcome))
                self.assertEqual(store.status(key), outcome)
        summary = store.summary()
        self.assertEqual({k: summary[k] for k in outcomes}, dict.fromkeys(outcomes, 1))
        self.assertEqual((summary["held"], summary["total"]), (0, 4))

    def test_schema_1_stores_keep_working_and_cannot_hold_failed(self):
        path = self.dir / "v1.db"
        _make_v1(path)
        for cls in (FixtureReservation, TerminalReservationStore):
            with self.subTest(store=cls.__name__):
                store = cls(path)
                self.assertFalse(store.supports_failed())
                key = WorkKey("scope", "backend", "gen", "v1-" + cls.__name__)
                self.assertTrue(store.reserve(key))
                self.assertTrue(store.claim(key))
                self.assertFalse(store.record_terminal(key, "FAILED"))
                self.assertEqual(store.status(key), "RUNNING")  # the hold stays: fail closed
                self.assertTrue(store.record_terminal(key, "COMPLETED"))
        self.assertEqual(_user_version(path), 1)  # never migrated in place
        self.assertEqual(TerminalReservationStore(path).summary()["FAILED"], 0)

    def test_an_unknown_schema_fails_closed(self):
        path = self.dir / "v3.db"
        store = TerminalReservationStore.initialize(path)
        with closing(sqlite3.connect(path)) as con:
            con.execute("PRAGMA user_version = 3")
        self.assertFalse(store.reserve(A))
        self.assertFalse(store.supports_failed())
        self.assertEqual(store.status(A), "UNKNOWN")

    def test_capacity_fails_closed_with_failed_rows_counted(self):
        store = TerminalReservationStore.initialize(self.dir / "small.db", limit=2)
        for i in range(2):
            key = WorkKey("m01", "llama", "g1", f"r{i}")
            self.assertTrue(store.reserve(key) and store.claim(key) and store.record_terminal(key, "FAILED"))
        self.assertFalse(store.reserve(WorkKey("m01", "llama", "g1", "r2")))
        self.assertEqual(store.summary()["FAILED"], 2)

    def test_opening_never_creates_a_store(self):
        path = self.dir / "missing.db"
        store = TerminalReservationStore(path)
        self.assertFalse(store.supports_failed())
        self.assertFalse(store.reserve(A))
        self.assertFalse(path.exists())


# -- process identity ---------------------------------------------------------------------------------------------
class ProcessIdentityTests(unittest.TestCase):
    def test_running_exited_and_reused_identities(self):
        from noema_orin.process_identity import confirmed_gone, identity

        self.assertIsNotNone(identity(os.getpid()))
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            ident = identity(proc.pid)
            self.assertIsNotNone(ident)
            self.assertFalse(confirmed_gone(proc.pid, ident))
            self.assertTrue(confirmed_gone(proc.pid, ["not", "this", "process"]))
        finally:
            proc.kill()
            proc.wait()
        self.assertIsNone(identity(proc.pid))
        self.assertTrue(confirmed_gone(proc.pid, ident))

    def test_an_unreadable_identity_is_not_death(self):
        from noema_orin import process_identity

        with patch.object(process_identity, "identity", side_effect=process_identity.IdentityUnknown("x")):
            self.assertFalse(process_identity.confirmed_gone(os.getpid(), ["anything"]))
        self.assertFalse(process_identity.confirmed_gone(os.getpid(), None))


# -- a real local llama-server stand-in ---------------------------------------------------------------------------
class _Llama:
    """`ok` answers 200 JSON, `error` answers 500, `hang` reads the request and never answers."""

    def __init__(self, mode="ok", delay=0.0):
        self.mode, self.delay = mode, delay
        self.requests = 0
        self.spans = []
        self.received = threading.Event()
        self.release = threading.Event()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                t0 = time.time()
                self.rfile.read(int(self.headers.get("content-length", 0)))
                outer.requests += 1
                outer.received.set()
                if outer.mode == "hang":
                    outer.release.wait(30)
                    return
                time.sleep(outer.delay)
                if outer.mode == "error":
                    self.send_response(500)
                    self.send_header("content-length", "0")
                    self.end_headers()
                    return
                body = json.dumps({"choices": [{"message": {"content": '{"choice": 1}'}}]}).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                outer.spans.append((t0, time.time()))

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = "http://127.0.0.1:%d/v1" % self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


def _request(url, timeout=15.0):
    return {"base_url": url, "model": "fixture", "system": "fixture-system", "user": "fixture-user",
            "response_format": {"type": "json_object"}, "max_tokens": 60, "timeout": timeout}


def _receipted(db, member, store, *, limits=None, **kw):
    from noema_orin.inference_receipts import SchedulerReceipts
    from noema_orin.inference_scheduler import InferenceScheduler, class_limits

    return InferenceScheduler(db, member=member, admission=lambda: "GREEN",
                              limits=class_limits({}, overrides=limits or FAST), poll_s=0.005,
                              receipts=SchedulerReceipts(store, db, **kw))


def _ledger(db):
    with closing(sqlite3.connect(db)) as con:
        return con.execute("SELECT request_id, scope, owner_pid, worker_pid, phase FROM sched_receipts_v1 "
                           "ORDER BY created").fetchall()


def _sched_rows(db):
    with closing(sqlite3.connect(db)) as con:
        return con.execute("SELECT id, member, cls, state, reason FROM sched_v1 ORDER BY enqueued").fetchall()


def _key(row_id, member="m01"):
    from noema_orin.inference_receipts import BACKEND, DEFAULT_GENERATION

    return WorkKey(member, BACKEND, DEFAULT_GENERATION, row_id)


def _never(*a, **kw):
    raise AssertionError("an unreceipted call must never run")


class ReceiptFlowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.db = self.dir / "sched.db"
        self.store = TerminalReservationStore.initialize(self.dir / "receipts.db")

    def test_a_committed_completed_receipt_comes_before_the_result(self):
        with _Llama("ok") as llama:
            sched = _receipted(self.db, "m01", self.store)
            out = sched.run("turn", _never, max_tokens=400, llama_request=_request(llama.url))
        self.assertEqual(out, {"choice": 1})
        self.assertEqual(llama.requests, 1)
        row_id = _sched_rows(self.db)[0][0]
        self.assertEqual(self.store.status(_key(row_id)), "COMPLETED")
        self.assertEqual(_sched_rows(self.db)[0][3:], ("DONE", None))
        self.assertEqual(_ledger(self.db)[0][4], "resolved")
        self.assertEqual(self.store.summary()["held"], 0)

    def test_an_explicit_server_error_ends_cancelled_execution_ended(self):
        with _Llama("error") as llama:
            out = _receipted(self.db, "m01", self.store).run("turn", _never, max_tokens=60,
                                                             llama_request=_request(llama.url))
        self.assertIsNone(out)
        row_id = _sched_rows(self.db)[0][0]
        self.assertEqual(self.store.status(_key(row_id)), "CANCELLED_EXECUTION_ENDED")
        self.assertEqual(_sched_rows(self.db)[0][3:], ("NO_RESULT", "server_error"))
        self.assertEqual(self.store.summary()["held"], 0)

    def test_a_deadline_miss_writes_failed_only_after_the_worker_is_gone(self):
        from noema_orin.inference_scheduler import SchedulerAbstain
        from noema_orin.process_identity import identity

        # 2 s leaves a loaded host time to start the worker and upload before the deadline.
        sched = _receipted(self.db, "m01", self.store, limits={**FAST, "turn": (2.0, 60)})
        with _Llama("hang") as llama:
            t0 = time.monotonic()
            with self.assertRaises(SchedulerAbstain) as caught:
                sched.run("turn", _never, max_tokens=60, llama_request=_request(llama.url))
            self.assertLess(time.monotonic() - t0, 8.0)
            self.assertEqual(caught.exception.reason, "deadline_missed")
            self.assertEqual(llama.requests, 1)
        row_id, _scope, _owner, worker, phase = _ledger(self.db)[0]
        self.assertIsNone(identity(worker), "the worker must have exited before FAILED")
        self.assertEqual(phase, "resolved")
        self.assertEqual(self.store.status(_key(row_id)), "FAILED")
        self.assertEqual(_sched_rows(self.db)[0][3:], ("DEADLINE_MISSED", "late"))
        with _Llama("ok") as llama:  # released: the next call runs
            self.assertEqual(sched.run("turn", _never, max_tokens=60, llama_request=_request(llama.url)),
                             {"choice": 1})

    def test_a_worker_that_never_spawned_is_tombstoned_never_started(self):
        from noema_orin.inference_deadline import DeadlineError
        from noema_orin.inference_scheduler import SchedulerAbstain

        def runner(request, *, timeout, on_spawn):
            raise DeadlineError("inference_request_invalid")

        sched = _receipted(self.db, "m01", self.store, runner=runner)
        with self.assertRaises(SchedulerAbstain) as caught:
            sched.run("turn", _never, max_tokens=60, llama_request=_request("http://127.0.0.1:9/v1"))
        self.assertEqual(caught.exception.reason, "never_started")
        self.assertEqual(self.store.status(_key(_sched_rows(self.db)[0][0])), "NEVER_STARTED")
        self.assertEqual(self.store.summary()["held"], 0)

    def test_unconfirmable_worker_death_keeps_the_hold_until_it_is_confirmed(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: (worker.poll() is None and worker.kill(), worker.wait()))

        def runner(request, *, timeout, on_spawn):
            on_spawn(worker.pid)
            raise RuntimeError("could not reap")  # the runner never reached its own reap

        sched = _receipted(self.db, "m01", self.store, runner=runner)
        with self.assertRaises(SchedulerAbstain) as caught:
            sched.run("turn", _never, max_tokens=60, llama_request=_request("http://127.0.0.1:9/v1"))
        self.assertEqual(caught.exception.reason, "receipt_unresolved")
        key = _key(_sched_rows(self.db)[0][0])
        self.assertEqual(self.store.status(key), "RUNNING")
        # The one hold blocks every other call, which abstains without running.
        calls = []
        other = _receipted(self.dir / "other-sched.db", "m02", self.store,
                           runner=lambda *a, **kw: calls.append(1))
        with self.assertRaises(SchedulerAbstain) as caught:
            other.run("turn", _never, max_tokens=60, llama_request=_request("http://127.0.0.1:9/v1"))
        self.assertEqual((caught.exception.reason, calls), ("receipt_unavailable", []))
        sched._receipts.reap(force=True)
        self.assertEqual(self.store.status(key), "RUNNING")  # still alive: still held
        worker.kill()
        worker.wait()
        sched._receipts.reap(force=True)
        self.assertEqual(self.store.status(key), "FAILED")
        self.assertEqual(self.store.summary()["held"], 0)

    def test_a_completed_commit_failure_abstains_and_the_http_200_never_counts(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        class NoCommit(TerminalReservationStore):
            def record_terminal(self, key, outcome):
                return False if outcome == "COMPLETED" else super().record_terminal(key, outcome)

        store = NoCommit(self.store_path())
        with _Llama("ok") as llama:
            sched = _receipted(self.db, "m01", store)
            with self.assertRaises(SchedulerAbstain) as caught:
                sched.run("turn", _never, max_tokens=60, llama_request=_request(llama.url))
            self.assertEqual(llama.requests, 1)
        self.assertEqual(caught.exception.reason, "receipt_commit_failed")
        key = _key(_sched_rows(self.db)[0][0])
        self.assertEqual(store.status(key), "RUNNING")
        self.assertEqual(_ledger(self.db)[0][4], "ended")
        sched._receipts.reap(force=True)  # the worker is gone and the owner gave it up: FAILED, never COMPLETED
        self.assertEqual(store.status(key), "FAILED")
        self.assertEqual(store.summary()["COMPLETED"], 0)

    def store_path(self):
        return self.dir / "receipts.db"

    def test_a_missing_or_schema_1_store_means_every_call_abstains_unrun(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        v1 = self.dir / "v1.db"
        _make_v1(v1)
        for path in (self.dir / "missing.db", v1):
            with self.subTest(store=path.name):
                calls = []
                sched = _receipted(self.dir / f"{path.name}-sched.db", "m01", TerminalReservationStore(path),
                                   runner=lambda *a, **kw: calls.append(1))
                with self.assertRaises(SchedulerAbstain) as caught:
                    sched.run("turn", _never, max_tokens=60, llama_request=_request("http://127.0.0.1:9/v1"))
                self.assertEqual((caught.exception.reason, calls), ("receipt_unavailable", []))
        self.assertFalse((self.dir / "missing.db").exists())

    def test_a_call_without_a_worker_request_never_runs_unreceipted(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        with self.assertRaises(SchedulerAbstain) as caught:
            _receipted(self.db, "m01", self.store).run("turn", _never, max_tokens=60)
        self.assertEqual(caught.exception.reason, "receipt_unavailable")
        self.assertEqual(self.store.summary()["total"], 0)


class CrossProcessTests(unittest.TestCase):
    """The owner is a real separate process; the worker is the real exec worker; HTTP is real and local."""

    OWNER = r'''
import os, sys
from pathlib import Path
from noema_orin.inference_receipts import SchedulerReceipts
from noema_orin.inference_scheduler import InferenceScheduler, class_limits
from noema_orin.terminal_reservation import TerminalReservationStore
db, store_path, url, member, mode = sys.argv[1:6]
store = TerminalReservationStore(Path(store_path))
if mode == "crash_after_completed":
    real = store.record_terminal
    def record(key, outcome):
        ok = real(key, outcome)
        if ok and outcome == "COMPLETED":
            os._exit(77)  # the owner dies after the durable COMPLETED, before returning
        return ok
    store.record_terminal = record
sched = InferenceScheduler(db, member=member, admission=lambda: "GREEN",
                           limits=class_limits({}, overrides={"turn": (20.0, 60)}), poll_s=0.005,
                           receipts=SchedulerReceipts(store, db))
request = {"base_url": url, "model": "fixture", "system": "s", "user": "u",
           "response_format": None, "max_tokens": 60, "timeout": 20.0}
out = sched.run("turn", lambda *a: None, max_tokens=60, llama_request=request)
sys.exit(0 if out == {"choice": 1} else 3)
'''

    HOLDER = r'''
import sys, time
from pathlib import Path
from noema_orin.terminal_reservation import TerminalReservationStore, WorkKey
store = TerminalReservationStore(Path(sys.argv[1]))
key = WorkKey("lab", "another-backend", "g7", "held-elsewhere")
assert store.reserve(key) and store.claim(key)
print("held", flush=True)
time.sleep(60)
'''

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.db = self.dir / "sched.db"
        self.store_path = self.dir / "receipts.db"
        self.store = TerminalReservationStore.initialize(self.store_path)

    def _owner(self, url, member="m03", mode="normal", db=None):
        proc = subprocess.Popen([sys.executable, "-c", self.OWNER, str(db or self.db), str(self.store_path), url,
                                 member, mode], env=ENV, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (proc.poll() is None and proc.kill(), proc.wait()))
        return proc

    def test_the_single_hold_spans_keys_and_processes(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        holder = subprocess.Popen([sys.executable, "-c", self.HOLDER, str(self.store_path)], env=ENV,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (holder.poll() is None and holder.kill(), holder.wait(), holder.stdout.close()))
        self.assertEqual(holder.stdout.readline().strip(), b"held")
        with _Llama("ok") as llama:
            sched = _receipted(self.db, "m01", self.store)
            for _ in range(2):
                with self.assertRaises(SchedulerAbstain) as caught:
                    sched.run("turn", _never, max_tokens=60, llama_request=_request(llama.url))
                self.assertEqual(caught.exception.reason, "receipt_unavailable")
            holder.kill()
            holder.wait()
            # Process exit alone never releases a hold (D-124); this one has no tracked worker to confirm.
            with self.assertRaises(SchedulerAbstain):
                sched.run("turn", _never, max_tokens=60, llama_request=_request(llama.url))
            self.assertEqual(llama.requests, 0)

    def test_separate_owner_processes_take_receipts_one_at_a_time(self):
        with _Llama("ok", delay=0.15) as llama:
            owners = [self._owner(llama.url, member=f"m0{i}") for i in range(1, 4)]
            codes = [p.wait(60) for p in owners]
            self.assertEqual(codes, [0, 0, 0])
            spans = sorted(llama.spans)
        self.assertEqual(len(spans), 3)
        for (_a0, a1), (b0, _b1) in zip(spans, spans[1:]):
            self.assertLessEqual(a1, b0)
        summary = self.store.summary()
        self.assertEqual((summary["COMPLETED"], summary["held"]), (3, 0))

    def test_owner_death_releases_the_hold_only_after_its_worker_is_gone(self):
        from noema_orin.process_identity import identity

        with _Llama("hang") as llama:
            owner = self._owner(llama.url)
            self.assertTrue(llama.received.wait(20), "the worker never uploaded its request")
            row_id, _scope, owner_pid, worker, _phase = _ledger(self.db)[0]
            self.assertEqual(owner_pid, owner.pid)
            key = _key(row_id, "m03")
            self.assertEqual(self.store.status(key), "RUNNING")
            worker_identity = identity(worker)
            self.assertIsNotNone(worker_identity)
            os.kill(worker, signal.SIGSTOP)  # Linux PDEATHSIG may still kill it at once; both are legal
            owner.kill()
            owner.wait(10)
            reaper = _receipted(self.db, "m04", self.store)
            reaper._receipts.reap(force=True)
            if identity(worker) == worker_identity:
                self.assertEqual(self.store.status(key), "RUNNING", "released while the worker still existed")
                try:
                    os.kill(worker, signal.SIGCONT)
                except ProcessLookupError:
                    pass
            end = time.monotonic() + 10
            while identity(worker) == worker_identity and time.monotonic() < end:
                time.sleep(0.02)
            self.assertIsNone(identity(worker), "an orphaned worker must exit on owner EOF")
            reaper._receipts.reap(force=True)
            self.assertEqual(self.store.status(key), "FAILED")
            self.assertEqual(self.store.summary()["held"], 0)

    def test_a_crash_after_a_durable_completed_reruns_nothing(self):
        with _Llama("ok") as llama:
            owner = self._owner(llama.url, mode="crash_after_completed")
            self.assertEqual(owner.wait(60), 77)
            self.assertEqual(llama.requests, 1)
            row_id = _ledger(self.db)[0][0]
            key = _key(row_id, "m03")
            self.assertEqual(self.store.status(key), "COMPLETED")
            sched = _receipted(self.db, "m01", self.store)
            sched._receipts.reap(force=True)
            self.assertEqual(self.store.status(key), "COMPLETED")
            self.assertFalse(self.store.reserve(key), "the same key never runs again")
            self.assertEqual(sched.run("turn", _never, max_tokens=60, llama_request=_request(llama.url)),
                             {"choice": 1})
            self.assertEqual(llama.requests, 2, "only the new call reached the server")
        self.assertEqual(self.store.status(key), "COMPLETED")
        self.assertEqual((self.store.summary()["COMPLETED"], self.store.summary()["held"]), (2, 0))


# -- the flags ----------------------------------------------------------------------------------------------------
class FlagTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_receipts_off_leaves_the_scheduler_exactly_as_before(self):
        from noema_orin.inference_scheduler import from_env

        sched = from_env({"NOEMA_INFERENCE_SCHEDULER": "1"}, member="m01", root=self.root)
        self.assertIsNone(sched._receipts)
        seen = []

        def call(timeout, max_tokens):
            seen.append((max_tokens, timeout <= 2.0))
            return {"choice": 0}

        # The adapter now passes its request; with receipts off it is ignored and the call runs in-process.
        self.assertEqual(sched.run("turn", call, max_tokens=400, llama_request=_request("http://127.0.0.1:9/v1")),
                         {"choice": 0})
        self.assertEqual(seen, [(60, True)])
        with closing(sqlite3.connect(sched.db_path)) as con:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(tables, {"sched_v1"})
        self.assertFalse((self.root / "shared" / "inference-receipts.db").exists())
        for env in ({"NOEMA_SCHED_RECEIPTS": "1"}, {"NOEMA_SCHED_RECEIPTS": "1", "NOEMA_INFERENCE_SCHEDULER": "0"}):
            self.assertIsNone(from_env(env, member="m01", root=self.root))
        self.assertIsNone(from_env({"NOEMA_INFERENCE_SCHEDULER": "1", "NOEMA_SCHED_RECEIPTS": "0"},
                                   member="m01", root=self.root)._receipts)

    def test_receipts_on_use_a_provisioned_store_and_never_create_one(self):
        from noema_orin.inference_receipts import SchedulerReceipts
        from noema_orin.inference_scheduler import SchedulerAbstain, from_env

        env = {"NOEMA_INFERENCE_SCHEDULER": "1", "NOEMA_SCHED_RECEIPTS": "1"}
        sched = from_env(env, member="m01", root=self.root, admission=lambda: "GREEN")
        self.assertIsInstance(sched._receipts, SchedulerReceipts)
        path = self.root / "shared" / "inference-receipts.db"
        self.assertEqual(sched._receipts.store_path, path)
        with self.assertRaises(SchedulerAbstain) as caught:
            sched.run("turn", _never, max_tokens=60, llama_request=_request("http://127.0.0.1:9/v1"))
        self.assertEqual(caught.exception.reason, "receipt_unavailable")
        self.assertFalse(path.exists())
        with self.assertRaises(ValueError):
            from_env({**env, "NOEMA_SCHED_RECEIPTS_LIMIT": "lots"}, member="m01", root=self.root)
        custom = from_env({**env, "NOEMA_SCHED_RECEIPTS_DB": str(self.root / "r.db"),
                           "NOEMA_SCHED_RECEIPTS_LIMIT": "500"}, member="m01", root=self.root)
        self.assertEqual((custom._receipts.store_path, custom._receipts.store._limit), (self.root / "r.db", 500))

    def test_init_receipts_provisions_a_schema_2_store_and_never_replaces_one(self):
        from noema_orin.inference_scheduler import main

        path = self.root / "r.db"
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["init-receipts", "--receipts-db", str(path)]), 0)
        self.assertEqual(json.loads(buf.getvalue())["schema"], 2)
        self.assertEqual((_user_version(path), os.stat(path).st_mode & 0o777), (2, 0o600))
        with redirect_stdout(io.StringIO()), self.assertRaises(FileExistsError):
            main(["init-receipts", "--receipts-db", str(path)])

    def test_receipts_summary_prints_counts_against_the_limit_and_never_creates_a_store(self):
        # D-142: the native run's stop rule reads only these aggregate counts on the Orin.
        from noema_orin.inference_scheduler import main

        path = self.root / "r.db"
        store = TerminalReservationStore.initialize(path)
        done, held = _key("done"), _key("held")
        self.assertTrue(store.reserve(done) and store.claim(done) and store.record_terminal(done, "COMPLETED"))
        self.assertTrue(store.reserve(held))
        buf = io.StringIO()
        with redirect_stdout(buf), patch.dict(os.environ, {"NOEMA_SCHED_RECEIPTS_LIMIT": "100000"}):
            self.assertEqual(main(["receipts-summary", "--receipts-db", str(path)]), 0)
        out = json.loads(buf.getvalue())
        self.assertEqual((out["COMPLETED"], out["RESERVED"], out["total"], out["held"], out["limit"]),
                         (1, 1, 2, 1, 100000))
        self.assertEqual(out["used_pct"], 0.002)
        self.assertEqual(set(out), {"receipts_db", "limit", "used_pct", "total", "held", "RESERVED", "RUNNING",
                                    "COMPLETED", "CANCELLED_EXECUTION_ENDED", "NEVER_STARTED", "FAILED"})
        missing = self.root / "none.db"
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["receipts-summary", "--receipts-db", str(missing)]), 1)
        self.assertEqual(json.loads(buf.getvalue())["status"], "UNKNOWN")
        self.assertFalse(missing.exists())

    def test_embeddings_stay_untimed_and_unreceipted(self):
        from noema_orin.inference_scheduler import ScheduledEmbedder

        store = TerminalReservationStore.initialize(self.root / "r.db")
        sched = _receipted(self.root / "s.db", "m01", store)

        class _Emb:
            def embed(self, text):
                return [0.5]

        self.assertEqual(ScheduledEmbedder(_Emb(), sched).embed("x"), [0.5])
        self.assertEqual(store.summary()["total"], 0)
        self.assertEqual([r[2:4] for r in _sched_rows(self.root / "s.db")], [("embed", "DONE")])
        missing = _receipted(self.root / "s2.db", "m01", TerminalReservationStore(self.root / "none.db"))
        self.assertEqual(ScheduledEmbedder(_Emb(), missing).embed("x"), [0.5])


@unittest.skipUnless(_HAS_CLIENT, "OrinAdapter needs noema_client")
class AdapterReceiptTests(unittest.TestCase):
    def test_a_local_first_turn_runs_in_the_worker_and_ends_completed(self):
        from noema_orin.orin_adapter import OrinAdapter

        with tempfile.TemporaryDirectory() as tmp, _Llama("ok") as llama:
            store = TerminalReservationStore.initialize(Path(tmp) / "r.db")
            ad = OrinAdapter(base_url=llama.url, model="fixture", brief="b", timeout=15.0)
            ad.independent_mode = True
            ad.inference_scheduler = _receipted(Path(tmp) / "s.db", "m01", store)
            with patch.dict(os.environ, {"NOEMA_INFERENCE_MODE": "local_first", "NOEMA_LOCAL_LLM_BASE": llama.url}), \
                    patch("noema_orin.llm_client.call_llama_server", side_effect=_never):
                self.assertEqual(ad._chat_unadmitted("s", "u", num_predict=60), {"choice": 1})
            self.assertEqual(llama.requests, 1)
            self.assertEqual((store.summary()["COMPLETED"], store.summary()["held"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
