"""Public deterministic strategy and opt-in steward acceptance fixtures."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from noema_orin.charters import get_charter
from noema_orin.strategy import StrategyEvaluator, evaluate_strategy
from noema_orin.playbooks.common import PlaybookContext
from noema_orin.playbooks.steward import run_steward_playbook


def snapshot(damaged=False):
    return {"self": "p.1", "sequence": 4, "resources": {"energy": 8, "storage": 8},
            "organizations": [{"org_id": "org.1", "my_role": "founder", "offices": []}],
            "location": {"room_id": "room.1", "entities": ([{"entity_id": "infra.1", "entity_type": "INFRASTRUCTURE", "condition": 20}] if damaged else [])}}


def context(canonical, options=(), allowed=()):
    ad = SimpleNamespace(allowed=set(allowed), verbs=set(allowed), default_args={}, memory=None,
                         world_map=None, dwell=0, _social_outreach_ready=lambda: False)
    return PlaybookContext(ad, canonical, list(options), "founder", "room.1", 4, {}, {})


class StrategyTests(unittest.TestCase):
    def test_need_and_no_need(self):
        charter = get_charter("founder")
        self.assertIn("infrastructure_repair", evaluate_strategy(snapshot(True), charter)["needs"])
        self.assertEqual(evaluate_strategy(snapshot(), charter)["current_play"], "OBSERVE")

    def test_unchanged_state_and_restart_are_deterministic(self):
        state = snapshot(True)
        before = copy.deepcopy(state)
        first = StrategyEvaluator().evaluate("founder", state, SimpleNamespace(extra={}))
        state["sequence"] += 1
        second = StrategyEvaluator().evaluate("founder", json.loads(json.dumps(state)), SimpleNamespace(extra={}))
        self.assertEqual(first, second)
        self.assertEqual(before["location"], state["location"])

    def test_traits_only_bounded_priority_no_authority(self):
        a = evaluate_strategy(snapshot(True), get_charter("founder"), {"caution": -1e20})
        b = evaluate_strategy(snapshot(True), get_charter("founder"), {"caution": 1e20})
        self.assertEqual(a["needs"], b["needs"])
        self.assertTrue(all(0 <= p["priority"] <= 100 for p in b["priorities"]))
        self.assertNotEqual(a["priorities"], b["priorities"])
        self.assertLessEqual(abs(a["priorities"][0]["priority"] - b["priorities"][0]["priority"]), 10)

    def test_roles_rank_their_observed_mission_needs(self):
        state = snapshot(True)
        state["scars"] = [{"scar_id": "scar.1"}]
        state["location"]["exits"] = []
        self.assertEqual(evaluate_strategy(state, get_charter("custodian"))["priorities"][0]["need"], "infrastructure_repair")
        self.assertEqual(evaluate_strategy(state, get_charter("archivist"))["priorities"][0]["need"], "evidence_review")
        self.assertEqual(evaluate_strategy(state, get_charter("surveyor"))["priorities"][0]["need"], "route_observation")

    def test_storage_is_free_capacity_not_material_amount(self):
        state = snapshot()
        state["resources"]["storage"] = 16
        self.assertIn("storage", evaluate_strategy(state, get_charter("quartermaster"))["needs"]["resource_recovery"])
        state["resources"]["storage"] = 0
        summary = evaluate_strategy(state, get_charter("quartermaster"))
        self.assertNotIn("resource_recovery", summary["needs"])
        self.assertIn("capacity_relief", summary["needs"])

    def test_apply_strategy_reorders_existing_goals_without_resetting_identity(self):
        from noema_orin.agenda import AgendaManager, AgendaStep
        from noema_orin.strategy import apply_strategy
        repair = AgendaStep("REPAIR_INFRA", target_id="infra.1", priority=.1, created_seq=1, expires_seq=40)
        craft = AgendaStep("CRAFT_FOR_FLEET", priority=.9)
        mgr = AgendaManager(steps=[craft, repair])
        summary = evaluate_strategy(snapshot(True), get_charter("custodian"), {"caution": 1})
        apply_strategy(mgr, summary, snapshot(True))
        self.assertIs(mgr.steps[0], repair)
        self.assertEqual(repair.created_seq, 1)
        before = [s.to_dict() for s in mgr.steps]
        apply_strategy(mgr, summary, snapshot(True))
        self.assertEqual(before, [s.to_dict() for s in mgr.steps])
        with tempfile.TemporaryDirectory() as directory:
            mgr.save(Path(directory))
            restored = AgendaManager.from_disk(Path(directory))
            apply_strategy(restored, summary, snapshot(True))
            self.assertEqual(before, [s.to_dict() for s in restored.steps])
        mgr.steps = [AgendaStep("POST_CONTRACT")]
        apply_strategy(mgr, evaluate_strategy(snapshot(), get_charter("founder")), snapshot())
        self.assertEqual(mgr.steps, [])

    @unittest.skipUnless(importlib.util.find_spec("noema_client"), "needs noema-client")
    def test_bootstrap_uses_existing_org_create_proposal_not_welcome(self):
        state = snapshot()
        state["organizations"] = []
        ctx = context(state, [{"action": "ORG_CREATE"}], ["ORG_CREATE"])
        ctx.adapter.default_args = {"ORG_CREATE": {"name": "Reach Compact"}}
        ctx.adapter._welcome = lambda *_: self.fail("welcome does not create organizations")
        result = run_steward_playbook(ctx)
        self.assertEqual(result.proposal.action, "ORG_CREATE")
        self.assertEqual(result.proposal.arguments["name"], "Reach Compact")

    def test_all_six_roles_and_unknown_evidence(self):
        for role in ("founder", "quartermaster", "custodian", "archivist", "speaker", "surveyor"):
            summary = evaluate_strategy({}, get_charter(role))
            self.assertEqual(summary["evidence_status"], "NOT_COMPUTABLE")
            self.assertTrue(summary["active_objectives"])
            self.assertTrue(all(o["status"] == "NOT_COMPUTABLE" for o in summary["active_objectives"]))
            self.assertLess(len(json.dumps(summary)), 4096)

    @unittest.skipUnless(importlib.util.find_spec("noema_client"), "needs noema-client")
    def test_quiet_steward_never_calls_founder_generic_contract(self):
        with patch("noema_orin.shop_planner.plan_civic_contract", side_effect=AssertionError("generic contract")):
            result = run_steward_playbook(context(snapshot(), [{"action": "CONTRACT_POST"}], ["CONTRACT_POST"]))
        self.assertEqual(result.proposal.action, "WAIT")

    @unittest.skipUnless(importlib.util.find_spec("noema_client"), "needs noema-client")
    def test_repair_needs_observed_damage_and_allowed_option(self):
        option = {"action": "REPAIR", "target_id": "infra.1"}
        self.assertEqual(run_steward_playbook(context(snapshot(True), [option], ["REPAIR"])).proposal.action, "REPAIR")
        self.assertEqual(run_steward_playbook(context(snapshot(), [option], ["REPAIR"])).proposal.action, "WAIT")
        self.assertEqual(run_steward_playbook(context(snapshot(True), [option], [])).proposal.action, "WAIT")
        empty = snapshot(True)
        empty["resources"]["storage"] = 16
        self.assertEqual(run_steward_playbook(context(empty, [option], ["REPAIR"])).proposal.action, "WAIT")

    @unittest.skipUnless(importlib.util.find_spec("noema_client"), "needs noema-client")
    def test_commission_only_observed_need_and_no_duplicate_open_contract(self):
        state = snapshot(True)
        state["resources"]["compute"] = 2
        state["organizations"][0]["treasury"] = {"storage": 10}
        option = {"action": "CONTRACT_POST", "target_id": "org.1"}
        result = run_steward_playbook(context(state, [option], ["CONTRACT_POST"]))
        self.assertEqual(result.proposal.arguments["contract_kind"], "REPAIR_TARGET")
        self.assertEqual(result.proposal.arguments["entity_id"], "infra.1")
        state["open_contracts"] = [{"org_id": "org.1", "kind": "REPAIR_TARGET"}]
        self.assertEqual(run_steward_playbook(context(state, [option], ["CONTRACT_POST"])).proposal.action, "WAIT")

    @unittest.skipUnless(importlib.util.find_spec("noema_client"), "needs noema-client")
    def test_office_review_does_not_appoint_and_resource_recovery_is_need_gated(self):
        state = snapshot()
        state["organizations"][0]["offices"] = [{"office_id": "office.1", "status": "VACANT"}]
        options = [{"action": "INSPECT", "target_id": "office.1"}, {"action": "ORG_APPOINT", "target_id": "office.1"}]
        result = run_steward_playbook(context(state, options, ["INSPECT", "ORG_APPOINT"]))
        self.assertEqual(result.state, "STEWARD_OFFICE_REVIEW")
        self.assertEqual(result.proposal.action, "INSPECT")
        state["resources"]["energy"] = 0
        result = run_steward_playbook(context(state, [{"action": "RECHARGE", "target_id": "source.1"}], ["RECHARGE"]))
        self.assertEqual(result.state, "STEWARD_RESOURCE_RECOVERY")
        unrelated = run_steward_playbook(context(state, [{"action": "HARVEST", "target_id": "source.1"}], ["HARVEST"]))
        self.assertEqual(unrelated.proposal.action, "WAIT")

    @unittest.skipUnless(importlib.util.find_spec("noema_client"), "needs noema-client")
    def test_unsafe_verbs_and_unobserved_targets_are_never_selected(self):
        options = [{"action": "ORG_APPOINT", "target_id": "org.1"}, {"action": "REPAIR", "target_id": "invented"}]
        self.assertEqual(run_steward_playbook(context(snapshot(True), options, ["ORG_APPOINT", "REPAIR"])).proposal.action, "WAIT")
