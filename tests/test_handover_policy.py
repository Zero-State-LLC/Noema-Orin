"""Volunteer opportunities use a resident's own observations and receipts."""
import importlib.util
from copy import deepcopy
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_client.policy import ClientPolicy
from noema_orin import handover_policy as policy, yard_policy as yard

if __package__:
    from . import test_yard_policy as fixtures
else:
    import test_yard_policy as fixtures


def start():
    p = fixtures.Yard()._builder()
    m = p["memory"]
    m["active"] = dict(node="entity.producer", scope=m["scope"][:3]+["steward"], origin=m["origin"],
                       annex=m["annex"], built_cycle=1, sequence=30, paid=dict(energy=7, compute=3,
                       storage=3, influence=0))
    first = policy.decide(p)
    assert first["reason"] == "handover_waiting" and first["proposal"] is None
    assert "yard" not in first["memory"]
    p["memory"] = first["memory"]
    return p


def opening():
    p = start()
    o = p["observation"]
    o["sequence"] += 3
    o["location"]["exits"] = [dict(direction="south", to_room_name="Solar Yard", two_way=True,
                                    to_room_id=fixtures.YARD)]
    o["affordances"][-1] = dict(action="MOVE", verb="MOVE", target_id="south", available=True,
                                requires=dict(energy=2))
    return p


@unittest.skipUnless(ClientPolicy(allowed_actions=["SURVEY_SITE"]).permits("SURVEY_SITE"),
                     "candidate SDK required for survey")
