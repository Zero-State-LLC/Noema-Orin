"""D-111: a role is shown, and can change, only the knobs its code reads.

Live (2026-11-29, every knob_patch since D-105): 43 knob requests. 21 moved a knob the role reads, 12 asked a knob past
its bound, 3 asked for no change, and 7 moved a knob the role never reads: all m05 (speaker) inspect_novelty_weight,
which only the archivist's INSPECT rule reads, 0.709 down to 0.259 and back up to 0.559. The reflect request listed all 9
knobs for every role. Measured on the live knob files, the current_knobs entry was 701 or 702 characters for every
member; the knobs each role reads take 92 (maintenance, 1 knob) to 464 (quartermaster, 6 knobs).
"""
from __future__ import annotations

import importlib.util
import inspect
import json
import unittest

from noema_orin import orin_adapter, persona as persona_mod, rsi as rsi_mod
from noema_orin.roles import ROLES

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
ROLE_KNOBS = getattr(rsi_mod, "ROLE_KNOBS", None)
SPEAKER_KNOBS = {"dwell_before_route", "energy_reserve_floor", "social_outreach_cooldown"}


def _knobs() -> dict:
    return {k: (int(v[0]) if v[3] else float(v[0])) for k, v in rsi_mod.KNOB_SPECS.items()}


def _persona(role: str) -> dict:
    return {"name": "Cantor", "role": role,
            "traits": {"caution": 0.4, "curiosity": 0.5, "sociability": 0.9, "thrift": 0.3},
            "quirk": "opens with a weather report", "lessons": ["Speak at the board first. [seq 96000]"]}


def _sent(persona: dict, knobs: dict) -> dict:
    captured: dict = {}

    def fake(system, user):
        captured.update(system=system, user=user)
        return {"trait_deltas": {}}

    original = orin_adapter._cloud_reflect
    orin_adapter._cloud_reflect = fake
    try:
        orin_adapter.reflect(None, persona, [], dossier={"turns": 6, "recent_turns": []}, knobs=knobs)
    finally:
        orin_adapter._cloud_reflect = original
    return captured


class RoleKnobMap(unittest.TestCase):
    def test_every_role_has_known_knobs(self):
        self.assertIsNotNone(ROLE_KNOBS, "rsi.ROLE_KNOBS")
        self.assertEqual(set(ROLE_KNOBS), set(ROLES))
        for role, names in ROLE_KNOBS.items():
            self.assertTrue(names, role)
            self.assertLessEqual(set(names), set(rsi_mod.KNOB_SPECS), role)

    def test_only_the_archivist_reads_the_inspect_knob(self):
        self.assertIsNotNone(ROLE_KNOBS, "rsi.ROLE_KNOBS")
        self.assertEqual({r for r, names in ROLE_KNOBS.items() if "inspect_novelty_weight" in names}, {"archivist"})
        self.assertEqual(set(ROLE_KNOBS["speaker"]), SPEAKER_KNOBS)


class ReflectShowsOnlyTheRolesKnobs(unittest.TestCase):
    def test_speaker_sees_its_three_knobs(self):
        shown = json.loads(_sent(_persona("speaker"), _knobs())["user"])["current_knobs"]
        self.assertEqual(set(shown), SPEAKER_KNOBS)
        self.assertEqual(shown["social_outreach_cooldown"], {"value": 12, "min": 6, "max": 30, "max_step": 1})

    def test_system_text_names_only_those_knobs(self):
        system = _sent(_persona("speaker"), _knobs())["system"]
        self.assertIn("social_outreach_cooldown", system)
        for name in ("inspect_novelty_weight", "harvest_batch_target", "shop_margin_bias", "tool_repair_floor"):
            self.assertNotIn(name, system)
        self.assertIn("max_step", system)

    def test_maintenance_sees_one_knob(self):
        shown = json.loads(_sent(_persona("maintenance"), _knobs())["user"])["current_knobs"]
        self.assertEqual(list(shown), ["harvest_batch_target"])

    def test_an_unknown_role_still_sees_every_knob(self):
        sent = _sent(_persona("cartographer"), _knobs())
        self.assertEqual(set(json.loads(sent["user"])["current_knobs"]), set(rsi_mod.KNOB_SPECS))
        for name in rsi_mod.KNOB_SPECS:
            self.assertIn(name, sent["system"])


