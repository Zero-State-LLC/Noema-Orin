"""Agenda completion is settled consequence evidence, never a proposal."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from noema_orin.agenda import AgendaManager, AgendaStep


def observation(condition=20, *, seq=11, room="room.work", contracts=None):
    return {"sequence": seq, "location": {"room_id": room, "entities": [
        {"entity_id": "infra.1", "condition": condition}]},
        "open_contracts": [] if contracts is None else contracts}


class AgendaOutcomeTests(unittest.TestCase):
    def manager(self, goal="REPAIR_INFRA", target="infra.1", room="room.work"):
        return AgendaManager(steps=[AgendaStep(goal, room, target, created_seq=1, expires_seq=50)])

    def test_legacy_unbound_goal_rejects_known_player_and_world_label_conflicts(self):
        for key in ("self", "world", "world_id", "genesis_id", "genesis_hash"):
            with self.subTest(key=key):
                manager = self.manager()
                manager.mark_progress(canonical={**observation(80), key: "identity.new"}, action="REPAIR",
                                      target_id="infra.1", current_seq=11, outcome={"ok": True},
                                      before={**observation(seq=10), key: "identity.old"})
                self.assertNotEqual(manager.steps[0].status, "done")

    def test_proposal_alone_never_completes(self):
        manager = self.manager()
        manager.mark_progress(canonical=observation(80), action="REPAIR", target_id="infra.1", current_seq=11)
        self.assertNotEqual(manager.steps[0].status, "done")

    def test_repair_requires_exact_success_target_and_condition_increase(self):
        for ok, target, condition in [(False, "infra.1", 80), (1, "infra.1", 80),
                                      (True, None, 80), (True, "other", 80), (True, "infra.1", 20)]:
            with self.subTest(ok=ok, target=target, condition=condition):
                manager = self.manager()
                manager.mark_progress(canonical=observation(condition), action="REPAIR", target_id=target,
                                      current_seq=11, outcome={"ok": ok}, before=observation(seq=10))
                self.assertNotEqual(manager.steps[0].status, "done")
        manager = self.manager()
        manager.mark_progress(canonical=observation(80), action="REPAIR", target_id="infra.1", current_seq=11,
                              outcome={"ok": True}, before=observation(seq=10), evidence_id="receipt.1")
        self.assertEqual(manager.steps[0].status, "done")
        self.assertEqual(manager.steps[0].completed_seq, 11)
        self.assertEqual(manager.steps[0].evidence["evidence_id"], "receipt.1")

    def test_missing_before_and_unknown_goal_fail_closed(self):
        for goal, before in [("REPAIR_INFRA", None), ("UNKNOWN", observation(seq=10))]:
            manager = self.manager(goal)
            manager.mark_progress(canonical=observation(80), action="REPAIR", target_id="infra.1", current_seq=11,
                                  outcome={"ok": True}, before=before)
            self.assertNotEqual(manager.steps[0].status, "done")

    def test_move_does_not_complete_survey(self):
        manager = self.manager("SURVEY_FRONTIER", None, None)
        manager.mark_progress(canonical=observation(room="new"), action="MOVE", target_id="new", current_seq=11,
                              outcome={"ok": True}, before=observation(seq=10))
        self.assertNotEqual(manager.steps[0].status, "done")

    def test_survey_requires_inspect_and_new_target_room_evidence(self):
        manager = self.manager("SURVEY_FRONTIER", None, "new")
        manager.mark_progress(canonical=observation(room="new"), action="INSPECT", target_id="new", current_seq=11,
                              outcome={"ok": True}, before=observation(seq=10))
        self.assertEqual(manager.steps[0].status, "done")

    def test_governance_is_not_contract_and_contract_needs_new_record(self):
        for action, contracts in [("ORG_GOVERNANCE_RULE", [{"contract_id": "c.1"}]),
                                  ("CONTRACT_POST", [])]:
            manager = self.manager("POST_CONTRACT", None)
            manager.mark_progress(canonical=observation(contracts=contracts), action=action, target_id=None,
                                  current_seq=11, outcome={"ok": True}, before=observation(seq=10))
            self.assertNotEqual(manager.steps[0].status, "done")
        manager = self.manager("POST_CONTRACT", None)
        manager.mark_progress(canonical=observation(contracts=[{"contract_id": "c.1"}]), action="CONTRACT_POST",
                              target_id=None, current_seq=11, outcome={"ok": True}, before=observation(seq=10))
        self.assertEqual(manager.steps[0].status, "done")

    def test_refresh_preserves_active_goal_identity_and_expiry(self):
        manager = self.manager("SURVEY_FRONTIER", None, None)
        step = manager.active_step(10)
        identity = step.step_id
        manager.refresh(role="surveyor", canonical=observation(), world_map=None, traits={}, current_seq=11, turn_count=10)
        self.assertIs(manager.steps[0], step)
        self.assertEqual(manager.steps[0].step_id, identity)
        self.assertEqual(manager.steps[0].expires_seq, 50)
        manager.active_step(50)
        self.assertEqual(step.status, "blocked")
        self.assertEqual(step.blocked_reason, "expired")

    def test_outcome_identity_stale_and_cross_world_evidence_fail_closed(self):
        for outcome, before in [({"ok": True, "action": "MOVE"}, observation(seq=10)),
                                ({"ok": True, "target_id": "other"}, observation(seq=10)),
                                ({"ok": True}, observation(seq=11)),
                                ({"ok": True}, {**observation(seq=10), "world_id": "old"})]:
            manager = self.manager()
            manager.mark_progress(canonical={**observation(80), "world_id": "new"}, action="REPAIR",
                                  target_id="infra.1", current_seq=11, outcome=outcome, before=before)
            self.assertNotEqual(manager.steps[0].status, "done")

    def test_refresh_is_bounded_deterministic_and_keeps_terminal_reason(self):
        def refresh(manager, seq):
            manager.refresh(role="surveyor", canonical=observation(seq=seq), world_map=None,
                            traits={}, current_seq=seq, turn_count=seq)
        left, right = self.manager("SURVEY_FRONTIER", None, None), self.manager("SURVEY_FRONTIER", None, None)
        refresh(left, 50)
        refresh(right, 50)
        self.assertEqual([s.to_dict() for s in left.steps], [s.to_dict() for s in right.steps])
        self.assertTrue(any(s.status == "blocked" and s.blocked_reason == "expired" for s in left.steps))
        for seq in range(51, 300):
            refresh(left, seq)
            self.assertLessEqual(len(left.steps), 5)
        self.assertEqual(len({s.step_id for s in left.steps}), len(left.steps))

    def test_old_persisted_step_defaults_are_compatible(self):
        step = AgendaStep.from_dict({"goal_kind": "REPAIR_INFRA", "target_id": "infra.1"})
        self.assertIsNotNone(step)
        self.assertEqual(step.status, "pending")
        self.assertTrue(step.step_id)
        self.assertEqual(step.evidence, {})

    def test_other_supported_goals_need_their_specific_canonical_delta(self):
        cases = [
            ("CRAFT_FOR_FLEET", "CRAFT", "workshop.1", {"inventory": []},
             {"inventory": [{"item_id": "item.1", "archetype": "arc_welder"}]}),
            ("RESTOCK_STALL", "TRADE", "stall.1", {"shop_listings": []},
             {"shop_listings": [{"listing_id": "listing.1", "stall_id": "stall.1", "fills_remaining": 2}]}),
            ("INSPECT_SCAR", "RECONSTRUCT", "scar.1",
             {"scars": [{"scar_id": "scar.1", "reconstruction_confidence": 0.1}]},
             {"scars": [{"scar_id": "scar.1", "reconstruction_confidence": 0.5}]}),
        ]
        for goal, action, target, old, new in cases:
            with self.subTest(goal=goal):
                manager = self.manager(goal, target)
                manager.mark_progress(canonical={**observation(), **old}, action=action, target_id=target,
                                      current_seq=11, outcome={"ok": True}, before={**observation(seq=10), **old})
                self.assertNotEqual(manager.steps[0].status, "done")
                manager.mark_progress(canonical={**observation(seq=12), **new}, action=action, target_id=target,
                                      current_seq=12, outcome={"ok": True}, before={**observation(seq=11), **old})
                self.assertEqual(manager.steps[0].status, "done")

    def test_unavailable_goal_evidence_is_explicitly_unknown_not_done(self):
        for goal, action in [("SUPPLY_PEER", "SUPPLY"), ("HERALD_DIGEST", "BOARD")]:
            manager = self.manager(goal)
            manager.mark_progress(canonical=observation(), action=action, target_id="infra.1", current_seq=11,
                                  outcome={"ok": True}, before=observation(seq=10))
            self.assertNotEqual(manager.steps[0].status, "done")
            self.assertEqual(manager.steps[0].evidence["label"], "NOT_COMPUTABLE")

    def test_expired_step_cannot_complete_and_receipt_cannot_complete_two_steps(self):
        manager = self.manager()
        step = manager.steps[0]
        manager.mark_progress(canonical=observation(80, seq=50), action="REPAIR", target_id="infra.1",
                              current_seq=50, outcome={"ok": True}, before=observation(seq=49))
        self.assertEqual(step.status, "blocked")
        self.assertEqual(step.blocked_reason, "expired")
        manager = self.manager()
        manager.steps.append(AgendaStep("REPAIR_INFRA", "room.work", "infra.1", created_seq=1, expires_seq=50))
        for _ in range(2):
            manager.mark_progress(canonical=observation(80), action="REPAIR", target_id="infra.1", current_seq=11,
                                  outcome={"ok": True}, before=observation(seq=10), evidence_id="receipt.1")
        self.assertEqual(sum(s.status == "done" for s in manager.steps), 1)

    def test_missing_canonical_collections_are_not_empty_baselines(self):
        for goal, action, extra in [
            ("CRAFT_FOR_FLEET", "CRAFT", {"inventory": [{"item_id": "item.1"}]}),
            ("POST_CONTRACT", "CONTRACT_POST", {"open_contracts": [{"contract_id": "c.1"}]}),
        ]:
            manager = self.manager(goal, None)
            before = {"sequence": 10, "location": {"room_id": "room.work"}}
            manager.mark_progress(canonical={**observation(), **extra}, action=action, target_id=None,
                                  current_seq=11, outcome={"ok": True}, before=before)
            self.assertNotEqual(manager.steps[0].status, "done")

    def test_refresh_cadence_survives_restart_and_handles_session_counter_reset(self):
        manager = self.manager("SURVEY_FRONTIER", None, None)
        manager.refresh(role="surveyor", canonical=observation(), world_map=None, traits={},
                        current_seq=11, turn_count=100)
        with tempfile.TemporaryDirectory() as root:
            manager.save(Path(root))
            loaded = AgendaManager.from_disk(Path(root))
        self.assertEqual(loaded.last_refresh_turn, 100)
        self.assertFalse(loaded.needs_refresh(101, 12))
        self.assertFalse(loaded.needs_refresh(0, 12))
        self.assertTrue(loaded.needs_refresh(10, 13))

    def test_corrupt_persisted_step_does_not_crash_restart(self):
        self.assertIsNone(AgendaStep.from_dict({"goal_kind": "REPAIR_INFRA", "created_seq": "broken"}))
        self.assertIsNone(AgendaStep.from_dict({"goal_kind": "REPAIR_INFRA", "priority": float("nan")}))

    def test_malformed_canonical_collections_fail_closed(self):
        manager = self.manager("CRAFT_FOR_FLEET", None)
        manager.mark_progress(canonical={**observation(), "inventory": [{"item_id": "item.1"}]},
                              action="CRAFT", target_id=None, current_seq=11, outcome={"ok": True},
                              before={**observation(seq=10), "inventory": [None]})
        self.assertNotEqual(manager.steps[0].status, "done")

    def test_original_step_id_never_completes_active_replacement(self):
        manager = self.manager()
        original = manager.steps[0]
        replacement = AgendaStep("REPAIR_INFRA", "room.work", "infra.1", created_seq=2, expires_seq=50)
        manager.steps = [replacement, original]
        manager.mark_progress(canonical=observation(80), action="REPAIR", target_id="infra.1", current_seq=11,
                              outcome={"ok": True}, before=observation(seq=10), step_id=original.step_id)
        self.assertEqual(original.status, "done")
        self.assertNotEqual(replacement.status, "done")
        manager.mark_progress(canonical=observation(80, seq=12), action="REPAIR", target_id="infra.1", current_seq=12,
                              outcome={"ok": True}, before=observation(seq=11), step_id="not-retained")
        self.assertNotEqual(replacement.status, "done")

    def test_original_pre_expiry_settlement_can_arrive_after_planner_expired_it(self):
        manager = self.manager()
        original = manager.steps[0]
        manager.active_step(50)
        self.assertEqual(original.blocked_reason, "expired")
        manager.mark_progress(canonical=observation(80), action="REPAIR", target_id="infra.1", current_seq=11,
                              outcome={"ok": True}, before=observation(seq=10), step_id=original.step_id)
        self.assertEqual(original.status, "done")
        self.assertEqual(original.completed_seq, 11)

    def test_scope_binding_requires_current_evidence_and_survives_restart(self):
        manager = AgendaManager()
        canonical = {**observation(), "world_id": "world.1", "genesis_id": "genesis.1"}
        self.assertTrue(manager.bind(canonical))
        manager.refresh(role="surveyor", canonical=canonical, world_map=None, traits={}, current_seq=11)
        original_id = manager.steps[0].step_id
        manager.set_strategy({"role": "surveyor", "current_play": "OBSERVE", "event_fingerprint": "event.1"})
        with tempfile.TemporaryDirectory() as root:
            manager.save(Path(root))
            loaded = AgendaManager.from_disk(Path(root))
        self.assertEqual(loaded.binding, {"world_id": "world.1", "genesis_id": "genesis.1"})
        self.assertIsNone(loaded.active_step(12))
        self.assertTrue(loaded.bind(canonical))
        self.assertEqual(loaded.active_step(12).step_id, original_id)
        self.assertEqual(loaded.strategy["event_fingerprint"], "event.1")
        self.assertTrue(loaded.bind({**canonical, "genesis_id": "genesis.2"}))
        self.assertNotEqual(loaded.steps[0].status, "done")
        self.assertEqual(loaded.steps[0].blocked_reason, "world_changed")
        self.assertIsNone(loaded.active_step(12))
        self.assertEqual(loaded.strategy, {})
        loaded.refresh(role="surveyor", canonical={**canonical, "genesis_id": "genesis.2"},
                       world_map=None, traits={}, current_seq=11)
        self.assertNotEqual(loaded.active_step(12).step_id, original_id)

    def test_unconfigured_legacy_agenda_remains_usable_without_genesis(self):
        manager = AgendaManager()
        canonical = {**observation(), "world_id": "world.sdk"}
        self.assertEqual(manager.binding, {})
        manager.refresh(role="surveyor", canonical=canonical, world_map=None, traits={}, current_seq=11)
        self.assertIsNotNone(manager.active_step(12))
        with tempfile.TemporaryDirectory() as root:
            manager.save(Path(root))
            restored = AgendaManager.from_disk(Path(root))
        self.assertEqual(restored.binding, {})
        self.assertIsNotNone(restored.active_step(12))

    def test_missing_scope_cannot_adopt_legacy_goals_or_generate_fresh_ones(self):
        manager = self.manager()
        self.assertFalse(manager.bind({**observation(), "world_id": "world.1"}))
        self.assertEqual(manager.steps[0].blocked_reason, "identity_unverified")
        manager.refresh(role="surveyor", canonical=observation(), world_map=None, traits={}, current_seq=11)
        self.assertIsNone(manager.active_step(12))
        self.assertFalse(manager.bind({**observation(), "world_id": "world.1", "genesis_id": []}))

    def test_bound_completion_requires_both_observations_in_same_bound_scope(self):
        manager = AgendaManager()
        canonical = {**observation(), "world_id": "world.1", "genesis_id": "genesis.1"}
        manager.bind(canonical)
        step = AgendaStep("REPAIR_INFRA", "room.work", "infra.1", created_seq=1, expires_seq=50)
        manager.steps = [step]
        manager.mark_progress(canonical={**canonical, **observation(80)}, action="REPAIR", target_id="infra.1",
                              current_seq=11, outcome={"ok": True}, before=observation(seq=10), step_id=step.step_id)
        self.assertNotEqual(step.status, "done")
        manager.mark_progress(canonical={**canonical, **observation(80, seq=12)}, action="REPAIR", target_id="infra.1",
                              current_seq=12, outcome={"ok": True},
                              before={**canonical, **observation(seq=11)}, step_id=step.step_id)
        self.assertEqual(step.status, "done")

    def test_strategy_summary_is_bounded_whitelisted_and_persistent(self):
        manager = AgendaManager()
        summary = {"role": "custodian", "current_play": "INFRASTRUCTURE_REPAIR",
                   "evidence_status": "OBSERVED", "event_fingerprint": "event.1",
                   "active_objectives": [{"key": "serviceability", "status": "OBSERVED", "raw": "private"}] * 100,
                   "needs": {"infrastructure_repair": ["infra.1"] * 100},
                   "priorities": [{"need": "infrastructure_repair", "priority": 80}] * 100,
                   "private_prompt": "never persisted"}
        manager.set_strategy(summary)
        summary["current_play"] = "mutated"
        self.assertEqual(manager.strategy["current_play"], "INFRASTRUCTURE_REPAIR")
        with tempfile.TemporaryDirectory() as root:
            manager.save(Path(root))
            loaded = AgendaManager.from_disk(Path(root))
        self.assertEqual(loaded.strategy, manager.strategy)
        self.assertNotIn("private_prompt", loaded.strategy)
        self.assertLessEqual(len(loaded.strategy["active_objectives"]), 6)
        self.assertLessEqual(len(loaded.strategy["needs"]["infrastructure_repair"]), 6)
        self.assertNotIn("raw", loaded.strategy["active_objectives"][0])

    def test_evidence_and_identity_survive_restart_and_are_bounded(self):
        manager = self.manager()
        manager.mark_progress(canonical=observation(80), action="REPAIR", target_id="infra.1", current_seq=11,
                              outcome={"ok": True, "private": "not persisted"}, before=observation(seq=10),
                              evidence_id="x" * 1000)
        with tempfile.TemporaryDirectory() as root:
            manager.save(Path(root))
            loaded = AgendaManager.from_disk(Path(root))
        self.assertEqual(loaded.steps[0].step_id, manager.steps[0].step_id)
        self.assertEqual(loaded.steps[0].status, "done")
        self.assertLessEqual(len(loaded.steps[0].evidence["evidence_id"]), 160)
        self.assertNotIn("private", loaded.steps[0].evidence)


if __name__ == "__main__":
    unittest.main()
