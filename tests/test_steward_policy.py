"""The experimental steward needs complete local evidence before extending service."""
from copy import deepcopy
import importlib.util
import unittest

if __package__:
    from .test_caretaker_policy import ACTOR, ANNEX, NODE, PRICE, keeper
else:
    from test_caretaker_policy import ACTOR, ANNEX, NODE, PRICE, keeper


def steward(phase="monitoring", energy=41):
    p = keeper(phase, energy=energy)
    p["memory"]["scope"][-1] = p["role"] = "steward"
    obs = p["observation"]
    if phase == "monitoring":
        obs["location"]["entities"][0].update(condition=75, repairable=True)
        obs["affordances"].append(dict(action="REPAIR", verb="COMMIT", operation="REPAIR", target_id=NODE,
                                       available=True, requires=dict(energy=3, compute=2)))
    return p


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires SDK")
class StewardTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.annex_policy import decide
        self.choose = decide

    def train(self, delivery_delay=0):
        p = steward("refuel", energy=60)
        p["memory"].update(charging=True)
        req = self.choose(p)
        self.assertEqual(req["proposal"]["arguments"]["amount"], 5)
        obs = p["observation"]
        obs.update(sequence=54, material_lots=[dict(amount=5)])
        obs["budgets"].update(storage=11, energy=58, compute=54)
        paid = dict(ok=True, settled=True, observation=deepcopy(obs), request_id=req["request_id"],
                    provenance=dict(player_id=ACTOR), events=[
            dict(event_type="BUDGET_CONSUMED", sequence=52, payload=dict(
                player_id=ACTOR, cost_paid=dict(energy=2, compute=1), reason="HARVEST")),
            dict(event_type="RESOURCE_TRANSFER", sequence=53, payload=dict(
                kind="harvest", resource="materials", from_id="entity.cache", to_id=ACTOR, amount=5)),
            dict(event_type="ENTITY_UPDATE", sequence=54, payload=dict(
                operation="HARVEST", field="stock_amount", entity_id="entity.cache"))])
        result = self.choose(dict(p, memory=req["memory"], outcome=paid))
        for n in range(1, 6):
            obs.update(sequence=54+n, cycle=20+n, material_lots=[dict(amount=5-n)] if n < 5 else [])
            obs["budgets"].update(storage=11+n, energy=58+n*2)
            wait = dict(ok=True, settled=True, observation=deepcopy(obs), request_id=f"wait.{n}",
                        provenance=dict(player_id=ACTOR), events=[
                dict(event_type="WAIT", sequence=53+n, payload=dict(player_id=ACTOR, cycles=1)),
                dict(event_type="BUDGET_CONSUMED", sequence=54+n, payload=dict(
                    player_id=ACTOR, cost_paid=dict(storage=1), reason="WAIT_FUEL", energy_gained=2))])
            if n == 5:
                obs["cycle"] += delivery_delay
                obs["sequence"] += delivery_delay
            before = deepcopy(result["memory"])
            forged = deepcopy(wait)
            forged["events"][-1]["payload"]["energy_gained"] = 4
            held = self.choose(dict(p, memory=result["memory"], fuel_outcome=forged))
            self.assertEqual(before, held["memory"])
            self.assertIsNone(held["proposal"])
            result = self.choose(dict(p, memory=result["memory"], fuel_outcome=wait))
            evidence = result["memory"]["proficiency"]
            self.assertEqual("fuel" in evidence, n == 5)
        return result["memory"]["proficiency"]

    def demonstrated(self):
        p = steward()
        p["observation"].update(sequence=88, cycle=32)
        m = p["memory"]
        m.update(sequence=87, cycle=31, proficiency=self.train(), restores=1, repairs=1,
                 history=[dict(target=NODE, site=ANNEX, sequence=78, cycle=30, before=60, after=75,
                               paid=dict(energy=3, compute=2))],
                 restoration=dict(sequence=70, cycle=29, condition=50, paid=PRICE))
        m["restorations"] = [dict(m["restoration"], abandonment=dict(sequence=61, cycle=28),
                                  shortage=dict(sequence=63, cycle=28, stock=8))]
        return p

    def test_default_and_earned_departure(self):
        self.assertEqual(self.choose(steward())["reason"], "move")
        p = self.demonstrated()
        choice = self.choose(p)
        self.assertEqual(choice["reason"], "repair")
        self.assertEqual(choice["memory"]["proficiency"]["threshold"], 30)
        use = choice["memory"]["proficiency"]["last_extension"]
        self.assertEqual((use["repair"], use["restoration"], use["burn"], use["energy"]), (78, 70, 59, 41))
        p["observation"]["budgets"]["energy"] = 30
        self.assertEqual(self.choose(p)["reason"], "move")

    def test_no_transfer_to_other_site_or_stale_expensive_service(self):
        p = self.demonstrated()
        for case in ("scope", "missing", "expired", "storage", "history", "restoration", "price", "level"):
            stale = deepcopy(p)
            m = stale["memory"]
            if case == "scope":
                m["proficiency"]["scope"][-1] = "entity.unrelated"
            if case == "missing":
                del m["proficiency"]["fuel"]
            if case == "expired":
                stale["observation"]["cycle"] = 80
            if case == "storage":
                stale["observation"]["affordances"][-1]["requires"]["storage"] = 1
            if case == "history":
                m["history"][-1]["target"] = "entity.other"
            if case == "restoration":
                m["restorations"] = []
            if case == "price":
                m["proficiency"]["fuel"]["paid"]["energy"] = 3
            if case == "level":
                m["proficiency"] = dict(level=1, threshold=30)
            fallback = self.choose(stale)
            self.assertEqual(fallback["reason"], "move", case)
            self.assertEqual(fallback["memory"]["proficiency"]["threshold"], 45)
            self.assertNotIn("last_extension", fallback["memory"]["proficiency"])

    def test_refusal_invalidates_service_preference(self):
        p = self.demonstrated()
        request = self.choose(p)
        denied = dict(request_id=request["request_id"], ok=False, settled=False)
        result = self.choose(dict(p, memory=request["memory"], outcome=denied))
        self.assertEqual(result["memory"]["phase"], "rejected")
        self.assertEqual(result["memory"]["proficiency"]["level"], 0)
        self.assertNotIn("fuel", result["memory"]["proficiency"])

    def test_keeper_unchanged_and_no_new_authority(self):
        p = self.demonstrated()
        p["role"] = p["memory"]["scope"][-1] = "keeper"
        self.assertEqual(self.choose(p)["reason"], "move")
        p = self.demonstrated()
        p["observation"]["location"]["exits"][0]["two_way"] = False
        self.assertIsNone(self.choose(p)["proposal"])
        p = self.demonstrated()
        p["observation"]["budgets"]["energy"] = 12
        self.assertIsNone(self.choose(p)["proposal"])

    def test_delayed_delivery_cannot_extend_fuel_evidence_beyond_24_cycles(self):
        packet = self.demonstrated()
        for delay in (0, 1, 2):
            packet["memory"]["proficiency"] = self.train(delivery_delay=delay)
            self.assertEqual(packet["memory"]["proficiency"]["fuel"]["cycle"], 25)
            packet["observation"]["cycle"] = 49
            at_boundary = self.choose(packet)
            self.assertEqual(at_boundary["reason"], "repair")
            packet["observation"]["cycle"] = 50
            expired = self.choose(packet)
            self.assertEqual(expired["reason"], "move")
            self.assertEqual(expired["memory"]["proficiency"]["reason"], "invalid_refill")

    def test_prior_reconciliation_clock_cache_requires_new_evidence(self):
        packet = self.demonstrated()
        packet["memory"]["proficiency"]["version"] = 1
        choice = self.choose(packet)
        self.assertEqual(choice["reason"], "move")
        self.assertEqual(choice["memory"]["proficiency"]["version"], 2)
        self.assertNotIn("fuel", choice["memory"]["proficiency"])
        self.assertEqual(choice["memory"]["history"], packet["memory"]["history"])