class Handover(unittest.TestCase):
    def test_wait_by_cycles_then_revalidate_and_take_over(self):
        p = start()
        o = p["observation"]
        for cycle in (70, 70, 71):
            o.update(cycle=cycle, sequence=o["sequence"]+1)
            result = policy.decide(p)
            self.assertEqual(result["reason"], "handover_waiting")
            p["memory"] = result["memory"]
        o.update(cycle=72, sequence=420)
        for bad in ("offer", "price", "cargo", "authority", "tool", "scope"):
            q = deepcopy(p)
            view = q["observation"]
            if bad == "offer":
                view["affordances"].pop()
            elif bad == "price":
                view["affordances"][-1]["requires"]["storage"] = 0
            elif bad == "cargo":
                view["budgets"]["storage"] -= 1
            elif bad == "authority":
                view["affordances"][-1]["acting_for"] = "org.one"
            elif bad == "scope":
                q["genesis_id"] = "other"
            else:
                view["equipment"]["TOOL_SLOT"]["condition"] -= 3
            self.assertIsNone(policy.decide(q)["proposal"], bad)
        taken = policy.decide(p)
        self.assertEqual(taken["proposal"]["arguments"]["operation"], "HARVEST")
        self.assertEqual(taken["memory"]["handover"]["phase"], "filling")
        self.assertEqual(policy.decide(dict(p, memory=taken["memory"]))["reason"], "pending")
        self.assertEqual(yard.decide(fixtures.Yard()._builder())["reason"], "yard_harvest")

    def test_new_route_is_observation_only(self):
        p = opening()
        a = policy.decide(p)
        self.assertIsNone(a["proposal"])
        m = a["memory"]
        self.assertNotIn("yard", m)
        self.assertEqual(m["handover"]["phase"], "observed")
        self.assertEqual(m["handover"]["observed_sequence"], p["observation"]["sequence"])
        self.assertNotIn("receipts", m["handover"])
        self.assertNotIn("peer", m["handover"])
        self.assertEqual(m["replenish"]["node"], "entity.producer")
        self.assertEqual(m["replenish"]["spent"], 0)

    def test_ambiguous_routes_and_missing_evidence_cannot_trigger_work(self):
        for case in ("missing", "duplicate", "oneway", "route", "stale", "project", "budget", "owner"):
            p = opening()
            o = p["observation"]
            if case == "missing":
                o["affordances"].pop()
            elif case == "duplicate":
                o["location"]["exits"] *= 2
            elif case == "oneway":
                o["location"]["exits"][0]["two_way"] = False
            elif case == "route":
                o["location"]["exits"][0]["to_room_id"] = "elsewhere"
            elif case == "stale":
                o["sequence"] = p["memory"]["handover"]["offered_sequence"]
            elif case == "project":
                o["affordances"].append(fixtures.Yard()._builder()["observation"]["affordances"][-1])
            elif case == "budget":
                o["budgets"]["energy"] += 1
            else:
                p["memory"]["active"]["scope"][2] = "player.other"
            a = policy.decide(p)
            self.assertIsNone(a["proposal"], case)
            self.assertNotIn("replenish", a["memory"], case)

    def test_witness_can_respond_to_later_shortage_using_own_assignment(self):
        p = opening()
        o = p["observation"]
        m = p["memory"]
        o["location"]["entities"] += [
            dict(entity_id="entity.salvage-cache", stock_resource="materials", stock_amount=26, harvestable=True),
            dict(entity_id="entity.production-node-ewm", stock_resource="materials", stock_amount=9, harvestable=True),
        ]
        o["location"]["exits"].append(dict(direction="up", two_way=True, to_room_id=m["annex"],
                                           to_room_name="Workshop Annex"))
        o["affordances"] += [
            dict(action="MOVE", verb="MOVE", target_id="up", available=True, requires=dict(energy=2)),
            dict(action="HARVEST", operation="HARVEST", verb="COMMIT", target_id="entity.production-node-ewm",
                 available=True, requires=dict(energy=1, compute=1)),
        ]
        a = policy.decide(p)
        self.assertIsNone(a["proposal"])
        p["memory"] = a["memory"]
        # A second distinct settled cycle confirms the observed stock plateau.
        o["cycle"] += 1
        o["sequence"] += 1
        p["memory"] = policy.decide(p)["memory"]
        o["cycle"] += 1
        o["sequence"] += 3
        o["location"]["entities"][-2]["stock_amount"] = 22.3473
        chosen = policy.decide(p)
        self.assertEqual(chosen["proposal"]["arguments"], dict(entity_id="entity.production-node-ewm",
                                                                amount=1, operation="HARVEST"))
        self.assertNotIn("yard", chosen["memory"])
        for case in ("paid", "node", "offer", "observation", "replay"):
            q = deepcopy(p)
            saved = q["memory"]
            if case == "paid":
                saved["active"]["paid"]["storage"] = 0
            elif case == "node":
                saved["active"]["node"] = "entity.other"
            elif case == "offer":
                saved["handover"]["offered_sequence"] = saved["handover"]["observed_sequence"]
            elif case == "observation":
                saved["handover"]["observed_sequence"] += 200
            else:
                q["observation"]["sequence"] -= 60
            self.assertIsNone(policy.decide(q)["proposal"], case)

    def test_learn_both_stocks_and_rearm_on_higher_capacity(self):
        j = dict(cycle=1, sequence=10, loaded=0)
        def observe(cache, source, step=1):
            j["cycle"] += step
            j["sequence"] += 1
            return policy._stock_signal(j, cache, source)
        self.assertFalse(observe(26, 9)[1])
        self.assertFalse(observe(26, 9, 0)[1])
        self.assertFalse(observe(22.3473, 9)[1])  # duplicate round is not confirmation
        for stock, source, drop in ((26, 9, 22.3473), (29, 9, 25.3945), (32, 10, 28.51)):
            self.assertFalse(observe(stock, source)[1])
            self.assertFalse(observe(stock, source)[1])
            self.assertTrue(observe(drop, source)[1])
            self.assertFalse(observe(drop, source, 0)[1])
            self.assertFalse(observe(stock-1, source)[0])
            self.assertTrue(observe(stock, source)[0])
            self.assertFalse(observe(stock, source)[1])
            self.assertFalse(observe(drop, source, 2)[1])  # observations missing
            self.assertFalse(observe(stock, source)[1])
            self.assertFalse(observe(stock, source)[1])
            self.assertFalse(observe(drop, source-3)[1])  # ambiguous second deficit
        self.assertFalse(observe(None, 9)[1])
        self.assertFalse(observe(26, 9)[0])  # obsolete lower floor
