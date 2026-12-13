"""Read-only observation windows and scoped recovery for the reserve builder."""
import importlib.util
import json
import unittest


def packet(cycle=7, sequence=20, *, owner="player.origin", target="project.gantry", cargo=False):
    return {"role": "relief", "world_id": "test.frontier", "genesis_id": "genesis.1", "observation": {
        "player_id": "player.reserve", "sequence": sequence, "cycle": cycle, "in_world": True,
        "location": {"room_id": "room.hub", "exits": [], "entities": [
            {"entity_id": "entity.ore", "stock_resource": "materials", "stock_amount": 1.2, "harvestable": True},
            {"entity_id": target, "entity_type": "PROJECT", "label": "annex gantry"}]},
        "budgets": {"energy": 78 if cargo else 80, "compute": 63 if cargo else 64, "storage": 15 if cargo else 16},
        "trades": [], "material_lots": [{"amount": 1}] if cargo else [],
        "affordances": [{"action": "HARVEST", "verb": "COMMIT", "operation": "HARVEST", "available": True,
                         "target_id": "entity.ore", "requires": {"energy": 2, "compute": 1}},
                        {"action": "BUILD", "verb": "BUILD", "operation": "BUILD_CONTRIBUTE",
                         "target_id": target, "target_label": "annex gantry", "direction": "up",
                         "player_id": owner, "available": cargo,
                         "reason": None if cargo else "You do not have materials in hold.", "requires": {"energy": 2, "compute": 1, "storage": 1}}]}}


def complete(data):
    obs = data["observation"]
    obs["location"]["exits"].append({"direction": "up", "to_room_id": "room.deck",
                                    "to_room_name": "Workshop Annex", "two_way": True})
    obs["affordances"].pop()
    return data


