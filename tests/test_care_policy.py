"""Local cutter care must be paid, observed and limited to one excursion."""
from copy import deepcopy
import importlib.util
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_continuity_policy import ready, tick, PEERS
else:
    from test_continuity_policy import ready, tick, PEERS

from noema_orin import care_policy as policy, balance_policy

ACTOR = PEERS["founder"]
PRICE = dict(energy=2, compute=1, storage=1)
TOOL = "item.tool"


def settle(p, action, *fields):
    o = p["observation"]
    o["sequence"] += len(fields)
    p.update(memory=action["memory"], outcome=dict(
        ok=True, settled=True, request_id=action["request_id"], provenance=dict(player_id=ACTOR),
        observation=deepcopy(o), events=[dict(event_type=k, payload=v, sequence=o["sequence"]-len(fields)+i+1)
                                         for i, (k, v) in enumerate(fields)]))


def load(condition=55):
    p = ready()
    o = p["observation"]
    p["memory"]["replenish"]["condition"] = o["equipment"]["TOOL_SLOT"]["condition"] = condition+3
    tick(p)
    pull = balance_policy.decide(p)
    o["budgets"].update(energy=45, storage=13, compute=39)
    o["material_lots"] = [dict(material="SALVAGE_COMPOSITE", grade="REFINED",
                               origin_room_id=p["memory"]["origin"], amount=3)]
    o["equipment"]["TOOL_SLOT"]["condition"] = condition
    o["location"]["entities"][0]["stock_amount"] = 23
    source = "entity.salvage-cache"
    settle(p, pull,
           ("ENTITY_UPDATE", dict(entity_id=TOOL, set=dict(condition=condition, equipped_slot="TOOL_SLOT"))),
           ("BUDGET_CONSUMED", dict(player_id=ACTOR, reason="HARVEST", cost_paid=dict(energy=1, compute=1))),
           ("RESOURCE_TRANSFER", dict(kind="harvest", resource="materials", amount=3, to_id=ACTOR,
                                      from_id=source, grade="REFINED")),
           ("ENTITY_UPDATE", dict(entity_id=source, field="stock_amount", operation="HARVEST", to=23)))
    return p


def arrive(p, action, up=True):
    direction, back = ("up", "down") if up else ("down", "up")
    o = p["observation"]
    dest = p["memory"]["annex" if up else "origin"]
    origin = o["location"]["room_id"]
    o["location"] = dict(room_id=dest, name="Workshop Annex" if up else "Home",
                         entities=[dict(entity_type="INFRASTRUCTURE", label="workshop",
                                        entity_id="infra.entry.annex.workshop", condition=100)] if up else [],
                         exits=[dict(direction=back, two_way=True, to_room_id=origin)])
    o["affordances"] = [dict(action="MOVE", verb="MOVE", target_id=back, available=True, requires=dict(energy=2))]
    if up:
        o["affordances"].append(dict(action="REPAIR", operation="REPAIR", verb="COMMIT", target_id=TOOL,
                                     item_id=TOOL, available=True, requires=PRICE.copy()))
    o["budgets"]["energy"] -= 2
    settle(p, action, ("MOVE", dict(player_id=ACTOR, direction=direction, to=dest, cost_paid=dict(energy=2),
                                    **{"from": origin})))


def repaired():
    p = load()
    arrive(p, policy.decide(p))
    repair = policy.decide(p)
    assert repair["proposal"] == dict(command="COMMIT", arguments=dict(operation="REPAIR", entity_id=TOOL))
    o = p["observation"]
    o["budgets"].update(energy=41, compute=38, storage=14)
    o["equipment"]["TOOL_SLOT"]["condition"] = 90
    o["material_lots"][0]["amount"] = 2
    settle(p, repair, ("BUDGET_CONSUMED", dict(player_id=ACTOR, reason="REPAIR_ITEM", cost_paid=PRICE)),
           ("ENTITY_UPDATE", dict(entity_id=TOOL, set=dict(condition=90), unset=[])))
    return p


