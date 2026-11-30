"""Public deterministic strategy and opt-in steward acceptance fixtures."""
import copy
import importlib.util
import json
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
        a = evaluate_strategy(snapshot(True), get_charter("founder"), {"care": -1e20})
        b = evaluate_strategy(snapshot(True), get_charter("founder"), {"care": 1e20})
        self.assertEqual(a["needs"], b["needs"])
        self.assertTrue(all(0 <= p["priority"] <= 100 for p in b["priorities"]))
        self.assertLessEqual(abs(a["priorities"][0]["priority"] - b["priorities"][0]["priority"]), 10)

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
