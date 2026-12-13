"""An abandoned producer merits one return only under observed shortage."""
from copy import deepcopy
import importlib.util
import unittest


NODE = "entity.producer"
ACTOR = "player.manager"
ANNEX = "room.deck"
ORIGIN = "room.hub"
PRICE = dict(energy=7, compute=3, storage=3, influence=0)


def frame(phase="monitoring", stock=6):
    upstairs = phase != "demand"
    room = ANNEX if upstairs else ORIGIN
    direction = "down" if upstairs else "up"
    loaded = 3 if phase == "restoring" else 0
    edge = dict(direction=direction, to_room_id=ORIGIN if upstairs else ANNEX,
                two_way=True, to_room_name="Hub" if upstairs else "Workshop Annex")
    offers = [dict(action="MOVE", verb="MOVE", target_id=direction, requires={"energy": 1}, available=True)]
    if upstairs:
        entities = [dict(entity_id=NODE, entity_type="INFRASTRUCTURE", label="production-node", condition=90)]
        offers.append(dict(action="BUILD", verb="BUILD", operation="RESTORE", target_id=NODE,
                           available=bool(loaded), requires=dict(PRICE),
                           reason=None if loaded else "You do not have materials in hold."))
    else:
        entities = [dict(entity_id="entity.cache", stock_resource="materials", harvestable=True, stock_amount=stock)]
        offers.append(dict(action="HARVEST", verb="COMMIT", operation="HARVEST", target_id="entity.cache",
                           available=True, requires=dict(energy=2, compute=1)))
    obs = dict(sequence=51, cycle=20, in_world=True, player_id=ACTOR, trades=[],
               location=dict(room_id=room, exits=[edge], entities=entities), affordances=offers,
               budgets=dict(energy=60, compute=55, storage=16-loaded),
               material_lots=[dict(amount=loaded)] if loaded else [])
    memory = dict(version=1, scope=["w", "g", ACTOR, "caretaker"], phase=phase, node=NODE, loaded=loaded,
                  sequence=50, cycle=19, built_cycle=0, origin=ORIGIN, annex=ANNEX, repairs=0, history=[])
    if phase != "monitoring":
        memory.update(restore_quote=dict(PRICE))
    return dict(world_id="w", genesis_id="g", role="caretaker", observation=obs, memory=memory)


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires SDK")
class CaretakerTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.annex_policy import decide
        self.choose = decide

    def test_descend_once_only_for_own_unclaimed_node(self):
        choice = self.choose(frame())
        self.assertEqual(choice["proposal"], dict(command="MOVE", arguments=dict(direction="down")))
        self.assertEqual(choice["memory"]["restore_quote"], PRICE)
        for patch in [dict(target_id="entity.other"), dict(acting_for="org.other"), dict(requires=dict(PRICE, energy=1)),
                      dict(reason="Insufficient permission")]:
            packet = frame()
            packet["observation"]["affordances"][-1].update(patch)
            self.assertIsNone(self.choose(packet)["proposal"])
        packet = frame()
        packet["memory"]["restores"] = 1
        self.assertIsNone(self.choose(packet)["proposal"])

    def test_only_buy_quoted_cargo_for_shortage(self):
        for stock in (3, 8.9):
            self.assertEqual(self.choose(frame("demand", stock))["proposal"], dict(command="COMMIT", arguments=dict(
                operation="HARVEST", entity_id="entity.cache", amount=3)))
        for stock in (0, 2.9, 9):
            self.assertIsNone(self.choose(frame("demand", stock))["proposal"])
        packet = frame("demand")
        obs = packet["observation"]
        obs["location"]["entities"].append(dict(obs["location"]["entities"][0], entity_id="entity.other"))
        self.assertIsNone(self.choose(packet)["proposal"])
        obs["location"]["entities"].pop()
        obs["budgets"]["energy"] = 5
        self.assertIsNone(self.choose(packet)["proposal"])
        obs["budgets"]["energy"] = 55
        obs["affordances"][-1]["acting_for"] = "org.other"
        self.assertIsNone(self.choose(packet)["proposal"])

    def test_no_charge_on_shifted_quote_wrong_target_or_unavailable_offer(self):
        for patch in [dict(requires=dict(PRICE, storage=4)), dict(available=False), dict(target_id="entity.other")]:
            packet = frame("restoring")
            packet["observation"]["affordances"][-1].update(patch)
            self.assertIsNone(self.choose(packet)["proposal"])

    def test_settle_once_then_resume_maintenance(self):
        packet = frame("restoring")
        choice = self.choose(packet)
        self.assertEqual(choice["proposal"], dict(command="BUILD", arguments=dict(operation="RESTORE", entity_id=NODE)))
        obs = frame()["observation"]
        obs.update(sequence=53, budgets=dict(energy=53, compute=52, storage=16))
        obs["location"]["entities"][0].update(condition=50, repairable=True)
        obs["affordances"][-1] = dict(action="REPAIR", verb="COMMIT", operation="REPAIR", target_id=NODE,
                                      requires=dict(energy=3, compute=2), available=True)
        receipt = dict(ok=True, settled=True, request_id=choice["request_id"], provenance=dict(player_id=ACTOR),
                       observation=obs, events=[
                           dict(sequence=52, event_type="BUDGET_CONSUMED", payload={
                               "player_id": ACTOR, "cost_paid": PRICE, "reason": "RESTORE", "class": "production_node"}),
                           dict(sequence=53, event_type="ENTITY_UPDATE", payload=dict(
                               entity_id=NODE, operation="RESTORE", unset=["unclaimed"],
                               set=dict(unclaimed=False, condition=50, last_steward_cycle=20)))])
        followup = dict(packet, memory=choice["memory"], observation=obs, outcome=receipt)
        result = self.choose(followup)
        self.assertEqual(result["memory"]["restores"], 1)
        self.assertEqual(result["memory"]["phase"], "monitoring")
        self.assertEqual(result["reason"], "repair")
        for case in ("settled", "update", "budget", "condition"):
            bad = deepcopy(followup)
            if case == "settled":
                bad["outcome"]["settled"] = False
            if case == "update":
                bad["outcome"]["events"][-1]["payload"]["set"]["unclaimed"] = True
            if case == "budget":
                bad["observation"]["budgets"]["storage"] = 15
            if case == "condition":
                bad["observation"]["location"]["entities"][0]["condition"] = 90
            self.assertEqual(self.choose(bad)["memory"], choice["memory"])

    def test_reserve_preserved_for_repair_round_trip_and_restoration(self):
        repair = frame()
        repair["observation"]["location"]["entities"][0].update(condition=75, repairable=True)
        repair["observation"]["affordances"][-1] = dict(
            action="REPAIR", verb="COMMIT", operation="REPAIR", target_id=NODE,
            requires=dict(energy=3, compute=2), available=True)
        trip = deepcopy(repair)
        trip["observation"]["affordances"][-1].update(
            requires=dict(energy=3, compute=2, storage=1), available=False,
            reason="You do not have materials in hold.")
        refuel = frame("demand")
        refuel["memory"]["phase"] = "resupply"
        del refuel["memory"]["restore_quote"]
        for packet, minimum, action in [(repair, 15, "repair"), (trip, 20, "move"),
                                         (refuel, 18, "harvest"), (frame(), 24, "move"),
                                         (frame("demand"), 22, "harvest"), (frame("restoring"), 19, "restore")]:
            budget = packet["observation"]["budgets"]
            budget["energy"] = minimum - 1
            self.assertIsNone(self.choose(packet)["proposal"], (minimum, action))
            budget["energy"] = minimum
            self.assertEqual(self.choose(packet)["reason"], action)
        repair["role"] = repair["memory"]["scope"][-1] = "mechanic"
        repair["observation"]["budgets"]["energy"] = 3
        self.assertEqual(self.choose(repair)["reason"], "repair")
