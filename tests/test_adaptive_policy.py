"""Service is compared to observed recovery, including the material spent on intervention."""
from copy import deepcopy
import importlib.util
import json
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_reserve_care_policy import resident, step, load, burn, trip, settle, FOUNDER
else:
    from test_reserve_care_policy import resident, step, load, burn, trip, settle, FOUNDER

from noema_orin import adaptive_policy as policy, replenish_policy as service


def ready():
    p = resident()
    step(p)
    for i in range(3):
        load(p, step(p, 1))
        a = step(p)
        if not i:
            trip(p, a)
        while p["observation"]["material_lots"]:
            burn(p)
            step(p)
    return p


def decide(p, static=False):
    a = policy.decide(p, static=static)
    p.update(memory=json.loads(json.dumps(a["memory"])), outcome=None, fuel_outcome=None)
    return a


def sample(p, cache=42, source=9, *, static=False, gap=1):
    o = p["observation"]
    o.update(sequence=o["sequence"]+gap, cycle=o["cycle"]+gap)
    o["location"]["entities"][1]["stock_amount"] = cache
    o["location"]["entities"][2]["stock_amount"] = source
    return decide(p, static)


def baseline(static=False):
    p = ready()
    for v in (42, 42, 38.8444, 39.6888, 40.5332, 41.3776, 42, 42):
        assert sample(p, v, static=static)["proposal"] is None
    return p


def operate(p, a, static=False):
    o, m = p["observation"], p["memory"]
    b, tool = o["budgets"], o["equipment"]["TOOL_SLOT"]
    home, annex, node = m["origin"], m["annex"], m["active"]["node"]
    assert a["proposal"]["arguments"] == dict(operation="HARVEST", entity_id=service.SOURCE, amount=1)
    b.update(energy=b["energy"]-1, compute=b["compute"]-1, storage=b["storage"]-3)
    tool["condition"] -= 3
    o["material_lots"] = [dict(material="SALVAGE_COMPOSITE", grade="REFINED", amount=3, origin_room_id=home)]
    o["location"]["entities"][2]["stock_amount"] = 6
    settle(p, a,
           ("ENTITY_UPDATE", dict(entity_id=tool["item_id"], set=dict(condition=tool["condition"], equipped_slot="TOOL_SLOT"))),
           ("BUDGET_CONSUMED", dict(player_id=FOUNDER, reason="HARVEST", cost_paid=dict(energy=1, compute=1))),
           ("RESOURCE_TRANSFER", dict(kind="harvest", resource="materials", amount=3, grade="REFINED",
                                      from_id=service.SOURCE, to_id=FOUNDER)),
           ("ENTITY_UPDATE", dict(entity_id=service.SOURCE, field="stock_amount", operation="HARVEST", to=6)))
    up = decide(p, static)
    assert up["proposal"]["arguments"] == dict(direction="up")
    prior = o["location"], o["affordances"]
    o["location"] = dict(room_id=annex, entities=[dict(entity_type="INFRASTRUCTURE", label="production-node",
                         entity_id=node, condition=20)], exits=[dict(direction="down", two_way=True, to_room_id=home)])
    o["affordances"] = [dict(action="MOVE", verb="MOVE", target_id="down", available=True, requires=dict(energy=2)),
                         dict(action="BUILD", verb="BUILD", operation="RESTORE", target_id=node,
                              available=True, requires=service.RESTORE)]
    b["energy"] -= 2
    settle(p, up, ("MOVE", dict(player_id=FOUNDER, direction="up", to=annex, cost_paid=dict(energy=2), **{"from": home})))
    restore = decide(p, static)
    assert restore["proposal"]["arguments"] == dict(operation="RESTORE", entity_id=node)
    b.update(energy=b["energy"]-7, compute=b["compute"]-3, storage=b["storage"]+2)
    o["material_lots"][0]["amount"] = 1
    machine = o["location"]["entities"][0]
    machine["repairable"] = True
    o["affordances"][-1].update(action="REPAIR", verb="COMMIT", operation="REPAIR", requires=service.REPAIR)
    settle(p, restore,
           ("BUDGET_CONSUMED", dict(player_id=FOUNDER, reason="RESTORE", cost_paid=service.RESTORE,
                                    **{"class": "production_node"})),
           ("ENTITY_UPDATE", dict(entity_id=node, operation="RESTORE", unset=["unclaimed"],
                                  set=dict(condition=20, unclaimed=False, last_steward_cycle=o["cycle"]))))
    for health in (20, 35):
        repair = decide(p, static)
        assert repair["proposal"]["arguments"] == dict(operation="REPAIR", entity_id=node)
        b.update(energy=b["energy"]-3, compute=b["compute"]-2)
        machine["condition"] = health+15
        settle(p, repair, ("BUDGET_CONSUMED", dict(player_id=FOUNDER, reason="REPAIR", cost_paid=service.REPAIR)),
               ("ENTITY_UPDATE", dict(entity_id=node, actor_id=FOUNDER, field="condition", operation="REPAIR",
                                      to=health+15, **{"from": health})))
    down = decide(p, static)
    assert down["proposal"]["arguments"] == dict(direction="down")
    o["location"], o["affordances"] = prior
    b["energy"] -= 2
    settle(p, down, ("MOVE", dict(player_id=FOUNDER, direction="down", to=home, cost_paid=dict(energy=2),
                                  **{"from": annex})))
    assert decide(p, static)["proposal"] is None


