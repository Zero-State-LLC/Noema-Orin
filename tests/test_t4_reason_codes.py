"""T-4 (#397, SPEC R2): the turn choice is `{choice, reason_code}` from one closed, versioned enum.

- `local_first`: the JSON schema enforces the enum.
- `cloud_first`: the answer is free text, so the code is validated after the call.
- An invalid choice or code goes to the existing `_role_fallback` chain, unchanged.
- Codes are counted per resident (the session line names member and role). They never reach the world.
"""
from __future__ import annotations

import importlib.util
import os
import unittest
from unittest.mock import patch

from noema_orin.llm_client import build_choice_schema
from noema_orin.reason_codes import REASON_CODES, VERSION, TurnChoice, parse_choice

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None


class EnumTests(unittest.TestCase):
    def test_the_closed_initial_set(self):
        self.assertEqual(REASON_CODES, ("role_work", "goal_step", "need", "social", "explore", "vary", "wait"))
        self.assertIsInstance(REASON_CODES, tuple, "closed: not a mutable list")
        self.assertEqual(VERSION, 1)


class SchemaTests(unittest.TestCase):
    def test_schema_enforces_index_and_code(self):
        schema = build_choice_schema(4)["json_schema"]
        self.assertTrue(schema["strict"])
        body = schema["schema"]
        self.assertEqual(body["properties"]["choice"], {"type": "integer", "enum": [0, 1, 2, 3]})
        self.assertEqual(body["properties"]["reason_code"], {"type": "string", "enum": list(REASON_CODES)})
        self.assertEqual(sorted(body["required"]), ["choice", "reason_code"])
        self.assertIs(body["additionalProperties"], False)
        self.assertNotIn("why", body["properties"], "no free text in the turn choice")


class ParseTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse_choice({"choice": 2, "reason_code": "need"}, 3), TurnChoice(2, "need", None))
        self.assertTrue(parse_choice({"choice": 0, "reason_code": "wait"}, 1).ok)

    def test_extra_keys_are_ignored_not_kept(self):
        got = parse_choice({"choice": 1, "reason_code": "social", "why": "free text"}, 2)
        self.assertEqual(got, TurnChoice(1, "social", None))

    def test_every_invalid_shape(self):
        cases = {
            "shape": [None, [], "x", 3, {}],
            "choice": [
                {"reason_code": "wait"},
                {"choice": True, "reason_code": "wait"},
                {"choice": 1.0, "reason_code": "wait"},
                {"choice": "1", "reason_code": "wait"},
                {"choice": -1, "reason_code": "wait"},
                {"choice": 3, "reason_code": "wait"},
                {"choice": None, "reason_code": "wait"},
            ],
            "reason_code": [
                {"choice": 1},
                {"choice": 1, "reason_code": None},
                {"choice": 1, "reason_code": 5},
                {"choice": 1, "reason_code": "ROLE_WORK"},
                {"choice": 1, "reason_code": "role work"},
                {"choice": 1, "reason_code": " wait"},
                {"choice": 1, "reason_code": ""},
                {"choice": 1, "reason_code": "other"},
                {"choice": 1, "reason_code": ["wait"]},
                {"choice": 1, "why": "repair relay"},
            ],
        }
        for rule, shapes in cases.items():
            for data in shapes:
                with self.subTest(data=data):
                    got = parse_choice(data, 3)
                    self.assertFalse(got.ok)
                    self.assertEqual(got.rejected, rule)
                    self.assertIsNone(got.index)
                    self.assertIsNone(got.reason_code)

    def test_empty_menu_has_no_valid_choice(self):
        self.assertEqual(parse_choice({"choice": 0, "reason_code": "wait"}, 0).rejected, "choice")


OPTIONS = [
    {"action": "REPAIR", "label": "Repair the relay", "target_id": "relay"},
    {"action": "MOVE", "label": "Move north", "target_id": "north"},
    {"action": "WAIT", "label": "Wait"},
]


