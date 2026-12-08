"""D-106: the 40-option cap ran in raw observation order and cut role work in crowded rooms.

Live (last 600 turns per member, 2026-11-29 ~11:00Z), crowded Civic Exchange with 13 Players present:
- m02 (quartermaster) saw a median of 122 raw affordances per turn; 42 passed the role filter, and `_options` kept
  the first 40 in observation order. Per capped turn the kept 40 held 13.4 per-Player `trade <handle>` entries and
  11.7 SUPPLY entries. A power CONVERT m02 could use (energy median 4) was past entry 40 on 341 of the 346 capped
  turns, so the model, the role fallback (D-100's CONVERT lookup) and the planner never saw it.
- m01 (founder): 125 of 600 turns capped. AGREEMENT_FORM was past entry 40 on all of them, behind up to 39
  ORG_MEMBER_ADD entries (one per Player present) that `refine` then drops for every non-cohort Player.

Change: `_options` keeps every entry that passes the role filter, up to a 256-entry safety bound (the most observed
is 148). The model's own menu is unchanged: `_ask` still sends at most 24 entries, after hiding planner-only verbs.
"""
from __future__ import annotations

import importlib.util
import unittest

from noema_orin import orin_adapter
from noema_orin.orin_adapter import _options
from noema_orin.roles import role_for

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
OPTIONS_SAFETY_CAP = getattr(orin_adapter, "OPTIONS_SAFETY_CAP", 256)

HOME = "org.reach-compact.34df3bb5"
RES = {"attention": 8, "compute": 64, "energy": 4, "influence": 0, "storage": 4}
CONVERT_POWER = {"action": "CONVERT", "available": True, "cmd": "convert power", "convert_mode": "power",
                 "kind": "resource", "label": "Convert cargo to power", "operation": "CONVERT",
                 "requires": {"compute": 1}, "verb": "COMMIT"}
FULFILL = {"action": "TRADE", "available": True, "cmd": "fulfill listing.aff795cc", "kind": "social",
           "label": "Fulfill BUY_ORDER at Barter Stall", "listing_id": "listing.aff795cc", "listing_kind": "BUY_ORDER",
           "phase": "fulfill", "requires": {"compute": 1}, "stall_id": "entity.barter-stall.a1f880c3",
           "target_id": "listing.aff795cc", "verb": "TRADE"}


def _handles(n):
    return [f"visitor{i:02d}" for i in range(n)]


def _p2p_trade(h):
    return {"action": "TRADE", "available": True, "cmd": f"trade {h} offer=energy:1 want=energy:1", "kind": "social",
            "label": f"Trade with {h}", "requires": {"compute": 1}, "target_id": f"player.{h}", "target_label": h,
            "verb": "TRADE"}


def _supply(h):
    return {"acting_for": HOME, "action": "SUPPLY", "available": True, "cmd": f"supply player.{h} energy", "kind": "org",
            "label": f"Supply energy to {h}", "operation": "SUPPLY", "player_id": f"player.{h}",
            "requires": {"compute": 1}, "resource": "energy", "target_id": f"player.{h}"}


def _member_add(h):
    return {"action": "ORG_MEMBER_ADD", "available": True, "cmd": f"org invite {h}", "kind": "org", "org_id": HOME,
            "label": f"Invite {h}", "operation": "ORG_MEMBER_ADD", "target_id": f"player.{h}", "target_label": h}


def _inspect(i):
    return {"action": "INSPECT", "available": True, "kind": "primary", "label": f"Inspect thing {i}",
            "target_id": f"entity.thing-{i}"}


def _moves():
    return [{"action": "MOVE", "available": True, "kind": "move", "label": f"Go {d}", "target_id": d}
            for d in ("north", "south", "east", "west")]


def _quartermaster_room(players=13):
    """m02's observed order: INSPECTs, HARVEST, MOVEs, a TRADE per Player, a SUPPLY per Player, then CONVERT."""
    affs = [_inspect(i) for i in range(9)]
    affs.append({"action": "HARVEST", "available": True, "kind": "resource", "label": "Harvest salvage cache",
                 "operation": "HARVEST", "target_id": "entity.salvage-cache", "requires": {"energy": 1}})
    affs += _moves() + [_p2p_trade(h) for h in _handles(players)] + [_supply(h) for h in _handles(players)]
    affs += [FULFILL, CONVERT_POWER, {"action": "WAIT", "available": True, "kind": "utility", "label": "Wait"}]
    return {"resources": dict(RES), "material_lots": [], "affordances": affs,
            "location": {"room_id": "room.civic-exchange", "exits": []}}


