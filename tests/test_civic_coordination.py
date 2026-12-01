"""Synthetic multi-role module integration, not live fleet or world benefit.

Only local SQLite/JSON stores and canonical-shaped fixtures are used. Official
SDK cases skip explicitly without noema-client, never substitute a fake SDK.
"""
from __future__ import annotations

import contextlib
import copy
import io
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

try:
    from noema_client.types import ActionProposal, CommandResult, TurnResult
except ImportError:
    ActionProposal = CommandResult = TurnResult = None

from noema_orin.agenda import AgendaManager, AgendaStep
from noema_orin.charters import get_charter
from noema_orin.dashboard.agency import agency_summary
from noema_orin.memory import Memory, WorldMap
from noema_orin.orin_adapter import OrinAdapter, grounded_notice
from noema_orin.outcome_memory import OutcomeJournal, communication_key
from noema_orin.strategy import apply_strategy, evaluate_strategy


TARGET = "entity.synthetic-relay"
ROOM = "room.synthetic-relay"


def observation(player="player.Rivet-Custodian", *, sequence=20, condition=40):
    return {
        "self": player, "sequence": sequence, "cycle": 3,
        "world_id": "world.synthetic-coordination", "genesis_id": "genesis.synthetic",
        "location": {"room_id": ROOM, "exits": [], "entities": [
            {"entity_id": TARGET, "entity_type": "INFRASTRUCTURE",
             "infra_type": "relay", "condition": condition}]},
        "resources": {"energy": 50, "attention": 8, "compute": 40, "storage": 10},
        "affordances": [{"operation": "REPAIR", "target_id": TARGET, "available": True}],
        "organizations": [], "open_contracts": [],
    }


def receipt(proposal, after, *, accepted=True, settled=True):
    return TurnResult(ok=accepted, proposal=proposal, result=CommandResult(
        ok=accepted, observation={"canonical": after},
        error=None if accepted else {"code": "DENIED"}, settled=settled,
        http_status=200, failure=None, idempotency_key="synthetic-command",
        request_id="synthetic-request", raw={}))


class CivicCoordinationModuleIntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.world = WorldMap(self.root)
        self.addCleanup(self.world.close)

    def discover(self):
        canonical = observation("player.Perigee-Surveyor", sequence=19)
        self.assertEqual(self.world.observe_shared_work(
            ROOM, canonical["self"], canonical), 1)
        self.assertEqual(self.world.shared_work({"REPAIR"})[0]["observer_id"],
                         "player.Perigee-Surveyor")

    def select_agenda(self, player="player.Rivet-Custodian"):
        canonical = observation(player)
        remote = copy.deepcopy(canonical)
        remote["location"] = {"room_id": "room.synthetic-hub", "entities": [], "exits": []}
        remote["affordances"] = []
        manager = AgendaManager()
        # The custodian has no local repair observation. Only Perigee's shared
        # work can supply this target. Strategy below uses a later arrival view.
        manager.refresh(role="custodian", canonical=remote, world_map=self.world,
                        traits={}, current_seq=20, me=player)
        summary = evaluate_strategy(canonical, get_charter("custodian"))
        apply_strategy(manager, summary, canonical)
        manager.set_strategy(summary)
        step = manager.active_step(20)
        self.assertIsInstance(step, AgendaStep)
        self.assertEqual((step.goal_kind, step.target_id, step.target_room),
                         ("REPAIR_INFRA", TARGET, ROOM))
        return manager, step

    def test_perigee_discovery_independently_selects_persistent_custodian_goal(self):
        self.discover()
        manager, original = self.select_agenda()
        mind = self.root / "rivet"
        manager.save(mind)
        restored = AgendaManager.from_disk(mind)
        selected = restored.active_step(20)
        self.assertEqual(selected.step_id, original.step_id)
        self.assertEqual(selected.target_id, TARGET)
        self.assertNotEqual(selected.status, "done", "discovery is not repair")
        self.assertEqual(restored.strategy["current_play"], "INFRASTRUCTURE_REPAIR")

    def test_quiet_founder_strategy_does_not_fabricate_contract(self):
        quiet = observation("player.Helix-Founder", condition=100)
        quiet["affordances"] = []
        manager = AgendaManager()
        manager.refresh(role="founder", canonical=quiet, world_map=self.world,
                        traits={}, current_seq=20, me=quiet["self"])
        summary = evaluate_strategy(quiet, get_charter("founder"))
        apply_strategy(manager, summary, quiet)
        self.assertEqual(summary["current_play"], "OBSERVE")
        self.assertEqual(summary["blocked_reason"], "NO_ACTIONABLE_OBSERVED_NEED")
        self.assertNotIn("POST_CONTRACT", [step.goal_kind for step in manager.steps])
        self.assertEqual(quiet["open_contracts"], [])

    @unittest.skipIf(ActionProposal is None, "module integration needs official noema_client")
    def test_accepted_repair_delta_completes_original_discovered_goal(self):
        self.discover()
        manager, original = self.select_agenda()
        mind = self.root / "rivet"
        memory = Memory(mind)
        self.addCleanup(memory.close)
        journal = OutcomeJournal(mind)
        journal.begin_session()
        proposal = ActionProposal(action="REPAIR", target_id=TARGET)
        journal.note(observation(), proposal, {"goal_id": original.step_id})
        manager.save(mind)
        manager = AgendaManager.from_disk(mind)
        self.assertEqual(journal.reconcile(None, memory, manager)["unknown"], 1)
        self.assertNotEqual(manager.steps[0].status, "done")
        unchanged = receipt(proposal, observation(sequence=21))
        self.assertEqual(journal.reconcile([unchanged], memory, manager)["accepted"], 1)
        self.assertNotEqual(manager.steps[0].status, "done", "acceptance alone is not repair")
        # Each outcome has its own session. Never mutate an already accepted
        # command's canonical observation to turn a no-delta receipt into repair.
        journal.begin_session()
        journal.note(observation(), proposal, {"goal_id": original.step_id})
        improved = receipt(proposal, observation(sequence=21, condition=80))
        self.assertEqual(journal.reconcile([improved], memory, manager)["accepted"], 1)
        completed = next(s for s in manager.steps if s.step_id == original.step_id)
        self.assertEqual(completed.status, "done")
        self.assertEqual(completed.evidence["label"], "OBSERVED")
        self.assertEqual(completed.evidence["basis"], "target_condition_increased")
        evidence = copy.deepcopy(completed.evidence)
        self.assertEqual(journal.reconcile([improved], memory, manager)["duplicate"], 1)
        self.assertEqual(completed.evidence, evidence)
        manager.save(mind)
        self.assertEqual(
            agency_summary(mind, role="custodian")["useful_outcomes"],
            {"status": "OBSERVED", "count": 1, "numerator": 1, "denominator": 2, "source": "canonical_receipts"},
        )

    @unittest.skipIf(ActionProposal is None, "module integration needs official noema_client")
    def test_simultaneous_selected_contenders_return_only_one_repair(self):
        self.discover()
        players = ("player.Rivet-Custodian", "player.Second-Custodian")
        # Both select before either acquires a lease, exercising the final guard.
        managers = [self.select_agenda(player)[0] for player in players]
        barrier = threading.Barrier(2)

        def decide(index):
            # SQLite connections are owned and closed by the thread using them.
            with WorldMap(self.root) as world:
                adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture")
                adapter.world_map = world
                adapter.agenda_manager = managers[index]
                canonical = observation(players[index])
                proposal = ActionProposal(action="REPAIR", target_id=TARGET)
                with patch.object(adapter, "_menu", return_value=[]), \
                        patch.object(adapter, "_plan", return_value=proposal):
                    barrier.wait(timeout=10)
                    returned = adapter.decide({"canonical": canonical})
                self.assertEqual(adapter.recent[-1]["action"], returned.action)
                return returned

        # Redirect once outside the threads, not concurrent global stdout swaps.
        with contextlib.redirect_stdout(io.StringIO()), ThreadPoolExecutor(max_workers=2) as pool:
            returned = list(pool.map(decide, range(2)))
        self.assertEqual(sorted(p.action for p in returned), ["REPAIR", "WAIT"])
        self.assertEqual([p.target_id for p in returned if p.action == "REPAIR"], [TARGET])

    @unittest.skipIf(ActionProposal is None, "module integration needs official noema_client")
    def test_cantor_notice_requires_exact_accepted_receipt_not_generation_or_usefulness(self):
        mind = self.root / "cantor"
        memory = Memory(mind)
        self.addCleanup(memory.close)
        memory.remember("Synthetic relay condition increased to 80.", kind="room",
                        room=ROOM, sequence=21)
        canonical = observation("player.Cantor-Speaker", sequence=22, condition=80)
        text = grounded_notice(memory, world_map=self.world, canonical=canonical)
        self.assertIsNotNone(text)
        manager = AgendaManager(steps=[AgendaStep("HERALD_DIGEST", ROOM,
                                                  created_seq=22, expires_seq=50)])
        journal = OutcomeJournal(mind)
        journal.begin_session()
        proposal = ActionProposal(action="BOARD", arguments={"text": text})
        journal.note(canonical, proposal, {"goal_id": manager.steps[0].step_id})
        facts = lambda: memory.db.execute("SELECT text FROM facts WHERE kind='noticed'").fetchall()
        self.assertEqual(facts(), [])
        self.assertEqual(grounded_notice(memory, world_map=self.world, canonical=canonical), text)
        self.assertEqual(journal.reconcile(None, memory, manager)["unknown"], 1)
        after = observation("player.Cantor-Speaker", sequence=23, condition=80)
        changed = ActionProposal(action="BOARD", arguments={"text": text + " altered"})
        self.assertEqual(journal.reconcile([receipt(changed, after)], memory, manager)["mismatch"], 1)
        self.assertEqual(facts(), [])
        self.assertEqual(journal.reconcile([receipt(proposal, after, settled=False)], memory, manager)["unknown"], 1)
        self.assertEqual(facts(), [])
        accepted = receipt(proposal, after)
        self.assertEqual(journal.reconcile([accepted], memory, manager)["accepted"], 1)
        self.assertEqual(facts(), [(communication_key(text),)])
        self.assertIsNone(grounded_notice(memory, world_map=self.world, canonical=canonical))
        self.assertNotEqual(manager.steps[0].status, "done", "delivery is not usefulness")
        self.assertEqual(journal.reconcile([accepted], memory, manager)["duplicate"], 1)
        self.assertEqual(len(facts()), 1)
        manager.save(mind)
        self.assertEqual(
            agency_summary(mind, role="speaker")["useful_outcomes"],
            {"status": "OBSERVED", "count": 0, "numerator": 0, "denominator": 1, "source": "canonical_receipts"},
        )
