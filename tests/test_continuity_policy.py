"""Bounded personal work requires intact prior evidence and a fresh local observation."""
from copy import deepcopy
import importlib.util
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_mutual_policy import resident, packet, PEERS, ORG, WORKS
    from .test_replenish_policy import signal
else:
    from test_mutual_policy import resident, packet, PEERS, ORG, WORKS
    from test_replenish_policy import signal
from noema_orin import continuity_policy as policy, mutual_policy as mutual
from noema_orin.keeper import balance


def ready():
    p = resident("founder")
    o, m = p["observation"], p["memory"]
    seed = signal()["observation"]
    o.update(cycle=53, sequence=190, equipment=seed["equipment"], affordances=seed["affordances"],
             location=seed["location"], organizations=packet("founder", "accepted")["observation"]["organizations"])
    o["location"]["room_id"] = m["origin"]
    o["location"]["exits"][0]["to_room_id"] = m["annex"]
    o["location"]["entities"][0].update(stock_amount=26, entity_type="NODE", label="salvage-cache")
    o["affordances"].append(dict(o["affordances"][0], target_id=policy.service.CACHE))
    o["organizations"][0].update(**mutual.TERMS, created_cycle=50)
    o["organizations"][0]["offices"][0].update(holder_player_id=PEERS["steward"])
    o["budgets"]["energy"] = 46
    m.update(sequence=190, cycle=53)
    m["active"].update(scope=m["scope"][:3]+["steward"], origin=m["origin"], annex=m["annex"])
    m["replenish"].update(tool="item.tool", condition=91, peak=dict(cache=26, source=9))
    rows = [dict(op=op, sequence=171+i, cycle=50, cost=mutual.coop.PRICE[op])
            for i, op in enumerate(("ORG_CREATE", "MESSAGE", "ORG_MEMBER_ADD", "ORG_OFFICE_CREATE", "ORG_OFFICE_ASSIGN"))]
    rows.extend(dict(op="WAIT_FUEL", sequence=180+i, cycle=50+i, units=1, gained=2) for i in range(3))
    m["mutual"] = dict(scope=m["scope"][:3]+["founder"], origin=m["origin"], phase="complete",
                       sequence=190, cycle=53, started=50, initial=m["replenish"]["balance"], balance=balance(o),
                       loaded=0, receipts=rows, trade_id="trade.1", org=ORG, consent="msg.174.abc",
                       office=WORKS, observed_delivery=177, last_fuel_id="wait.3", fuel_units=3, fuel_energy=6)
    return p


def tick(p):
    a = policy.decide(p)
    p["memory"] = a["memory"]
    p["observation"]["sequence"] += 1
    p["observation"]["cycle"] += 1
    return a


