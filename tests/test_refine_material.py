"""D-102: offer REFINE only when the hold has 2 SOUND units of the material after the engine's lot trim.

Live (m03, all retained history, 11-27 16:01Z to 11-28 21:44Z, 278 REFINEs): the engine advertised "refine
salvage_composite" on SOUND-or-better lots. REFINE squares the lots with the hold, then consumes 2 units "SOUND or
better", lowest grade first. So when the SOUND units ran short it refused BUDGET_EXCEEDED ("You need 2 SOUND
SALVAGE_COMPOSITE lots to refine", 28) or spent REFINED lots to make one REFINED lot (49). The rule drops all 49, 27
of the 28 refusals, and keeps 117 of the 123 genuine upgrades (the other 6 were fed by a SUPPLY that landed after
the observation).
"""
from __future__ import annotations

import importlib.util
import unittest

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None

REFINE = {"action": "REFINE", "available": True, "cmd": "refine salvage_composite", "kind": "utility",
          "material": "SALVAGE_COMPOSITE", "operation": "REFINE", "requires": {"compute": 1, "energy": 2}}


def _lots(*triples):
    return [{"material": m, "grade": g, "amount": n} for m, g, n in triples]


def _canonical(lots, storage, equipment=None):
    return {"resources": {"attention": 8, "compute": 64, "energy": 3, "influence": 40, "storage": storage},
            "material_lots": lots, "equipment": equipment or {},
            "affordances": [REFINE, {"action": "WAIT", "available": True}]}


