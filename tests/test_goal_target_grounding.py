"""Goal targets are pinned to grounded world IDs, and the replay says why a target was rejected (D-175).

T-9 (D-172) found the archivist's and custodian's proposals rejected for their target under every model, the cause
NOT_COMPUTABLE. A counts-only check on the Orin then showed every captured case of both roles has a target the
validator accepts, named by the observation, and no fact naming any world ID. So the request was at fault, not the
rule or the cases: the target slots were free strings, and the prompt never said which slot a target kind fills or
that an observed target needs the observation's cite. The validator is unchanged.
"""
from __future__ import annotations

import unittest
import unittest.mock

from noema_orin.goal_planner import (
    PROMPT_VERSION, SYSTEM, TARGET_FAILURES, goal_schema, planner_prompt, target_candidates, target_failure,
    validate_case,
)
from noema_orin.goal_replay import evaluate_goal_replay

OBS = "o1000"


def _case(role="custodian", ids=("room.civic-exchange", "room.archive", "infra.relay-3", "north"), facts=()):
    return {"v": 1, "role": role, "seq": 1000, "catalog_version": 1, "session": "s",
            "facts": [{"id": fid, "seq": 990, "text": text} for fid, text in facts],
            "observation": {"id": OBS, "room": "room.civic-exchange", "ids": sorted(ids), "resources": {}},
            "agenda": [], "outcomes": [], "default_rooms": {"CRAFT_FOR_FLEET": "room.civic-exchange"},
            "pending": []}


def _raw(goal="REPAIR_INFRA", target=None, cites=(OBS,), step="EQUIPMENT_UPKEEP"):
    return {"goal_id": goal, "target": target or {}, "steps": [step], "cites": list(cites),
            "reason_code": "role_work"}


def _target_props(case):
    return planner_prompt(case)[2]["json_schema"]["schema"]["properties"]["target"]["properties"]


class CandidateTests(unittest.TestCase):
    def test_world_ids_from_the_observation_and_offered_facts_split_into_rooms_and_entities(self):
        case = _case(facts=[("f1", "Seen: room.depot holds infra.valve-9.")])
        ids, rooms = target_candidates(case)
        self.assertEqual(ids, ["infra.relay-3", "infra.valve-9"])
        self.assertEqual(rooms, ["room.archive", "room.civic-exchange", "room.depot"])

    def test_a_direction_or_bare_item_name_is_never_a_candidate(self):
        ids, rooms = target_candidates(_case(ids=("room.a", "north", "emergency_field_welder")))
        self.assertEqual((ids, rooms), ([], ["room.a", "room.civic-exchange"]))


class SchemaTests(unittest.TestCase):
    def test_a_role_with_a_target_goal_gets_its_target_slots_pinned(self):
        props = _target_props(_case())
        self.assertEqual(props["id"]["enum"], ["infra.relay-3"])
        self.assertEqual(props["room"]["enum"], ["room.archive", "room.civic-exchange"])

    def test_an_empty_slot_is_left_out_so_nothing_can_be_put_there(self):
        props = _target_props(_case(role="archivist", ids=("room.a",)))
        self.assertNotIn("id", props)
        self.assertEqual(props["room"]["enum"], ["room.a", "room.civic-exchange"])

    def test_a_role_with_no_target_goal_keeps_the_free_target_object(self):
        self.assertEqual(_target_props(_case(role="founder")), goal_schema(["POST_CONTRACT"], ["X"], [OBS])
                         ["json_schema"]["schema"]["properties"]["target"]["properties"])
        self.assertNotIn("enum", _target_props(_case(role="founder"))["id"])

    def test_every_schema_conforming_observed_target_with_the_observation_cited_is_valid(self):
        for role, goal, slot, step in (("custodian", "REPAIR_INFRA", "id", "EQUIPMENT_UPKEEP"),
                                       ("archivist", "INSPECT_SCAR", "room", "SCAR_ATTEST")):
            case = _case(role=role)
            for value in _target_props(case)[slot]["enum"]:
                if value in case["observation"]["ids"]:
                    _p, rule = validate_case(_raw(goal, {slot: value}, step=step), case)
                    self.assertIsNone(rule, (role, value))


