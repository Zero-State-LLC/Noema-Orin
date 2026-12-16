"""D-117: real adapter selection never establishes a settled fact."""
from __future__ import annotations

import contextlib
import io
import json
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


@unittest.skipIf(ActionProposal is None, "needs official noema_client")
class AdapterOutcomeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mind = Path(self.tmp.name)
        self.adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture")
        self.adapter.memory = Memory(self.mind)
        self.addCleanup(self.adapter.memory.close)
        self.adapter.mind_dir = self.mind
        self.canonical = {"self": "player.fixture", "sequence": 10, "cycle": 3,
                          "world_id": "world.fixture", "genesis_id": "genesis.fixture",
                          "location": {"room_id": "room.civic-exchange", "entities": [], "exits": []},
                          "resources": {"energy": 50, "attention": 8, "compute": 40, "storage": 10},
                          "affordances": [], "organizations": []}

    def decide(self, proposal):
        with patch.object(self.adapter, "_menu", return_value=[]), \
                patch.object(self.adapter, "_plan", return_value=proposal), contextlib.redirect_stdout(io.StringIO()):
            return self.adapter.decide({"canonical": self.canonical})

    def test_mixed_idle_streak_uses_only_an_affordable_observed_exit(self):
        self.canonical["location"]["exits"] = [
            {"direction": "west", "to_room_id": "room.storage"},
            {"direction": "east", "to_room_id": "room.transit"}]
        self.canonical["affordances"] = [
            {"action": "MOVE", "target_id": "east", "available": False, "requires": {"energy": 1}},
            {"action": "MOVE", "target_id": "west", "available": True, "requires": {"energy": 2}}]
        for action in ["LOOK", "WAIT", "INSPECT", "WAIT", "LOOK"]:
            self.assertEqual(self.decide(ActionProposal(action=action)).action, action)
        move = self.decide(ActionProposal(action="INSPECT"))
        self.assertEqual((move.action, move.target_id), ("MOVE", "west"))
        from noema_client.actions import validate_proposal
        from noema_client.observations import to_observation
        from noema_client.policy import ClientPolicy

        sent = validate_proposal(move, to_observation(self.canonical), ClientPolicy())
        self.assertEqual(sent.command, "MOVE")
        self.assertEqual(sent.arguments["direction"], "west")
        self.assertEqual(self.decide(ActionProposal(action="LOOK")).action, "LOOK")

    def test_idle_recovery_preserves_new_inspection_subject(self):
        self.canonical["location"]["exits"] = [{"direction": "west", "to_room_id": "room.storage"}]
        self.canonical["affordances"] = [
            {"action": "MOVE", "target_id": "west", "available": True, "requires": {"energy": 2}}]
        for action in ["LOOK", "WAIT", "INSPECT", "WAIT", "LOOK"]:
            self.decide(ActionProposal(action=action, target_id="entity.old" if action == "INSPECT" else None))
        inspection = self.decide(ActionProposal(action="INSPECT", target_id="entity.new"))
        self.assertEqual((inspection.action, inspection.target_id), ("INSPECT", "entity.new"))

    def test_idle_recovery_requires_affordable_permitted_exit_and_no_energy_progress(self):
        self.canonical["location"]["exits"] = [{"direction": "west", "to_room_id": "room.storage"}]
        offer = {"action": "MOVE", "target_id": "west", "available": True, "requires": {"energy": 51}}
        self.canonical["affordances"] = [offer]
        for action in ["LOOK", "WAIT", "INSPECT", "WAIT", "LOOK"]:
            self.decide(ActionProposal(action=action))
        recover = lambda: self.adapter._idle_exit(self.canonical, "INSPECT")
        self.assertIsNone(recover())
        offer["requires"]["energy"] = 1
        self.adapter.allowed = frozenset({"WAIT", "LOOK"})
        self.assertIsNone(recover())
        self.adapter.allowed = frozenset({"MOVE"})
        self.canonical["resources"]["energy"] += 1
        self.assertIsNone(recover())
        self.canonical["resources"]["energy"] -= 1
        self.assertIsNotNone(recover())
        self.canonical["location"]["exits"] = []
        self.assertIsNone(recover())

    def facts(self, kind):
        return [r[0] for r in self.adapter.memory.db.execute("SELECT text FROM facts WHERE kind=?", (kind,))]

    def test_closed_routes_bound_varied_inspections_with_a_wait(self):
        self.canonical["affordances"] = [
            {"action": "MOVE", "target_id": "east", "available": False},
            {"action": "WAIT", "available": True}]
        for i in range(5):
            self.assertEqual(self.decide(ActionProposal(action="INSPECT", target_id=f"entity.{i}")).action,
                             "INSPECT")
        self.assertEqual(self.decide(ActionProposal(action="INSPECT", target_id="entity.5")).action, "WAIT")
        self.assertEqual(self.decide(ActionProposal(action="INSPECT", target_id="entity.6")).action, "INSPECT")

    def test_closed_route_wait_does_not_cross_a_cycle_or_replace_productive_work(self):
        self.canonical["affordances"] = [
            {"action": "MOVE", "target_id": "east", "available": False},
            {"action": "WAIT", "available": True}]
        for i in range(5):
            self.decide(ActionProposal(action="INSPECT", target_id=f"entity.{i}"))
        self.canonical["cycle"] += 1
        self.assertEqual(self.decide(ActionProposal(action="INSPECT", target_id="entity.new")).action, "INSPECT")
        self.canonical["cycle"] -= 1
        self.assertEqual(self.decide(ActionProposal(action="REPAIR", target_id="entity.work")).action, "REPAIR")

    def test_closed_route_wait_requires_explicit_permission_and_all_routes_closed(self):
        for variant in ("open", "unknown", "no_wait", "denied_wait"):
            with self.subTest(variant=variant):
                self.adapter.turn_log = []
                self.adapter.recent = []
                self.adapter.allowed = frozenset({"MOVE", "INSPECT"}) if variant == "denied_wait" else frozenset()
                self.canonical["affordances"] = [
                    {"action": "MOVE", "target_id": "east", "available": False},
                    {"action": "WAIT", "available": variant != "no_wait"}]
                if variant in ("open", "unknown"):
                    self.canonical["affordances"].append({"action": "MOVE", "target_id": "west",
                                                         "available": True if variant == "open" else None})
                for i in range(6):
                    self.assertEqual(self.decide(ActionProposal(action="INSPECT", target_id=f"entity.{i}")).action,
                                     "INSPECT")

    def test_unsent_publish_agreement_and_focus_change_no_completed_state(self):
        proposals = [ActionProposal(action="RECONSTRUCT_PUBLISH", arguments={"subject_ref": "entity.1"}),
                     ActionProposal(action="AGREEMENT_FORM", target_id="player.peer", arguments={"player_id": "player.peer"}),
                     ActionProposal(action="FOCUS", arguments={"track": "surveyor"})]
        for proposal in proposals:
            self.decide(proposal)
        self.assertEqual(self.facts("published"), [], "selection is not settlement")
        self.assertEqual(self.adapter.held_tracks, [], "unsubmitted focus is not a held track")

    def test_agenda_is_not_advanced_by_selection(self):
        manager = SimpleNamespace(mark_progress=lambda **kwargs: self.fail("proposal must not advance agenda"))
        self.adapter.agenda_manager = manager
        self.decide(ActionProposal(action="REPAIR", target_id="entity.1"))

    def test_greeting_marker_waits_for_successful_result(self):
        self.adapter.cohort_ids = {"player.cohort"}
        self.canonical["organizations"] = [{"org_id": "org.fixture", "name": "Reach Compact",
                                             "my_role": "founder", "created_cycle": 1}]
        proposal = self.adapter._welcome(self.canonical, [{"action": "MESSAGE", "target_id": "player.visitor"}])
        self.assertIsNotNone(proposal)
        self.assertEqual(self.facts("welcomed"), [], "unsent greeting must remain eligible")

    def test_grounded_notice_generation_does_not_claim_publication(self):
        from noema_orin.orin_adapter import grounded_notice
        self.adapter.memory.remember("Relay Quarter relay is failing.", kind="room", room="room.relay", sequence=9)
        first = grounded_notice(self.adapter.memory)
        self.assertIsNotNone(first)
        self.assertEqual(self.facts("noticed"), [], "generating a notice does not deliver it")
        self.assertEqual(grounded_notice(self.adapter.memory), first, "unsent notice stays eligible")

    def test_grounded_market_digest_generation_does_not_claim_publication(self):
        from noema_orin.orin_adapter import grounded_market_and_contract_digest
        world_map = SimpleNamespace(observed_listings=lambda: [])
        self.canonical["open_contracts"] = [{"contract_id": "contract.fixture", "kind": "REPAIR_TARGET"}]
        text = grounded_market_and_contract_digest(self.adapter.memory, world_map, self.canonical)
        self.assertIsNotNone(text)
        self.assertEqual(self.facts("noticed"), [], "digest is a proposal, not a delivered communication")

    def test_failed_advisory_claim_does_not_submit_duplicate_work(self):
        self.adapter.world_map = SimpleNamespace(claim_target=lambda *args, **kwargs: False)
        proposal = self.decide(ActionProposal(action="REPAIR", target_id="entity.1"))
        self.assertEqual(proposal.action, "WAIT")
        self.assertEqual(self.adapter.recent[-1]["action"], "WAIT")

    def test_journal_only_labels_the_final_returned_proposal(self):
        class Journal:
            def __init__(self):
                self.rows = []
            def note(self, canonical, proposal, **metadata):
                self.rows.append((canonical, proposal, metadata))
                return "fixture-receipt"
        journal = Journal()
        self.adapter.outcome_journal = journal
        proposal = self.decide(ActionProposal(action="LOOK"))
        self.assertEqual(len(journal.rows), 1, "all final proposals need one pending record")
        self.assertIs(journal.rows[0][1], proposal)
        self.assertEqual(journal.rows[0][0]["sequence"], 10)

    def configure_steward(self):
        from noema_orin.agenda import AgendaManager
        self.adapter.health.role = "Aphelia-founder"
        self.adapter.agenda_manager = AgendaManager()
        self.adapter.allowed = frozenset({"WAIT", "LOOK", "INSPECT", "MOVE", "ORG_CREATE"})
        self.adapter.verbs = {"ORG_CREATE"}
        (self.mind / "charter.json").write_text(json.dumps({
            "schema_version": 1, "enabled": True, "charter_version": 1,
            "role": "founder", "player_id": "player.fixture",
            "world_id": "world.fixture", "genesis_id": "genesis.fixture",
        }))

    def test_identity_bound_opt_in_dispatches_quiet_steward_without_inference_or_wandering(self):
        self.configure_steward()
        self.canonical["organizations"] = [{"org_id": "org.fixture", "name": "Reach Compact", "my_role": "founder"}]
        with patch.object(self.adapter, "_menu", return_value=[]), \
                patch.object(self.adapter, "_ask", side_effect=AssertionError("quiet monitoring needs no inference")), \
                patch.object(self.adapter, "_loop_break_move", side_effect=AssertionError("quiet monitoring must not wander")), \
                contextlib.redirect_stdout(io.StringIO()):
            for i in range(4):
                self.canonical["sequence"] = 10 + i
                proposal = self.adapter.decide({"canonical": self.canonical})
                self.assertEqual(proposal.action, "WAIT")
        self.assertEqual(self.adapter.last_playbook_state, "STEWARD_OBSERVE")
        self.assertEqual(self.adapter.active_charter.presentation, "Civic Steward")
        self.assertEqual(self.adapter.health.role, "Aphelia-founder", "compatibility role and identity must not mutate")
        self.assertTrue(self.adapter.agenda_manager.strategy, "strategy must use the persistent agenda store")

    def test_missing_genesis_evidence_cannot_activate_configured_charter(self):
        self.configure_steward()
        self.canonical.pop("genesis_id")
        self.canonical["world"] = self.canonical.pop("world_id")
        with patch.object(self.adapter, "_menu", return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            self.adapter.decide({"canonical": self.canonical})
        self.assertIsNone(getattr(self.adapter, "active_charter", None))
        self.assertEqual(getattr(self.adapter, "charter_state", None), "missing_genesis_evidence")

    def test_wrong_live_player_cannot_activate_charter(self):
        self.configure_steward()
        self.canonical["self"] = "player.other"
        with patch.object(self.adapter, "_menu", return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            self.adapter.decide({"canonical": self.canonical})
        self.assertIsNone(getattr(self.adapter, "active_charter", None))
        self.assertEqual(getattr(self.adapter, "charter_state", None), "inactive")

    def test_activated_charter_is_revoked_on_next_observation_identity_change(self):
        self.configure_steward()
        self.decide(ActionProposal(action="WAIT"))
        self.assertIsNotNone(self.adapter.active_charter)
        self.canonical["genesis_id"] = "genesis.other"
        self.decide(ActionProposal(action="WAIT"))
        self.assertIsNone(self.adapter.active_charter)

    def test_legacy_unbound_agenda_remains_eligible_without_genesis(self):
        from noema_orin.agenda import AgendaManager

        self.adapter.agenda_manager = AgendaManager()
        self.adapter.health.role = "Aphelia-founder"
        self.adapter.verbs = {"ORG_CREATE"}
        canonical = dict(self.canonical)
        canonical.pop("genesis_id")
        with contextlib.redirect_stdout(io.StringIO()):
            self.adapter.decide({"canonical": canonical})
        manager = self.adapter.agenda_manager
        self.assertFalse(manager.binding)
        self.assertIsNotNone(manager.active_step(10), "unactivated legacy agenda must remain compatible")
        self.assertIsNone(self.adapter.active_charter)

    def test_restored_bound_agenda_is_not_reused_without_genesis(self):
        from noema_orin.agenda import AgendaManager

        manager = AgendaManager()
        manager.bind(self.canonical)
        manager.refresh(role="founder", canonical=self.canonical, world_map=None, traits={}, current_seq=10)
        self.adapter.agenda_manager = manager
        self.adapter.health.role = "Aphelia-founder"
        self.adapter.verbs = {"ORG_CREATE"}
        canonical = dict(self.canonical)
        canonical.pop("genesis_id")
        with contextlib.redirect_stdout(io.StringIO()):
            self.adapter.decide({"canonical": canonical})
        self.assertIsNone(manager.active_step(10))
        self.assertTrue(all(step.blocked_reason == "identity_unverified" for step in manager.steps))

    def test_final_claim_uses_observed_identity_scope(self):
        from noema_orin.memory import claim_scope

        calls = []
        def acquire(*args, **kwargs):
            calls.append(kwargs)
            return True
        self.adapter.world_map = SimpleNamespace(claim_target=acquire)
        self.decide(ActionProposal(action="REPAIR", target_id="entity.1"))
        self.assertEqual(calls, [{"scope": claim_scope(self.canonical)}])

    def test_failed_grounded_plan_does_not_fall_back_to_model_or_wandering(self):
        self.configure_steward()
        with patch.object(self.adapter, "_menu", return_value=[]), \
                patch.object(self.adapter, "_plan", side_effect=OSError("fixture disk failure")), \
                patch.object(self.adapter, "_ask", side_effect=AssertionError("failed plan needs no model")), \
                patch.object(self.adapter, "_loop_break_move", side_effect=AssertionError("failed plan must not wander")), \
                contextlib.redirect_stdout(io.StringIO()):
            for _ in range(4):
                self.assertEqual(self.adapter.decide({"canonical": self.canonical}).action, "WAIT")
        self.assertEqual(self.adapter.last_playbook_state, "STEWARD_BLOCKED")


if __name__ == "__main__":
    unittest.main()
