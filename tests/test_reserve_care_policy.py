"""Post-service reserve work uses only paid personal pulls, repair and fuel receipts."""
import importlib.util
import json
import unittest
from copy import deepcopy

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_peer_policy import delivered, steward, draw, tick, QUOTE, policy as peer, FOUNDER
    from .test_continuity_policy import ready
    from .test_care_policy import settle as receipt, PRICE
else:
    from test_peer_policy import delivered, steward, draw, tick, QUOTE, policy as peer, FOUNDER
    from test_continuity_policy import ready
    from test_care_policy import settle as receipt, PRICE

from noema_orin import reserve_care_policy as policy, cue_policy, adaptive_policy

CACHE = "entity.salvage-cache"


def settle(p, action, *fields):
    receipt(p, action, *fields)
    p["outcome"]["provenance"]["player_id"] = FOUNDER


def resident(extra_shortfall=0, missed=False):
    p = delivered()
    # A shorter prior refuelling history leaves this founder at 31 before the four personal draws.
    m, o = p["memory"], p["observation"]
    j = m["continuity"]
    del j["receipts"][-2:], j["burns"][-6:], j["receipts"][3]
    j.update(loaded=0, harvests=18, condition=37, spent=99, fuel_units=42, fuel_energy=84)
    if extra_shortfall:
        del j["receipts"][-extra_shortfall:], j["burns"][-3*extra_shortfall:]
        j.update(harvests=18-extra_shortfall, condition=37+3*extra_shortfall, spent=99-extra_shortfall,
                 fuel_units=42-3*extra_shortfall, fuel_energy=84-6*extra_shortfall)
    energy = 30 if missed else 31-5*extra_shortfall
    for b in (j["balance"], m["peer"]["initial"], m["peer"]["balance"]):
        b["energy"] = energy
    m["peer"]["pending"]["before"]["energy"] = energy
    for obs in (o, p["outcome"]["observation"]):
        obs["budgets"]["energy"] = energy
        obs["equipment"]["TOOL_SLOT"]["condition"] = j["condition"]
    if not missed:
        o.update(unclaimed_lines=[], affordances=[QUOTE])
        o["location"]["entities"][0]["condition"] = 79
    for _ in range(0 if missed else 4):
        p = draw(p, peer.decide(p))
        p = tick(dict(p, memory=peer.decide(p)["memory"], outcome=None), 3)
    o = p["observation"]
    seed = ready()["observation"]
    o["location"]["entities"].extend(seed["location"]["entities"])
    o["location"]["entities"][1]["stock_amount"] = 37
    o.update(unclaimed_lines=["The generator is unclaimed."], affordances=seed["affordances"])
    return p


def step(p, cycles=0):
    o = p["observation"]
    o["cycle"] += cycles
    o["sequence"] += cycles
    a = policy.decide(p)
    p.update(memory=json.loads(json.dumps(a["memory"])), outcome=None, fuel_outcome=None)
    return a


def load(p, action):
    o = p["observation"]
    assert action["proposal"]["arguments"] == dict(operation="HARVEST", entity_id=CACHE, amount=1)
    o["budgets"]["energy"] -= 1
    o["budgets"]["compute"] -= 1
    o["budgets"]["storage"] -= 3
    o["material_lots"] = [dict(material="SALVAGE_COMPOSITE", grade="REFINED", amount=3,
                               origin_room_id=p["memory"]["origin"])]
    tool = o["equipment"]["TOOL_SLOT"]
    tool["condition"] -= 3
    cache = o["location"]["entities"][1]
    cache["stock_amount"] -= 3
    settle(p, action,
           ("ENTITY_UPDATE", dict(entity_id=tool["item_id"], set=dict(condition=tool["condition"], equipped_slot="TOOL_SLOT"))),
           ("BUDGET_CONSUMED", dict(player_id=FOUNDER, reason="HARVEST", cost_paid=dict(energy=1, compute=1))),
           ("RESOURCE_TRANSFER", dict(kind="harvest", resource="materials", amount=3, to_id=FOUNDER,
                                      from_id=CACHE, grade="REFINED")),
           ("ENTITY_UPDATE", dict(entity_id=CACHE, field="stock_amount", operation="HARVEST", to=cache["stock_amount"])))


