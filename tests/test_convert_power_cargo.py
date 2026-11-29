"""D-109: don't offer a power CONVERT the hold can't feed (3 cargo, or 2 SILICA_CELL).

D-100 checked only compute mode, because no power CONVERT had been refused: with the old 40-entry cap the power CONVERT
rarely reached m02's menu. D-106 lifted the cap, and from 14:06Z to 15:54Z on 11-29 m02 sent 35 power CONVERTs, all
chosen by the model. 11 were refused BUDGET_EXCEEDED ("Convert power requires 2 SILICA_CELL or 3 cargo in hold"), all
with free storage 14 to 16 of 16, that is 0 to 2 cargo. Six of them landed in one canary session, whose rejection rate
(0.2333 > 0.15) rolled back and quarantined m02's candidate at 15:13Z.

The engine (world-actions.ts, CONVERT power) takes 2 SILICA_CELL from the reconciled lots, else needs occupied cargo
(capacity - free storage - carried item bulk - trade reservations) of at least 3. From the observation: with no
equipment the capacity is 16 and no item bulk is carried, so occupied cargo is 16 - storage. Trade reservations aren't
observed (they can only make the engine refuse more). With equipment the capacity may be 24, so the CONVERT stays on
offer, as do an unreadable storage or lot list. Over every power CONVERT in m02's retained logs (34 with an outcome),
the rule keeps all 23 that converted and drops all 11 that were refused for cargo.
"""
from __future__ import annotations

import unittest

CONVERT_POWER = {"action": "CONVERT", "available": True, "cmd": "convert power", "convert_mode": "power",
                 "kind": "resource", "label": "Convert cargo to power", "operation": "CONVERT",
                 "requires": {"compute": 1}, "verb": "COMMIT"}
SALVAGE = [{"amount": 35, "grade": "SOUND", "material": "SALVAGE_COMPOSITE", "origin_room_id": "room.civic-exchange"}]
FULL = {"attention": 6, "compute": 46, "energy": 26, "influence": 40, "storage": 14}


def _canonical(lots, resources=None, affordances=None):
    return {"resources": dict(resources or FULL), "material_lots": lots,
            "affordances": list(affordances or [CONVERT_POWER, {"action": "WAIT", "available": True}]),
            "location": {"room_id": "room.civic-exchange", "exits": [
                {"direction": "north", "to_room_id": "room.relay-quarter"}]}}


class PowerNeedsThreeCargo(unittest.TestCase):
    def test_power_with_two_cargo_is_not_offered(self):
        from noema_orin.orin_adapter import _convert_has_material

        # m02 15:00:00Z: free storage 14 of 16, lots list 2 SALVAGE_COMPOSITE -> refused BUDGET_EXCEEDED
        two = [{"amount": 2, "grade": "SOUND", "material": "SALVAGE_COMPOSITE"}]
        self.assertFalse(_convert_has_material(CONVERT_POWER, _canonical(two, FULL)))
        self.assertFalse(_convert_has_material(CONVERT_POWER, _canonical([], {**FULL, "storage": 16})))
        self.assertFalse(_convert_has_material(CONVERT_POWER, _canonical(SALVAGE, {**FULL, "storage": 15})),
                         "the hold, not a stale lot list, decides: lots are squared to the hold first")

    def test_power_with_three_cargo_is_offered(self):
        from noema_orin.orin_adapter import _convert_has_material

        # m02 14:50:02Z: free storage 13 of 16 -> converted 3 cargo into +6 energy
        three = [{"amount": 3, "grade": "SOUND", "material": "SALVAGE_COMPOSITE"}]
        self.assertTrue(_convert_has_material(CONVERT_POWER, _canonical(three, {**FULL, "storage": 13})))
        self.assertTrue(_convert_has_material(CONVERT_POWER, _canonical(SALVAGE, {**FULL, "storage": 0})))

    def test_two_silica_feed_power_without_cargo(self):
        from noema_orin.orin_adapter import _convert_has_material

        silica = [{"amount": 2, "grade": "SOUND", "material": "SILICA_CELL"}]
        self.assertTrue(_convert_has_material(CONVERT_POWER, _canonical(silica, {**FULL, "storage": 14})))

    def test_unknowns_stay_on_offer(self):
        from noema_orin.orin_adapter import _convert_has_material

        rig = {**_canonical([], {**FULL, "storage": 16}), "equipment": {"cargo_rig": "item.rig.1"}}
        self.assertTrue(_convert_has_material(CONVERT_POWER, rig), "a cargo rig makes the capacity 24")
        no_storage = _canonical([], {k: v for k, v in FULL.items() if k != "storage"})
        self.assertTrue(_convert_has_material(CONVERT_POWER, no_storage), "no storage reading")
        self.assertTrue(_convert_has_material(CONVERT_POWER, {"resources": {**FULL, "storage": 16}}),
                        "no lot list observed")

    def test_menu_drops_power_on_an_empty_hold(self):
        from noema_orin.orin_adapter import _options
        from noema_orin.roles import role_for

        allowed = frozenset(role_for("quartermaster")["allow"])
        aff = [CONVERT_POWER, {"action": "WAIT", "available": True}]
        empty = _canonical([], {**FULL, "storage": 16}, affordances=aff)
        self.assertEqual([o["action"] for o in _options(empty, allowed)], ["WAIT"])
        loaded = _canonical(SALVAGE, {**FULL, "storage": 2}, affordances=aff)
        self.assertEqual([o["action"] for o in _options(loaded, allowed)], ["CONVERT", "WAIT"])


if __name__ == "__main__":
    unittest.main()
