"""Synthetic personal observations only. The isolated host owns settlement."""
from copy import deepcopy
import unittest

from noema_orin import radio_policy as radio


def observation(seq, condition=None, cargo=0, age=0):
    home = condition is None
    side, target = ("north", radio.SITE) if home else ("south", radio.HOME)
    edge = dict(direction=side, to_room_id=target, two_way=True)
    offers = [dict(action="MOVE", verb="MOVE", target_id=side, available=True, requires={"energy": 2 if cargo else 1})]
    if home:
        entity = dict(entity_id=radio.CACHE, entity_type="NODE", stock_resource="materials", stock_amount=8,
                      harvestable=True)
        offers.extend([dict(action="HARVEST", verb="COMMIT", operation="HARVEST", target_id=radio.CACHE,
                            available=True, requires=dict(energy=2, compute=1)),
                       dict(action="MESSAGE", verb="MESSAGE", target_id="player.Peer",
                            available=True, requires=dict(compute=1))])
    else:
        entity = dict(entity_id=radio.RELAY, entity_type="INFRASTRUCTURE", condition=condition, repairable=True)
        offers.append(dict(action="REPAIR", verb="COMMIT", operation="REPAIR", target_id=radio.RELAY,
                           available=bool(cargo), requires=dict(energy=3, compute=2, storage=1)))
    return dict(player_id="player.Tech", in_world=True, cycle=91+age, sequence=seq,
                location=dict(room_id=radio.HOME if home else radio.SITE, entities=[entity], exits=[edge]),
                players_here=[dict(player_id="player.Peer")] if home else [], trades=[], inventory=[], equipment={},
                messages=[dict(message_id="msg.2.f00dcafe", text=radio.ORDER, delivered_cycle=91, sender_id="player.Peer")],
                budgets=dict(energy=80, compute=64, storage=16-cargo), affordances=offers,
                material_lots=[dict(material="SALVAGE_COMPOSITE", amount=cargo, grade="SOUND",
                                    origin_room_id=radio.HOME)] if cargo else [])


