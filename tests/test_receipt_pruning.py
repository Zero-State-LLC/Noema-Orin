"""Receipt pruning for T-13's #337 receipts (D-143): only resolved terminal rows past KEEP, counted first."""
from __future__ import annotations

import io
import json
import os
import sqlite3
import tempfile
import time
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

HOUR = 3600


def _hour(ts):
    return time.strftime("%Y-%m-%dT%H:00Z", time.gmtime(ts))


def _tables(db):
    with closing(sqlite3.connect(db)) as con:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _pruned(db):
    with closing(sqlite3.connect(db)) as con:
        return {(h, s): n for h, s, n in con.execute("SELECT hour, state, n FROM sched_receipts_pruned")}


def _ledger_ids(db):
    with closing(sqlite3.connect(db)) as con:
        return {r[0]: r[1] for r in con.execute("SELECT request_id, phase FROM sched_receipts_v1")}


class _Fixture(unittest.TestCase):
    keep_s = HOUR

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.ledger = self.dir / "sched.db"
        self.store_path = self.dir / "receipts.db"
        self.store = self.make_store()
        self.receipts = self.make_receipts(self.store)

    def make_store(self):
        return TerminalReservationStore.initialize(self.store_path, limit=5000)

    def make_receipts(self, store, keep_s="default"):
        from noema_orin.inference_receipts import SchedulerReceipts

        r = SchedulerReceipts(store, self.ledger, keep_s=self.keep_s if keep_s == "default" else keep_s)
        with closing(r._ledger()):
            pass  # the ledger table exists, as after any receipted call
        return r

    def key(self, rid):
        from noema_orin.inference_receipts import BACKEND, DEFAULT_GENERATION

        return WorkKey("m01", BACKEND, DEFAULT_GENERATION, rid)

    def put(self, rid, state, *, resolved_ago=2 * HOUR, phase="resolved", ledger=True):
        """A store row in `state` and (optionally) its ledger row, resolved `resolved_ago` seconds ago."""
        key = self.key(rid)
        self.assertTrue(self.store.reserve(key))
        if state != "RESERVED":
            if state == "NEVER_STARTED":
                self.assertTrue(self.store.record_terminal(key, state))
            else:
                self.assertTrue(self.store.claim(key))
                if state != "RUNNING":
                    self.assertTrue(self.store.record_terminal(key, state))
        resolved = time.time() - resolved_ago
        if ledger:
            with closing(sqlite3.connect(self.ledger)) as con, con:
                con.execute("INSERT INTO sched_receipts_v1 (request_id, scope, generation, owner_pid, phase, created, "
                            "resolved) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (rid, key.scope, key.generation, os.getpid(), phase, resolved, resolved))
        return resolved


class StorePruneTests(_Fixture):
    def test_prune_terminal_deletes_only_terminal_rows_and_counts_what_it_deleted(self):
        self.put("c", "COMPLETED", ledger=False)
        self.put("f", "FAILED", ledger=False)
        self.put("h", "RUNNING", ledger=False)  # the one hold
        seen = []
        got = self.store.prune_terminal(["c", "f", "h", "absent"], before_delete=seen.append)
        self.assertEqual(got, {"COMPLETED": 1, "FAILED": 1})
        self.assertEqual(seen, [{"c": "COMPLETED", "f": "FAILED", "h": "RUNNING"}])
        self.assertEqual(self.store.status(self.key("h")), "RUNNING")
        self.assertEqual(self.store.summary()["total"], 1)

    def test_a_failing_count_step_deletes_nothing(self):
        self.put("c", "COMPLETED", ledger=False)

        def boom(present):
            raise RuntimeError("counts not written")

        with self.assertRaises(RuntimeError):
            self.store.prune_terminal(["c"], before_delete=boom)
        self.assertEqual(self.store.status(self.key("c")), "COMPLETED")

    def test_the_fixture_itself_gets_no_delete_and_bad_input_is_refused(self):
        self.assertFalse(hasattr(FixtureReservation, "prune_terminal"))
        with self.assertRaises(ValueError):
            self.store.prune_terminal(["x"] * 501)
        with self.assertRaises(ValueError):
            self.store.prune_terminal([7])
        self.assertEqual(TerminalReservationStore(self.dir / "none.db").prune_terminal(["x"]), None)
        self.assertFalse((self.dir / "none.db").exists())


class PruneRuleTests(_Fixture):
    def test_resolved_terminal_rows_past_keep_are_counted_by_hour_and_state_then_pruned(self):
        stamps = {rid: self.put(rid, state, resolved_ago=ago) for rid, state, ago in (
            ("c1", "COMPLETED", 2 * HOUR), ("c2", "COMPLETED", 2 * HOUR), ("x", "CANCELLED_EXECUTION_ENDED", 3 * HOUR),
            ("f", "FAILED", 5 * HOUR), ("n", "NEVER_STARTED", 26 * HOUR))}
        self.receipts.reap(force=True)
        for rid in stamps:
            self.assertEqual(self.store.status(self.key(rid)), "UNKNOWN")
        self.assertEqual(_ledger_ids(self.ledger), {})
        expected = {}
        for rid, state in (("c1", "COMPLETED"), ("c2", "COMPLETED"), ("x", "CANCELLED_EXECUTION_ENDED"),
                           ("f", "FAILED"), ("n", "NEVER_STARTED")):
            k = (_hour(stamps[rid]), state)
            expected[k] = expected.get(k, 0) + 1
        self.assertEqual(_pruned(self.ledger), expected)
        self.receipts.reap(force=True)  # nothing more to prune; counts are not added again
        self.assertEqual(_pruned(self.ledger), expected)

    def test_a_busy_ledger_never_holds_the_store_lock_for_long(self):
        """Under the store's write lock the ledger wait is short: a busy ledger rolls the batch back, never blocks."""
        self.receipts.reap(force=True)  # the counts table exists, as after any earlier pass
        self.put("due", "COMPLETED", resolved_ago=2 * HOUR)
        with closing(sqlite3.connect(self.ledger, isolation_level=None)) as other:
            other.execute("BEGIN IMMEDIATE")  # another resident's scheduler write, held
            try:
                start = time.monotonic()
                self.receipts.reap(force=True)
                elapsed = time.monotonic() - start
            finally:
                other.execute("ROLLBACK")
        self.assertLess(elapsed, 1.0)
        self.assertEqual(self.store.status(self.key("due")), "COMPLETED")
        self.assertEqual(_ledger_ids(self.ledger), {"due": "resolved"})
        self.assertEqual(_pruned(self.ledger), {})
        self.receipts.reap(force=True)  # the ledger is free again: the next pass prunes it, counted once
        self.assertEqual(self.store.status(self.key("due")), "UNKNOWN")
        self.assertEqual(sum(_pruned(self.ledger).values()), 1)

    def test_rows_inside_keep_stay(self):
        self.put("recent", "COMPLETED", resolved_ago=HOUR - 60)
        self.receipts.reap(force=True)
        self.assertEqual(self.store.status(self.key("recent")), "COMPLETED")
        self.assertEqual(_ledger_ids(self.ledger), {"recent": "resolved"})
        self.assertEqual(_pruned(self.ledger), {})

    def test_held_rows_are_never_pruned_even_with_a_forged_resolved_ledger_row(self):
        self.put("held", "RUNNING", resolved_ago=10 * HOUR)  # ledger claims resolved: forged
        self.receipts.reap(force=True)
        self.assertEqual(self.store.status(self.key("held")), "RUNNING")
        self.assertEqual(_ledger_ids(self.ledger), {"held": "resolved"})
        self.assertEqual(_pruned(self.ledger), {})
        # And a RESERVED hold, after the RUNNING one is finished elsewhere.
        self.assertTrue(self.store.record_terminal(self.key("held"), "CANCELLED_EXECUTION_ENDED"))
        self.receipts.reap(force=True)
        self.put("reserved", "RESERVED", resolved_ago=10 * HOUR, phase="pruning")  # even a forged counted row
        self.receipts.reap(force=True)
        self.assertEqual(self.store.status(self.key("reserved")), "RESERVED")
        self.assertIn("reserved", _ledger_ids(self.ledger))

    def test_a_store_row_without_a_ledger_row_stays(self):
        self.put("orphan", "COMPLETED", ledger=False)
        self.receipts.reap(force=True)
        self.assertEqual(self.store.status(self.key("orphan")), "COMPLETED")

    def test_open_and_ended_ledger_rows_are_not_pruned(self):
        self.put("ended", "COMPLETED", resolved_ago=5 * HOUR, phase="ended")
        self.receipts.reap(force=True)  # the dead-owner pass resolves it now; KEEP counts from now
        self.assertEqual(self.store.status(self.key("ended")), "COMPLETED")
        self.assertEqual(_ledger_ids(self.ledger), {"ended": "resolved"})

    def test_a_crash_between_store_and_ledger_delete_neither_double_counts_nor_orphans(self):
        stamp = self.put("c", "COMPLETED")
        with patch.object(type(self.receipts), "_drop_pruned_ledger_rows", side_effect=RuntimeError("died")):
            self.receipts.reap(force=True)
        self.assertEqual(self.store.status(self.key("c")), "UNKNOWN")  # store row gone
        self.assertEqual(_ledger_ids(self.ledger), {"c": "pruning"})  # ledger row left behind
        self.assertEqual(_pruned(self.ledger), {(_hour(stamp), "COMPLETED"): 1})
        self.receipts.reap(force=True)
        self.assertEqual(_ledger_ids(self.ledger), {})
        self.assertEqual(_pruned(self.ledger), {(_hour(stamp), "COMPLETED"): 1})

    def test_a_crash_between_counts_and_store_delete_does_not_double_count(self):
        stamp = self.put("c", "FAILED")
        real = TerminalReservationStore.prune_terminal

        def counts_then_die(store, ids, before_delete=None):
            return real(store, ids, before_delete=lambda present: (before_delete(present), 1 / 0))

        with patch.object(TerminalReservationStore, "prune_terminal", counts_then_die):
            self.receipts.reap(force=True)
        self.assertEqual(self.store.status(self.key("c")), "FAILED")  # rolled back: still there
        self.assertEqual(_pruned(self.ledger), {(_hour(stamp), "FAILED"): 1})
        self.receipts.reap(force=True)
        self.assertEqual(self.store.status(self.key("c")), "UNKNOWN")
        self.assertEqual(_ledger_ids(self.ledger), {})
        self.assertEqual(_pruned(self.ledger), {(_hour(stamp), "FAILED"): 1})

    def test_one_pass_prunes_at_most_500_rows(self):
        old = time.time() - 2 * HOUR
        with closing(sqlite3.connect(self.store_path)) as st, st, closing(sqlite3.connect(self.ledger)) as led, led:
            for i in range(1200):
                key = self.key(f"r{i}")
                st.execute("INSERT INTO work VALUES (?, ?, ?, ?, 'COMPLETED')",
                           (key.scope, key.backend, key.generation, key.request_id))
                led.execute("INSERT INTO sched_receipts_v1 (request_id, scope, generation, owner_pid, phase, created, "
                            "resolved) VALUES (?, ?, ?, ?, 'resolved', ?, ?)",
                            (key.request_id, key.scope, key.generation, os.getpid(), old, old))
        sizes = []
        real = TerminalReservationStore.prune_terminal

        def spy(store, ids, before_delete=None):
            sizes.append(len(ids))
            return real(store, ids, before_delete=before_delete)

        with patch.object(TerminalReservationStore, "prune_terminal", spy):
            self.receipts.reap(force=True)
            self.assertEqual(self.store.summary()["total"], 700)
            self.receipts.reap(force=True)
            self.receipts.reap(force=True)
        self.assertEqual(sizes, [500, 500, 200])
        self.assertEqual(self.store.summary()["total"], 0)
        self.assertEqual(sum(_pruned(self.ledger).values()), 1200)

    def test_the_dead_owner_reap_still_runs_with_pruning_on(self):
        self.put("old", "COMPLETED")
        key = self.key("dead-owner")
        self.assertTrue(self.store.reserve(key))
        with closing(sqlite3.connect(self.ledger)) as con, con:
            con.execute("INSERT INTO sched_receipts_v1 (request_id, scope, generation, owner_pid, owner_identity, "
                        "phase, created) VALUES (?, ?, ?, ?, ?, 'open', ?)",
                        ("dead-owner", key.scope, key.generation, 2 ** 22 + 12345, json.dumps(["gone"]), time.time()))
        self.receipts.reap(force=True)
        self.assertEqual(self.store.status(key), "NEVER_STARTED")
        self.assertEqual(_ledger_ids(self.ledger), {"dead-owner": "resolved"})
        self.assertEqual(self.store.status(self.key("old")), "UNKNOWN")


class V1PruneTests(_Fixture):
    def make_store(self):
        os.close(os.open(self.store_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        with closing(sqlite3.connect(self.store_path)) as con:
            con.executescript(SCHEMA_V1)
        return TerminalReservationStore(self.store_path, limit=5000)

    def test_a_schema_1_store_prunes_its_terminal_states(self):
        for rid, state in (("c", "COMPLETED"), ("x", "CANCELLED_EXECUTION_ENDED"), ("n", "NEVER_STARTED")):
            self.put(rid, state)
        self.receipts.reap(force=True)
        self.assertEqual(self.store.summary()["total"], 0)
        self.assertEqual(sorted(s for _h, s in _pruned(self.ledger)),
                         ["CANCELLED_EXECUTION_ENDED", "COMPLETED", "NEVER_STARTED"])
        with closing(sqlite3.connect(self.store_path)) as con:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 1)


class KeepUnsetTests(_Fixture):
    keep_s = None

    def test_keep_unset_prunes_nothing_and_adds_no_table(self):
        self.put("c", "COMPLETED", resolved_ago=1000 * HOUR)
        self.receipts.reap(force=True)
        self.assertEqual(self.store.status(self.key("c")), "COMPLETED")
        self.assertEqual(_ledger_ids(self.ledger), {"c": "resolved"})
        self.assertEqual(_tables(self.ledger), {"sched_receipts_v1"})


class KeepEnvTests(unittest.TestCase):
    def test_keep_is_parsed_only_with_receipts_on_and_fails_closed(self):
        from noema_orin.inference_receipts import SchedulerReceipts
        from noema_orin.inference_scheduler import from_env

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = {"NOEMA_INFERENCE_SCHEDULER": "1", "NOEMA_SCHED_RECEIPTS": "1"}
            self.assertIsNone(from_env(base, member="m01", root=root, admission=lambda: "GREEN")._receipts._keep_s)
            on = from_env({**base, "NOEMA_SCHED_RECEIPTS_KEEP_S": "3600"}, member="m01", root=root,
                          admission=lambda: "GREEN")
            self.assertEqual(on._receipts._keep_s, 3600)
            for bad in ("3599", "0", "-7200", "3600.5", "1h"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    SchedulerReceipts.from_env({"NOEMA_SCHED_RECEIPTS_KEEP_S": bad}, root=root,
                                               ledger_path=root / "s.db")
            # Effective only with NOEMA_SCHED_RECEIPTS=1: otherwise it is never read.
            off = from_env({"NOEMA_INFERENCE_SCHEDULER": "1", "NOEMA_SCHED_RECEIPTS_KEEP_S": "10"}, member="m01",
                           root=root, admission=lambda: "GREEN")
            self.assertIsNone(off._receipts)
            with self.assertRaises(ValueError):
                SchedulerReceipts(TerminalReservationStore(root / "r.db"), root / "s.db", keep_s=60)


class SummaryTests(_Fixture):
    def test_receipts_summary_adds_pruned_totals_and_tolerates_no_table(self):
        from noema_orin.inference_scheduler import main

        self.put("c", "COMPLETED")
        self.put("f", "FAILED", resolved_ago=30 * HOUR)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["receipts-summary", "--receipts-db", str(self.store_path),
                                   "--db", str(self.ledger)]), 0)
        self.assertNotIn("pruned", json.loads(buf.getvalue()))  # no table yet: no key, no failure
        self.receipts.reap(force=True)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["receipts-summary", "--receipts-db", str(self.store_path),
                                   "--db", str(self.ledger)]), 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["pruned"], {"COMPLETED": 1, "FAILED": 1})
        self.assertEqual(out["total"], 0)
        buf = io.StringIO()
        with redirect_stdout(buf):
            main(["receipts-summary", "--receipts-db", str(self.store_path), "--db", str(self.dir / "none.db")])
        self.assertNotIn("pruned", json.loads(buf.getvalue()))
        self.assertFalse((self.dir / "none.db").exists())


if __name__ == "__main__":
    unittest.main()