def trip(p, up):
    o, m = p["observation"], p["memory"]
    tool = o["equipment"]["TOOL_SLOT"]
    home, annex = m["origin"], m["annex"]
    previous = o["location"], o["affordances"]
    o["location"] = dict(room_id=annex, exits=[dict(direction="down", two_way=True, to_room_id=home)],
                         entities=[dict(entity_type="INFRASTRUCTURE", label="workshop", condition=100,
                                        entity_id="facility.workshop")])
    o["affordances"] = [dict(action="MOVE", verb="MOVE", target_id="down", available=True, requires=dict(energy=2)),
                         dict(action="REPAIR", verb="COMMIT", operation="REPAIR", available=True, requires=PRICE,
                              target_id=tool["item_id"], item_id=tool["item_id"])]
    o["budgets"]["energy"] -= 2
    settle(p, up, ("MOVE", dict(player_id=FOUNDER, to=annex, direction="up", cost_paid=dict(energy=2), **{"from": home})))
    repair = step(p)
    assert repair["proposal"]["arguments"] == dict(operation="REPAIR", entity_id=tool["item_id"])
    o["budgets"]["energy"] -= 2
    o["budgets"]["storage"] += 1
    o["budgets"]["compute"] -= 1
    o["material_lots"][0]["amount"] -= 1
    tool["condition"] += 35
    settle(p, repair, ("BUDGET_CONSUMED", dict(player_id=FOUNDER, reason="REPAIR_ITEM", cost_paid=PRICE)),
           ("ENTITY_UPDATE", dict(entity_id=tool["item_id"], set=dict(condition=tool["condition"]), unset=[])))
    down = step(p)
    assert down["proposal"]["arguments"] == dict(direction="down")
    o["location"], o["affordances"] = previous
    o["budgets"]["energy"] -= 2
    settle(p, down, ("MOVE", dict(player_id=FOUNDER, to=home, direction="down", cost_paid=dict(energy=2),
                                  **{"from": annex})))
    return step(p)


def burn(p):
    o = p["observation"]
    o["budgets"]["energy"] += 2
    o["budgets"]["storage"] += 1
    o["cycle"] += 1
    lot = o["material_lots"][0]
    lot["amount"] -= 1
    if not lot["amount"]:
        o["material_lots"].clear()
    settle(p, dict(memory=p["memory"], request_id=f'wait.{o["cycle"]}'), ("WAIT", dict(player_id=FOUNDER, cycles=1)),
           ("BUDGET_CONSUMED", dict(player_id=FOUNDER, reason="WAIT_FUEL", cost_paid=dict(storage=1), energy_gained=2)))
    p["fuel_outcome"] = p.pop("outcome")