class Continuity(unittest.TestCase):
    def test_reserve_mode_is_host_controlled(self):
        for floor in (True, False):
            p = ready()
            p["floor"] = not floor
            for _ in range(2):
                result = policy.decide(p, floor=floor)
                p["memory"] = result["memory"]
                p["observation"]["cycle"] += 1
                p["observation"]["sequence"] += 1
            self.assertEqual(result["proposal"] is None, floor)

    def test_only_below_departure_requirement(self):
        p = ready()
        for _ in range(2):
            p["memory"] = policy.decide(p, floor=True)["memory"]
            p["observation"]["cycle"] += 1
            p["observation"]["sequence"] += 1
        for delta in (-1, 0, 1):
            m, o = deepcopy(p["memory"]), deepcopy(p["observation"])
            j = m["continuity"]
            j["refueling"] = True
            j["balance"]["energy"] = o["budgets"]["energy"] = policy.service.DEPARTURE_ENERGY + delta
            result = policy._reserve(dict(m, replenish=j), o, floor=True)
            if delta < 0:
                self.assertEqual(result["proposal"]["arguments"]["entity_id"], policy.service.CACHE)
                self.assertEqual(j["pending"]["deficit"], 1)
            else:
                self.assertIsNone(result)
                self.assertFalse(j["refueling"])

    def test_no_duplicate_or_racing_and_no_lost_history(self):
        p = ready()
        before = deepcopy(p["memory"])
        self.assertEqual(tick(p)["reason"], "continuity_watch")
        a = tick(p)
        self.assertEqual(a["proposal"], dict(command="COMMIT", arguments=dict(
            operation="HARVEST", entity_id=policy.service.CACHE, amount=1)))
        self.assertEqual(a["memory"]["continuity"]["pending"]["purpose"], "fuel_top_up")
        self.assertEqual(tick(p)["reason"], "pending")
        for k in ("mutual", "replenish"):
            self.assertEqual(before[k], p["memory"][k])
        p["outcome"] = dict(ok=False, settled=False, events=[], request_id=a["request_id"],
                            provenance=dict(player_id=PEERS["founder"]))
        self.assertIsNone(tick(p)["proposal"])
        del p["outcome"]
        self.assertIsNone(tick(p)["proposal"])

    def test_proof_gates(self):
        for case in ("receipt", "role", "delivery", "cost", "tool", "source", "assignment", "timing", "budget"):
            p = ready()
            tick(p)
            m, o = p["memory"], p["observation"]
            if case == "receipt":
                m["mutual"]["receipts"].pop()
            elif case == "role":
                o["organizations"][0]["my_role"] = "member"
            elif case == "delivery":
                m["mutual"]["observed_delivery"] = 171
            elif case == "cost":
                m["replenish"]["receipts"].pop()
            elif case == "tool":
                o["equipment"]["TOOL_SLOT"]["condition"] = 2
            elif case == "source":
                o["location"]["entities"][1]["stock_amount"] = 8
            elif case == "assignment":
                m["active"]["scope"][-1] = "observer"
            elif case == "timing":
                o["cycle"] += 1
            else:
                o["budgets"]["energy"] += 1
            self.assertIsNone(tick(p)["proposal"], case)

    def test_personal_burn_requires_verified_debit_and_rearming(self):
        p = ready()
        tick(p)
        chosen = policy.decide(p)
        p["memory"] = chosen["memory"]
        actor = PEERS["founder"]
        o = p["observation"]
        o["budgets"].update(energy=45, storage=13, compute=39)
        o["material_lots"] = [dict(material="SALVAGE_COMPOSITE", grade="REFINED",
                                   origin_room_id="room.start", amount=3)]
        o["equipment"]["TOOL_SLOT"]["condition"] = 88
        stocks = o["location"]["entities"]
        stocks[0]["stock_amount"] = 23
        o["sequence"] += 4

        def receipt(rid, events):
            return dict(ok=True, settled=True, provenance=dict(player_id=actor), observation=deepcopy(o),
                        request_id=rid, events=[dict(event_type=k, payload=v, sequence=o["sequence"]-len(events)+i+1)
                                                for i, (k, v) in enumerate(events)])

        p["outcome"] = receipt(chosen["request_id"], [
            ("ENTITY_UPDATE", dict(entity_id="item.tool", set=dict(condition=88, equipped_slot="TOOL_SLOT"))),
            ("BUDGET_CONSUMED", dict(player_id=actor, reason="HARVEST", cost_paid=dict(energy=1, compute=1))),
            ("RESOURCE_TRANSFER", dict(kind="harvest", resource="materials", amount=3, to_id=actor,
                                       from_id=policy.service.CACHE, grade="REFINED")),
            ("ENTITY_UPDATE", dict(entity_id=policy.service.CACHE, field="stock_amount", operation="HARVEST", to=23)),
        ])
        denied = deepcopy(p)
        denied["outcome"]["settled"] = False
        self.assertEqual(policy.decide(denied)["reason"], "invalid_input")
        wrong = deepcopy(p)
        wrong["outcome"]["events"][-1]["payload"]["to"] = 22
        self.assertEqual(policy.decide(wrong)["reason"], "invalid_input")
        self.assertEqual(tick(p)["reason"], "continuity_burn")
        row = p["memory"]["continuity"]["receipts"][0]
        self.assertEqual((row["source"], row["stock_before"], row["stock_after"]), (policy.service.CACHE, 26, 23))
        del p["outcome"]
        for i in range(3):
            o["budgets"]["energy"] += 2
            o["budgets"]["storage"] += 1
            o["sequence"] += 2
            if i == 2:
                o["material_lots"].clear()
            else:
                o["material_lots"][0]["amount"] -= 1
            self.assertEqual(policy.decide(p)["reason"], "invalid_input")
            p["fuel_outcome"] = receipt("wait." + str(4+i), [
                ("WAIT", dict(player_id=actor, cycles=1)),
                ("BUDGET_CONSUMED", dict(player_id=actor, reason="WAIT_FUEL", cost_paid=dict(storage=1),
                                         energy_gained=2)),
            ])
            denied = deepcopy(p)
            denied["fuel_outcome"]["events"][-1]["payload"]["energy_gained"] = 3
            self.assertEqual(policy.decide(denied)["reason"], "invalid_input")
            self.assertEqual(tick(p)["reason"], "continuity_burn" if i < 2 else "continuity_watch")
            self.assertEqual(policy.decide(p)["reason"], "invalid_input")
            del p["fuel_outcome"]
        j = p["memory"]["continuity"]
        self.assertEqual((j["spent"], j["fuel_energy"], j["balance"]["energy"]), (1, 6, 51))
        self.assertEqual([b["purpose"] for b in j["burns"]], ["reserve"]*3)
        stocks[1]["stock_amount"] = 9
        stocks[0]["stock_amount"] = 22
        self.assertIsNone(tick(p)["proposal"])
        self.assertEqual(p["memory"]["continuity"]["signals"], [])
        stocks[0]["stock_amount"] = 26
        self.assertIsNone(tick(p)["proposal"])
        self.assertEqual(tick(p)["memory"]["continuity"]["pending"]["deficit"], 3)

    def test_true_drop_only_after_stable_stock_and_within_trip_allowance(self):
        p = ready()
        tick(p)
        o = p["observation"]
        # Observe a local plateau while the personal quote is temporarily unavailable.
        quote = o["affordances"].pop()
        self.assertIsNone(tick(p)["proposal"])
        o["affordances"].append(quote)
        o["location"]["entities"][0]["stock_amount"] = 22
        capped = deepcopy(p)
        capped["memory"]["continuity"]["signals"] = [dict(cycle=i) for i in range(policy.TRIPS)]
        self.assertIsNone(tick(capped)["proposal"])
        low = deepcopy(p)
        low["observation"]["budgets"]["compute"] = 7
        self.assertIsNone(tick(low)["proposal"])
        a = tick(p)
        self.assertEqual(a["reason"], "continuity_harvest")
        j = a["memory"]["continuity"]
        self.assertNotIn("purpose", j["pending"])
        self.assertEqual(a["proposal"]["arguments"]["entity_id"], mutual.SOURCE)
        self.assertEqual(len(j["signals"]), 1)

    def test_no_fallback_to_service_stock(self):
        for case in ("missing", "duplicate", "amount", "small", "grade", "shared", "unavailable"):
            p = ready()
            o = p["observation"]
            cache = o["location"]["entities"][0]
            quote = o["affordances"][-1]
            if case == "missing":
                o["affordances"].pop()
            elif case == "duplicate":
                o["affordances"].append(dict(quote))
            elif case == "amount":
                quote.update(requires=dict(energy=2, compute=1))
            elif case == "small":
                cache["stock_amount"] = 17
                p["memory"]["replenish"]["peak"]["cache"] = 17
            elif case == "grade":
                cache["condition"] = 84
            elif case == "shared":
                quote.update(acting_for=ORG, office_id=WORKS)
            else:
                quote["available"] = False
            self.assertEqual(tick(p)["reason"], "continuity_watch")
            self.assertIsNone(tick(p)["proposal"], case)