@unittest.skipUnless(_HAS_CLIENT, "needs noema_client")
class AskTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.orin_adapter import OrinAdapter

        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        a.verbs = {"REPAIR"}
        self.a = a
        self.calls = []

    def _ask(self, answer, mode="cloud_first"):
        def chat(system, user, **kw):
            self.calls.append({"system": system, **kw})
            return answer

        with patch.dict(os.environ, {"NOEMA_INFERENCE_MODE": mode}), patch.object(self.a, "_chat", side_effect=chat):
            return self.a._ask({"canonical": {}}, [dict(o) for o in OPTIONS])

    def test_valid_answer_is_a_proposal_and_counted(self):
        p = self._ask({"choice": 0, "reason_code": "role_work"})
        self.assertEqual((p.action, p.target_id), ("REPAIR", "relay"))
        self.assertNotIn("reason_code", p.arguments or {}, "the code never reaches the world")
        self.assertEqual(self.a.stats_reason_codes, {"role_work": 1})
        self.assertEqual(getattr(self.a, "stats_choice_rejected", {}), {})

    def test_invalid_code_abstains_and_is_counted_by_rule(self):
        self.assertIsNone(self._ask({"choice": 0, "reason_code": "because"}))
        self.assertIsNone(self._ask({"choice": 9, "reason_code": "need"}))
        self.assertIsNone(self._ask({"choice": 1, "why": "old shape"}))
        self.assertIsNone(self._ask({}))
        self.assertEqual(self.a.stats_choice_rejected, {"reason_code": 2, "choice": 1, "shape": 1})
        self.assertEqual(getattr(self.a, "stats_reason_codes", {}), {})

    def test_local_first_sends_the_enum_schema(self):
        self._ask({"choice": 1, "reason_code": "explore"}, mode="local_first")
        schema = self.calls[0]["response_format"]["json_schema"]["schema"]
        self.assertEqual(schema["properties"]["reason_code"]["enum"], list(REASON_CODES))
        self.assertEqual(schema["properties"]["choice"]["enum"], [0, 1, 2])

    def test_cloud_first_validates_after_the_call(self):
        self.assertIsNone(self._ask({"choice": 1, "reason_code": "Explore"}))
        self.assertNotIn("response_format", self.calls[0])
        self.assertEqual(self.a.stats_choice_rejected, {"reason_code": 1})

    def test_instruction_names_every_code_and_no_free_text(self):
        self._ask({"choice": 2, "reason_code": "wait"})
        system = self.calls[0]["system"]
        self.assertIn('"reason_code"', system)
        for code in REASON_CODES:
            self.assertIn(code, system)
        self.assertNotIn('"why"', system)

    def test_invalid_answer_takes_the_existing_fallback_chain(self):
        import contextlib
        import io
        import json

        from noema_client.types import ActionProposal

        canonical = {"self": "player.x", "sequence": 5, "cycle": 1,
                     "location": {"room_id": "room.a", "exits": []}, "resources": {"energy": 5, "storage": 16},
                     "affordances": [{"action": "REPAIR", "available": True, "target_id": "relay"},
                                     {"action": "WAIT", "available": True}]}
        fallback = ActionProposal(action="REPAIR", target_id="relay")
        out = io.StringIO()
        with patch.object(self.a, "_plan", return_value=None), \
                patch.object(self.a, "_chat", return_value={"choice": 0, "reason_code": "nope"}), \
                patch.object(self.a, "_role_fallback", return_value=fallback) as role_fallback, \
                contextlib.redirect_stdout(out):
            self.a.allowed = frozenset({"REPAIR", "WAIT", "MOVE", "LOOK"})
            p = self.a.decide({"canonical": canonical})
        turn = next(json.loads(x) for x in out.getvalue().splitlines() if '"turn"' in x)
        self.assertEqual(turn["source"], "fallback")
        self.assertIs(p, fallback)
        role_fallback.assert_called_once()
        self.assertNotIn("reason_code", turn, "per-turn codes stay out of telemetry")


if __name__ == "__main__":
    unittest.main()
