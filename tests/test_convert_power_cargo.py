"""D-160 (replaces D-109's cargo check): a power CONVERT is offered exactly when the engine marks it available.

D-109 found the engine advertising power CONVERT on budgets alone: m02 sent 35 in 11-29's canary and 11 were refused
BUDGET_EXCEEDED ("Convert power requires 2 SILICA_CELL or 3 cargo in hold"). The adapter re-checked the hold itself as
16 - storage, and assumed a cargo rig made the hold 24. Noema #990 (1d8b3f61) moved the check into the affordance: at
ENGINE_PIN, `available` requires 2 SILICA_CELL in the reconciled lots or 3 unreserved cargo excluding item bulk, plus
compute 1 and energy below 80 (actions.ts:5966-5987). A rig makes the hold 22 (items.ts:26). The adapter now trusts
`available` and copies none of it.
"""
from __future__ import annotations

import unittest

CONVERT_POWER = {"action": "CONVERT", "available": True, "cmd": "convert power", "convert_mode": "power",
                 "kind": "resource", "label": "Convert cargo to power", "operation": "CONVERT",
                 "requires": {"compute": 1}, "verb": "COMMIT"}
CONVERT_POWER_EMPTY = {**CONVERT_POWER, "available": False,
                       "reason": "Requires compute 1, 2 SILICA_CELL or 3 cargo, and energy < 80."}
SALVAGE = [{"amount": 35, "grade": "SOUND", "material": "SALVAGE_COMPOSITE", "origin_room_id": "room.civic-exchange"}]
FULL = {"attention": 6, "compute": 46, "energy": 26, "influence": 40, "storage": 14}


def _canonical(convert, lots=(), resources=None, equipment=None):
    return {"resources": dict(resources or FULL), "material_lots": list(lots), "equipment": equipment or {},
            "affordances": [convert, {"action": "WAIT", "available": True}],
            "location": {"room_id": "room.civic-exchange", "exits": [
                {"direction": "north", "to_room_id": "room.relay-quarter"}]}}


class PowerFollowsTheEngine(unittest.TestCase):
    def _menu(self, canonical):
        from noema_orin.orin_adapter import _options
        from noema_orin.roles import role_for

        return [o["action"] for o in _options(canonical, frozenset(role_for("quartermaster")["allow"]))]

    def test_menu_drops_power_the_engine_marks_unavailable(self):
        self.assertEqual(self._menu(_canonical(CONVERT_POWER_EMPTY, [], {**FULL, "storage": 16})), ["WAIT"])

    def test_menu_keeps_power_the_engine_marks_available(self):
        self.assertEqual(self._menu(_canonical(CONVERT_POWER, SALVAGE, {**FULL, "storage": 2})), ["CONVERT", "WAIT"])

    def test_the_adapter_does_not_re_count_the_hold(self):
        """Free storage 15 is 1 unit by the old 16 - storage rule, but the engine decides; with a rig the hold is 22."""
        self.assertEqual(self._menu(_canonical(CONVERT_POWER, [], {**FULL, "storage": 15})), ["CONVERT", "WAIT"])
        rig = {"tool": {"item": "cargo_rig"}}
        self.assertEqual(self._menu(_canonical(CONVERT_POWER_EMPTY, SALVAGE, {**FULL, "storage": 20}, rig)), ["WAIT"])


if __name__ == "__main__":
    unittest.main()