class MissedService(unittest.TestCase):
    def expired(self):
        p = resident(missed=True)
        self.assertEqual(step(p)["reason"], "peer_waiting")
        self.assertEqual(step(p, 15)["reason"], "peer_waiting")
        self.assertEqual(step(p, 1)["reason"], "reserve_care_watch")
        return p

    def test_owner_waits_without_harvesting_and_respects_original_deadline(self):
        for delay in (2, 4):
            p = steward()
            o = p["observation"]
            offers = o["affordances"]
            o["affordances"] = [a for a in offers if a.get("operation") != "RESTORE"]
            for i in range(delay):
                a = step(p, int(i > 0))
                self.assertEqual(a["reason"], "call_wait")
                self.assertEqual(a["memory"]["call"]["loaded"], 0)
            o["affordances"] = offers
            a = step(p, 1)
            if delay == 2:
                self.assertEqual(a["proposal"]["arguments"]["operation"], "HARVEST")
            else:
                self.assertEqual(a["memory"]["call"]["stop"], "terms_changed")
                self.assertIsNone(step(p, 1)["proposal"])

    def test_rejects_stale_handoff_and_partial_recharge(self):
        p = resident(missed=True)
        step(p)
        self.assertEqual(step(p, 17)["reason"], "peer_deferred")
        self.assertNotIn("reserve_care", p["memory"])
        p = resident(missed=True)
        o = p["observation"]
        o.update(unclaimed_lines=[], affordances=[QUOTE])
        o["location"]["entities"][0]["condition"] = 79
        p = draw(p, step(p))
        step(p)
        p["observation"]["unclaimed_lines"] = ["The generator is unclaimed."]
        p["observation"]["affordances"] = ready()["observation"]["affordances"]
        self.assertEqual(step(p, 16)["reason"], "peer_deferred")
        self.assertNotIn("reserve_care", p["memory"])

    def test_rejects_replayed_fuel_and_missing_stock_evidence(self):
        p = self.expired()
        self.assertIsNone(step(p)["proposal"])
        p["observation"]["location"]["entities"][1]["stock_amount"] = 29
        self.assertIsNone(step(p, 1)["proposal"])
        p = self.expired()
        load(p, step(p, 1))
        step(p)
        burn(p)
        replay = deepcopy(p["fuel_outcome"])
        step(p)
        p["fuel_outcome"] = replay
        self.assertEqual(step(p)["reason"], "invalid_input")
        self.assertEqual(p["memory"]["reserve_care"]["fuel_units"], 1)

    def test_missed_call_recovers_without_requesting_more_service(self):
        p = self.expired()
        prior = deepcopy(p["memory"]["peer"])
        for _ in range(2):
            a = step(p, 1)
            load(p, a)
            self.assertEqual(step(p)["reason"], "reserve_care_burn")
            for _ in range(3):
                burn(p)
                self.assertIsNone(step(p)["proposal"])
        j = p["memory"]["reserve_care"]
        self.assertEqual((j["mode"], j["phase"], j["harvests"], j["balance"]["energy"]),
                         ("missed_service", "complete", 2, 40))
        self.assertEqual((len(j["burns"]), j["loaded"], j["spent"]), (6, 0, 2))
        self.assertEqual(p["memory"]["peer"], prior)
        self.assertNotIn("adaptive", adaptive_policy.decide(p)["memory"])
        self.assertIsNone(step(p, 1)["proposal"])

    def test_recovery_stops_for_changed_outage_invalid_history_or_timeout(self):
        for case in ("history", "released", "represented", "deadline", "refused"):
            p = self.expired()
            if case == "history":
                p["memory"]["peer"]["stop"] = "refused"
            elif case == "released":
                p["observation"]["unclaimed_lines"] = []
            elif case == "represented":
                for a in p["observation"]["affordances"]:
                    a["acting_for"] = "org.other"
            elif case == "refused":
                a = step(p, 1)
                p["outcome"] = dict(ok=False, settled=False, events=[], request_id=a["request_id"],
                                    provenance=dict(player_id=FOUNDER))
            a = step(p, 32 if case == "deadline" else 1)
            self.assertIsNone(a["proposal"], case)
            if case in ("deadline", "refused", "released"):
                self.assertEqual(a["memory"]["reserve_care"]["phase"], "deferred", case)


