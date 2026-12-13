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
    upstairs = phase not in ("demand", "refuel")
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


def keeper(phase="monitoring", stock=20, energy=29):
    p = frame(phase, stock)
    p["role"] = p["memory"]["scope"][-1] = "keeper"
    p["observation"]["budgets"]["energy"] = energy
    if phase == "monitoring":
        p["observation"]["affordances"].pop()
    if phase == "refuel":
        del p["memory"]["restore_quote"]
    return p


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires SDK")
class KeeperTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.annex_policy import decide
        self.choose = decide

    def test_low_energy_descent_and_only_abundant_fuel(self):
        down = self.choose(keeper())
        self.assertEqual(down["proposal"], dict(command="MOVE", arguments=dict(direction="down")))
        for energy in (13, 14, 46, 60):
            self.assertIsNone(self.choose(keeper(energy=energy))["proposal"])
        for stock in (0, 7, 15.9):
            self.assertIsNone(self.choose(keeper("refuel", stock))["proposal"])
        for stock in (16, 21):
            fuel = self.choose(keeper("refuel", stock))
            self.assertEqual(fuel["proposal"]["arguments"]["amount"], 5)
        self.assertIsNone(self.choose(keeper("refuel", 24, 60))["proposal"])

    def test_rearm_below_fuel_threshold_without_consuming_stock(self):
        for stock in (9, 10, 15):
            status = self.choose(keeper("refuel", stock, 42))
            self.assertIsNone(status["proposal"])
            low = keeper("refuel", 7, 42)
            low["observation"].update(sequence=52, cycle=21)
            response = self.choose(dict(low, memory=status["memory"]))
            self.assertEqual(response["proposal"] is not None, stock >= 10)
            if stock >= 10:
                self.assertEqual(response["proposal"]["command"], "MOVE")

    def test_recent_service_blocks_premature_rearm(self):
        for age in (11, 12):
            p = keeper("refuel", 10, 42)
            p["memory"]["history"] = [dict(cycle=20-age)]
            self.assertEqual(self.choose(p)["memory"].get("inspection_armed", False), age == 12)

    def test_committed_return_is_not_preempted_by_fuel(self):
        p = keeper("demand", 6, 38)
        p["memory"]["abandonment"] = dict(sequence=49, cycle=19)
        response = self.choose(p)
        self.assertEqual(response["proposal"]["arguments"]["amount"], 3)
        self.assertFalse(response["memory"].get("charging"))

    def test_stabilize_after_low_energy_return_with_exit_reserve(self):
        for energy in (17, 18):
            p = keeper(energy=energy)
            p["memory"].update(restores=1, restoration=dict(cycle=19, sequence=49))
            p["observation"]["location"]["entities"][0].update(repairable=True, condition=30)
            p["observation"]["affordances"].append(dict(action="REPAIR", verb="COMMIT", operation="REPAIR",
                target_id=NODE, available=True, requires=dict(energy=3, compute=2)))
            self.assertEqual(self.choose(p)["reason"], "move" if energy == 17 else "repair")

    def test_only_new_low_stock_triggers_inspection(self):
        quiet = keeper("refuel", 20, 60)
        status = self.choose(quiet)
        self.assertIsNone(status["proposal"])
        low = keeper("refuel", 5, 60)
        low["observation"].update(sequence=52, cycle=21)
        inspection = self.choose(dict(low, memory=status["memory"]))
        self.assertEqual(inspection["proposal"], dict(command="MOVE", arguments=dict(direction="up")))
        self.assertIsNone(self.choose(low)["proposal"])

    def test_repeated_restore_requires_fresh_paid_opportunity(self):
        active = keeper("restoring", energy=50)
        m = active["memory"]
        m.update(restores=1, restoration=dict(sequence=20, cycle=3))
        self.assertIsNone(self.choose(active)["proposal"])
        m.update(abandonment=dict(sequence=45, cycle=19), shortage=dict(sequence=47, cycle=19, stock=7))
        self.assertEqual(self.choose(active)["reason"], "restore")
        m["shortage"]["sequence"] = 18
        self.assertIsNone(self.choose(active)["proposal"])

    def test_no_burn_or_repetition_without_matched_wait_receipt(self):
        p = keeper("refuel", energy=30)
        obs = p["observation"]
        obs["budgets"]["storage"] = 11
        obs["material_lots"] = [dict(amount=5)]
        p["memory"].update(loaded=5, charging=True)
        status = self.choose(p)
        self.assertIsNone(status["proposal"])
        p["memory"] = status["memory"]
        self.assertEqual(self.choose(p)["memory"], status["memory"])
        obs.update(sequence=53, cycle=21, material_lots=[dict(amount=4)])
        obs["budgets"].update(storage=12, energy=32)
        self.assertEqual(self.choose(p)["reason"], "invalid_receipt")
        result = dict(ok=True, settled=True, request_id="wait.7.2", observation=deepcopy(obs),
                      provenance=dict(player_id=ACTOR), events=[
                          dict(sequence=51, event_type="WAIT", payload=dict(player_id=ACTOR, cycles=1)),
                          dict(sequence=52, event_type="BUDGET_CONSUMED", payload=dict(
                              player_id=ACTOR, cost_paid=dict(storage=1), reason="WAIT_FUEL", energy_gained=2))])
        for patch in (dict(settled=False), dict(provenance=dict(player_id="player.x")),
                      dict(events=result["events"][:1])):
            bad = self.choose(dict(p, fuel_outcome=dict(result, **patch)))
            self.assertEqual(bad["memory"], p["memory"])
        burned = self.choose(dict(p, fuel_outcome=result))
        self.assertEqual(burned["memory"]["fuel_units"], 1)
        self.assertEqual(burned["memory"]["loaded"], 4)
        self.assertIsNone(burned["proposal"])
        replay = self.choose(dict(p, fuel_outcome=result, memory=burned["memory"]))
        self.assertEqual(replay["memory"], burned["memory"])

    def test_committing_wait_allows_scheduled_updates_but_no_hidden_personal_changes(self):
        p = keeper("refuel", energy=40)
        obs = p["observation"]
        obs.update(material_lots=[dict(amount=2)])
        obs["budgets"]["storage"] = 14
        p["memory"].update(loaded=2, charging=True)
        p["memory"] = self.choose(p)["memory"]
        obs.update(sequence=55, cycle=21, material_lots=[dict(amount=1)])
        obs["budgets"].update(storage=15, energy=42)
        p["fuel_outcome"] = dict(ok=True, settled=True, request_id="wait.8.17", observation=deepcopy(obs),
                                provenance=dict(player_id=ACTOR), events=[
            dict(sequence=52, event_type="WAIT", payload=dict(player_id=ACTOR, cycles=1,
                 world_cycle=21, cycle_committed=True)),
            dict(sequence=53, event_type="ENTITY_UPDATE", payload=dict(
                 entity_id=NODE, operation="PRODUCTION", authorizer="schedule")),
            dict(sequence=54, event_type="BUDGET_CONSUMED", payload=dict(
                 player_id="player.other", reason="SPOIL", cost_paid=dict(storage=1))),
            dict(sequence=55, event_type="BUDGET_CONSUMED", payload=dict(
                 player_id=ACTOR, reason="WAIT_FUEL", cost_paid=dict(storage=1), energy_gained=2))])
        result = self.choose(p)
        self.assertEqual(result["memory"]["loaded"], 1)
        self.assertEqual(result["memory"]["fuel_units"], 1)
        self.assertIsNone(result["proposal"])
        for case in ("spoiled", "duplicate", "sequence", "commit", "energy", "storage", "actor", "inventory"):
            bad = deepcopy(p)
            events = bad["fuel_outcome"]["events"]
            if case == "spoiled":
                events[2]["payload"]["player_id"] = ACTOR
            if case == "duplicate":
                events[2]["payload"] = events[-1]["payload"]
            if case == "sequence":
                events[1]["sequence"] = 52
            if case == "commit":
                events[0]["payload"]["cycle_committed"] = False
            if case == "energy":
                events[-1]["payload"]["energy_gained"] = 1
            if case == "storage":
                events[-1]["payload"]["cost_paid"]["storage"] = 2
            if case == "actor":
                events[-1]["payload"]["player_id"] = "player.other"
            if case == "inventory":
                bad["observation"]["material_lots"][0]["amount"] = 2
            self.assertEqual(self.choose(bad)["memory"], p["memory"], case)

    def test_early_departure_refueling_hysteresis_and_shortage_override(self):
        self.assertEqual(self.choose(keeper(energy=45))["reason"], "move")
        for energy in (45, 60, 66):
            p = keeper("refuel", stock=17, energy=energy)
            p["memory"]["charging"] = energy > 45
            self.assertEqual(self.choose(p)["reason"], "harvest")
        p = keeper("refuel", stock=18, energy=67)
        p["memory"]["charging"] = True
        full = self.choose(p)
        self.assertIsNone(full["proposal"])
        self.assertFalse(full["memory"]["charging"])
        for energy in (39, 40):
            p = keeper("refuel", stock=7, energy=energy)
            p["memory"].update(charging=True, inspection_armed=True)
            response = self.choose(p)
            self.assertEqual(response["proposal"] is not None, energy >= 40)

    def test_one_fuel_lot_exhausts_before_next_batch(self):
        p = keeper("refuel", energy=40)
        obs = p["observation"]
        obs.update(material_lots=[dict(amount=5)])
        obs["budgets"]["storage"] = 11
        p["memory"].update(loaded=5, charging=True)
        p["memory"] = self.choose(p)["memory"]
        for index in range(5):
            energy = 42 + 2 * index
            remaining = 4 - index
            obs["budgets"].update(storage=16-remaining, energy=energy)
            obs["material_lots"] = [dict(amount=remaining)] if remaining else []
            obs["sequence"] += 1
            obs["cycle"] += 1
            receipt = dict(ok=True, settled=True, request_id=f"wait.{index}.2", observation=deepcopy(obs),
                           provenance=dict(player_id=ACTOR), events=[
                              dict(sequence=obs["sequence"]-1, event_type="WAIT", payload=dict(player_id=ACTOR, cycles=1)),
                              dict(sequence=obs["sequence"], event_type="BUDGET_CONSUMED", payload=dict(
                                  player_id=ACTOR, reason="WAIT_FUEL", cost_paid=dict(storage=1), energy_gained=2))])
            choice = self.choose(dict(p, fuel_outcome=receipt))
            self.assertEqual(choice["memory"]["fuel_units"], index+1)
            self.assertEqual(choice["memory"]["fuel_energy"], 2*(index+1))
            p["memory"] = choice["memory"]
            if remaining:
                self.assertIsNone(choice["proposal"])
                self.assertIsNone(self.choose(p)["proposal"])
            else:
                self.assertEqual(choice["proposal"]["arguments"]["amount"], 5)

    def test_repeated_restore_settlement_is_bounded_and_rearms_only_on_new_offer(self):
        p = keeper("restoring", energy=62)
        p["memory"].update(restores=8, restoration=dict(sequence=39, cycle=4),
                           restorations=[dict(sequence=i) for i in range(8)],
                           abandonment=dict(sequence=47, cycle=18), shortage=dict(sequence=49, cycle=19, stock=8))
        request = self.choose(p)
        self.assertEqual(request["reason"], "restore")
        obs = keeper(energy=55)["observation"]
        obs["sequence"] = 53
        obs["budgets"]["compute"] = 52
        obs["location"]["entities"][0].update(condition=50, repairable=True)
        result = dict(ok=True, settled=True, request_id=request["request_id"], observation=obs,
                      provenance=dict(player_id=ACTOR), events=[
                          dict(sequence=52, event_type="BUDGET_CONSUMED", payload={
                              "player_id": ACTOR, "cost_paid": PRICE, "reason": "RESTORE", "class": "production_node"}),
                          dict(sequence=53, event_type="ENTITY_UPDATE", payload=dict(
                              entity_id=NODE, operation="RESTORE", unset=["unclaimed"],
                              set=dict(unclaimed=False, condition=50, last_steward_cycle=20)))])
        paid = self.choose(dict(p, memory=request["memory"], observation=obs, outcome=result))
        memory = paid["memory"]
        self.assertEqual(memory["restores"], 9)
        self.assertEqual(len(memory["restorations"]), 8)
        self.assertIsNone(memory["restore_quote"])
        self.assertEqual(memory["restorations"][-1]["shortage"]["stock"], 8)
        self.assertIsNone(self.choose(dict(p, memory=memory, observation=obs, outcome=result))["proposal"])

    def test_reserve_also_applies_before_construction(self):
        p = keeper(energy=18)
        p["memory"].update(phase="inside", origin_quote=4, loaded=3)
        del p["memory"]["node"]
        obs = p["observation"]
        obs["location"]["entities"] = [dict(entity_id="entity.shop", entity_type="INFRASTRUCTURE", label="workshop")]
        obs["material_lots"] = [dict(amount=3)]
        obs["budgets"]["storage"] = 13
        obs["affordances"].append({"action": "BUILD", "verb": "BUILD", "operation": "CONSTRUCT",
                                  "class": "production_node", "requires": PRICE, "available": True})
        self.assertIsNone(self.choose(p)["proposal"])
        obs["budgets"]["energy"] = 20
        self.assertEqual(self.choose(p)["reason"], "construct")
