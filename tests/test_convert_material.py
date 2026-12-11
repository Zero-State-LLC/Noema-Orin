"""D-100: don't offer a CONVERT the hold can't feed, and don't loop-break into a LOOK at attention 0.

Live (2026-11-28 14:43Z to 18:57Z): m02 (quartermaster) sat in Relay Quarter at energy 1, attention 0, holding only
SALVAGE_COMPOSITE. The engine advertised "convert compute" as available (affordances check budgets only), so the model
sent CONVERT twice per session and the engine refused both, BUDGET_EXCEEDED "Convert compute requires 2 SILICA_CELL in
hold". The repeat triggered a loop break, which can't MOVE at energy 1 and fell back to LOOK, refused at attention 0.
Three refusals tripped the client's circuit breaker within the session's first 3 minutes, 108 sessions in a row:
231 refused CONVERTs and 109 refused LOOKs, 340 of the fleet's 3,580 labelled turns since 09:07Z. Replayed through
this code with m02's own memory and knobs, the same 326 observations give 326 WAITs (they refuel it).

D-160: the material half of D-100 is now the engine's. Noema #990 (1d8b3f61) made CONVERT's `available` check the
reconciled lots (compute: 2 SILICA_CELL; power: 2 SILICA_CELL or 3 unreserved cargo, actions.ts:5966-6005 at
ENGINE_PIN), so the adapter trusts `available` and no longer re-counts the hold. The fixtures below mark a CONVERT the
hold can't feed unavailable, as the engine does now. The loop-break half of D-100 is unchanged.
"""
from __future__ import annotations

import importlib.util
import unittest

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None

CONVERT_COMPUTE = {"action": "CONVERT", "available": True, "cmd": "convert compute", "convert_mode": "compute",
                   "kind": "resource", "label": "Convert silica to compute", "operation": "CONVERT",
                   "requires": {"energy": 1}, "verb": "COMMIT"}
CONVERT_POWER = {**CONVERT_COMPUTE, "cmd": "convert power", "convert_mode": "power", "label": "Convert cargo to power",
                 "requires": {"compute": 1}}
CONVERT_COMPUTE_NO_SILICA = {**CONVERT_COMPUTE, "available": False,
                             "reason": "Requires energy 1, 2 SILICA_CELL, and compute < 64."}
STUCK = {"attention": 0, "compute": 61, "energy": 1, "influence": 40, "storage": 0}
SALVAGE = [{"amount": 35, "grade": "SOUND", "material": "SALVAGE_COMPOSITE", "origin_room_id": "room.civic-exchange"}]


def _canonical(lots, resources=None, affordances=None):
    """The engine marks compute CONVERT available only with 2 SILICA_CELL in the reconciled lots."""
    silica = sum(int(lot.get("amount") or 0) for lot in lots if lot.get("material") == "SILICA_CELL")
    convert = CONVERT_COMPUTE if silica >= 2 else CONVERT_COMPUTE_NO_SILICA
    return {"resources": dict(resources or STUCK), "material_lots": lots,
            "affordances": list(affordances or [convert, {"action": "WAIT", "available": True}]),
            "location": {"room_id": "room.relay-quarter", "exits": [
                {"direction": "south", "to_room_id": "room.civic-exchange"}]}}