class Reserve(unittest.TestCase):
    def test_paid_repair_and_eight_burns(self):
        p = resident()
        self.assertEqual(cue_policy.decide(p)["reason"], "peer_complete")
        self.assertIsNone(step(p)["proposal"])
        prior = deepcopy(p["memory"])
        for i in range(3):
            a = step(p, 1)
            self.assertEqual(policy.decide(p)["reason"], "pending")
            load(p, a)
            action = step(p)
            if not i:
                self.assertEqual(action["proposal"]["arguments"], dict(direction="up"))
                action = trip(p, action)
            self.assertIsNone(action["proposal"])
            while p["observation"]["material_lots"]:
                burn(p)
                self.assertIsNone(step(p)["proposal"])
        j = p["memory"]["reserve_care"]
        self.assertEqual((j["phase"], j["balance"]["energy"], j["harvests"]), ("complete", 54, 3))
        self.assertEqual((j["spent"], j["fuel_energy"], j["condition"]), (9, 16, 63))
        self.assertEqual(j["care"]["phase"], "complete")
        for key in ("peer", "continuity", "replenish", "mutual"):
            self.assertEqual(p["memory"][key], prior[key])
        self.assertIsNone(step(p, 1)["proposal"])

    def test_five_pull_limit_when_reserve_target_remains_out_of_reach(self):
        p = resident(3)
        step(p)
        for i in range(5):
            load(p, step(p, 1))
            action = step(p)
            if not i:
                trip(p, action)
            p["observation"]["location"]["entities"][1]["stock_amount"] = 37
            while p["observation"]["material_lots"]:
                burn(p)
                step(p)
        j = p["memory"]["reserve_care"]
        self.assertEqual((j["phase"], j["harvests"], j["balance"]["energy"]), ("deferred", 5, 49))
        self.assertIsNone(step(p, 1)["proposal"])

    def test_replayed_fuel_does_not_create_energy_and_tampered_history_is_rejected(self):
        p = resident()
        step(p)
        load(p, step(p, 1))
        trip(p, step(p))
        burn(p)
        first = deepcopy(p["fuel_outcome"])
        step(p)
        replayed = policy.decide(dict(p, fuel_outcome=first))
        self.assertEqual(replayed["reason"], "invalid_input")
        self.assertEqual(replayed["memory"], p["memory"])
        for key in ("gained", "sequence"):
            q = deepcopy(p)
            q["memory"]["reserve_care"]["burns"][0][key] = 0
            self.assertEqual(policy.decide(q)["reason"], "invalid_input")

    def test_declines_change_peak_but_do_not_immediately_trigger_a_pull(self):
        p = resident()
        step(p)
        self.assertIsNone(step(p)["proposal"])
        p["observation"]["location"]["entities"][1]["stock_amount"] = 31
        self.assertIsNone(step(p, 1)["proposal"])
        self.assertIsNotNone(step(p, 1)["proposal"])

    def test_unsafe_or_mismatched_inputs_never_spend(self):
        initial = resident()
        for case in ("scarce", "production", "shared", "duplicate", "stale", "scope", "available", "pending", "last"):
            p = deepcopy(initial)
            step(p)
            o = p["observation"]
            if case == "scarce":
                o["location"]["entities"][1]["stock_amount"] = 29
            elif case == "production":
                o["location"]["entities"][2]["stock_amount"] = 5
            elif case == "shared":
                o["affordances"][-1]["acting_for"] = "org.some"
            elif case == "duplicate":
                o["affordances"].append(o["affordances"][-1])
            elif case == "stale":
                o["sequence"] -= 2
            elif case == "scope":
                p["genesis_id"] = "other"
            elif case == "available":
                o["unclaimed_lines"].clear()
            elif case == "pending":
                p["memory"]["peer"]["pending"] = {}
            else:
                p["memory"]["peer"]["receipts"].pop()
            self.assertIsNone(step(p, 1)["proposal"], case)

    def test_bad_receipt_retains_reservation_and_refusal_halts(self):
        p = resident()
        step(p)
        a = step(p, 1)
        q = deepcopy(p)
        load(q, a)
        q["outcome"]["events"][-1]["payload"]["to"] -= 1
        bad = policy.decide(q)
        self.assertEqual(bad["reason"], "invalid_input")
        self.assertEqual(bad["memory"], p["memory"])
        p["outcome"] = dict(ok=False, settled=False, events=[], provenance=dict(player_id=FOUNDER), request_id=a["request_id"])
        self.assertEqual(step(p)["memory"]["reserve_care"]["phase"], "deferred")
        self.assertIsNone(step(p, 1)["proposal"])
