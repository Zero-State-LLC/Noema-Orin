"""A mechanic services only the production node from its own settled build."""
import importlib.util
import json
import unittest


def frame(condition=75, cargo=False):
    room = "room.deck"
    node = "entity.node"
    actor = "player.mechanic"
    offer = {"action": "REPAIR", "verb": "COMMIT", "operation": "REPAIR", "target_id": node,
             "requires": {"energy": 3, "compute": 2}, "available": True}
    if cargo:
        offer.update(requires=dict(offer["requires"], storage=1), available=False,
                     reason="You do not have materials in hold.")
    obs = dict(player_id=actor, sequence=42, cycle=6, in_world=True, material_lots=[], trades=[],
               budgets=dict(energy=60, compute=52, storage=16),
               location=dict(room_id=room, exits=[dict(direction="down", to_room_id="room.hub", two_way=True)],
                             entities=[dict(entity_id=node, entity_type="INFRASTRUCTURE", label="production-node",
                                            condition=condition, repairable=True)]),
               affordances=[offer, dict(action="MOVE", verb="MOVE", target_id="down", requires=dict(energy=1),
                                        available=True)])
    memory = dict(scope=["world", "genesis", actor, "mechanic"], version=1, origin="room.hub", annex=room,
                  sequence=41, cycle=5, phase="monitoring", loaded=0, repairs=0, history=[], node=node,
                  built_cycle=0, origin_quote=4, paid=dict(energy=7, compute=3, storage=3, influence=0))
    return dict(world_id="world", genesis_id="genesis", role="mechanic", observation=obs, memory=memory)


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires SDK")
class MechanicTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.annex_policy import decide
        self.decide = decide

    def test_wait_for_wear_promotion_budget_and_unambiguous_authority(self):
        for case in ["healthy", "underway", "early", "wrong", "scar", "ambiguous", "blocked", "fuel",
                     "trade", "insufficient", "stale", "treasury"]:
            data = frame(76 if case == "healthy" else 75)
            obs = data["observation"]
            node = obs["location"]["entities"][0]
            if case == "underway":
                obs["affordances"].append(dict(operation="BUILD_CONTRIBUTE", target_id="entity.node"))
            if case == "early":
                data["memory"]["built_cycle"] = 6
            if case == "wrong":
                data["memory"]["node"] = "entity.other"
            if case == "scar":
                node["scar"] = True
            if case == "ambiguous":
                obs["affordances"].append(dict(obs["affordances"][0]))
            if case == "blocked":
                obs["affordances"][0]["available"] = False
            if case == "fuel":
                obs["budgets"]["energy"] = 2
            if case == "trade":
                obs["trades"].append({"trade_id": "trade.x"})
            if case == "insufficient":
                obs["budgets"]["compute"] = 1
            if case == "stale":
                obs["cycle"] = 4
            if case == "treasury":
                obs["affordances"][0]["acting_for"] = "org.test"
            self.assertIsNone(self.decide(data)["proposal"], case)

    def test_repair_receipts_and_restart(self):
        data = frame()
        repair = self.decide(data)
        self.assertEqual(repair["proposal"], dict(command="COMMIT", arguments=dict(
                         operation="REPAIR", entity_id="entity.node")))
        data["memory"] = json.loads(json.dumps(repair["memory"]))
        self.assertEqual(self.decide(data)["reason"], "pending")
        actor = data["observation"]["player_id"]
        after = frame(90)["observation"]
        after.update(sequence=44, budgets=dict(energy=57, compute=50, storage=16))
        result = dict(ok=True, request_id=repair["request_id"], settled=True, observation=after,
                      provenance=dict(player_id=actor), events=[
                          dict(sequence=43, event_type="BUDGET_CONSUMED", payload=dict(
                              player_id=actor, cost_paid=dict(energy=3, compute=2), reason="REPAIR")),
                          dict(sequence=44, event_type="ENTITY_UPDATE", payload={
                              "operation": "REPAIR", "entity_id": "entity.node", "field": "condition",
                              "from": 75, "to": 90, "actor_id": actor})])
        for bad in [dict(result, settled=False), dict(result, events=result["events"][:1]),
                    dict(result, observation=dict(after, budgets=dict(after["budgets"], energy=60)))]:
            self.assertEqual(self.decide(dict(data, observation=after, outcome=bad))["memory"], data["memory"])
        complete = self.decide(dict(data, observation=after, outcome=result))
        self.assertEqual(complete["memory"]["repairs"], 1)
        self.assertEqual(complete["memory"]["history"][-1]["after"], 90)
        repeat = frame()
        repeat["observation"]["sequence"] = 45
        self.assertIsNone(self.decide(dict(repeat, memory=complete["memory"]))["proposal"])
        repeat["observation"]["cycle"] = 9
        self.assertEqual(self.decide(dict(repeat, memory=complete["memory"]))["reason"], "repair")

    def test_supply_trip_requires_real_cargo_cost_and_full_round_trip_budget(self):
        data = frame(cargo=True)
        self.assertEqual(self.decide(data)["proposal"], dict(command="MOVE", arguments=dict(direction="down")))
        data["observation"]["budgets"]["energy"] = 7
        self.assertIsNone(self.decide(data)["proposal"])
        data["observation"]["budgets"]["energy"] = 40
        data["observation"]["affordances"][0]["reason"] = "Unauthorized"
        self.assertIsNone(self.decide(data)["proposal"])

    def test_resupply_does_not_loop_or_leave_annex_with_spare_cargo(self):
        actor = "player.mechanic"
        data = frame(cargo=True)

        def advance(choice, obs, events):
            seq = choice["memory"]["sequence"]
            obs["sequence"] = seq + len(events)
            result = dict(ok=True, settled=True, request_id=choice["request_id"], observation=obs,
                          provenance=dict(player_id=actor), events=[
                              dict(sequence=seq+i, event_type=kind, payload=payload)
                              for i, (kind, payload) in enumerate(events, 1)])
            return self.decide(dict(data, observation=obs, memory=choice["memory"], outcome=result))

        def move(direction, start, end):
            return [("MOVE", {"from": start, "to": end, "direction": direction, "player_id": actor,
                              "cost_paid": {"energy": 1}})]

        down = self.decide(data)
        hub = frame()["observation"]
        hub.update(location=dict(room_id="room.hub",
                                 exits=[dict(direction="up", two_way=True, to_room_id="room.deck",
                                             to_room_name="Workshop Annex")],
                                 entities=[dict(entity_id="entity.mine", harvestable=True,
                                                stock_resource="materials", stock_amount=1.4)]),
                   affordances=[dict(action="MOVE", verb="MOVE", target_id="up", available=True,
                                     requires=dict(energy=1)),
                                dict(action="HARVEST", verb="COMMIT", operation="HARVEST",
                                     target_id="entity.mine", available=True, requires=dict(energy=2, compute=1))])
        hub["budgets"]["energy"] -= 1
        harvest = advance(down, hub, move("down", "room.deck", "room.hub"))
        self.assertEqual(harvest["proposal"]["arguments"]["amount"], 1)
        hub.update(budgets=dict(energy=57, compute=51, storage=15), material_lots=[dict(amount=1)])
        up = advance(harvest, hub, [
            ("BUDGET_CONSUMED", dict(player_id=actor, cost_paid=dict(energy=2, compute=1), reason="HARVEST")),
            ("RESOURCE_TRANSFER", dict(kind="harvest", from_id="entity.mine", to_id=actor,
                                       resource="materials", amount=1)),
            ("ENTITY_UPDATE", dict(field="stock_amount", entity_id="entity.mine", operation="HARVEST"))])
        self.assertEqual(up["proposal"], dict(command="MOVE", arguments=dict(direction="up")))
        deck = frame(cargo=True)["observation"]
        deck.update(budgets=dict(energy=56, compute=51, storage=15), material_lots=[dict(amount=1)])
        self.assertIsNone(advance(up, deck, move("up", "room.hub", "room.deck"))["proposal"])
        deck["affordances"][0].update(available=True, reason=None)
        repair = advance(up, deck, move("up", "room.hub", "room.deck"))
        self.assertEqual(repair["reason"], "repair")
        self.assertEqual(repair["memory"]["pending"]["cost"]["storage"], 1)