class RefineNeedsSound(unittest.TestCase):
    def test_two_sound_units_are_an_upgrade(self):
        from noema_orin.orin_adapter import _refine_has_sound

        hold = _lots(("SALVAGE_COMPOSITE", "SOUND", 5), ("SALVAGE_COMPOSITE", "REFINED", 1))
        self.assertTrue(_refine_has_sound(REFINE, _canonical(hold, storage=10)))

    def test_refined_only_is_not_offered(self):
        """Live: S15, lots REFINED 2 -> accepted, the 2 REFINED became 1 REFINED."""
        from noema_orin.orin_adapter import _refine_has_sound

        self.assertFalse(_refine_has_sound(REFINE, _canonical(_lots(("SALVAGE_COMPOSITE", "REFINED", 2)), storage=14)))

    def test_one_sound_unit_is_not_offered(self):
        """Live: lots REFINED 3 + SOUND 1, S13 -> refused BUDGET_EXCEEDED (twice), or consumed a REFINED lot."""
        from noema_orin.orin_adapter import _refine_has_sound

        hold = _lots(("SALVAGE_COMPOSITE", "REFINED", 3), ("SALVAGE_COMPOSITE", "SOUND", 1))
        self.assertFalse(_refine_has_sound(REFINE, _canonical(hold, storage=12)))

    def test_sound_listed_but_trimmed_by_the_hold(self):
        """Live: S15 (1 occupied), lots REFINED 2 + SOUND 2 -> refused: the engine trims the listed lots to the 1 unit
        the hold carries, lowest grade first, so both SOUND units go."""
        from noema_orin.orin_adapter import _refine_has_sound

        hold = _lots(("SALVAGE_COMPOSITE", "REFINED", 2), ("SALVAGE_COMPOSITE", "SOUND", 2))
        self.assertFalse(_refine_has_sound(REFINE, _canonical(hold, storage=15)))

    def test_shortfall_credited_as_sound_salvage(self):
        """Live: S11 (5 occupied), lots REFINED 3 + SOUND 1 -> accepted, next REFINED 4: the engine credited the
        unlisted unit as SOUND SALVAGE_COMPOSITE, which made 2."""
        from noema_orin.orin_adapter import _refine_has_sound

        hold = _lots(("SALVAGE_COMPOSITE", "REFINED", 3), ("SALVAGE_COMPOSITE", "SOUND", 1))
        self.assertTrue(_refine_has_sound(REFINE, _canonical(hold, storage=11)))
        other = dict(REFINE, material="SILICA_CELL", cmd="refine silica_cell")
        silica = _lots(("SILICA_CELL", "SOUND", 1))
        self.assertFalse(_refine_has_sound(other, _canonical(silica, storage=10)), "only salvage is credited")

    def test_empty_lot_list_hides_the_refine(self):
        """Live 22:17:55Z: the observation after a refused HARVEST (engine failedAction) has no material_lots, which
        the client reads as []. The 5 occupied units counted as credited SOUND salvage, REFINE was offered, and the
        engine spent 2 of the hold's REFINED units to make 1."""
        from noema_orin.orin_adapter import _refine_has_sound

        self.assertFalse(_refine_has_sound(REFINE, _canonical([], storage=11)))
        self.assertFalse(_refine_has_sound(REFINE, _canonical(_lots(("SALVAGE_COMPOSITE", "SOUND", 0)), storage=11)))

    def test_unknowable_hold_keeps_the_refine(self):
        """A cargo rig makes the hold larger than 16, so 16 - storage can't square the lots."""
        from noema_orin.orin_adapter import _refine_has_sound

        hold = _lots(("SALVAGE_COMPOSITE", "REFINED", 2))
        self.assertTrue(_refine_has_sound(REFINE, _canonical(hold, storage=14, equipment={"tool": {"item": "x"}})))
        no_storage = _canonical(hold, storage=14)
        no_storage["resources"].pop("storage")
        self.assertTrue(_refine_has_sound(REFINE, no_storage))

    def test_material_from_cmd_and_unknowns(self):
        from noema_orin.orin_adapter import _refine_has_sound

        raw = {k: v for k, v in REFINE.items() if k != "material"}
        self.assertFalse(_refine_has_sound(raw, _canonical(_lots(("SALVAGE_COMPOSITE", "REFINED", 2)), storage=14)))
        self.assertTrue(_refine_has_sound(REFINE, {"resources": {"storage": 14}}), "no lot list observed")
        self.assertTrue(_refine_has_sound({"action": "REFINE"}, _canonical([], storage=14)), "no material named")

    def test_other_materials_do_not_count(self):
        from noema_orin.orin_adapter import _refine_has_sound

        hold = _lots(("SILICA_CELL", "SOUND", 4), ("SALVAGE_COMPOSITE", "SOUND", 1))
        self.assertFalse(_refine_has_sound(REFINE, _canonical(hold, storage=11)))

    def test_menu_drops_the_refine_and_keeps_the_rest(self):
        from noema_orin.orin_adapter import _options
        from noema_orin.roles import role_for

        allowed = frozenset(role_for("custodian")["allow"])
        thin = _canonical(_lots(("SALVAGE_COMPOSITE", "REFINED", 2)), storage=14)
        self.assertEqual([o["action"] for o in _options(thin, allowed)], ["WAIT"])
        full = _canonical(_lots(("SALVAGE_COMPOSITE", "SOUND", 2)), storage=14)
        self.assertEqual([o["action"] for o in _options(full, allowed)], ["REFINE", "WAIT"])


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class GenericFallbackRefine(unittest.TestCase):
    """The client's generic adapter reads raw affordances (as D-100 found for CONVERT), so its REFINE is re-checked."""

    def _adapter(self, generic_choice):
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        spec = role_for("custodian")
        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        a.allowed = frozenset(spec["allow"])
        a.verbs = set(spec["verbs"])
        a.default_args = {}
        a.memory = None
        a.recent = [{"action": "WAIT", "target": None}]  # WAIT already tried: the generic adapter is asked

        class Generic:
            def decide(self, _context):
                return generic_choice

        a.fallback = Generic()
        return a

    def test_hidden_refine_becomes_wait(self):
        from noema_client.types import ActionProposal

        refine = ActionProposal(action="REFINE", arguments={"material": "SALVAGE_COMPOSITE"})
        a = self._adapter(refine)
        thin = _canonical(_lots(("SALVAGE_COMPOSITE", "REFINED", 2)), storage=14)
        self.assertEqual(a._role_fallback({"canonical": thin}, []).action, "WAIT")
        full = _canonical(_lots(("SALVAGE_COMPOSITE", "SOUND", 2)), storage=14)
        self.assertEqual(a._role_fallback({"canonical": full}, []).action, "REFINE")


if __name__ == "__main__":
    unittest.main()
