"""Exercise the private patrol boundary with synthetic receipts, never production data."""
import copy
import importlib.util
import json
import unittest

ORIGIN, SITE, ACTOR = "room.hub", "room.archive", "player.L"
SOURCE, TARGET = "entity.source", "entity.generator"
SCOPE = ["test.hub", "genesis.1", ACTOR]
REPAIR = {"energy": 3, "compute": 2, "storage": 1}
GATHER = {"energy": 2, "compute": 1}


def event(seq, event_type, **payload):
    return {"sequence": seq, "event_type": event_type, "payload": payload}


def observed(room, seq, energy, compute, free):
    return {"cycle": 1, "location": {"room_id": room, "entities": [], "exits": []},
            "player_id": ACTOR, "sequence": seq, "in_world": True, "trades": [], "affordances": [],
            "material_lots": [] if free == 16 else [{"amount": 1}],
            "budgets": {"energy": energy, "compute": compute, "storage": free}}


def receipt(obs, *events):
    return {"request_id": "upkeep." + str(obs["sequence"]), "settled": True, "ok": True,
            "observation": obs, "events": list(events), "provenance": {"player_id": ACTOR}}


def trial():
    harvested = receipt(observed(ORIGIN, 13, 76, 63, 15),
        event(11, "BUDGET_CONSUMED", reason="HARVEST", cost_paid=GATHER, player_id=ACTOR),
        event(12, "RESOURCE_TRANSFER", kind="harvest", from_id=SOURCE, to_id=ACTOR, resource="materials", amount=1),
        event(13, "ENTITY_UPDATE", entity_id=SOURCE, field="stock_amount", operation="HARVEST"))
    moved = receipt(observed(SITE, 14, 74, 63, 15),
        event(14, "MOVE", player_id=ACTOR, direction="down", to=SITE, cost_paid={"energy": 2}, **{"from": ORIGIN}))
    repaired = receipt(observed(SITE, 16, 71, 61, 16),
        event(15, "BUDGET_CONSUMED", reason="REPAIR", cost_paid=REPAIR, player_id=ACTOR),
        event(16, "ENTITY_UPDATE", entity_id=TARGET, actor_id=ACTOR, field="condition", operation="REPAIR",
              to=100, **{"from": 99}))
    repaired["observation"]["location"]["entities"] = [{"entity_id": TARGET, "condition": 100}]
    paid = {"site": SITE, "target": TARGET, "sequence": 16, "cycle": 1, "before": 99, "after": 100, "paid": REPAIR}
    memory = {"version": 1, "scope": SCOPE, "origin": ORIGIN, "location": SITE, "site": SITE,
              "target": TARGET, "status": "restored", "history": [paid], "sequence": 16}
    obs = observed(ORIGIN, 30, 70, 61, 16)
    obs["location"].update(entities=[{"entity_id": SOURCE, "stock_resource": "materials",
                                      "harvestable": True, "stock_amount": 1.2}],
                           exits=[{"direction": "down", "two_way": True, "to_room_id": SITE}])
    obs["affordances"] = [
        {"action": "HARVEST", "operation": "HARVEST", "verb": "COMMIT", "target_id": SOURCE,
         "available": True, "requires": GATHER},
        {"action": "MOVE", "verb": "MOVE", "target_id": "down", "available": True, "requires": {"energy": 1}}]
    notice = {"world_id": SCOPE[0], "genesis_id": SCOPE[1], "site": SITE, "settled": True, "events": [
        event(28, "BUDGET_CONSUMED", player_id="player.E", reason="CONVERT", cost_paid={"compute": 1}),
        event(29, "RESOURCE_TRANSFER", from_id=TARGET, to_id="player.E", resource="energy", amount=6),
        event(30, "ENTITY_UPDATE", entity_id=TARGET, set={"condition": 99})]}
    return {"role": "custodian", "world_id": SCOPE[0], "genesis_id": SCOPE[1], "observation": obs,
            "training": {"memory": memory, "receipts": [harvested, moved, repaired]}, "notice": notice}


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires official SDK")
class PatrolTest(unittest.TestCase):
    def setUp(self):
        from noema_orin.patrol_policy import decide
        self.decide = decide

    def test_only_verified_experience_changes_first_step(self):
        data = trial()
        learned = self.decide(data)
        self.assertEqual(learned["proposal"], {"command": "COMMIT", "arguments": {
            "operation": "HARVEST", "entity_id": SOURCE, "amount": 1}})
        self.assertEqual(learned["memory"]["skill"]["source"], SOURCE)
        del data["training"]
        self.assertEqual(self.decide(data)["proposal"], {"command": "MOVE", "arguments": {"direction": "down"}})
        resumed = dict(data, memory=json.loads(json.dumps(learned["memory"])))
        self.assertIsNone(self.decide(resumed)["proposal"])

    def test_no_action_without_a_fresh_verified_need(self):
        for change in ({"settled": False}, {"world_id": "test.other"}, {"site": ORIGIN}):
            data = trial()
            data["notice"].update(change)
            self.assertIsNone(self.decide(data)["proposal"])
        data = trial()
        data["observation"]["sequence"] += 1
        self.assertIsNone(self.decide(data)["proposal"])
        data = trial()
        data["notice"]["events"][-1]["payload"]["set"]["condition"] = 100
        self.assertIsNone(self.decide(data)["proposal"])
        del data["notice"]
        learned = self.decide(data)
        self.assertIsNone(learned["proposal"])
        self.assertIn("skill", learned["memory"])

    def test_rejects_unpaid_wrong_actor_wrong_route_and_inconsistent_receipts(self):
        for index, patch in ((0, {"settled": False}), (1, {"provenance": {"player_id": "player.X"}}),
                             (2, {"ok": False}), (2, {"events": []})):
            data = trial()
            data["training"]["receipts"][index].update(patch)
            self.assertIsNone(self.decide(data)["proposal"])
        for key, value in (("to", ORIGIN), ("from", SITE), ("cost_paid", {"energy": 0})):
            data = trial()
            data["training"]["receipts"][1]["events"][0]["payload"][key] = value
            self.assertIsNone(self.decide(data)["proposal"])
        data = trial()
        data["training"]["memory"]["history"][0]["before"] = 42
        self.assertIsNone(self.decide(data)["proposal"])

    def test_respect_current_access_stock_and_budget(self):
        data = trial()
        for field, value in (("energy", 6), ("compute", 2), ("storage", 0)):
            case = copy.deepcopy(data)
            case["observation"]["budgets"][field] = value
            self.assertIsNone(self.decide(case)["proposal"])
        for i in (0, 1):
            case = copy.deepcopy(data)
            case["observation"]["affordances"][i]["available"] = False
            self.assertIsNone(self.decide(case)["proposal"])
        data["observation"]["location"]["entities"][0]["stock_amount"] = 0.9
        self.assertIsNone(self.decide(data)["proposal"])

    def test_saved_skill_survives_restart_but_cannot_cross_worlds_or_versions(self):
        data = trial()
        notice = data.pop("notice")
        data["training"]["receipts"][1]["observation"]["private"] = "private-example"
        learned = self.decide(data)
        self.assertNotIn("private-example", json.dumps(learned))
        del data["training"]
        data.update(notice=notice, memory=json.loads(json.dumps(learned["memory"])))
        self.assertEqual(self.decide(data)["proposal"]["arguments"]["entity_id"], SOURCE)
        self.assertIsNone(self.decide(dict(data, genesis_id="genesis.2"))["proposal"])
        data["memory"]["skill"]["version"] = "other"
        self.assertIsNone(self.decide(data)["proposal"])

    def test_incomplete_saved_evidence_cannot_dispatch(self):
        data = trial()
        notice = data.pop("notice")
        memory = self.decide(data)["memory"]
        del data["training"]
        for key in ("evidence", "cost", "scope", "sequence"):
            saved = copy.deepcopy(memory)
            del saved["skill"][key]
            self.assertIsNone(self.decide(dict(data, memory=saved, notice=notice))["proposal"])