class RecoveryWatch(unittest.TestCase):
    def step(self, p, amount, jump=1):
        o = p["observation"]
        o["location"]["entities"][0]["stock_amount"] = amount
        result = policy.decide(p, watch=True)
        self.assertEqual(result["reason"], "continuity_watch")
        self.assertIsNone(result["proposal"])
        p["memory"] = result["memory"]
        o["sequence"] += 1
        o["cycle"] += jump

    def test_stall_dispatch_and_no_clock_acceleration(self):
        p = ready()
        for amount in (26, 26):
            self.step(p, amount)
        self.step(p, 22, 0)
        self.step(p, 22)
        self.step(p, 22)
        result = policy.decide(p, watch=True)
        self.assertEqual(result["reason"], "continuity_harvest")
        self.assertEqual(result["proposal"]["arguments"]["entity_id"], mutual.SOURCE)
        self.assertTrue(result["memory"]["continuity"]["checks"][-1]["stalled"])

    def test_no_dispatch_after_rebound_gap_or_source_loss(self):
        for case in ("rebound", "gap", "source"):
            p = ready()
            for amount in (26, 26):
                self.step(p, amount)
            self.step(p, 22, 2 if case == "gap" else 1)
            source = p["observation"]["location"]["entities"][1]
            if case == "source":
                source["stock_amount"] = 8
            self.step(p, 23 if case == "rebound" else 22)
            source["stock_amount"] = 9
            self.step(p, 22)
            self.step(p, 22)

    def test_history_bound(self):
        p = ready()
        for _ in range(15):
            for amount in (26, 26, 22, 23):
                self.step(p, amount)
        self.assertEqual(len(p["memory"]["continuity"]["checks"]), 12)
