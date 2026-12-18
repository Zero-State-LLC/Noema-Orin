"""The repair cost and the free hold are different observations."""
from copy import deepcopy
import unittest

from noema_orin.agenda import AgendaManager
from noema_orin.institutional import propose_projects
from noema_orin.project_planner import install_projects, project_goal, proposal_matches_goal

TARGET = "entity.relay"
OBSERVATION = {
    "sequence": 22, "self": "player.fixture", "world_id": "fixture.world", "genesis_id": "fixture.genesis",
    "resources": {"energy": 5, "compute": 4, "storage": 16},
    "location": {"room_id": "room.workshop", "entities": [
        {"entity_id": TARGET, "entity_type": "INFRASTRUCTURE", "condition": 70}
    ]},
}
QUOTE = {"action": "REPAIR", "target_id": TARGET, "raw": {
    "action": "REPAIR", "verb": "COMMIT", "operation": "REPAIR", "target_id": TARGET,
    "available": True, "requires": {"energy": 3, "compute": 2},
}}


def project(options, observation=OBSERVATION):
    return propose_projects(observation, "custodian", options=options)[0]


class WorkshopRepairFeasibilityTests(unittest.TestCase):
    def test_available_personal_workshop_quote_runs_with_empty_hold(self):
        current = project([QUOTE])
        self.assertIsNone(current["blocked_reason"])
        agenda = AgendaManager()
        install_projects(agenda, [current], OBSERVATION["sequence"])
        self.assertEqual(project_goal(agenda, OBSERVATION["sequence"], OBSERVATION["resources"]).target_id, TARGET)
        self.assertEqual(current["goals"][0]["resource_requirements"], {"energy": 3, "compute": 2})

    def test_uncertain_or_material_charging_offer_stays_blocked(self):
        for patch in (
            {"requires": None}, {"requires": {"energy": 3}}, {"requires": {"energy": True, "compute": 2}},
            {"requires": {"energy": 3, "compute": 2, "storage": 1}},
            {"requires": {"energy": 3, "compute": 2, "storage": 0}},
            {"requires": {"energy": 99, "compute": 2}}, {"available": None}, {"available": False},
            {"action": None}, {"operation": "RESTORE"}, {"verb": "REPAIR"}, {"target_id": "entity.other"},
            {"acting_for": "org.fixture"}, {"office_id": "office.fixture"}, {"extent": "overhaul"},
            {"item_id": "item.fixture"}, {"emergency_scope_id": "scope.fixture"},
        ):
            with self.subTest(patch=patch):
                offer = {**QUOTE, "raw": {**QUOTE["raw"], **patch}}
                self.assertIsNotNone(project([offer])["blocked_reason"])
        unavailable = {**QUOTE, "available": False}
        self.assertIsNotNone(project([unavailable])["blocked_reason"])

    def test_incomplete_observation_and_competing_offer_stay_blocked(self):
        for missing in ("storage", "compute"):
            observation = deepcopy(OBSERVATION)
            observation["resources"].pop(missing)
            self.assertIsNotNone(project([QUOTE], observation)["blocked_reason"])
        for action in ("RESTORE", "REMEDIATE", "REPAIR"):
            with self.subTest(action=action):
                competitor = {**QUOTE, "action": action}
                self.assertIsNotNone(project([QUOTE, competitor])["blocked_reason"])
        self.assertIsNotNone(project([QUOTE] + [{}] * 128 + [QUOTE])["blocked_reason"])

    def test_dispatch_must_still_match_the_plain_quote_and_current_budgets(self):
        agenda = AgendaManager()
        install_projects(agenda, [project([QUOTE])], 22)
        resources = OBSERVATION["resources"]
        goal = project_goal(agenda, 22, resources)
        self.assertIsNotNone(goal)
        plain = {"action": "REPAIR", "target_id": TARGET, "arguments": {"operation": "REPAIR"}}
        self.assertTrue(proposal_matches_goal(goal, plain, [QUOTE], observed_budgets=resources))
        sdk_form = {**plain, "arguments": {"operation": "REPAIR", "kind": "primary"}}
        self.assertTrue(proposal_matches_goal(goal, sdk_form, [QUOTE], observed_budgets=resources))
        for proposal in (
            {**plain, "action": "RESTORE"}, {**plain, "action": "REMEDIATE"},
            {**plain, "target_id": "entity.other"}, {**plain, "arguments": {}},
            {**plain, "arguments": {"operation": "REPAIR", "acting_for": "org.fixture"}},
            {**plain, "arguments": {"operation": "REPAIR", "extent": "overhaul"}},
        ):
            with self.subTest(proposal=proposal):
                self.assertFalse(proposal_matches_goal(goal, proposal, [QUOTE], observed_budgets=resources))
        self.assertFalse(proposal_matches_goal(goal, plain, [QUOTE], observed_budgets={**resources, "energy": 2}))
        self.assertFalse(proposal_matches_goal(goal, plain, [QUOTE], observed_budgets={}))
        self.assertFalse(proposal_matches_goal(goal, plain, [], observed_budgets=resources))
        charging = {**QUOTE, "raw": {**QUOTE["raw"], "requires": {"energy": 3, "compute": 2, "storage": 1}}}
        self.assertFalse(proposal_matches_goal(goal, plain, [charging], observed_budgets=resources))
