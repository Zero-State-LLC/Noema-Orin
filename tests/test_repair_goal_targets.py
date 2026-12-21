"""An entity goal's observed target must be one its verbs are offered for (D-177).

D-175 pinned the target slots to grounded world IDs but left the validator accepting any observed world ID for
`REPAIR_INFRA`: players, orgs, offices, listings, contracts and exits included. A step completes only on an offered
action with one of its goal's verbs and the step's own target, so such a goal could never complete. Counts on the
Orin (2026-12-18) found the custodian's slot at 9 to 101 IDs, of which 0 to 2 were offered REPAIR, RESTORE or
REMEDIATE, the verbs `refresh()` and `propose_projects` bind the goal through.

Now an observed entity target must be the target of an offered affordance with one of `TARGET_VERBS[goal]`. A target
named only in a cited fact is unchanged, since the observation cannot say what it is. Boundary cases record the offered
targets, so a replay gives the live verdict; a case captured before D-177 has none, and keeps the old rule.
"""
from __future__ import annotations

import json
import unittest
import unittest.mock

from noema_orin.agenda import GOAL_COMPLETION_VERBS, AgendaManager
from noema_orin.goal_planner import (
    GOAL_TARGETS, PROMPT_VERSION, TARGET_FAILURES, TARGET_VERBS, boundary_case, catalog, offered_targets,
    planner_prompt, target_candidates, target_failure, validate, validate_case,
)
from noema_orin.goal_replay import evaluate_goal_replay
from noema_orin.grounded_speech import Fact

SEQ = 1000
OBS = f"o{SEQ}"
ROOM = "room.civic-exchange"
CANONICAL = {
    "self": "player.Rivet-Custodian", "sequence": SEQ, "cycle": 24665,
    "location": {"room_id": ROOM, "exits": [{"direction": "down", "to_room_id": "room.archive"}],
                 "entities": [{"entity_id": "infra.relay-3", "entity_type": "INFRASTRUCTURE", "condition": 60},
                              {"entity_id": "infra.beacon-1", "entity_type": "INFRASTRUCTURE", "condition": 100},
                              {"entity_id": "player.Bram-Quartermaster"}]},
    "resources": {"energy": 3, "attention": 8, "storage": 16},
    "affordances": [
        {"action": "REPAIR", "available": False, "target_id": "infra.relay-3"},
        {"action": "REPAIR", "available": True, "target_id": "infra.relay-3", "extent": "overhaul"},
        {"action": "REMEDIATE", "available": True, "target_id": "scar.fault-2"},
        {"action": "INSPECT", "available": True, "target_id": "infra.beacon-1"},
        {"action": "SUPPLY", "available": True, "target_id": "player.Bram-Quartermaster"},
        {"action": "CONTRACT_FULFILL", "available": True, "target_id": "contract.c-7"},
    ],
}
FACT = Fact("f1", "Seen: room.depot holds infra.valve-9 and infra.beacon-1.", SEQ - 5)


def _raw(target, goal="REPAIR_INFRA", cites=(OBS,), step="EQUIPMENT_UPKEEP"):
    return {"goal_id": goal, "target": target, "steps": [step], "cites": list(cites), "reason_code": "role_work"}


def _live(raw, canonical=CANONICAL):
    return validate(raw, role="custodian", facts=[FACT], current_seq=SEQ, canonical=canonical)[1]


class _Adapter:
    """What `boundary_case` reads: no memory facts beyond FACT, no journal, no world map."""

    memory = None
    outcome_journal = None
    transition_log = None
    world_map = None


def _case(canonical=CANONICAL):
    with unittest.mock.patch("noema_orin.grounded_speech.eligible_facts", return_value=[FACT]):
        case = boundary_case(_Adapter(), canonical, AgendaManager(), role="custodian", seq=SEQ)
    return json.loads(json.dumps(case))  # as it is read back from the log


class TargetVerbTests(unittest.TestCase):
    def test_each_entity_goal_has_verbs_that_complete_it(self):
        entity_goals = {g for g, kind in GOAL_TARGETS.items() if kind == "entity"}
        self.assertEqual(set(TARGET_VERBS), entity_goals)
        for goal, verbs in TARGET_VERBS.items():
            self.assertTrue(verbs and verbs <= GOAL_COMPLETION_VERBS[goal], goal)

    def test_repair_binds_as_refresh_and_projects_do_never_a_contract(self):
        self.assertEqual(TARGET_VERBS["REPAIR_INFRA"], frozenset({"REPAIR", "RESTORE", "REMEDIATE"}))

    def test_offered_targets_are_read_from_the_affordances_whatever_their_availability(self):
        self.assertEqual(offered_targets(CANONICAL, ["REPAIR_INFRA"]),
                         {"REPAIR_INFRA": ["infra.relay-3", "scar.fault-2"]})
        self.assertEqual(offered_targets(CANONICAL, []), {})

    def test_an_observation_without_affordances_says_nothing(self):
        self.assertIsNone(offered_targets({k: v for k, v in CANONICAL.items() if k != "affordances"},
                                          ["REPAIR_INFRA"]))
        self.assertEqual(offered_targets({**CANONICAL, "affordances": []}, ["REPAIR_INFRA"]), {"REPAIR_INFRA": []})


