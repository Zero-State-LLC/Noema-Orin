"""Planning is not canonical evidence that a proposed command completed."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from noema_orin.memory import Memory
from noema_orin.playbooks.archivist import run_archivist_playbook
from noema_orin.playbooks.common import PlaybookContext
from noema_orin.shop_planner import plan_founder_governance_and_commemorate


class SpeculativeMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.memory = Memory(Path(self.tmp.name))
        self.canonical = {
            "sequence": 40,
            "location": {"room_id": "room.civic-exchange"},
            "resources": {"compute": 5, "attention": 3},
            "organizations": [{"org_id": "org.1", "offices": [{"office_id": "office.1", "status": "OCCUPIED"}]}],
            "lore_attractors": [{"attractor_id": "lore.1", "basin": "crystallized"}],
        }

    def tearDown(self):
        self.memory.close()
        self.tmp.cleanup()

    def assert_marker_absent(self, kind, text):
        self.assertIsNone(self.memory.db.execute(
            "SELECT 1 FROM facts WHERE kind=? AND text=?", (kind, text)
        ).fetchone())

    def founder(self, action):
        return plan_founder_governance_and_commemorate(
            self.canonical, "org.1", self.memory, [{"action": action}]
        )

    def archivist(self):
        adapter = SimpleNamespace(memory=self.memory, world_map=None, dwell=0)
        ctx = PlaybookContext(adapter, self.canonical, [{"action": "COMMEMORATE"}],
                              "archivist", "room.civic-exchange", 40, {}, {})
        result = run_archivist_playbook(ctx)
        return result.proposal if result else None

    def test_unsent_or_refused_founder_proposals_remain_eligible(self):
        # Neither leaving a proposal unsent nor a refusal gives this pure helper
        # successful outcome evidence. Calling it again must offer the same act.
        for action, kind, text in (
            ("ORG_GOVERNANCE_RULE", "governance_rule", "open_charter:org.1"),
            ("COMMEMORATE", "commemorated", "lore.1"),
        ):
            for outcome in ("unsent", "refused"):
                with self.subTest(action=action, outcome=outcome):
                    first = self.founder(action)
                    self.assertEqual(first.action if hasattr(first, "action") else first["action"], action)
                    self.assert_marker_absent(kind, text)
                    second = self.founder(action)
                    self.assertEqual(second, first)
                    self.assert_marker_absent(kind, text)

    @unittest.skipUnless(importlib.util.find_spec("noema_client"), "needs noema-client")
    def test_unsent_or_refused_archivist_proposals_remain_eligible(self):
        for scar in ({"scar_id": "scar.1", "fossilized": True},
                     {"scar_id": "scar.1", "strength": 0.9}):
            self.canonical["scars"] = [scar]
            for outcome in ("unsent", "refused"):
                with self.subTest(scar=scar, outcome=outcome):
                    first = self.archivist()
                    self.assertEqual(first.action, "COMMEMORATE")
                    self.assert_marker_absent("commemorated", "scar.1")
                    self.assertEqual(self.archivist(), first)
                    self.assert_marker_absent("commemorated", "scar.1")

    def test_confirmed_completion_markers_still_suppress_duplicates(self):
        for action, kind, text in (
            ("ORG_GOVERNANCE_RULE", "governance_rule", "open_charter:org.1"),
            ("COMMEMORATE", "commemorated", "lore.1"),
        ):
            self.memory.remember(text, kind=kind, room=None, sequence=41)
            self.assertIsNone(self.founder(action))
        self.canonical["scars"] = [{"scar_id": "scar.1", "fossilized": True}]
        self.memory.remember("scar.1", kind="commemorated", room="room.civic-exchange", sequence=41)
        if importlib.util.find_spec("noema_client"):
            self.assertIsNone(self.archivist())

    @unittest.skipUnless(importlib.util.find_spec("noema_client"), "needs noema-client")
    def test_unsent_supply_does_not_invent_a_supporting_relationship(self):
        from noema_orin.playbooks.quartermaster import run_quartermaster_playbook

        canonical = {"sequence": 40, "resources": {"energy": 20, "compute": 10},
                     "location": {"room_id": "room.civic-exchange"}}
        adapter = SimpleNamespace(memory=self.memory, world_map=None, dwell=0,
                                  role_handles={"custodian": "peer"}, recent=[],
                                  verbs={"SUPPLY"}, cohort_ids={"player.peer"}, default_args={})
        ctx = PlaybookContext(adapter, canonical,
                              [{"action": "SUPPLY", "target_id": "player.peer", "raw": {"resource": "storage"}}],
                              "quartermaster", "room.civic-exchange", 40, {}, {})
        first = run_quartermaster_playbook(ctx)
        self.assertEqual(first.proposal.action, "SUPPLY")
        self.assertEqual(self.memory.relations("player.peer")["supporting"], 0)
        self.assertEqual(run_quartermaster_playbook(ctx).proposal, first.proposal)
        self.assertEqual(self.memory.relations("player.peer")["supporting"], 0)

    def test_observed_published_open_charter_needs_no_proposed_completion(self):
        self.canonical["organizations"][0]["governance_rule"] = {
            "published": True, "admission_mode": "OPEN_CHARTER"
        }
        self.assertIsNone(self.founder("ORG_GOVERNANCE_RULE"))
        self.assert_marker_absent("governance_rule", "open_charter:org.1")