def receipt(choice, obs, events):
    return {"ok": True, "settled": True, "request_id": choice["request_id"], "observation": obs,
            "provenance": {"player_id": obs["player_id"]}, "events": [
                {"event_type": kind, "sequence": obs["sequence"] - len(events) + i + 1, "payload": fields}
                for i, (kind, fields) in enumerate(events)]}


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires official SDK")
class ReliefTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.relief_policy import decide
        self.choose = decide
        first = decide(packet())
        self.assertIsNone(first["proposal"])
        self.history = json.loads(json.dumps(first["memory"]))

    def test_wait_two_cycles_through_restart_and_high_activity(self):
        self.assertEqual(self.history["first_seen"], 7)
        for cycle, seq in [(7, 100), (8, 150)]:
            result = self.choose(dict(packet(cycle, seq), memory=self.history))
            self.assertIsNone(result["proposal"])
            self.history = result["memory"]
        eligible = dict(packet(9, 151), memory=self.history)
        choice = self.choose(eligible)
        self.assertEqual(choice, self.choose(eligible))
        self.assertEqual(choice["proposal"], {"command": "COMMIT", "arguments": {
            "operation": "HARVEST", "amount": 1, "entity_id": "entity.ore"}})
        self.assertEqual(self.choose(dict(packet(10, 200), memory=choice["memory"]))["reason"], "pending")

    def test_new_owner_different_project_missing_visibility_and_progress_restart_window(self):
        changed = packet(9, 22)
        changed["observation"]["location"]["entities"][-1]["condition"] = 91
        for data in [packet(9, 22, owner="player.other"), packet(9, 22, target="project.other"), changed]:
            decision = self.choose(dict(data, memory=self.history))
            self.assertIsNone(decision["proposal"])
            self.assertEqual(decision["memory"]["first_seen"], 9)
        missing = packet(8, 21)
        missing["observation"]["affordances"].pop()
        reset = self.choose(dict(missing, memory=self.history))
        self.assertIsNone(self.choose(dict(packet(9, 22), memory=reset["memory"]))["proposal"])

    def test_early_completion_stale_frames_and_self_assignment_never_trigger_gathering(self):
        for data in [complete(packet(8, 21)), packet(9, 22, owner="player.reserve"),
                     packet(6, 21), packet(9, 19), packet(9, 20), dict(packet(9, 22), genesis_id="other")]:
            self.assertIsNone(self.choose(dict(data, memory=self.history))["proposal"])

    def test_receipt_reconciliation_and_handoff(self):
        gather = self.choose(dict(packet(9, 22), memory=self.history))
        next_packet = packet(9, 25, cargo=True)
        actor = "player.reserve"
        result = receipt(gather, next_packet["observation"], [
            ("BUDGET_CONSUMED", {"player_id": actor, "reason": "HARVEST", "cost_paid": {"energy": 2, "compute": 1}}),
            ("RESOURCE_TRANSFER", {"kind": "harvest", "resource": "materials", "from_id": "entity.ore",
                                   "to_id": actor, "amount": 1}),
            ("ENTITY_UPDATE", {"entity_id": "entity.ore", "field": "stock_amount", "operation": "HARVEST"})])
        for data in [complete(packet(9, 28, cargo=True)), packet(9, 28, owner="player.other", cargo=True)]:
            stale = self.choose(dict(data, memory=gather["memory"], outcome=result))
            self.assertIsNone(stale["proposal"])
            self.assertEqual(stale["memory"]["phase"], "stood_down")
        assist = self.choose(dict(next_packet, memory=gather["memory"], outcome=result))
        self.assertEqual(assist["proposal"], {"command": "BUILD", "arguments": {
            "operation": "BUILD_CONTRIBUTE", "entity_id": "project.gantry"}})
        after = complete(packet(9, 28))
        after["observation"]["budgets"].update(energy=76, compute=62)
        outcome = receipt(assist, after["observation"], [
            ("BUDGET_CONSUMED", {"player_id": actor, "reason": "BUILD_CONTRIBUTE",
                                 "cost_paid": {"energy": 2, "compute": 1, "storage": 1}}),
            ("ENTITY_UPDATE", {"entity_id": "project.gantry", "actor_id": actor, "room_id": "room.hub",
                               "operation": "BUILD_CONTRIBUTE", "completed": True, "set": {"in_progress": False}}),
            ("ROOM_COMMISSIONED", {"room_id": "room.deck", "parent_room_id": "room.hub",
                                   "direction": "up", "actor_id": actor, "project_id": "project.gantry"})])
        for bad in [dict(outcome, settled=False), dict(outcome, request_id="wrong"),
                    dict(outcome, events=outcome["events"][:-1])]:
            unresolved = self.choose(dict(after, memory=assist["memory"], outcome=bad))
            self.assertIsNone(unresolved["proposal"])
            self.assertEqual(unresolved["memory"], assist["memory"])
        final = self.choose(dict(after, memory=assist["memory"], outcome=outcome))
        self.assertEqual(final["memory"]["phase"], "commissioned")
        self.assertEqual(final["memory"]["owner"], "player.origin")
        self.assertIsNone(self.choose(dict(packet(13, 41), memory=final["memory"]))["proposal"])

    def test_restricted_or_ambiguous_offer_never_spends(self):
        for mutation in [{"reason": "Restricted."}, {"acting_for": "org.test"}, {"available": True},
                         {"requires": {"energy": 1}}, {"creator_id": "player.other"}]:
            data = packet(9, 23)
            data["observation"]["affordances"][-1].update(mutation)
            self.assertIsNone(self.choose(dict(data, memory=self.history))["proposal"])

    def test_rejection_prevents_further_spending(self):
        gather = self.choose(dict(packet(9, 24), memory=self.history))
        rejection = {"request_id": gather["request_id"], "ok": False, "settled": False}
        rejected = self.choose(dict(packet(9, 25), memory=gather["memory"], outcome=rejection))
        self.assertEqual(rejected["memory"]["phase"], "rejected")
        self.assertIsNone(self.choose(dict(packet(18, 33), memory=rejected["memory"]))["proposal"])