class LiveValidatorTests(unittest.TestCase):
    def test_an_offered_target_is_valid(self):
        self.assertIsNone(_live(_raw({"id": "infra.relay-3"})))
        self.assertIsNone(_live(_raw({"id": "scar.fault-2"})))

    def test_an_observed_target_its_verbs_are_not_offered_for_is_rejected(self):
        for target in ("player.Bram-Quartermaster", "contract.c-7", "infra.beacon-1", "room.archive", ROOM):
            self.assertEqual(_live(_raw({"id": target})), "unknown_target", target)

    def test_a_target_named_only_in_a_cited_fact_is_unchanged(self):
        self.assertIsNone(_live(_raw({"id": "infra.valve-9", "room": "room.depot"}, cites=["f1"])))

    def test_a_fact_cannot_ground_a_target_the_observation_shows_is_not_workable(self):
        self.assertEqual(_live(_raw({"id": "infra.beacon-1", "room": "room.depot"}, cites=["f1", OBS])),
                         "unknown_target")

    def test_without_affordances_the_old_rule_holds(self):
        bare = {k: v for k, v in CANONICAL.items() if k != "affordances"}
        self.assertIsNone(_live(_raw({"id": "player.Bram-Quartermaster"}), canonical=bare))

    def test_a_goal_with_no_target_is_untouched(self):
        self.assertIsNone(_live(_raw({}, goal="CRAFT_FOR_FLEET", step="GATHER_SUPPLY")))


class CaseTests(unittest.TestCase):
    def test_the_case_records_what_each_entity_goal_is_offered(self):
        obs = _case()["observation"]
        self.assertEqual(obs["goal_targets"], {"REPAIR_INFRA": ["infra.relay-3", "scar.fault-2"]})

    def test_a_role_without_entity_goals_records_an_empty_map(self):
        with unittest.mock.patch("noema_orin.grounded_speech.eligible_facts", return_value=[]):
            case = boundary_case(_Adapter(), CANONICAL, AgendaManager(), role="archivist", seq=SEQ)
        self.assertEqual(case["observation"]["goal_targets"], {})

    def test_replayed_verdicts_equal_the_live_validator(self):
        case = _case()
        for target, cites in ((({"id": "infra.relay-3"}), [OBS]), ({"id": "scar.fault-2"}, [OBS]),
                              ({"id": "player.Bram-Quartermaster"}, [OBS]), ({"id": "contract.c-7"}, [OBS]),
                              ({"id": "infra.beacon-1"}, [OBS]), ({"id": "room.archive"}, [OBS]),
                              ({"id": "infra.valve-9", "room": "room.depot"}, ["f1"]),
                              ({"id": "infra.beacon-1", "room": "room.depot"}, ["f1", OBS])):
            raw = _raw(target, cites=cites)
            self.assertEqual(validate_case(raw, case)[1], _live(raw), target)

    def test_a_case_captured_before_d177_keeps_the_old_rule(self):
        case = _case()
        del case["observation"]["goal_targets"]
        self.assertIsNone(validate_case(_raw({"id": "player.Bram-Quartermaster"}), case)[1])


class PromptTests(unittest.TestCase):
    def _schema(self, case):
        return planner_prompt(case)[2]["json_schema"]["schema"]["properties"]

    def test_the_entity_slot_holds_offered_targets_and_targets_named_only_in_facts(self):
        ids, rooms = target_candidates(_case())
        self.assertEqual(ids, ["infra.relay-3", "infra.valve-9", "scar.fault-2"])
        self.assertIn("room.depot", rooms)
        self.assertEqual(self._schema(_case())["target"]["properties"]["id"]["enum"], ids)

    def test_with_nothing_to_target_the_entity_goal_leaves_the_menu(self):
        bare = {**CANONICAL, "affordances": [a for a in CANONICAL["affordances"]
                                             if a["action"] not in ("REPAIR", "REMEDIATE")]}
        with unittest.mock.patch("noema_orin.grounded_speech.eligible_facts", return_value=[]):
            case = json.loads(json.dumps(boundary_case(_Adapter(), bare, AgendaManager(), role="custodian", seq=SEQ)))
        props = self._schema(case)
        self.assertNotIn("id", props["target"]["properties"])
        self.assertEqual(props["goal_id"]["enum"], ["CRAFT_FOR_FLEET"])

    def test_a_case_captured_before_d177_keeps_the_version_2_target_slots(self):
        case = _case()
        del case["observation"]["goal_targets"]
        props = self._schema(case)
        self.assertEqual(props["goal_id"]["enum"], list(catalog("custodian")))
        self.assertIn("player.Bram-Quartermaster", props["target"]["properties"]["id"]["enum"])
        self.assertIn("contract.c-7", props["target"]["properties"]["id"]["enum"])

    def test_the_prompt_version_names_the_change(self):
        self.assertEqual(PROMPT_VERSION, 4)


class ReplayTests(unittest.TestCase):
    def test_target_failure_names_an_observed_target_its_verbs_are_not_offered_for(self):
        self.assertIn("id_no_goal_affordance", TARGET_FAILURES)
        case = _case()
        self.assertEqual(target_failure(_raw({"id": "player.Bram-Quartermaster"}), case), "id_no_goal_affordance")
        self.assertEqual(target_failure(_raw({"id": "infra.beacon-1", "room": "room.depot"}, cites=["f1", OBS]),
                                        case), "id_no_goal_affordance")
        self.assertIsNone(target_failure(_raw({"id": "infra.relay-3"}), case))

    def test_the_report_counts_the_scored_cases_that_record_offered_targets(self):
        new, old = _case(), _case()
        del old["observation"]["goal_targets"]
        new["session"] = old["session"] = "s"
        with unittest.mock.patch("noema_orin.goal_replay.split_of", return_value="heldout"):
            report = evaluate_goal_replay({"m03": [new, old, new]}, lambda *_a: _raw({"id": "infra.relay-3"}),
                                          policy_name="t")
        self.assertEqual(report["cases"]["scored_with_goal_targets"], 2)
        rate = report["goal_proposal_validity"]
        self.assertEqual((rate["numerator"], rate["denominator"]), (3, 3))


if __name__ == "__main__":
    unittest.main()