class CitationRequestTests(unittest.TestCase):
    def _request(self, case):
        system, _, fmt = planner_prompt(case)
        return system, fmt["json_schema"]["schema"]["properties"]["cites"]

    def test_observation_is_the_only_source_for_the_archivist_rooms(self):
        case = _case(role="archivist", facts=[("f1", "Low energy in room.archive-east.")])
        # A genuine alternative room stays available through the fact.
        _, cites = self._request(case)
        self.assertIn("f1", cites["items"]["enum"])
        raw = _raw("INSPECT_SCAR", {"room": "room.archive-east"}, ["f1"], "SCAR_ATTEST")
        self.assertIsNone(validate_case(raw, case)[1])

        case["facts"][0]["text"] = "Low energy at infra.relay-3."
        raw["target"] = {"room": "room.archive"}
        self.assertEqual(target_failure(raw, case), "room_observed_not_cited")
        _, cites = self._request(case)
        self.assertEqual(cites["items"]["enum"], [OBS])
        self.assertEqual((cites["minItems"], cites["maxItems"]), (1, 1))
        raw["cites"] = [OBS]
        self.assertIsNone(validate_case(raw, case)[1])

    def test_legacy_null_text_cannot_supply_a_room_or_drop_a_replay_case(self):
        case = _case(role="archivist", facts=[("f1", None)])
        self.assertEqual(self._request(case)[1]["items"]["enum"], [OBS])
        raw = _raw("INSPECT_SCAR", {"room": "room.archive"}, [OBS], "SCAR_ATTEST")
        self.assertIsNone(validate_case(raw, case)[1])

    def test_a_fact_naming_an_observed_room_remains_a_source(self):
        case = _case(role="archivist", facts=[("f1", "Visited room.archive.")])
        self.assertIn("f1", self._request(case)[1]["items"]["enum"])
        raw = _raw("INSPECT_SCAR", {"room": "room.archive"}, ["f1"], "SCAR_ATTEST")
        self.assertIsNone(validate_case(raw, case)[1])

    def test_observed_targets_get_the_exact_cite_even_in_a_mixed_menu(self):
        for role, goal, target, step, why in (
                ("custodian", "REPAIR_INFRA", {"id": "infra.relay-3"}, "EQUIPMENT_UPKEEP", "id_observed_not_cited"),
                ("archivist", "INSPECT_SCAR", {"room": "room.archive"}, "SCAR_ATTEST", "room_observed_not_cited")):
            case = _case(role=role, facts=[("f1", "Energy low.")])
            case["observation"]["goal_targets"] = {"REPAIR_INFRA": ["infra.relay-3"]}
            raw = _raw(goal, target, ["f1"], step)
            self.assertEqual(target_failure(raw, case), why)
            system, cites = self._request(case)
            self.assertIn('"cites": ["o1000"]', system)
            if role == "custodian":  # CRAFT_FOR_FLEET can still use a fact alone.
                self.assertIn("f1", cites["items"]["enum"])
            self.assertEqual(validate_case(raw, case)[1], "unknown_target")
            raw["cites"] = [OBS]
            self.assertIsNone(validate_case(raw, case)[1])

    def test_no_observation_or_no_target_goal_keeps_the_original_request(self):
        case = _case(role="archivist", facts=[("f1", "Energy low.")])
        case["observation"]["id"] = None
        self.assertEqual(self._request(case)[0], SYSTEM)
        self.assertEqual(self._request(case)[1]["items"]["enum"], ["f1"])
        for role in ("founder", "custodian"):
            case = _case(role=role, facts=[("f1", "Energy low.")])
            case["observation"]["goal_targets"] = {}
            system, cites = self._request(case)
            self.assertEqual(system, SYSTEM)
            self.assertEqual(cites["items"]["enum"], ["f1", OBS])


class PromptTests(unittest.TestCase):
    def test_the_system_text_names_each_slot_and_the_observation_cite(self):
        self.assertIn("target.room", SYSTEM)
        self.assertIn("target.id", SYSTEM)
        self.assertIn("observation.id", SYSTEM)
        self.assertGreaterEqual(PROMPT_VERSION, 2)  # 3 since D-177, which keeps this text


class FailureTests(unittest.TestCase):
    def _why(self, raw, case=None):
        case = case or _case()
        _p, rule = validate_case(raw, case)
        self.assertIn(rule, ("missing_target", "unknown_target"))
        why = target_failure(raw, case)
        self.assertIn(why, TARGET_FAILURES)
        return why

    def test_each_cause_is_named(self):
        self.assertEqual(self._why(_raw(target={})), "no_target")
        self.assertEqual(self._why(_raw(target={"id": "infra.relay-3"}, cites=["f1"]),
                                   _case(facts=[("f1", "No ids here.")])), "id_observed_not_cited")
        self.assertEqual(self._why(_raw(target={"id": "relay three"})), "id_not_a_world_id")
        self.assertEqual(self._why(_raw(target={"id": "infra.nowhere"})), "id_not_offered")
        self.assertEqual(self._why(_raw(target={"id": "infra.relay-3", "room": "room.nowhere"})), "room_not_offered")
        self.assertEqual(self._why(_raw(target={"id": "infra.valve-9"}),
                                   _case(facts=[("f1", "Seen: infra.valve-9.")])), "id_in_uncited_fact")
        self.assertEqual(self._why(_raw(target={"id": "infra.valve-9"}, cites=["f1"]),
                                   _case(facts=[("f1", "Seen: infra.valve-9.")])), "entity_room_missing")
        arch = _case(role="archivist")
        self.assertEqual(self._why(_raw("INSPECT_SCAR", {"id": "room.archive"}, step="SCAR_ATTEST"), arch),
                         "room_goal_target_in_id")
        self.assertEqual(self._why(_raw("INSPECT_SCAR", {"room": "room.archive"}, cites=["f1"], step="SCAR_ATTEST"),
                                   _case(role="archivist", facts=[("f1", "x")])), "room_observed_not_cited")

    def test_a_valid_or_otherwise_rejected_proposal_has_no_target_failure(self):
        self.assertIsNone(target_failure(_raw(target={"id": "infra.relay-3"}), _case()))
        self.assertIsNone(target_failure(_raw(goal="CRAFT_FOR_FLEET"), _case()))

    def test_the_replay_counts_target_failures_by_role(self):
        case = _case()
        replies = iter([_raw(target={"id": "infra.nowhere"}), _raw(target={"id": "infra.relay-3"}), _raw(target={})])
        with unittest.mock.patch("noema_orin.goal_replay.split_of", return_value="heldout"):
            report = evaluate_goal_replay({"m03": [case, case, case]}, lambda *_a: next(replies), policy_name="t")
        self.assertEqual(report["prompt_version"], PROMPT_VERSION)
        self.assertEqual(report["goal_proposal_validity"]["target_detail"], {"id_not_offered": 1, "no_target": 1})
        self.assertEqual(report["by_role"]["custodian"]["target_detail"], {"id_not_offered": 1, "no_target": 1})


if __name__ == "__main__":
    unittest.main()
