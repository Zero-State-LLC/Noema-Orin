"""Outage detection, verified round trips and personal power observations."""
from copy import deepcopy
import importlib.util
import json
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_grid_policy import ACTOR, ROOM, GEN, packet, result
    from .test_paths_policy import links
else:
    from test_grid_policy import ACTOR, ROOM, GEN, packet, result
    from test_paths_policy import links

from noema_orin import survey_policy as policy
from noema_orin.keeper import balance

YARD, ANNEX = ROOM+".yard", "room.annex"
EXITS = (("up", ANNEX, 2), ("south", YARD, 1))


def power(o, target=GEN, usable=False):
    o["affordances"] = [a for a in o["affordances"] if a["action"] != "RECHARGE"]
    o["location"]["entities"] = [dict(entity_id=target, label="generator", entity_type="INFRASTRUCTURE",
                                      condition=82)] if target else []
    o["unclaimed_lines"] = [] if usable or not target else ["The generator is unclaimed."]
    if usable:
        o["affordances"].append(dict(action="RECHARGE", verb="COMMIT", operation="RECHARGE",
                                     available=True, target_id=target, target_label="generator"))


def start(energy=76):
    p = packet(0, energy, False)
    m, o = p["memory"], p["observation"]
    links(o, *EXITS)
    power(o)
    o["organizations"] = [dict(org_id="org.power", status="ACTIVE", name="Maintenance Mutual")]
    m.update(phase="grid", grid=dict(scope=m["scope"], room=ROOM, phase="complete", profile="reserve/1",
                                    cycle=6, sequence=44, builder=False, loaded=0, harvests=0, generator=GEN,
                                    balance=balance(o), tool="item.tool", condition=91, draws=1, gained=4,
                                    last_draw=5, receipts=[dict(op="RECHARGE", cycle=5, sequence=40, gained=4,
                                                              generator=GEN, condition=98)]))
    return p


def tick(p):
    a = policy.decide(p)
    p.update(memory=json.loads(json.dumps(a["memory"])), outcome=None)
    p["observation"]["cycle"] += 1
    p["observation"]["sequence"] += 1
    return a


def dispatch(p):
    tick(p)
    power(p["observation"], usable=True)
    tick(p)
    power(p["observation"])
    return tick(p)


def move(p, action, exits, target=None, usable=False):
    o = p["observation"]
    q = p["memory"]["survey"]["pending"]
    o["location"].update(room_id=q["to"])
    o["budgets"]["energy"] -= q["energy"]
    links(o, *exits)
    power(o, target, usable)
    p["outcome"] = result(action, o, [("MOVE", dict(player_id=ACTOR, direction=q["direction"],
                                             to=q["to"], cost_paid=dict(energy=q["energy"]), **{"from": q["from"]}))])


