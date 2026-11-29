"""D-105: what a reflection asks of the knobs is what the knobs do, and the model sees the whole persona.

Live (2026-11-29 05:00Z), after D-103 brought reflections back and every member promoted a first candidate:
- reflect() sent `json.dumps(payload, sort_keys=True)[:6000]`. Sorted keys put the persona after a 4 to 5 KB dossier,
  so for 5 of 7 members (the ones with 20 lessons) the cut fell inside persona.lessons. The model never saw the
  character's traits, name, role or quirk, nor session_actions, and the JSON ended mid-string.
- 3 of the 7 live candidates changed no knob: m02 asked energy_reserve_floor +0.5 and m04 dwell_before_route -0.5
  (2 +/- 0.5 rounds half to even, back to 2), and maint asked harvest_batch_target +2 at its max of 8.
"""
from __future__ import annotations

import importlib.util
import json
import unittest

from noema_orin import orin_adapter
from noema_orin.rsi import KNOB_SPECS, apply_knob_deltas, build_session_dossier

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None


def _long_session_dossier(turns: int = 31) -> dict:
    """A dossier shaped like m05's 05:00Z session: 25 recent turns with long consequences."""
    log = [{
        "seq": 96700 + i, "room": "room.civic-exchange", "action": "INSPECT" if i % 3 else "WAIT",
        "target": "entity.salvage-cache", "source": "model", "budgets": {"energy": 6, "storage": 1},
        "consequence": "You study the salvage cache. Its seams are scored where earlier crews pried at the plating; " * 2,
    } for i in range(turns)]
    return build_session_dossier(role="speaker", role_verbs={"BOARD", "SHOUT"}, turn_log=log,
                                 rejections={"by_verb_code": {"HARVEST:STALE_HEAD": 1}})


def _persona(lessons: int = 20) -> dict:
    return {"name": "Cantor", "role": "speaker", "traits": {"caution": 0.4, "curiosity": 0.5, "sociability": 0.9,
                                                          "thrift": 0.3},
            "quirk": "opens with a weather report",
            "lessons": [f"Lesson {i}: obsessive inspection of a static cache leads to idling [seq {96000 + i}]"
                        for i in range(lessons)]}


def _knobs() -> dict:
    return {k: (int(v[0]) if v[3] else float(v[0])) for k, v in KNOB_SPECS.items()}


class ReflectPayloadIsWhole(unittest.TestCase):
    def _sent(self, persona, recent, dossier, knobs):
        captured = {}

        def fake(system, user):
            captured.update(system=system, user=user)
            return {"trait_deltas": {}}

        original = orin_adapter._cloud_reflect
        orin_adapter._cloud_reflect = fake
        try:
            orin_adapter.reflect(None, persona, recent, dossier=dossier, knobs=knobs)
        finally:
            orin_adapter._cloud_reflect = original
        return captured

    def test_full_session_payload_is_valid_json_within_the_worker_limit(self):
        recent = [{"action": "INSPECT", "target": "entity.salvage-cache"}] * 40
        sent = self._sent(_persona(), recent, _long_session_dossier(), _knobs())["user"]
        self.assertLessEqual(len(sent), 6000)
        payload = json.loads(sent)  # the old cut ended mid-string
        self.assertEqual(payload["persona"]["traits"]["sociability"], 0.9)
        self.assertEqual(payload["persona"]["name"], "Cantor")
        self.assertEqual(payload["persona"]["quirk"], "opens with a weather report")

    def test_grounding_survives_trimming(self):
        dossier = _long_session_dossier()
        payload = json.loads(self._sent(_persona(), [], dossier, _knobs())["user"])
        self.assertEqual(payload["dossier"]["valid_sequences"], dossier["valid_sequences"])
        self.assertGreater(len(payload["dossier"]["recent_turns"]), 0)
        self.assertEqual(payload["dossier"]["recent_turns"][-1], dossier["recent_turns"][-1], "newest turns are kept")
        self.assertEqual(len(dossier["recent_turns"]), 25, "the caller's dossier is not trimmed in place")

    def test_lessons_are_the_latest_five(self):
        payload = json.loads(self._sent(_persona(), [], _long_session_dossier(), _knobs())["user"])
        self.assertEqual(payload["persona"]["lessons"], _persona()["lessons"][-5:])

    def test_short_session_keeps_session_actions(self):
        recent = [{"action": "WAIT", "target": None}] * 3
        payload = json.loads(self._sent(_persona(3), recent, _long_session_dossier(2), _knobs())["user"])
        self.assertEqual(payload["session_actions"], recent)

    def test_knobs_carry_bounds_and_step(self):
        # D-111: the quartermaster reads both of these knobs; a speaker is no longer shown them.
        sent = self._sent({**_persona(), "role": "quartermaster"}, [], _long_session_dossier(), _knobs())
        knobs = json.loads(sent["user"])["current_knobs"]
        self.assertEqual(knobs["harvest_batch_target"], {"value": 8, "min": 3, "max": 8, "max_step": 1})
        self.assertEqual(knobs["scar_avoidance_weight"], {"value": 0.7, "min": 0.0, "max": 1.0, "max_step": 0.15})
        self.assertIn("whole steps", sent["system"])
        self.assertIn("max_step", sent["system"])