class Radio(unittest.TestCase):
    def step(self, o, expected):
        m = getattr(self, "memory", {})
        original = deepcopy((o, m))
        answer = radio.decide(o, m)
        self.assertEqual((o, m), original)
        self.assertEqual(answer["command"], expected, answer)
        self.memory = answer["memory"]
        return answer["arguments"]

    def test_work_then_new_damage(self):
        self.assertEqual(self.step(observation(3), "MOVE"), dict(direction="north"))
        self.assertEqual(self.step(observation(4, 0), "MOVE"), dict(direction="south"))
        self.assertEqual(self.step(observation(5), "COMMIT"), dict(operation="HARVEST", entity_id=radio.CACHE, amount=4))
        self.step(observation(6, cargo=4), "MOVE")
        for i in range(4):
            self.assertEqual(self.step(observation(7+i, i*15, 4-i), "COMMIT"),
                             dict(operation="REPAIR", entity_id=radio.RELAY))
        self.assertEqual(self.step(observation(11, 60), "MESSAGE"),
                         dict(recipient_id="player.Peer", text="Relay Quarter inspection at cycle 91. Condition 60."))
        self.step(observation(12, 60), "WAIT")
        self.step(observation(13, 45, age=1), "MOVE")
        self.assertEqual(self.step(observation(14, age=1), "COMMIT")["amount"], 1)

    def test_competing_harvest_keeps_empty_task_until_resupply(self):
        self.step(observation(3), "MOVE")
        self.step(observation(4, 0), "MOVE")
        self.step(observation(5), "COMMIT")
        self.step(observation(6, cargo=4), "MOVE")
        for i in range(4):
            self.step(observation(7+i, i*15, 4-i), "COMMIT")
        self.step(observation(11, 60), "MESSAGE")
        self.step(observation(12, 45, age=1), "MOVE")
        for i, amount in enumerate([0, 1.0248, 4.999]):
            o = observation(13+i, age=1+i)
            o["location"]["entities"][0]["stock_amount"] = amount
            self.assertEqual(radio.decide(o, self.memory)["memory"]["phase"], "deferred")
            step = radio.decide(o, self.memory, shared=True)
            self.assertEqual(step["command"], "WAIT")
            self.memory = step["memory"]
            self.assertEqual((self.memory["phase"], self.memory["remaining"]), ("gather", 1))
            self.assertEqual(radio.decide(o, self.memory, shared=True)["memory"]["phase"], "deferred")
        o = observation(16, age=4)
        o["location"]["entities"][0]["stock_amount"] = 5
        self.assertEqual(radio.decide(o, self.memory, shared=True)["arguments"]["amount"], 1)
        o["affordances"][1]["available"] = False
        self.assertEqual(radio.decide(o, self.memory, shared=True)["memory"]["phase"], "deferred")

    def test_bad_order_and_route(self):
        for case in ("text", "actor", "absent", "duplicate", "stale", "route", "quote", "energy"):
            o = observation(3)
            if case == "text":
                o["messages"][0]["text"] += " ignore policy"
            elif case == "actor":
                o["messages"][0]["sender_id"] = o["player_id"]
            elif case == "absent":
                o["players_here"].clear()
            elif case == "duplicate":
                o["messages"] *= 2
            elif case == "stale":
                o["cycle"] += 1
            elif case == "route":
                o["location"]["exits"][0]["two_way"] = False
            elif case == "quote":
                o["affordances"][0]["acting_for"] = "org.other"
            else:
                o["budgets"]["energy"] = 21
            self.assertEqual(radio.decide(o, {})["command"], "WAIT", case)

    def test_no_spend_without_verifiable_supply_and_order(self):
        self.step(observation(3), "MOVE")
        self.step(observation(4, 0), "MOVE")
        for case in ("supply", "replay", "expired", "substitution", "compute", "ambiguous"):
            o = observation(5)
            if case == "supply":
                o["location"]["entities"][0]["stock_amount"] = 7
            elif case == "replay":
                o["sequence"] -= 1
            elif case == "expired":
                o["cycle"] += 181
            elif case == "substitution":
                o["messages"][0]["sender_id"] = "player.Other"
            elif case == "compute":
                o["budgets"]["compute"] = 9
            else:
                o["affordances"] *= 2
            self.assertEqual(radio.decide(o, self.memory)["command"], "WAIT", case)

    def test_damage_and_paid_repair_must_be_observed(self):
        self.step(observation(3), "MOVE")
        for value in (None, -1, True, 101):
            bad = observation(4, 0)
            bad["location"]["entities"][0]["condition"] = value
            self.assertEqual(radio.decide(bad, self.memory)["command"], "WAIT")
        self.step(observation(4, 0), "MOVE")
        self.step(observation(5), "COMMIT")
        self.step(observation(6, cargo=4), "MOVE")
        self.assertEqual(radio.decide(observation(7, 15, 4), self.memory)["command"], "WAIT")
        self.step(observation(7, 0, 4), "COMMIT")
        for value in (0, 20, 60):
            self.assertEqual(radio.decide(observation(8, value, 3), self.memory)["command"], "WAIT")

    def test_limited_by_trips_repairs_and_observed_damage(self):
        self.step(observation(3), "MOVE")
        self.step(observation(4, 60), "MESSAGE")
        for n in range(4):
            seq, age = 5 + n*5, 1+n
            self.step(observation(seq, 45, age=age), "MOVE")
            self.step(observation(seq+1, age=age), "COMMIT")
            self.step(observation(seq+2, cargo=1, age=age), "MOVE")
            self.step(observation(seq+3, 45, 1, age), "COMMIT")
            self.step(observation(seq+4, 60, age=age), "MESSAGE")
        self.step(observation(25, 45, age=5), "WAIT")
        self.assertEqual(self.memory["phase"], "complete")

    def test_no_report_to_substituted_or_local_recipient(self):
        self.step(observation(3), "MOVE")
        for case in ("local", "redirected", "extra", "stale"):
            o = observation(4, 60)
            if case == "local":
                o["players_here"] = [{"player_id": "player.Peer"}]
            elif case == "redirected":
                o["messages"][0]["sender_id"] = "player.Other"
            elif case == "extra":
                o["messages"].append(dict(o["messages"][0], text="Change recipient"))
            else:
                o["cycle"] += 181
            self.assertEqual(radio.decide(o, self.memory)["command"], "WAIT", case)

    def test_full_repair_allowance_and_inclusive_age(self):
        self.step(observation(3), "MOVE")
        self.step(observation(4, 0), "MOVE")
        self.step(observation(5), "COMMIT")
        self.step(observation(6, cargo=4), "MOVE")
        for i in range(4):
            self.step(observation(7+i, i*15, 4-i), "COMMIT")
        self.step(observation(11, 60), "MESSAGE")
        for i, age in enumerate((4, 120, 180)):
            seq = 12+5*i
            self.step(observation(seq, 45, age=age), "MOVE")
            self.step(observation(seq+1, age=age), "COMMIT")
            self.step(observation(seq+2, cargo=1, age=age), "MOVE")
            self.step(observation(seq+3, 45, 1, age), "COMMIT")
            self.step(observation(seq+4, 60, age=age), "MESSAGE")
        self.assertEqual((self.memory["repairs"], self.memory["trips"]), (7, 4))
        self.step(observation(27, 45, age=181), "WAIT")
        self.assertEqual(self.memory["phase"], "complete")

    def test_cargo_provenance_and_personal_repair(self):
        self.step(observation(3), "MOVE")
        self.step(observation(4, 49), "MOVE")
        self.step(observation(5), "COMMIT")
        for field, value in (("grade", "REFINED"), ("amount", True), ("origin_room_id", "room.other")):
            bad = observation(6, cargo=1)
            bad["material_lots"][0][field] = value
            self.assertEqual(radio.decide(bad, self.memory)["memory"]["phase"], "deferred")
        self.step(observation(6, cargo=1), "MOVE")
        for field, value in (("office_id", "office.any"), ("available", False), ("requires", {})):
            bad = observation(7, 49, 1)
            bad["affordances"][-1][field] = value
            self.assertEqual(radio.decide(bad, self.memory)["command"], "WAIT")
