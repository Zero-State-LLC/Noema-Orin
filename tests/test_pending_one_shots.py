"""Unsettled one-shots suppress duplicate proposals, never manufacture facts."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

try:
    from noema_client.types import ActionProposal
except ImportError:
    ActionProposal = None

from noema_orin.memory import Memory
from noema_orin.orin_adapter import OrinAdapter
from noema_orin.outcome_memory import OutcomeJournal
from noema_orin.roles import role_for


@unittest.skipUnless(ActionProposal is not None, "needs noema-client")
class PendingOneShotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mind = Path(self.tmp.name)
        self.adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture")
        self.adapter.memory = Memory(self.mind)
        self.addCleanup(self.adapter.memory.close)
        self.adapter.mind_dir = self.mind
        self.journal = OutcomeJournal(self.mind)
        self.journal.begin_session()
        self.adapter.outcome_journal = self.journal
        self.canonical = {
            "self": "player.fixture", "sequence": 10, "cycle": 3,
            "world_id": "world.fixture", "genesis_id": "genesis.fixture",
            "location": {"room_id": "room.civic-exchange", "entities": [], "exits": []},
            "resources": {"energy": 50, "attention": 8, "compute": 40, "storage": 10},
            "affordances": [], "organizations": [],
        }

    def pending(self, proposal, canonical=None, metadata=None):
        # Missing API is an assertion RED, not an import/attribute error.
        method = getattr(self.journal, "is_pending", lambda *_args, **_kwargs: False)
        return method(self.canonical if canonical is None else canonical, proposal, metadata)

    def facts(self):
        return list(self.adapter.memory.db.execute(
            "SELECT text, kind FROM facts WHERE kind IN ('commemorated', 'welcomed', 'published', 'noticed', 'governance_rule')"
        ))

    def decide(self, proposal):
        with patch.object(self.adapter, "_menu", return_value=[]), \
                patch.object(self.adapter, "_plan", return_value=proposal), \
                contextlib.redirect_stdout(io.StringIO()):
            return self.adapter.decide({"canonical": self.canonical})

    def test_unknown_one_shot_is_pending_without_completed_facts(self):
        proposal = ActionProposal(action="COMMEMORATE", target_id="scar.first", arguments={"scar_id": "scar.first"})
        self.journal.note(self.canonical, proposal)
        before = self.journal.path.read_bytes()
        self.assertTrue(self.pending(proposal), "unsettled one-shot must suppress a duplicate")
        self.assertEqual(self.journal.path.read_bytes(), before, "pending queries must be read-only")
        self.assertEqual(self.facts(), [])
        other = ActionProposal(action="COMMEMORATE", target_id="scar.second", arguments={"scar_id": "scar.second"})
        self.assertFalse(self.pending(other), "another fossil remains eligible")

    def test_welcome_skips_pending_recipient_and_can_greet_second_visitor(self):
        self.adapter.cohort_ids = set()
        self.canonical["organizations"] = [{"org_id": "org.fixture", "name": "Reach Compact", "my_role": "founder", "created_cycle": 1}]
        options = [{"action": "MESSAGE", "target_id": "player.first"},
                   {"action": "MESSAGE", "target_id": "player.second"}]
        first = self.adapter._welcome(self.canonical, options)
        self.assertEqual(first.target_id, "player.first")
        self.journal.note(self.canonical, first, {"welcome": True})
        reworded = ActionProposal(action="MESSAGE", target_id="player.first",
                                  arguments={"recipient_id": "player.first", "text": "A reworded welcome"})
        self.assertTrue(self.pending(reworded, metadata={"welcome": True}), "marker identity, not message wording, defines a one-shot")
        self.assertFalse(self.pending(reworded), "ordinary messages have no welcome provenance")
        second = self.adapter._welcome(self.canonical, options)
        self.assertIsNotNone(second)
        self.assertEqual(second.target_id, "player.second")
        self.assertEqual(self.facts(), [])

    def test_focus_pending_hides_only_matching_track_without_claiming_it(self):
        self.adapter.allowed = frozenset({"FOCUS", "WAIT"})
        self.adapter.verbs = {"FOCUS"}
        self.adapter.focus_tracks = ["surveyor", "archivist"]
        self.adapter.held_tracks = []
        self.canonical["affordances"] = [
            {"action": "FOCUS", "available": True, "track": "surveyor"},
            {"action": "FOCUS", "available": True, "track": "archivist"},
        ]
        proposal = ActionProposal(action="FOCUS", arguments={"track": "surveyor"})
        self.journal.note(self.canonical, proposal)
        self.assertTrue(self.pending(proposal))
        self.assertFalse(self.pending(ActionProposal(action="FOCUS", arguments={"track": "archivist"})))
        menu = self.adapter._menu({"canonical": self.canonical})
        tracks = [o["raw"].get("track") for o in menu if o["action"] == "FOCUS"]
        self.assertNotIn("surveyor", tracks)
        self.assertIn("archivist", tracks)
        self.assertEqual(self.adapter.held_tracks, [])
        self.assertEqual(self.facts(), [])

    def test_archivist_plan_skips_pending_fossil_and_selects_next(self):
        spec = role_for("archivist")
        self.adapter.allowed = frozenset(spec["allow"])
        self.adapter.verbs = set(spec["verbs"])
        self.adapter.health.role = "fixture-archivist"
        self.canonical["scars"] = [{"scar_id": "scar.first", "fossilized": True},
                                    {"scar_id": "scar.second", "fossilized": True}]
        options = [{"action": "COMMEMORATE", "raw": {}}]
        first = self.adapter._plan({"canonical": self.canonical}, options)
        self.assertEqual(first.target_id, "scar.first")
        self.journal.note(self.canonical, first)
        second = self.adapter._plan({"canonical": self.canonical}, options)
        self.assertEqual(second.target_id, "scar.second")
        self.assertEqual(self.facts(), [])

    def test_final_duplicate_guard_waits_without_loop_break_wandering(self):
        proposal = ActionProposal(action="RECONSTRUCT_PUBLISH", arguments={"subject_ref": "entity.first"})
        self.journal.note(self.canonical, proposal)
        for recent_action in (proposal.action, "WAIT"):
            with self.subTest(recent_action=recent_action):
                self.adapter.recent = [{"action": recent_action, "target": None}] * 2
                with patch.object(self.adapter, "_loop_break_move", side_effect=AssertionError("pending duplicate must not wander")):
                    result = self.decide(proposal)
                self.assertEqual(result.action, "WAIT")
        self.assertEqual(self.adapter.recent[-1]["action"], "WAIT")
        self.assertEqual(self.journal.rows[-1]["action"], "WAIT")
        self.assertEqual(self.facts(), [])

    def test_founder_advances_past_pending_governance_and_lore(self):
        from noema_orin.shop_planner import plan_founder_governance_and_commemorate

        self.canonical["organizations"] = [{"org_id": "org.fixture", "offices": [{"office_id": "office.fixture"}]}]
        self.canonical["lore_attractors"] = [
            {"attractor_id": "lore.first", "basin": "crystallized"},
            {"attractor_id": "lore.second", "basin": "crystallized"}]
        options = [{"action": "ORG_GOVERNANCE_RULE"}, {"action": "COMMEMORATE"}]
        for action, target in (("ORG_GOVERNANCE_RULE", "org.fixture"),
                               ("COMMEMORATE", "lore.first"), ("COMMEMORATE", "lore.second")):
            proposal = plan_founder_governance_and_commemorate(
                self.canonical, "org.fixture", self.adapter.memory, options, pending=self.journal.is_pending)
            self.assertEqual((proposal.action, proposal.target_id), (action, target))
            self.journal.note(self.canonical, proposal)
        self.assertIsNone(plan_founder_governance_and_commemorate(
            self.canonical, "org.fixture", self.adapter.memory, options, pending=self.journal.is_pending))
        self.assertEqual(self.facts(), [])

    def test_full_journal_blocks_untracked_one_shot_but_not_repeatable_work(self):
        from noema_orin.outcome_memory import MAX_PENDING

        for _ in range(MAX_PENDING):
            self.journal.note(self.canonical, ActionProposal(action="WAIT"))
        proposal = ActionProposal(action="COMMEMORATE", target_id="scar.new", arguments={"scar_id": "scar.new"})
        self.assertTrue(self.pending(proposal))
        self.assertEqual(self.decide(proposal).action, "WAIT")
        self.assertFalse(self.pending(ActionProposal(action="HARVEST", target_id="entity.vault")))
        self.assertEqual(self.facts(), [])

    def test_rejected_receipt_makes_one_shot_reeligible(self):
        proposal = ActionProposal(action="COMMEMORATE", target_id="scar.first", arguments={"scar_id": "scar.first"})
        self.journal.note(self.canonical, proposal)
        self.assertTrue(self.pending(proposal))
        result = SimpleNamespace(proposal=proposal, ok=False, failure="ACTION_REJECTED", reason=None,
                                 result=SimpleNamespace(observation=None, raw={}, error={"code": "DENIED"}))
        counts = self.journal.reconcile([result], self.adapter.memory)
        self.assertEqual(counts["rejected"], 1)
        self.assertFalse(self.pending(proposal))
        self.journal.begin_session()
        self.assertFalse(self.pending(proposal), "known rejection must not become an abandoned unknown")
        self.assertEqual(self.facts(), [])

    def test_repeatable_harvest_is_not_blocked(self):
        proposal = ActionProposal(action="HARVEST", target_id="entity.vault", arguments={"amount": 1})
        self.journal.note(self.canonical, proposal)
        self.assertFalse(self.pending(proposal))
        self.assertEqual(self.decide(proposal).action, "HARVEST")

    def test_unknown_remains_pending_across_begin_session_and_restart(self):
        proposal = ActionProposal(action="COMMEMORATE", target_id="scar.first", arguments={"scar_id": "scar.first"})
        self.journal.note(self.canonical, proposal)
        self.journal.begin_session()
        self.assertTrue(self.pending(proposal), "begin_session must retain unknown suppression")
        self.journal = OutcomeJournal(self.mind)
        self.assertTrue(self.pending(proposal), "restart must retain unknown suppression")
        self.journal.begin_session()
        self.assertTrue(self.pending(proposal))
        self.assertEqual(self.facts(), [])

    def test_known_scope_conflict_does_not_suppress(self):
        proposal = ActionProposal(action="COMMEMORATE", target_id="scar.first", arguments={"scar_id": "scar.first"})
        self.journal.note(self.canonical, proposal)
        for retained in (False, True):
            if retained:
                self.journal.begin_session()
                self.journal = OutcomeJournal(self.mind)
            for key in ("self", "world_id", "genesis_id"):
                with self.subTest(key=key, retained=retained):
                    changed = {**self.canonical, key: "different.identity"}
                    self.assertFalse(self.pending(proposal, changed))
            self.assertTrue(self.pending(proposal, {**self.canonical, "sequence": 99}))


if __name__ == "__main__":
    unittest.main()