class ConvertFollowsTheEngine(unittest.TestCase):
    def _menu(self, canonical):
        from noema_orin.orin_adapter import _options
        from noema_orin.roles import role_for

        return [o["action"] for o in _options(canonical, frozenset(role_for("quartermaster")["allow"]))]

    def test_available_convert_is_offered_without_a_hold_check(self):
        for convert in (CONVERT_COMPUTE, CONVERT_POWER):
            canonical = _canonical(SALVAGE, affordances=[convert, {"action": "WAIT", "available": True}])
            self.assertEqual(self._menu(canonical), ["CONVERT", "WAIT"], convert["convert_mode"])

    def test_unavailable_convert_is_dropped(self):
        for convert in (CONVERT_COMPUTE, CONVERT_POWER):
            refused = {**convert, "available": False}
            canonical = _canonical(SALVAGE, affordances=[refused, {"action": "WAIT", "available": True}])
            self.assertEqual(self._menu(canonical), ["WAIT"], convert["convert_mode"])

    def test_menu_drops_the_convert_and_keeps_the_rest(self):
        from noema_orin.orin_adapter import _options
        from noema_orin.roles import role_for

        allowed = frozenset(role_for("quartermaster")["allow"])
        self.assertEqual([o["action"] for o in _options(_canonical(SALVAGE), allowed)], ["WAIT"])
        silica = [{"amount": 2, "grade": "SOUND", "material": "SILICA_CELL"}]
        self.assertEqual([o["action"] for o in _options(_canonical(silica), allowed)], ["CONVERT", "WAIT"])


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class LoopBreakAffordsItsLook(unittest.TestCase):
    def _adapter(self):
        from noema_orin.orin_adapter import OrinAdapter

        a = OrinAdapter.__new__(OrinAdapter)
        a.world_map = None
        return a

    def test_no_look_at_attention_zero(self):
        a = self._adapter()
        self.assertEqual(a._loop_break_move({"canonical": _canonical(SALVAGE)}).action, "WAIT")

    def test_look_when_attention_allows(self):
        a = self._adapter()
        ctx = {"canonical": _canonical(SALVAGE, resources={**STUCK, "attention": 1})}
        self.assertEqual(a._loop_break_move(ctx).action, "LOOK")

    def test_stuck_turn_never_proposes_a_refused_convert_or_look(self):
        """decide() on m02's stuck observation, with the model and planner stubbed to the choices they made live."""
        import contextlib
        import io

        from noema_client.types import ActionProposal

        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        spec = role_for("quartermaster")
        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        a.allowed = frozenset(spec["allow"])
        a.verbs = set(spec["verbs"])
        a.supply = set(spec.get("supply") or ())
        a.default_args = dict(spec.get("args") or {})
        a._plan = lambda *_a, **_k: None
        seen_menus = []

        def ask(context, options):
            seen_menus.append([o["action"] for o in options])
            convert = next((o for o in options if o["action"] == "CONVERT"), None)
            return ActionProposal(action="CONVERT", arguments={"convert_mode": "compute"}) if convert else None

        a._ask = ask
        out = io.StringIO()
        actions = []
        with contextlib.redirect_stdout(out):
            for _ in range(3):
                actions.append(a.decide({"canonical": _canonical(SALVAGE)}).action)
        self.assertNotIn("CONVERT", actions)
        self.assertNotIn("LOOK", actions)
        self.assertTrue(all("CONVERT" not in m for m in seen_menus), seen_menus)

    def _fallback_adapter(self, generic_choice):
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        spec = role_for("quartermaster")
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

    def test_generic_fallback_convert_is_checked_like_the_menu(self):
        from noema_client.types import ActionProposal

        bare = ActionProposal(action="CONVERT", arguments={"kind": "resource", "operation": "CONVERT"})
        a = self._fallback_adapter(bare)
        out = a._role_fallback({"canonical": _canonical(SALVAGE)}, [])
        self.assertEqual(out.action, "WAIT", "no silica: the engine refuses it")
        silica = [{"amount": 2, "grade": "SOUND", "material": "SILICA_CELL"}]
        out = a._role_fallback({"canonical": _canonical(silica)}, [])
        self.assertEqual((out.action, (out.arguments or {}).get("convert_mode")), ("CONVERT", "compute"),
                         "sent with the convert_mode the generic proposal drops (D-097)")

    def test_generic_fallback_other_choices_unchanged(self):
        from noema_client.types import ActionProposal

        a = self._fallback_adapter(ActionProposal(action="WAIT"))
        self.assertEqual(a._role_fallback({"canonical": _canonical(SALVAGE)}, []).action, "WAIT")


if __name__ == "__main__":
    unittest.main()