def _founder_room(players=39):
    """m01's observed order: INSPECTs, MOVEs, an ORG_MEMBER_ADD per Player present, then the colocated agreement."""
    hs = _handles(players)
    affs = [_inspect(i) for i in range(9)] + _moves() + [_member_add(h) for h in hs]
    affs.append({"action": "AGREEMENT_FORM", "available": True, "agreement_type": "MUTUAL_AID", "kind": "org",
                 "label": "Form mutual aid with visitor00", "player_id": "player.visitor00",
                 "target_id": "player.visitor00"})
    return {"resources": dict(RES), "affordances": affs,
            "players_here": [{"player_id": f"player.{h}", "handle": h} for h in hs],
            "organizations": [{"org_id": HOME, "my_role": "founder", "members": [], "offices": []}],
            "location": {"room_id": "room.civic-exchange", "exits": []}}


class OptionsList(unittest.TestCase):
    def setUp(self):
        self.qm = frozenset(role_for("quartermaster")["allow"])

    def test_quartermaster_sees_convert_in_a_crowded_room(self):
        actions = [o["action"] for o in _options(_quartermaster_room(), self.qm)]
        self.assertIn("CONVERT", actions)
        self.assertIn("WAIT", actions)

    def test_small_rooms_are_unchanged(self):
        c = _quartermaster_room(players=2)
        opts = _options(c, self.qm)
        self.assertEqual([o["raw"] for o in opts], c["affordances"], "nothing reordered or cut")
        self.assertEqual([o["i"] for o in opts], list(range(len(opts))))

    def test_a_pathological_observation_stays_bounded(self):
        c = {"resources": dict(RES), "affordances": [_inspect(i) for i in range(1000)]}
        self.assertEqual(len(_options(c, self.qm)), OPTIONS_SAFETY_CAP)


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class CrowdedRoomDecisions(unittest.TestCase):
    def _adapter(self, role):
        from noema_orin.orin_adapter import OrinAdapter

        spec = role_for(role)
        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        a.allowed = frozenset(spec["allow"])
        a.verbs = set(spec["verbs"])
        a.supply = set(spec.get("supply") or ())
        a.builds = tuple(spec.get("builds") or ())
        a.default_args = dict(spec.get("args") or {})
        a.memory = None
        a.recent = []
        return a

    def test_founder_menu_keeps_the_agreement_behind_many_invites(self):
        menu = self._adapter("founder")._menu({"canonical": _founder_room()})
        self.assertIn("AGREEMENT_FORM", [o["action"] for o in menu])
        self.assertNotIn("ORG_MEMBER_ADD", [o["action"] for o in menu], "refine drops non-cohort invites")

    def test_model_menu_is_still_at_most_24_and_holds_the_convert(self):
        a = self._adapter("quartermaster")
        sent = {}

        def chat(system, user, **kw):
            import json

            sent["options"] = json.loads(user)["options"]
            pick = next((o["i"] for o in sent["options"] if o["action"] == "CONVERT"), None)
            return {"choice": pick, "reason_code": "role_work"}

        a._chat = chat
        prop = a._ask({"canonical": _quartermaster_room()}, a._menu({"canonical": _quartermaster_room()}))
        self.assertLessEqual(len(sent["options"]), 24)
        self.assertNotIn("TRADE", {o["action"] for o in sent["options"]}, "TRADE stays planner-only")
        self.assertIn("CONVERT", {o["action"] for o in sent["options"]})
        self.assertEqual(getattr(prop, "action", None), "CONVERT")
        self.assertEqual((prop.arguments or {}).get("convert_mode"), "power")

    def test_generic_convert_is_sent_with_its_mode_in_a_crowded_room(self):
        """D-100's guard re-reads `_options` for the role menu's CONVERT. Under the old cap it found none here, so a
        generic CONVERT pick became a WAIT."""
        from noema_client.types import ActionProposal

        a = self._adapter("quartermaster")

        class Generic:
            def decide(self, _context):
                return ActionProposal(action="CONVERT")

        a.fallback = Generic()
        prop = a._role_fallback({"canonical": _quartermaster_room()}, [])
        self.assertEqual(prop.action, "CONVERT")
        self.assertEqual((prop.arguments or {}).get("convert_mode"), "power")


if __name__ == "__main__":
    unittest.main()