class UnreadKnobRequestsAreDropped(unittest.TestCase):
    def _normalize(self, patch, role):
        self.assertIn("role", inspect.signature(persona_mod.normalize_patch).parameters, "normalize_patch(patch, role=)")
        return persona_mod.normalize_patch(patch, role=role)

    def test_speaker_inspect_request_is_dropped_and_named(self):
        patch, fix = self._normalize({"trait_deltas": {"caution": 0.05},
                                      "knob_deltas": {"inspect_novelty_weight": -0.1, "dwell_before_route": -1}},
                                     "speaker")
        self.assertEqual(patch, {"trait_deltas": {"caution": 0.05}, "knob_deltas": {"dwell_before_route": -1}})
        self.assertEqual(fix, {"unread_knobs": ["inspect_novelty_weight"]})

    def test_only_unread_requests_leave_no_knob_request(self):
        patch, fix = self._normalize({"trait_deltas": {"caution": 0.05},
                                      "knob_deltas": {"inspect_novelty_weight": -0.1}}, "speaker")
        self.assertEqual(patch, {"trait_deltas": {"caution": 0.05}})
        self.assertEqual(fix, {"unread_knobs": ["inspect_novelty_weight"]})

    def test_an_unknown_knob_is_left_for_the_knob_check(self):
        patch, fix = self._normalize({"knob_deltas": {"energy": -1, "inspect_novelty_weight": 0.1}}, "speaker")
        self.assertEqual(patch, {"knob_deltas": {"energy": -1}})
        self.assertEqual(fix, {"unread_knobs": ["inspect_novelty_weight"]})
        self.assertFalse(rsi_mod.apply_knob_deltas(_knobs(), patch["knob_deltas"])[1], "unknown names still fail closed")

    def test_the_archivist_keeps_its_inspect_knob(self):
        patch, fix = self._normalize({"knob_deltas": {"inspect_novelty_weight": -0.1}}, "archivist")
        self.assertEqual(patch, {"knob_deltas": {"inspect_novelty_weight": -0.1}})
        self.assertEqual(fix, {})

    def test_a_renamed_key_is_scoped_too(self):
        patch, fix = self._normalize({"knobs_deltas": {"inspect_novelty_weight": -0.1, "social_outreach_cooldown": 1}},
                                     "speaker")
        self.assertEqual(patch, {"knob_deltas": {"social_outreach_cooldown": 1}})
        self.assertEqual(fix, {"renamed": ["knobs_deltas"], "unread_knobs": ["inspect_novelty_weight"]})

    def test_without_a_role_nothing_is_scoped(self):
        patch, fix = persona_mod.normalize_patch({"knob_deltas": {"inspect_novelty_weight": -0.1}})
        self.assertEqual(patch, {"knob_deltas": {"inspect_novelty_weight": -0.1}})
        self.assertEqual(fix, {})


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class SessionLineNamesTheDroppedKnob(unittest.TestCase):
    """players.main() end to end with the D-108 harness (m03, custodian, harvest_batch_target seeded at 6)."""

    def _run(self, patch):
        try:  # `unittest discover -s tests` puts tests/ itself on sys.path
            from test_reflection_fix import SessionLineCarriesTheFix
        except ImportError:
            from tests.test_reflection_fix import SessionLineCarriesTheFix
        return SessionLineCarriesTheFix()._run(patch)

    def test_custodian_social_request_is_dropped(self):
        session, persona, state = self._run({"trait_deltas": {"caution": 0.05},
                                             "knob_deltas": {"social_outreach_cooldown": 1, "harvest_batch_target": 1}})
        self.assertEqual(session["reflection"], "accepted", session)
        self.assertEqual(session.get("reflection_fix"), {"unread_knobs": ["social_outreach_cooldown"]})
        self.assertEqual(session.get("knob_patch"),
                         {"asked": {"harvest_batch_target": 1}, "changed": {"harvest_batch_target": [6, 7]}})
        self.assertEqual(state["candidate"]["patch"]["knob_deltas"], {"harvest_batch_target": 1})
        self.assertEqual(persona["version"], 2)

    def test_an_unread_request_alone_leaves_no_knob_patch(self):
        session, persona, state = self._run({"trait_deltas": {"caution": 0.05}, "knob_deltas": {"shop_margin_bias": 1}})
        self.assertEqual(session["reflection"], "accepted", session)
        self.assertEqual(session.get("reflection_fix"), {"unread_knobs": ["shop_margin_bias"]})
        self.assertNotIn("knob_patch", session)
        self.assertNotIn("knob_deltas", state["candidate"]["patch"])
        self.assertEqual(persona["version"], 2)


if __name__ == "__main__":
    unittest.main()