class Care(unittest.TestCase):
    def test_worn_only_after_valid_settlement(self):
        p = load()
        self.assertEqual(balance_policy.decide(p)["reason"], "continuity_burn")
        self.assertEqual(policy.decide(load(56))["reason"], "continuity_burn")
        up = policy.decide(p)
        self.assertEqual(up["proposal"], dict(command="MOVE", arguments=dict(direction="up")))
        self.assertEqual(policy.decide(dict(p, memory=up["memory"], outcome=None))["reason"], "pending")
        p["outcome"]["settled"] = False
        self.assertEqual(policy.decide(p)["reason"], "invalid_input")

    def test_return_then_burn_two_units(self):
        p = repaired()
        down = policy.decide(p)
        self.assertEqual(down["proposal"], dict(command="MOVE", arguments=dict(direction="down")))
        arrive(p, down, False)
        home = policy.decide(p)
        self.assertEqual(home["reason"], "continuity_burn")
        j = home["memory"]["continuity"]
        self.assertEqual((j["spent"], j["loaded"], j["condition"]), (7, 2, 90))
        self.assertEqual(j["care"]["receipts"], j["receipts"][1:])
        self.assertEqual(j["care"]["phase"], "complete")
        o = p["observation"]
        p.pop("outcome")
        for i in range(2):
            o["budgets"]["energy"] += 2
            o["budgets"]["storage"] += 1
            if i:
                o["material_lots"] = []
            else:
                o["material_lots"][0]["amount"] = 1
            settle(p, dict(home, request_id=f"wait.fuel.{i}"), ("WAIT", dict(player_id=ACTOR, cycles=1)),
                   ("BUDGET_CONSUMED", dict(player_id=ACTOR, reason="WAIT_FUEL", cost_paid=dict(storage=1),
                                            energy_gained=2)))
            p["fuel_outcome"] = p.pop("outcome")
            home = policy.decide(p)
            self.assertEqual(home["reason"], "continuity_watch" if i else "continuity_burn")
        self.assertEqual(home["memory"]["continuity"]["fuel_energy"], 4)
        m = home["memory"]
        # Observe another full interval. A real shortage still dispatches a normal plant trip.
        fresh = ready()["observation"]
        o.update(location=fresh["location"], affordances=fresh["affordances"])
        p.update(memory=m, fuel_outcome=None)
        for i in range(3):
            o["cycle"] += 1
            o["sequence"] += 1
            if i == 2:
                o["location"]["entities"][0]["stock_amount"] = 22
            job = policy.decide(p, floor=True)
            p["memory"] = job["memory"]
        self.assertEqual(job["proposal"]["arguments"]["entity_id"], "entity.production-node-ewm")
        self.assertEqual(job["memory"]["continuity"]["care"], m["continuity"]["care"])
        m["continuity"]["care"]["restored"] = 70
        self.assertEqual(policy.decide(dict(p, memory=m, fuel_outcome=None))["reason"], "invalid_input")

    def test_missing_or_ambiguous_workshop_or_quote_returns_unrepaired(self):
        for case in ("wrong", "price", "duplicate", "absent", "shared"):
            p = load()
            arrive(p, policy.decide(p))
            o = p["observation"]
            offer = o["affordances"][-1]
            if case == "wrong":
                offer["item_id"] = "other"
            elif case == "price":
                offer["requires"]["energy"] += 1
            elif case == "duplicate":
                o["affordances"].append(offer.copy())
            elif case == "absent":
                o["location"]["entities"].clear()
            else:
                offer["acting_for"] = "other"
            down = policy.decide(p)
            self.assertEqual(down["proposal"]["arguments"], dict(direction="down"))
            arrive(p, down, False)
            j = policy.decide(p)["memory"]["continuity"]
            self.assertEqual((j["care"]["phase"], j["condition"], j["loaded"]), ("deferred", 55, 3))

    def test_refused_repair_is_not_reissued(self):
        p = load()
        arrive(p, policy.decide(p))
        a = policy.decide(p)
        p.update(memory=a["memory"], outcome=dict(ok=False, settled=False, events=[], request_id=a["request_id"],
                                                   provenance=dict(player_id=ACTOR)))
        down = policy.decide(p)
        self.assertEqual(down["proposal"]["arguments"], dict(direction="down"))
        arrive(p, down, False)
        self.assertEqual(policy.decide(p)["memory"]["continuity"]["care"]["phase"], "deferred")

    def test_blocked_exit_halts_before_spending_reserve(self):
        p = load()
        arrive(p, policy.decide(p))
        p["observation"]["location"]["exits"].clear()
        stop = policy.decide(p)
        self.assertIsNone(stop["proposal"])
        j = stop["memory"]["continuity"]
        self.assertEqual((j["care"]["phase"], j["spent"], j["loaded"]), ("stranded", 3, 3))
        self.assertIsNone(policy.decide(dict(p, memory=stop["memory"], outcome=None))["proposal"])

    def test_no_second_diversion_after_refused_trip_even_if_still_worn(self):
        p = load()
        up = policy.decide(p)
        p.update(memory=up["memory"], outcome=dict(ok=False, settled=False, events=[], request_id=up["request_id"],
                                                   provenance=dict(player_id=ACTOR)))
        failed = policy.decide(p)
        self.assertEqual(failed["reason"], "continuity_burn")
        self.assertEqual(failed["memory"]["continuity"]["care"]["phase"], "deferred")
        o = p["observation"]
        for i in range(3):
            o["budgets"]["energy"] += 2
            o["budgets"]["storage"] += 1
            if i == 2:
                o["material_lots"] = []
            else:
                o["material_lots"][0]["amount"] -= 1
            settle(p, dict(failed, request_id=f"wait.after.{i}"), ("WAIT", dict(player_id=ACTOR, cycles=1)),
                   ("BUDGET_CONSUMED", dict(player_id=ACTOR, reason="WAIT_FUEL", cost_paid=dict(storage=1),
                                            energy_gained=2)))
            p["fuel_outcome"] = p.pop("outcome")
            failed = policy.decide(p)
        p.update(memory=failed["memory"], fuel_outcome=None)
        o["location"]["entities"][0]["stock_amount"] = 26
        for _ in range(2):
            o["cycle"] += 1
            o["sequence"] += 1
            pull = policy.decide(p)
            p["memory"] = pull["memory"]
        self.assertEqual(pull["reason"], "continuity_harvest")
        second = load(52)
        second["observation"]["budgets"].update(energy=50, compute=38)
        second["observation"].update(sequence=o["sequence"]+4, cycle=o["cycle"])
        settle(second, pull, *[(e["event_type"], e["payload"]) for e in second["outcome"]["events"]])
        resumed = policy.decide(second)
        self.assertEqual(resumed["reason"], "continuity_burn")
        self.assertEqual(resumed["memory"]["continuity"]["care"], failed["memory"]["continuity"]["care"])

    def test_wrong_debit_scope_or_tool_preserves_pending(self):
        for case in ("scope", "actor", "debit", "item", "condition", "missing", "cargo"):
            p = repaired()
            r = p["outcome"]
            if case == "scope":
                r["observation"]["world_id"] = "other"
            elif case == "actor":
                r["provenance"]["player_id"] = "other"
            elif case == "debit":
                r["events"][0]["payload"]["reason"] = "REPAIR"
            elif case == "item":
                r["events"][1]["payload"]["entity_id"] = "other"
            elif case == "condition":
                r["events"][1]["payload"]["set"]["condition"] -= 1
            elif case == "missing":
                r["events"].pop(0)
            else:
                r["observation"]["material_lots"][0]["amount"] = 3
            result = policy.decide(p)
            self.assertEqual(result["reason"], "invalid_input", case)
            self.assertEqual(result["memory"], p["memory"])
