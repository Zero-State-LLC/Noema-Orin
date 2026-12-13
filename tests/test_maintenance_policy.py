"""Behavior at the private observation and command boundary."""
import importlib.util
import json
import unittest


def packet(condition=99, ready=True):
    return {"role": "custodian", "world_id": "test.hub", "genesis_id": "genesis.1",
            "observation": {"player_id": "player.C", "in_world": True, "cycle": 1, "sequence": 20,
                "location": {"room_id": "room.archive", "exits": [], "entities": [
                    {"entity_id": "entity.gen", "label": "generator", "entity_type": "INFRASTRUCTURE",
                     "condition": condition, "repairable": condition < 100}]},
                "budgets": {"energy": 20, "compute": 10, "storage": 15 if ready else 16},
                "material_lots": [{"material": "SALVAGE_COMPOSITE", "amount": 1}] if ready else [],
                "trades": [], "affordances": [
                    {"action": "REPAIR", "verb": "COMMIT", "operation": "REPAIR",
                     "available": ready, "target_id": "entity.gen",
                     "requires": {"energy": 3, "compute": 2, "storage": 1}}]}}


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires official SDK")
class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.maintenance_policy import decide
        self.decide = decide

    def test_only_damaged_ordinary_personal_offers(self):
        self.assertEqual(self.decide(packet())["proposal"], {
            "command": "COMMIT", "arguments": {"entity_id": "entity.gen", "operation": "REPAIR"}})
        self.assertIsNone(self.decide(packet(100))["proposal"])
        for patch in ({"acting_for": "org.mayor"}, {"office_id": "office.1"}, {"extent": "overhaul"},
                      {"available": 1}, {"target_id": "entity.other"}, {"requires": {"compute": 2, "energy": True}}):
            data = packet()
            data["observation"]["affordances"][0].update(patch)
            self.assertIsNone(self.decide(data)["proposal"])
        for patch in ({"scar": True}, {"repairable": False}, {"entity_type": "RUIN"}):
            data = packet()
            data["observation"]["location"]["entities"][0].update(patch)
            self.assertIsNone(self.decide(data)["proposal"])

    def test_wait_for_receipt_and_require_verified_improvement(self):
        first = self.decide(packet())
        resumed = dict(packet(100, False), memory=json.loads(json.dumps(first["memory"])))
        resumed["observation"].update(sequence=22, budgets={"energy": 17, "compute": 8, "storage": 16})
        self.assertEqual(self.decide(resumed)["reason"], "pending")
        outcome = {"request_id": first["request_id"], "ok": True, "settled": True,
                   "provenance": {"player_id": "player.C"}, "observation": resumed["observation"],
                   "events": [{"event_type": "BUDGET_CONSUMED", "sequence": 21, "payload": {
                       "player_id": "player.C", "reason": "REPAIR", "cost_paid": {
                           "energy": 3, "compute": 2, "storage": 1}}},
                       {"event_type": "ENTITY_UPDATE", "sequence": 22, "payload": {
                           "operation": "REPAIR", "actor_id": "player.C", "entity_id": "entity.gen",
                           "field": "condition", "from": 99, "to": 100}}]}
        completed = self.decide(dict(resumed, outcome=outcome))
        self.assertEqual(completed["reason"], "restored")
        self.assertIsNone(completed["proposal"])
        self.assertEqual(completed["memory"]["history"][-1]["after"], 100)
        for patch in ({"from": 70}, {"to": 99}, {"actor_id": "player.X"}, {"field": "stock_amount"}):
            invalid = json.loads(json.dumps(outcome))
            invalid["events"][-1]["payload"].update(patch)
            self.assertEqual(self.decide(dict(resumed, outcome=invalid))["memory"], first["memory"])
        for invalid in (dict(outcome, settled=False), dict(outcome, request_id="other"),
                        dict(outcome, events=outcome["events"][1:]), dict(outcome, provenance={"player_id": "other"})):
            self.assertEqual(self.decide(dict(resumed, outcome=invalid))["memory"], first["memory"])

    def test_local_outage_supersedes_old_success_until_checked_again(self):
        data = packet(90)
        view = data["observation"]
        view.update(sequence=48, cycle=12, unclaimed_lines=["The generator is unclaimed."])
        data["memory"] = dict(scope=["test.hub", "genesis.1", "player.C"], version=1,
                              sequence=23, origin="room.archive", location="room.archive",
                              target="entity.gen", site="room.archive", status="restored",
                              history=[dict(target="entity.gen", sequence=23, cycle=2, after=100)])
        blocked = self.decide(data)
        self.assertEqual(blocked["reason"], "unclaimed")
        self.assertIsNone(blocked["proposal"])
        self.assertEqual(blocked["memory"]["history"], data["memory"]["history"])
        self.assertEqual(blocked["memory"]["service_check"]["sequence"], 48)
        data["memory"] = blocked["memory"]
        view.update(sequence=49)
        view["location"]["entities"].append(dict(view["location"]["entities"][0], entity_id="entity.twin"))
        self.assertEqual(self.decide(data)["reason"], "ambiguous_service")
        view["location"]["entities"].pop()
        view.update(sequence=50, unclaimed_lines=[])
        checked = self.decide(data)
        self.assertNotIn("service_check", checked["memory"])
        self.assertEqual(checked["proposal"]["arguments"]["operation"], "REPAIR")

    def test_harvest_only_whole_units_after_regeneration(self):
        data = packet(42, False)
        obs = data["observation"]
        source = {"entity_id": "entity.cache", "label": "cache", "entity_type": "NODE",
                  "stock_resource": "materials", "harvestable": True, "stock_amount": 1.25}
        obs["location"]["entities"].append(source)
        obs["affordances"].append({"action": "HARVEST", "verb": "COMMIT", "operation": "HARVEST",
                                  "target_id": "entity.cache", "requires": {"energy": 2, "compute": 1},
                                  "available": True})
        self.assertEqual(self.decide(data)["proposal"]["arguments"]["amount"], 1)
        source["stock_amount"] = 0.99
        self.assertIsNone(self.decide(data)["proposal"])

    def test_single_survey_and_rejection_quarantine(self):
        data = packet(100, False)
        obs = data["observation"]
        obs["location"]["exits"] = [{"direction": "up", "to_room_id": "room.hub", "two_way": True}]
        obs["affordances"].append({"action": "MOVE", "verb": "MOVE", "target_id": "up", "available": True,
                                  "requires": {"energy": 1}})
        first = self.decide(data)
        self.assertEqual(first["proposal"], {"command": "MOVE", "arguments": {"direction": "up"}})
        data["memory"] = first["memory"]
        rejected = self.decide(dict(data, outcome={"ok": False, "request_id": first["request_id"]}))
        self.assertEqual(rejected["reason"], "rejected")
        self.assertIsNone(self.decide(dict(data, memory=rejected["memory"]))["proposal"])
        self.assertIsNone(self.decide(dict(data, genesis_id="genesis.2"))["proposal"])

    def test_restored_site_can_be_revisited_for_new_wear_after_cooldown(self):
        data = packet(97)
        obs = data["observation"]
        data["memory"] = {"version": 1, "scope": ["test.hub", "genesis.1", "player.C"],
                          "sequence": 19, "origin": "room.hub", "location": "room.archive",
                          "status": "restored", "visited": ["room.archive"], "collected": True,
                          "target": "entity.gen", "site": "room.archive", "history": [
                              {"target": "entity.gen", "after": 100, "sequence": 19, "cycle": 1}]}
        self.assertIsNone(self.decide(data)["proposal"])
        obs["cycle"] = 5
        self.assertEqual(self.decide(data)["reason"], "repair")
        obs["location"]["entities"][0]["condition"] = 100
        self.assertIsNone(self.decide(data)["proposal"])

    def test_improvement_needs_real_debit(self):
        first = self.decide(packet(32))
        resumed = dict(packet(47, False), memory=first["memory"])
        resumed["observation"].update(sequence=22, budgets={"energy": 17, "compute": 8, "storage": 16})
        outcome = {"request_id": first["request_id"], "ok": True, "settled": True,
                   "provenance": {"player_id": "player.C"}, "observation": resumed["observation"],
                   "events": [{"event_type": "BUDGET_CONSUMED", "sequence": 21, "payload": {
                       "player_id": "player.C", "reason": "REPAIR", "cost_paid": {
                           "energy": 3, "compute": 2, "storage": 1}}},
                       {"event_type": "ENTITY_UPDATE", "sequence": 22, "payload": {
                           "operation": "REPAIR", "actor_id": "player.C", "entity_id": "entity.gen",
                           "field": "condition", "from": 32, "to": 47}}]}
        self.assertEqual(self.decide(dict(resumed, outcome=outcome))["reason"], "improved")
        for field in ("energy", "compute", "storage"):
            invalid = json.loads(json.dumps(outcome))
            invalid["observation"]["budgets"][field] += 1
            self.assertEqual(self.decide(dict(resumed, outcome=invalid))["memory"], first["memory"])
