"""Planner-only offers must not strand a resident's fallback menu."""
import importlib.util
import unittest

from noema_orin.orin_adapter import OrinAdapter
from noema_orin.roles import role_for


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "needs noema-client")
class RouteMenuRecoveryTests(unittest.TestCase):
    def test_planner_only_trade_and_held_focus_preserve_remaining_move(self):
        spec = role_for("surveyor")
        ad = OrinAdapter(base_url="http://example.invalid", model="unused", brief="")
        ad.allowed = frozenset(spec["allow"])
        ad.verbs = set(spec["verbs"])
        ad.held_tracks = ["surveyor", "explorer"]
        ad.focus_tracks = ("surveyor", "explorer")
        canonical = {
            "resources": {"energy": 14, "attention": 2, "storage": 7},
            "location": {"room_id": "room.civic-exchange", "exits": [
                {"direction": "down", "to_room_id": "room.archive"},
            ]},
            "affordances": [
                {"action": "INSPECT", "target_id": "entity.fixture", "available": True},
                {"action": "MOVE", "target_id": "down", "available": True, "requires": {"energy": 1}},
                {"action": "TRADE", "target_id": "player.fixture", "available": True},
                {"action": "FOCUS", "target_id": "surveyor", "available": True},
                {"action": "FOCUS", "target_id": "explorer", "available": True},
                {"action": "WAIT", "available": True},
            ],
        }
        context = {"canonical": canonical}
        menu = ad._menu(context)
        self.assertIn("TRADE", [o["action"] for o in menu])  # still available to the planner
        self.assertIn("MOVE", [o["action"] for o in menu])
        proposal = ad._role_fallback(context, menu)
        self.assertEqual((proposal.action, proposal.target_id), ("MOVE", "down"))

        # Genuine affordable work still takes precedence over leaving the room.
        canonical["affordances"].append({
            "action": "REPAIR", "target_id": "entity.damaged-fixture", "available": True,
        })
        work_menu = ad._menu(context)
        self.assertIn("REPAIR", [o["action"] for o in work_menu])
        self.assertNotIn("MOVE", [o["action"] for o in work_menu])