class Survey(unittest.TestCase):
    def test_repair_without_a_personal_grant(self):
        for condition, lines, recovered in [(75, [], True), (49, [], False), (35, [], False),
                                             (75, ["The generator is unclaimed."], False)]:
            p = start()
            o = p["observation"]
            machine = o["location"]["entities"][0]
            machine.update(condition=49, repairable=True)
            tick(p)
            machine.update(condition=condition)
            o["unclaimed_lines"] = lines
            self.assertIsNone(tick(p)["proposal"])
            trigger = p["memory"]["survey"]["trigger"]
            self.assertEqual(len(trigger), 2 if recovered else 1)
            self.assertFalse(trigger[-1]["usable"])
            power(o)
            self.assertEqual(tick(p)["proposal"] is not None, recovered)

    def test_recovery_history_needs_the_original_repair_evidence(self):
        p = start()
        o = p["observation"]
        o["location"]["entities"][0]["condition"] = 49
        tick(p)
        o["location"]["entities"][0]["condition"] = 75
        o["unclaimed_lines"] = []
        tick(p)
        power(o)
        for change in (dict(condition=49), dict(usable=True), dict(observed_repair=False)):
            stale = deepcopy(p)
            stale["memory"]["survey"]["trigger"][1].update(change)
            self.assertEqual(tick(stale)["reason"], "invalid_input")
        action = tick(p)
        move(p, action, (("north", ROOM, 1),) if p["memory"]["survey"]["pending"]["to"] == YARD
             else (("down", ROOM, 2),))
        self.assertIsNotNone(tick(p)["proposal"])

    def test_no_trigger_without_recovery_and_same_topology(self):
        for case in ("never", "wrong", "paid", "org", "links", "duplicate", "scope"):
            p = start()
            if case == "paid":
                p["memory"]["grid"]["receipts"][0]["gained"] = 2
            tick(p)
            o = p["observation"]
            if case != "never":
                power(o, usable=True)
            if case == "wrong":
                power(o, "entity.other", True)
            elif case == "org":
                o["organizations"].clear()
            elif case == "links":
                o["location"]["exits"].pop()
            elif case == "duplicate":
                o["affordances"].append(o["affordances"][-1])
            elif case == "scope":
                o["affordances"][-1]["acting_for"] = "org.power"
            self.assertIsNone(tick(p)["proposal"])
            power(o)
            self.assertIsNone(tick(p)["proposal"], case)

    def test_traverse_and_publish_only_observed_generators(self):
        p = start()
        a = dispatch(p)
        self.assertEqual(a["proposal"], dict(command="MOVE", arguments=dict(direction="south")))
        self.assertEqual(policy.decide(p)["reason"], "pending")
        initial = deepcopy(p["memory"]["grid"])
        move(p, a, [("north", ROOM, 1)], "entity.other", True)
        back = tick(p)
        self.assertEqual(back["proposal"]["arguments"], dict(direction="north"))
        move(p, back, EXITS, GEN)
        up = tick(p)
        move(p, up, [("down", ROOM, 2)])
        down = tick(p)
        move(p, down, EXITS, GEN)
        done = tick(p)
        self.assertEqual(done["reason"], "survey_complete")
        j = done["memory"]["survey"]
        self.assertEqual((j["moves"], j["spent"], j["room"]), (4, 6, ROOM))
        self.assertEqual([r["usable"] for r in j["trigger"]], [False, True, False])
        self.assertEqual(set(j["sites"]), {YARD, ROOM})
        self.assertEqual(j["sites"][YARD]["outbound"], [ROOM, YARD])
        self.assertEqual(j["sites"][YARD]["route"], [YARD, ROOM])
        self.assertTrue(j["sites"][YARD]["usable"])
        self.assertTrue(j["sites"][ROOM]["unclaimed"])
        self.assertEqual(initial, p["memory"]["grid"])
        self.assertIsNone(tick(p)["proposal"])

    def test_refusal_missing_receipt_and_bad_debit(self):
        p = start()
        a = dispatch(p)
        move(p, a, [("north", ROOM, 1)], "entity.other")
        broken = deepcopy(p)
        broken["outcome"]["events"][0]["payload"]["cost_paid"]["energy"] += 1
        self.assertEqual(policy.decide(broken)["reason"], "invalid_input")
        self.assertEqual(policy.decide(broken)["memory"], p["memory"])
        back = tick(p)
        p["outcome"] = dict(request_id=back["request_id"], ok=False, settled=False, events=[],
                            provenance=dict(player_id=ACTOR))
        stopped = tick(p)
        self.assertIsNone(stopped["proposal"])
        self.assertEqual(stopped["memory"]["survey"]["stop"], "refused")
        self.assertIsNone(tick(p)["proposal"])

    def test_return_is_reserved_before_visiting_another_room(self):
        p = start(15)
        first = dispatch(p)
        move(p, first, [("north", ROOM, 2), ("west", "unknown", 1)])
        back = tick(p)
        self.assertEqual(back["proposal"]["arguments"], dict(direction="north"))
        move(p, back, EXITS, GEN)
        stopped = tick(p)
        self.assertEqual(stopped["reason"], "survey_deferred")
        j = stopped["memory"]["survey"]
        self.assertEqual((j["balance"]["energy"], j["room"], j["stop"]), (12, ROOM, "reserve"))

    def test_site_with_unclaimed_notice_is_not_a_charging_offer(self):
        p = start()
        a = dispatch(p)
        move(p, a, [("north", ROOM, 1)], "entity.dark")
        back = tick(p)
        seen = back["memory"]["survey"]["sites"][YARD]
        self.assertTrue(seen["unclaimed"])
        self.assertFalse(seen["usable"])
        self.assertFalse(seen["route"])
        move(p, back, EXITS, GEN)
        self.assertEqual(tick(p)["memory"]["survey"]["sites"][YARD]["route"], [YARD, ROOM])

    def test_tampered_history_and_replayed_outcomes_do_not_spend(self):
        p = start()
        a = dispatch(p)
        move(p, a, [("north", ROOM, 1)], "entity.other")
        prior = deepcopy(p["outcome"])
        tick(p)
        for case in ("sequence", "cost", "source", "world", "trigger", "replay"):
            q = deepcopy(p)
            j = q["memory"]["survey"]
            if case == "sequence":
                j["receipts"][0]["sequence"] = 0
            elif case == "cost":
                j["spent"] += 1
            elif case == "source":
                j["pending"]["from"] = "other"
            elif case == "world":
                q["observation"]["world_id"] = "elsewhere"
            elif case == "trigger":
                j["trigger"][1]["generator"] = "other"
            else:
                q["outcome"] = prior
            self.assertEqual(policy.decide(q)["reason"], "invalid_input", case)

    def test_insufficient_reserve(self):
        p = start(14)
        self.assertIsNone(dispatch(p)["proposal"])