def trial(static=False, *, fast=False):
    p = baseline(static)
    operate(p, sample(p, 38.8444, static=static), static)
    burn(p)
    source = p["observation"]["location"]["entities"][2]
    source["stock_amount"] = 9 if fast else 7
    p["observation"]["location"]["entities"][1]["stock_amount"] = 42 if fast else 41
    decide(p, static)
    for _ in range(11):
        sample(p, static=static)
    return p


class Adaptive(unittest.TestCase):
    def test_control_recovery_is_passive_and_includes_loss_cycle(self):
        p = baseline()
        j = p["memory"]["adaptive"]
        self.assertEqual(j["signals"], [])
        episode, = j["episodes"]
        self.assertEqual((episode["mode"], episode["elapsed"], episode["shortfall"]), ("baseline", 4, 7.556))
        self.assertEqual(len(episode["samples"]), 5)

    def test_decline_faster_but_worse_joint_outcome(self):
        p = trial()
        j = p["memory"]["adaptive"]
        self.assertEqual(j["episodes"][1]["samples"][0]["deficit"], 6.1556)
        self.assertEqual(j["episodes"][1]["elapsed"], 2)
        self.assertEqual(j["episodes"][1]["shortfall"], 9.1556)
        p["static"] = True
        self.assertIsNone(sample(p, 38.8444)["proposal"])
        self.assertEqual(p["memory"]["adaptive"]["episodes"][-1]["mode"], "observe")
        self.assertEqual(j["balance"]["energy"], 38)
        self.assertEqual(j["condition"], 60)

    def test_static_repeat_and_learned_repeat_when_both_outcomes_pass(self):
        for static in (False, True):
            p = trial(static, fast=not static)
            previous = deepcopy(p["memory"]["reserve_care"])
            a = sample(p, 38.8444, static=static)
            self.assertEqual(a["proposal"]["arguments"]["entity_id"], service.SOURCE)
            operate(p, a, static)
            self.assertEqual(previous, p["memory"]["reserve_care"])
            self.assertEqual(len(p["memory"]["adaptive"]["signals"]), 2)

    def test_no_repeated_proposal_on_missing_refused_or_inconsistent_receipt(self):
        p = baseline()
        a = sample(p, 38.8444)
        self.assertEqual(policy.decide(p)["reason"], "pending")
        p["outcome"] = dict(request_id=a["request_id"], events=[], ok=False, settled=False,
                            provenance=dict(player_id="player.Other"))
        self.assertEqual(policy.decide(p)["reason"], "invalid_input")
        p["outcome"]["provenance"]["player_id"] = FOUNDER
        self.assertIsNone(decide(p)["proposal"])
        self.assertEqual(p["memory"]["adaptive"]["phase"], "deferred")
        self.assertIsNone(sample(p)["proposal"])

    def test_safety_limits_apply_to_static_even_when_bypassing_comparison(self):
        p = trial(static=True)
        j, o = p["memory"]["adaptive"], p["observation"]
        plateau = dict(cache=42, source=9)
        self.assertEqual(policy._choice(j, o, plateau)[0], "repeat")
        for case in ("tool", "cargo", "compute", "funds", "cooldown"):
            w, view = deepcopy(j), deepcopy(o)
            if case == "tool":
                w["condition"] = 3
            elif case == "cargo":
                w["loaded"] = 1
            elif case == "compute":
                view["budgets"]["compute"] = 7
            elif case == "funds":
                w["balance"]["energy"] = 31
            else:
                w["cycle"] = w["signals"][0]["cycle"]+11
            self.assertEqual(policy._choice(w, view, plateau)[0], "observe", case)

    def test_gap_does_not_shorten_an_episode_or_make_it_reusable(self):
        p = ready()
        sample(p)
        sample(p)
        sample(p, 38.8444)
        a = sample(p, gap=3)
        self.assertIsNone(a["proposal"])
        self.assertEqual(a["memory"]["adaptive"]["reason"], "incomplete_observations")
        sample(p)
        self.assertIsNone(sample(p, 38.8444)["proposal"])

    def test_equal_elapsed_does_not_win_even_at_lower_shortfall(self):
        base = dict(elapsed=4, shortfall=7.556)
        self.assertFalse(policy._improved(base, dict(elapsed=4, shortfall=6)))
        self.assertTrue(policy._improved(base, dict(elapsed=3, shortfall=7.556)))

    def test_source_offer_and_local_evidence_required(self):
        p = baseline()
        for case in ("quote", "gap", "mismatch", "wrong_scope", "static", "score"):
            q = deepcopy(p)
            if case == "quote":
                q["observation"]["affordances"][0]["acting_for"] = "org.invalid"
            if case == "mismatch":
                sample(q, 43)
                sample(q, 43)
            if case == "wrong_scope":
                q["genesis_id"] = "different"
            if case == "score":
                q["memory"]["adaptive"]["episodes"][0]["shortfall"] += 1
            self.assertIsNone(sample(q, 39.8444 if case == "mismatch" else 38.8444,
                                     static=case == "static", gap=2 if case == "gap" else 1)["proposal"], case)