class KnobStepsDoWhatTheyAsk(unittest.TestCase):
    def test_half_step_moves_an_integer_knob(self):
        """m02's +0.5 and m04's -0.5 on a knob at 2 used to round back to 2."""
        knobs = _knobs()
        up, ok = apply_knob_deltas({**knobs, "energy_reserve_floor": 2}, {"energy_reserve_floor": 0.5})
        self.assertTrue(ok)
        self.assertEqual(up["energy_reserve_floor"], 3)
        down, _ = apply_knob_deltas({**knobs, "dwell_before_route": 2}, {"dwell_before_route": -0.5})
        self.assertEqual(down["dwell_before_route"], 1)
        odd, _ = apply_knob_deltas({**knobs, "energy_reserve_floor": 3}, {"energy_reserve_floor": 0.5})
        self.assertEqual(odd["energy_reserve_floor"], 4, "the same request does the same thing at any parity")

    def test_small_requests_still_do_nothing(self):
        out, ok = apply_knob_deltas({**_knobs(), "energy_reserve_floor": 2}, {"energy_reserve_floor": 0.4})
        self.assertTrue(ok)
        self.assertEqual(out["energy_reserve_floor"], 2)

    def test_steps_stay_capped_and_bounded(self):
        out, _ = apply_knob_deltas({**_knobs(), "tool_repair_floor": 25}, {"tool_repair_floor": 5.0})
        self.assertEqual(out["tool_repair_floor"], 26)
        top, _ = apply_knob_deltas({**_knobs(), "harvest_batch_target": 8}, {"harvest_batch_target": 2.0})
        self.assertEqual(top["harvest_batch_target"], 8)
        frac, _ = apply_knob_deltas({**_knobs(), "inspect_novelty_weight": 0.452}, {"inspect_novelty_weight": -0.05})
        self.assertEqual(frac["inspect_novelty_weight"], 0.402)


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class SessionLineShowsTheKnobEffect(unittest.TestCase):
    """players.main() end to end (the D-103 harness): the session line says what the knobs did."""

    def _session(self, patch):
        try:  # `unittest discover -s tests` puts tests/ itself on sys.path
            from test_reflect_thinking import SessionLineSaysWhyNoReflection
        except ImportError:
            from tests.test_reflect_thinking import SessionLineSaysWhyNoReflection

        harness = SessionLineSaysWhyNoReflection()
        session, _persona = harness._run(patch)
        return session

    def test_a_knob_at_its_bound_shows_no_change(self):
        # The custodian seed gives harvest_batch_target 6; +1 moves it, and energy_reserve_floor +0.4 does not.
        session = self._session({"trait_deltas": {"caution": 0.05},
                                 "knob_deltas": {"harvest_batch_target": 1, "energy_reserve_floor": 0.4}})
        self.assertEqual(session["reflection"], "accepted")
        self.assertEqual(session["knob_patch"]["asked"], {"harvest_batch_target": 1, "energy_reserve_floor": 0.4})
        self.assertEqual(session["knob_patch"]["changed"], {"harvest_batch_target": [6, 7]})

    def test_no_knob_request_no_field(self):
        session = self._session({"trait_deltas": {"caution": 0.05}})
        self.assertEqual(session["reflection"], "accepted")
        self.assertNotIn("knob_patch", session)


if __name__ == "__main__":
    unittest.main()
