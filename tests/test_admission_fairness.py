"""Real SQLite connections exercise advisory admission without network or world writes."""
import multiprocessing
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path

try:
    from noema_orin.admission import SQLiteAdmission, Lease
except ImportError:
    SQLiteAdmission = Lease = None


def admit(gate, *args, **kwargs):
    """Fixture evidence says pressure is known clear unless explicitly overridden."""
    kwargs.setdefault("pressure", 0)
    return gate.acquire(*args, **kwargs)


def process_contender(path, barrier, output, index):
    db = sqlite3.connect(path, timeout=2)
    try:
        gate = SQLiteAdmission(db, scope="process-scope")
        barrier.wait(10)
        result = admit(gate, "inference", str(index), "request")
        output.put((result.granted, result.reason))
    finally:
        db.close()


class Clock:
    def __init__(self):
        self.now = 100.0
    def __call__(self):
        return self.now
    def sleep(self, seconds):
        self.now += seconds


class AdmissionFairness(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(SQLiteAdmission, "bounded admission implementation required")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "existing-map.db"
        self.clock = Clock()

    def gate(self, scope="world/genesis/profile/protocol", **kwargs):
        db = sqlite3.connect(self.path, timeout=2)
        self.addCleanup(db.close)
        return SQLiteAdmission(db, scope=scope, clock=self.clock,
                               sleep=self.clock.sleep, **kwargs)

    def test_capacity_retry_position_and_exact_release(self):
        a, b = self.gate(), self.gate()
        held = admit(a, "inference", "a", "first")
        self.assertTrue(held.granted)
        self.assertEqual(held.lease, admit(a, "inference", "a", "first").lease)
        self.assertEqual(admit(a, "inference", "a", "flood").reason, "owner_busy")
        self.assertEqual(admit(b, "inference", "b", "second").reason, "queued")
        self.clock.now += 1
        self.assertEqual(admit(a, "inference", "c", "third").reason, "queued")
        self.assertFalse(b.release(Lease(held.lease.scope, "inference", "wrong", "first", held.lease.token)))
        self.assertTrue(a.release(held.lease))
        self.assertFalse(admit(a, "inference", "c", "third").granted)
        second = admit(b, "inference", "b", "second")
        self.assertTrue(second.granted)
        self.assertFalse(a.release(held.lease))

    def test_dead_owner_expiry_and_fencing(self):
        a, b = self.gate(lease_seconds=2), self.gate(lease_seconds=2)
        old = admit(a, "inference", "a", "r").lease
        self.assertFalse(admit(b, "inference", "b", "r").granted)
        self.clock.now += 2
        new = admit(b, "inference", "b", "r")
        self.assertTrue(new.granted)
        self.assertFalse(a.release(old))

    def test_bounded_queue_expiry_and_scope_isolation(self):
        a = self.gate(max_rows=2, queue_seconds=3)
        self.assertTrue(admit(a, "repair", "a", "1").granted)
        self.assertEqual(admit(a, "repair", "b", "2").reason, "queued")
        self.assertEqual(admit(a, "repair", "c", "3").reason, "queue_full")
        self.clock.now += 3
        self.assertEqual(admit(a, "repair", "c", "3").reason, "queued")
        other = self.gate(scope="other", max_rows=4)
        self.assertTrue(admit(other, "repair", "a", "1").granted)

    def test_priority_boost_is_bounded_and_old_work_wins(self):
        a = self.gate(aging_seconds=1)
        held = admit(a, "inference", "held", "h").lease
        admit(a, "inference", "old", "o", priority=0)
        self.clock.now += 4
        admit(a, "inference", "new", "n", priority=3)
        # Retry cannot refresh enqueue timestamp or raise original priority.
        admit(a, "inference", "old", "o", priority=3)
        a.release(held)
        self.assertFalse(admit(a, "inference", "new", "n", priority=3).granted)
        self.assertTrue(admit(a, "inference", "old", "o").granted)

    def test_stop_bounded_wait_and_private_aggregate(self):
        a = self.gate()
        held = admit(a, "inference", "private-owner", "private-request")
        result = admit(a, "inference", "b", "b", wait_seconds=.3)
        self.assertEqual(result.reason, "timeout")
        self.assertLessEqual(self.clock.now, 100.301)
        self.assertEqual(admit(a, "inference", "c", "c", stop=lambda: True).reason, "stopped")
        event = threading.Event()
        def sleep(seconds):
            self.clock.sleep(seconds)
            event.set()
        a.sleep = sleep
        self.assertEqual(admit(a, "inference", "d", "d", wait_seconds=1, stop=event).reason, "stopped")
        telemetry = a.telemetry()
        self.assertNotIn("private", str(telemetry))
        self.assertEqual(telemetry["active"], 1)
        self.assertTrue(a.release(held.lease))

    def test_invalid_pressure_resources_scope_fail_closed(self):
        a = self.gate()
        self.assertEqual(a.acquire("inference", "a", "missing-pressure").reason, "unknown_pressure")
        for pressure in (None, float("nan"), -1, "unknown", True, 1.1):
            self.assertFalse(admit(a, "inference", "a", "r", pressure=pressure).granted)
        self.assertEqual(admit(a, "inference", "a", "r", pressure=1).reason, "pressure")
        self.assertEqual(admit(a, "unknown", "a", "r").reason, "invalid_resource")
        self.assertEqual(admit(a, "inference", "", "r").reason, "invalid_request")
        with self.assertRaises(ValueError):
            self.gate(scope="")
        self.assertEqual(a.telemetry()["rows"], 0)

    def test_rollback_does_not_commit_caller_work_or_partial_admission(self):
        a = self.gate()
        a.db.execute("CREATE TABLE application (value TEXT)")
        a.db.execute("INSERT INTO application VALUES ('uncommitted')")
        self.assertEqual(admit(a, "inference", "a", "r").reason, "storage_busy")
        self.assertTrue(a.db.in_transaction)
        a.db.rollback()
        self.assertEqual(a.db.execute("SELECT count(*) FROM application").fetchone()[0], 0)
        a.db.execute("CREATE TRIGGER deny_admission BEFORE INSERT ON orin_admission_v1 BEGIN SELECT RAISE(ABORT, 'failure'); END")
        self.assertEqual(admit(a, "inference", "a", "r").reason, "storage_error")
        self.assertFalse(a.db.in_transaction)
        self.assertEqual(a.telemetry()["rows"], 0)

    def test_locked_database_never_waits_sqlite_busy_timeout(self):
        a, b = self.gate(), self.gate()
        a.db.execute("BEGIN IMMEDIATE")
        started = time.monotonic()
        self.assertEqual(admit(b, "inference", "b", "r").reason, "storage_busy")
        # Real clock on shared runners: half the 2 s busy_timeout still proves it never waited.
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(b.db.execute("PRAGMA busy_timeout").fetchone()[0], 2000)
        a.db.rollback()

    def test_commit_and_rollback_failure_never_report_grant(self):
        a = self.gate()
        def deny_commit(action, first, second, database, trigger):
            if action == sqlite3.SQLITE_TRANSACTION and first == "COMMIT":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        a.db.set_authorizer(deny_commit)
        self.assertEqual(admit(a, "inference", "a", "r").reason, "storage_error")
        self.assertFalse(a.db.in_transaction)
        # Passing None only disables the authorizer on Python 3.11+.
        a.db.set_authorizer(lambda *args: sqlite3.SQLITE_OK)
        self.assertEqual(a.telemetry()["rows"], 0)
        a.db.execute("CREATE TRIGGER deny_insert BEFORE INSERT ON orin_admission_v1 BEGIN SELECT RAISE(ABORT, 'failure'); END")
        def deny_rollback(action, first, second, database, trigger):
            if action == sqlite3.SQLITE_TRANSACTION and first == "ROLLBACK":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        a.db.set_authorizer(deny_rollback)
        self.assertEqual(admit(a, "inference", "a", "r").reason, "storage_error")
        self.assertTrue(a.db.in_transaction)
        self.assertEqual(admit(a, "inference", "b", "r").reason, "storage_busy")
        # Passing None only disables the authorizer on Python 3.11+.
        a.db.set_authorizer(lambda *args: sqlite3.SQLITE_OK)
        a.db.rollback()
        self.assertEqual(a.telemetry()["rows"], 0)

    def test_owner_cannot_refresh_queue_or_lease_expiry(self):
        a = self.gate(lease_seconds=2, queue_seconds=1)
        held = admit(a, "inference", "a", "r").lease
        admit(a, "inference", "b", "r")
        before = a.db.execute("SELECT created,expires,priority FROM orin_admission_v1 ORDER BY seq").fetchall()
        self.clock.now += .5
        admit(a, "inference", "a", "r")
        admit(a, "inference", "b", "r", priority=3)
        after = a.db.execute("SELECT created,expires,priority FROM orin_admission_v1 ORDER BY seq").fetchall()
        self.assertEqual(before, after)
        self.clock.now += 1.5
        renewed = admit(a, "inference", "a", "r")
        self.assertTrue(renewed.granted)
        self.assertNotEqual(held.token, renewed.lease.token)
        self.assertFalse(a.release(held))

    def test_strict_bounds_and_stalled_fake_clock(self):
        a = self.gate(max_rows=3, capacities={"inference": 2})
        for i in range(3):
            admit(a, "inference", str(i), "r")
        self.assertEqual(admit(a, "inference", "fourth", "r").reason, "queue_full")
        self.assertEqual(a.telemetry()["rows"], 3)
        calls = []
        a.sleep = lambda seconds: calls.append(seconds)
        result = admit(a, "inference", "2", "r", wait_seconds=.1)
        self.assertEqual(result.reason, "timeout")
        self.assertLessEqual(len(calls), 2)
        for pressure in (10**1000, float("inf"), -float("inf")):
            self.assertFalse(admit(a, "inference", "x", "r", pressure=pressure).granted)
        for kwargs in ({"max_rows": 513}, {"capacities": {}}, {"lease_seconds": float("nan")},
                       {"capacities": {"inference": True}}, {"aging_seconds": 0}):
            with self.assertRaises(ValueError):
                self.gate(**kwargs)

    def test_equivalent_numeric_policies_and_clock_regression(self):
        a = self.gate(lease_seconds=30)
        b = self.gate(lease_seconds=30.0)
        held = admit(a, "inference", "a", "r").lease
        self.assertEqual(admit(b, "inference", "b", "r").reason, "queued")
        self.clock.now -= 1
        self.assertFalse(admit(a, "repair", "a", "r").granted)
        self.clock.now += 1
        self.assertTrue(a.release(held))

    def test_multiple_real_processes_serialize_capacity(self):
        self.gate()
        ctx = multiprocessing.get_context("spawn")
        barrier, output = ctx.Barrier(4), ctx.Queue()
        processes = [ctx.Process(target=process_contender,
                                 args=(str(self.path), barrier, output, i)) for i in range(4)]
        try:
            for process in processes:
                process.start()
            results = [output.get(timeout=15) for _ in processes]
            for process in processes:
                process.join(5)
                self.assertEqual(process.exitcode, 0)
            self.assertEqual(
                sum(granted for granted, _ in results), 1,
                f"expected exactly 1 grant across 4 contenders, got {results!r}",
            )
        finally:
            for process in processes:
                if process.is_alive():
                    process.terminate()
                    process.join(3)
            output.close()

    def test_policy_conflict_and_configured_targets_fail_closed(self):
        a = self.gate(capacities={"repair:target": 1})
        held = admit(a, "repair:target", "a", "r")
        self.assertTrue(held.granted)
        b = self.gate(capacities={"repair:target": 2})
        self.assertEqual(admit(b, "repair:target", "b", "r").reason, "policy_conflict")
        self.assertEqual(admit(a, "repair:other", "b", "r").reason, "invalid_resource")

    def test_cancel_has_no_authority_over_active_lease(self):
        a = self.gate()
        held = admit(a, "inference", "a", "r")
        self.assertFalse(a.cancel("inference", "a", "r"))
        self.assertTrue(held.granted)
        self.assertTrue(a.release(held.lease))

    def test_real_stop_event_interrupts_wait_without_network(self):
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        gate = SQLiteAdmission(db, scope="stop-test")
        admit(gate, "inference", "a", "r")
        stopped = threading.Event()
        timer = threading.Timer(.02, stopped.set)
        timer.start()
        try:
            start = time.monotonic()
            result = admit(gate, "inference", "b", "r", wait_seconds=5, stop=stopped)
            self.assertEqual(result.reason, "stopped")
            # Real clock on shared runners (0.34 s seen against a 0.3 s bound): well under the
            # 5 s wait still proves the stop event cut it short.
            self.assertLess(time.monotonic() - start, 2.0)
            self.assertEqual(gate.telemetry()["queued"], 0)
        finally:
            timer.join(1)

    def test_concurrent_real_connections_acquire_transactionally(self):
        self.gate()  # schema installed before contention
        barrier = threading.Barrier(8)
        results = []
        def contender(index):
            db = sqlite3.connect(self.path, timeout=2)
            try:
                gate = SQLiteAdmission(db, scope="world/genesis/profile/protocol")
                barrier.wait()
                results.append(admit(gate, "inference", str(index), "r"))
            finally:
                db.close()
        threads = [threading.Thread(target=contender, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(3)
        self.assertEqual(len(results), 8)
        self.assertEqual(
            sum(r.granted for r in results), 1,
            f"expected exactly 1 grant across 8 contenders, got {[(r.granted, r.reason) for r in results]!r}",
        )

    def test_commit_retries_brief_shared_reader_and_fails_closed_on_held_reader(self):
        a = self.gate()
        # Brief concurrent SHARED lock (as held momentarily by another process's BEGIN IMMEDIATE
        # in rollback-journal mode) must not cause the winning RESERVED transaction to roll back.
        reader_ready = threading.Event()
        release_reader = threading.Event()

        def brief_reader():
            conn = sqlite3.connect(self.path, timeout=0)
            try:
                conn.execute("BEGIN")
                conn.execute("SELECT count(*) FROM orin_admission_v1").fetchall()
                reader_ready.set()
                release_reader.wait(1)
                time.sleep(0.01)
                conn.rollback()
            finally:
                conn.close()

        thread = threading.Thread(target=brief_reader)
        thread.start()
        try:
            self.assertTrue(reader_ready.wait(2))
            release_reader.set()
            granted = admit(a, "inference", "winner", "r1", wait_seconds=0)
        finally:
            thread.join(3)
        self.assertTrue(granted.granted, f"expected commit retry to win, got {granted!r}")
        self.assertTrue(a.release(granted.lease))

        # A permanently held SHARED lock must still fail closed quickly without waiting busy_timeout.
        stuck = sqlite3.connect(self.path, timeout=2)
        self.addCleanup(stuck.close)
        stuck.execute("BEGIN")
        stuck.execute("SELECT count(*) FROM orin_admission_v1").fetchall()
        try:
            started = time.monotonic()
            denied = admit(a, "inference", "blocked", "r2", wait_seconds=0)
            # Real clock on shared runners: half the 2 s busy_timeout still proves it never waited.
            self.assertLess(time.monotonic() - started, 1.0)
            self.assertEqual((denied.granted, denied.reason), (False, "storage_busy"))
            self.assertEqual(a.db.execute("PRAGMA busy_timeout").fetchone()[0], 2000)

            # Stop signal interrupts commit retry immediately without committing.
            stopped = threading.Event()
            timer = threading.Timer(0.005, stopped.set)
            timer.start()
            try:
                stop_started = time.monotonic()
                stopped_result = admit(a, "inference", "stopped-owner", "r3", wait_seconds=0, stop=stopped)
                self.assertLess(time.monotonic() - stop_started, 0.15)
                self.assertFalse(stopped_result.granted)
                self.assertIn(stopped_result.reason, ("storage_busy", "stopped"))
            finally:
                timer.join(1)
        finally:
            stuck.rollback()
        self.assertEqual(a.telemetry()["rows"], 0)
