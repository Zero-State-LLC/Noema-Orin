"""Qualification of private vector reuse on synthetic, disposable data."""

import tempfile
import unittest
from pathlib import Path

from noema_orin.memory import Memory


class Spy:
    model_name = "fixture"
    dim = 2

    def __init__(self):
        self.calls = []
        self.reply = [1, 0]
        self.on_call = lambda: None

    def embed(self, text):
        self.calls.append(text)
        self.on_call()
        return self.reply


def observe(m, seq=1, room=None, text="civic fuel"):
    m.remember(text, room=room, kind="stock", sequence=seq)


class VectorReuse(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.spy = Spy()

    def store(self, rev="revision-A", directory="one", spy=None):
        m = Memory(
            self.root / directory, embedder=spy or self.spy, embedding_revision=rev
        )
        self.addCleanup(m.close)
        return m

    def test_reopen_refresh_and_private_scope(self):
        m = self.store()
        observe(m)
        observe(m, 2, text=" civic  fuel ")
        observe(m, 3, room="other")
        m.close()
        m = self.store()
        observe(m, 4)
        self.assertEqual(self.spy.calls, ["civic fuel"])
        self.assertEqual(
            m.db.execute(
                "select source_sequence from facts where room is null"
            ).fetchone()[0],
            4,
        )
        observe(self.store(directory="two"))
        self.assertEqual(len(self.spy.calls), 2)

    def test_revision_dimension_and_model_fence(self):
        observe(self.store())
        m = self.store("revision-B")
        observe(m, 2)
        self.spy.model_name = "another-model"
        observe(m, 3)
        self.spy.dim = 3
        self.spy.reply = [1, 0, 0]
        observe(m, 4)
        self.assertEqual(len(self.spy.calls), 4)
        self.assertEqual(
            m.db.execute("select dim from fact_embeddings").fetchone()[0], 3
        )

    def test_other_connection_can_invalidate_before_save(self):
        m, second = self.store(), self.store()
        second.db.execute("pragma busy_timeout=50")

        def invalidate():
            self.assertFalse(m.db.in_transaction)
            second.mark_stale(kind="stock", room=None, keep=set(), sequence=2)

        self.spy.on_call = invalidate
        observe(m)
        self.assertEqual(
            m.db.execute("select count(*) from fact_embeddings").fetchone()[0], 0
        )
        self.spy.on_call = lambda: None
        self.assertEqual(m.recall("civic fuel"), [])
        observe(m, 3)
        self.assertEqual(m.recall("civic fuel")[0]["source_sequence"], 3)

    def test_newer_model_wins_during_old_call(self):
        old = self.store()
        new = self.store("revision-B", spy=Spy())
        self.spy.on_call = lambda: observe(new, 2)
        observe(old)
        observe(new, 3)
        self.assertEqual(len(new.embedder.calls), 1)
        self.assertEqual(old.recall("unrelated"), [])

    def test_invalid_results_retry_and_restore(self):
        m = self.store()
        for bad in (None, [], [1], [1, float("nan")], [1, 1e9]):
            self.spy.reply = bad
            observe(m)
        self.assertEqual(
            m.db.execute("select count(*) from fact_embeddings").fetchone()[0], 0
        )
        self.spy.reply = [1, 0]
        observe(m)
        observe(m)
        self.assertEqual(len(self.spy.calls), 6)
        self.assertEqual(len(m.recall("unrelated")), 1)

    def test_no_explicit_revision_means_no_reuse(self):
        m = self.store(None)
        observe(m)
        observe(m)
        self.assertEqual(len(self.spy.calls), 2)
        with self.assertRaises(ValueError):
            self.store(" ")

    def test_bounded_recall_never_exposes_stale_or_unrelated_rows(self):
        m = self.store()
        for i in range(60):
            observe(m, i, text=f"civic stock {i}")
        m.mark_stale(
            kind="stock",
            room=None,
            keep={"civic stock 11", "civic stock 14"},
            sequence=70,
        )
        self.assertEqual(m.recall("civic", candidate_limit=8), m.recall("civic"))
        self.assertEqual(m.recall("absent", candidate_limit=8), [])
        with self.assertRaises(ValueError):
            m.recall("civic", candidate_limit=1)

    def test_inflight_work_is_bounded_and_refresh_can_retry(self):
        m = self.store()
        self.spy.on_call = lambda: observe(m, 2)
        observe(m)
        self.assertEqual(len(self.spy.calls), 1)
        self.spy.on_call = lambda: None
        observe(m, 3)
        self.assertEqual(m.recall("civic")[0]["source_sequence"], 3)

    def test_malformed_query_and_bad_cache_do_not_poison_fts(self):
        m = self.store()
        observe(m)
        with m.db:
            m.db.execute("update fact_embeddings set vec=x'007e007e'")
        observe(m, 2)
        self.assertEqual(len(self.spy.calls), 2)
        self.spy.reply = [float("nan"), 0]
        self.assertEqual(m.recall("unrelated"), [])
        self.assertEqual(m.recall("civic")[0]["source_sequence"], 2)

    def test_partial_rebuild_keeps_all_current_lexical_hits(self):
        legacy = self.store(None)
        for i in range(3):
            observe(legacy, text=f"civic fuel {i}")
        current = self.store()
        observe(current, 2, text="civic fuel 0")
        for cap in (None, 12):
            self.assertEqual(len(current.recall("civic", candidate_limit=cap)), 3)
        with current.db:
            current.db.execute("update fact_embeddings set vec='0000'")
        self.assertEqual(len(current.recall("civic")), 3)
        observe(current, 3, text="civic fuel 0")
        row = current.db.execute(
            "select typeof(vec) from fact_embeddings where model like 'fact-v1:%'"
        ).fetchone()
        self.assertEqual(row[0], "blob")
