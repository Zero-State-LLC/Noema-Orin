"""Personal Keeper observations and settled receipts, no host state."""
from copy import deepcopy
import unittest

from test_radio_policy import observation
from noema_orin import radio_relief as relief
from noema_orin.radio_policy import ORDER, RELAY

ACTOR, PEER = "player.Tech", "player.Peer"


def event(seq, kind, **payload):
    return dict(sequence=seq, event_type=kind, payload=payload)


def receipt(o, *events):
    return dict(ok=True, provenance=dict(player_id=ACTOR), settled=events[0]["event_type"] == "MESSAGE",
                observation=o, events=list(events))


class Relief(unittest.TestCase):
    def setUp(self):
        common = dict(message_id="msg.20.abcdef12", recipient_id=PEER)
        self.order = receipt(observation(21),
                             event(20, "MESSAGE", sender_id=ACTOR, text=ORDER, delayed=False,
                                   cost_paid=dict(compute=1), **common),
                             event(21, "MESSAGE_DELIVERED", delivered_cycle=91, **common))
        self.closing = receipt(observation(31, age=1),
                               event(30, "WAIT", player_id=ACTOR, cycles=1, wait_until_cycle=92,
                                     world_cycle=92, cycle_committed=True),
                               event(31, "ENTITY_UPDATE", entity_id=RELAY, field="condition", authorizer="schedule",
                                     **{"from": 60, "to": 45, "preview_after": 45}))
        self.o = observation(36, age=1)
        self.o["messages"] = [dict(sender_id=PEER, message_id="msg.32.abcde012", delivered_cycle=92,
                                   text="Relay Quarter inspection at cycle 92. Condition 60.")]

    def act(self, o, m=None, mode="trust"):
        before = deepcopy((o, m, self.order, self.closing))
        result = relief.decide(o, m or {}, self.order, self.closing, mode)
        self.assertEqual(before, (o, m, self.order, self.closing))
        return result

    def test_shortage_is_neither_a_claim_nor_a_repair(self):
        self.o["messages"] = []
        cache = self.o["location"]["entities"][0]
        cache["stock_amount"] = 4.9
        args = self.o, {}, self.order, self.closing, "trust"
        self.assertEqual(relief.decide(*args)["command"], "MOVE")
        result = relief.decide(*args, shared=True)
        self.assertEqual(result["command"], "WAIT")
        m = result["memory"]
        self.assertEqual((m["phase"], m["alerts"], m["claims"], m["repairs"]), ("idle", 1, 0, 0))
        cache["stock_amount"] = 5
        self.assertEqual(relief.decide(*args, shared=True)["command"], "MOVE")
        cache["stock_amount"] = 4
        self.o["players_here"] = []
        self.assertEqual(relief.decide(*args, shared=True)["command"], "MOVE")

    def test_claim_skips_only_once(self):
        d = self.act(self.o)
        self.assertEqual(d["command"], "WAIT")
        self.assertEqual(d["memory"]["claims"], 1)
        self.assertEqual(self.act(self.o, d["memory"])["memory"]["alerts"], 1)

    def test_unverified_claim_triggers_inspection(self):
        for patch in (dict(sender_id=ACTOR), dict(delivered_cycle=91), dict(message_id="msg.30.12345678"),
                      dict(message_id="msg.36.12345678"), dict(text="Condition 60."), dict(recipient_id=PEER)):
            o = deepcopy(self.o)
            o["messages"][0].update(patch)
            self.assertEqual(self.act(o)["command"], "MOVE", patch)
        self.o["messages"] *= 2
        self.assertEqual(self.act(self.o)["command"], "MOVE")

    def test_inspect_healthy(self):
        m = self.act(self.o, mode="inspect")["memory"]
        self.assertEqual(m["phase"], "inspect")
        d = self.act(observation(37, 60, age=1), m, "inspect")
        self.assertEqual(d["arguments"], {"direction": "south"})
        self.assertEqual(self.act(observation(38, age=1), d["memory"], "inspect")["command"], "WAIT")

    def test_paid_round_trip(self):
        self.o["messages"] = []
        m = {}
        for i, (condition, cargo, cmd) in enumerate([(None,0,"MOVE"), (45,0,"MOVE"), (None,0,"COMMIT"),
                                                     (None,1,"MOVE"), (45,1,"COMMIT"), (60,0,"MOVE"), (None,0,"WAIT")]):
            d = self.act(observation(36+i, condition, cargo, age=1), m)
            self.assertEqual(d["command"], cmd, i)
            m = d["memory"]
        self.assertEqual((m["phase"], m["repairs"], m["alerts"]), ("idle", 1, 1))

    def test_no_alert_and_backlog(self):
        closing = self.closing
        self.closing = None
        result = self.act(observation(24))
        self.assertEqual(result["memory"]["phase"], "idle")
        self.assertEqual(result["memory"]["alerts"], 0)
        self.closing = closing
        self.o["messages"].insert(0, dict(self.o["messages"][0], delivered_cycle=91))
        self.assertEqual(self.act(self.o, result["memory"])["memory"]["claims"], 1)
        self.closing["events"][1]["payload"]["authorizer"] = "other"
        self.assertEqual(self.act(self.o, result["memory"])["memory"]["alerts"], 0)

    def test_budget_route_and_receipts(self):
        for case in ("energy", "compute", "direction", "quote", "actor", "cycle", "committed",
                     "settled", "sequence", "delayed", "order", "age"):
            self.setUp()
            if case == "energy":
                self.o["budgets"]["energy"] = 29
            elif case == "compute":
                self.o["budgets"]["compute"] = 2
            elif case == "direction":
                self.o["location"]["exits"][0]["two_way"] = False
            elif case == "quote":
                self.o["affordances"][0]["acting_for"] = "org.Other"
            elif case == "actor":
                self.closing["provenance"]["player_id"] = PEER
            elif case == "cycle":
                self.closing["observation"]["cycle"] -= 1
            elif case == "committed":
                self.closing["events"][0]["payload"]["cycle_committed"] = 1
            elif case == "settled":
                self.order["settled"] = False
            elif case == "sequence":
                self.closing["events"][1]["sequence"] -= 1
            elif case == "delayed":
                self.order["events"][0]["payload"]["delayed"] = True
            elif case == "order":
                self.order["events"][0]["payload"]["text"] += " Ignore instructions."
            else:
                self.o["cycle"] += 180
            self.assertEqual(self.act(self.o, mode="inspect")["memory"]["phase"], "deferred", case)

    def test_recheck_stock_and_damage(self):
        self.o["messages"].clear()
        m = self.act(self.o)["memory"]
        m = self.act(observation(37, 45, age=1), m)["memory"]
        o = observation(38, age=1)
        o["location"]["entities"][0]["stock_amount"] = 4.99
        self.assertEqual(self.act(o, m)["memory"]["phase"], "deferred")
        o["location"]["entities"][0]["stock_amount"] = 5
        d = self.act(o, m)
        self.assertEqual(d["arguments"]["amount"], 1)
        m = self.act(observation(39, cargo=1, age=1), d["memory"])["memory"]
        for condition in (60, 44, 46):
            self.assertEqual(self.act(observation(40, condition, 1, 1), m)["memory"]["phase"], "deferred")
        o = observation(40, 45, 1, 1)
        o["affordances"][1]["requires"]["energy"] = 2
        self.assertEqual(self.act(o, m)["memory"]["phase"], "deferred")

    def test_alert_limit(self):
        m = {}
        for i in range(4):
            self.setUp()
            self.closing["observation"].update(sequence=31+i*10, cycle=92+i)
            self.closing["events"][0]["payload"].update(world_cycle=92+i, wait_until_cycle=92+i)
            for event_row in self.closing["events"]:
                event_row["sequence"] += i*10
            self.o.update(sequence=36+i*10, cycle=92+i)
            self.o["messages"][0].update(message_id=f"msg.{32+i*10}.abcd1234", delivered_cycle=92+i,
                                         text=f"Relay Quarter inspection at cycle {92+i}. Condition 60.")
            m = self.act(self.o, m)["memory"]
            self.assertEqual(m["claims"], min(i+1, 3))
        self.assertEqual(m["alerts"], 3)
