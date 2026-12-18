"""Decision contract tests for the isolated power delivery project."""
import importlib.util
import json
import unittest


def request(role="engineer"):
    return {"world_id": "test.reach", "genesis_id": "genesis.1", "role": role,
            "partner_id": "player.b", "observation": {
                "player_id": "player.a", "sequence": 2, "cycle": 0, "in_world": True,
                "location": {"room_id": "room.hub", "entities": [
                    {"entity_id": "entity.ore", "label": "ore", "stock_resource": "materials",
                     "harvestable": True, "stock_amount": 9}],
                    "exits": [{"direction": "north", "to_room_id": "room.site", "two_way": True}]},
                "budgets": {"energy": 80, "compute": 64, "storage": 16}, "material_lots": [],
                "trades": [], "affordances": [
                    {"action": "HARVEST", "verb": "COMMIT", "operation": "HARVEST",
                     "target_id": "entity.ore", "requires": {"energy": 2, "compute": 1}, "available": True},
                    {"action": "MOVE", "verb": "MOVE", "target_id": "north",
                     "requires": {"energy": 2}, "available": True}]}}


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires official SDK")
class SupplyTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.supply_policy import decide
        self.decide = decide

    def test_different_roles_reserve_distinct_lots(self):
        for role, amount in (("engineer", 5), ("courier", 4)):
            packet = request(role)
            first = self.decide(packet)
            self.assertEqual(first["proposal"], {"command": "COMMIT", "arguments": {
                "operation": "HARVEST", "entity_id": "entity.ore", "amount": amount}})
            self.assertEqual(first, self.decide(packet))
            packet["memory"] = json.loads(json.dumps(first["memory"]))
            self.assertEqual(self.decide(packet)["reason"], "pending")
            for field in ("genesis_id", "partner_id", "role", "world_id"):
                self.assertIsNone(self.decide({**packet, field: "other"})["proposal"])

    def test_supply_requires_viable_transport(self):
        for field, value in (("exits", []), ("entities", [])):
            packet = request()
            packet["observation"]["location"][field] = value
            self.assertIsNone(self.decide(packet)["proposal"])
        packet = request()
        packet["observation"]["location"]["exits"] *= 2
        self.assertIsNone(self.decide(packet)["proposal"])

    def test_rejected_command_is_quarantined(self):
        packet = request()
        choice = self.decide(packet)
        rejected = self.decide(dict(packet, memory=choice["memory"], outcome={
            "request_id": choice["request_id"], "ok": False, "error": {"code": "NOT_FOUND"}}))
        self.assertEqual(rejected["reason"], "rejected")
        self.assertIsNone(self.decide(dict(packet, memory=rejected["memory"]))["proposal"])

    def test_missing_or_mismatched_effect_preserves_pending(self):
        packet = request()
        choice = self.decide(packet)
        result = {"request_id": choice["request_id"], "ok": True, "settled": True,
                  "provenance": {"player_id": "player.a"}, "events": []}
        for invalid in (result, dict(result, request_id="wrong"), dict(result, settled=False)):
            decision = self.decide(dict(packet, memory=choice["memory"], outcome=invalid))
            self.assertIsNone(decision["proposal"])
            self.assertEqual(decision["memory"], choice["memory"])

    def site_packet(self, role, phase):
        packet = request(role)
        obs = packet["observation"]
        obs["location"] = {"room_id": "room.site", "entities": [
            {"entity_type": "INFRASTRUCTURE", "entity_id": "entity.gen", "condition": 100, "label": "generator"}]}
        obs["budgets"]["energy"] = 68
        obs["affordances"] = [
            {"action": "TRADE", "verb": "TRADE", "target_id": "player.b", "available": True, "requires": {"compute": 1}},
            {"action": "CONVERT", "operation": "CONVERT", "verb": "COMMIT", "convert_mode": "power",
             "available": True, "requires": {"compute": 1}}]
        packet["memory"] = {"version": 1, "sequence": 2, "phase": phase, "site": "room.site",
                            "scope": ["test.reach", "genesis.1", "player.a", "player.b", role]}
        if role == "engineer":
            packet["memory"]["generator"] = "entity.gen"
        return packet

    def test_late_courier_skips_completed_work_and_never_reoffers(self):
        packet = self.site_packet("courier", "assist")
        obs = packet["observation"]
        obs["material_lots"] = [{"material": "SALVAGE_COMPOSITE", "amount": 4}]
        obs["budgets"]["storage"] = 12
        choice = self.decide(packet)
        self.assertEqual(choice["reason"], "sell")
        self.assertEqual(choice["proposal"]["arguments"]["offered"], {"storage": 3})
        obs["sequence"] += 1
        outcome = {"request_id": choice["request_id"], "ok": True, "settled": True,
                   "provenance": {"player_id": "player.a"}, "events": [
                       {"event_type": "TRADE_PROPOSED", "sequence": 3, "payload": {
                           "trade_id": "trade.1", "proposer_id": "player.a", "counterparty_id": "player.b",
                           "offered": {"storage": 3}, "requested": {"compute": 1}, "cost_paid": {"compute": 1}}}]}
        next_choice = self.decide(dict(packet, memory=choice["memory"], outcome=outcome))
        self.assertEqual(next_choice["reason"], "offered")
        self.assertEqual(next_choice["memory"]["trade_id"], "trade.1")
        self.assertIsNone(self.decide(dict(packet, memory=next_choice["memory"]))["proposal"])

    def test_trade_only_with_named_partner_at_exact_terms(self):
        packet = self.site_packet("engineer", "buy")
        obs = packet["observation"]
        obs["affordances"].append({"action": "TRADE_ACCEPT", "verb": "TRADE", "target_id": "trade.1",
                                    "requires": {"compute": 1}, "available": True})
        offer = {"trade_id": "trade.1", "proposer_id": "player.b", "counterparty_id": "player.a",
                 "requested": {"compute": 1}, "offered": {"storage": 3}, "role": "counterparty", "status": "OPEN"}
        for invalid in (dict(offer, proposer_id="player.other"), dict(offer, requested={"compute": True}),
                        dict(offer, requested={"compute": 2}), dict(offer, offered={"storage": 2})):
            obs["trades"] = [invalid]
            self.assertIsNone(self.decide(packet)["proposal"])
        obs["trades"] = [offer]
        choice = self.decide(packet)
        self.assertEqual(choice["proposal"], {"command": "TRADE", "arguments": {
            "phase": "accept", "trade_id": "trade.1"}})

    def test_power_requires_amount_storage_and_wear_to_agree(self):
        packet = self.site_packet("engineer", "convert")
        obs = packet["observation"]
        obs["budgets"]["storage"] = 13
        choice = self.decide(packet)
        obs["sequence"] = 5
        result = {"request_id": choice["request_id"], "ok": True, "settled": True,
                  "provenance": {"player_id": "player.a"}, "observation": {"budgets": {"storage": 16, "energy": 74}},
                  "events": [{"event_type": "BUDGET_CONSUMED", "sequence": 3, "payload": {
                      "player_id": "player.a", "reason": "CONVERT", "cost_paid": {"compute": 1}}},
                      {"event_type": "RESOURCE_TRANSFER", "sequence": 4, "payload": {
                          "from_id": "entity.gen", "to_id": "player.a", "resource": "energy", "amount": 6}},
                      {"event_type": "ENTITY_UPDATE", "sequence": 5, "payload": {
                          "entity_id": "entity.gen", "set": {"condition": 99}}}]}
        for invalid in (dict(result, events=result["events"][:-1]),
                        dict(result, observation={"budgets": {"storage": 16, "energy": 75}})):
            self.assertEqual(self.decide(dict(packet, memory=choice["memory"], outcome=invalid))["memory"],
                             choice["memory"])
        credited = self.decide(dict(packet, memory=choice["memory"], outcome=result))
        self.assertEqual(credited["reason"], "powered")
        self.assertEqual(credited["memory"]["energy_delivered"], 6)
        self.assertIsNone(self.decide(dict(packet, memory=credited["memory"]))["proposal"])
