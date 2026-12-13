"""Personal survey observations, shaped like ENTER_WORLD and empty MOVE receipts."""
import unittest
from copy import deepcopy

from noema_orin import radio_initiative
from noema_orin.radio_policy import ORDER
from test_radio_policy import observation


def view(seq, condition=None):
    o = observation(seq, condition)
    o["messages"] = []
    o["budgets"].update(energy=52-(seq-10), compute=10)
    if condition is None:
        o["players_here"][0]["handle"] = "Neighbor"
    return o


class Initiative(unittest.TestCase):
    def step(self, o, memory, command):
        before = deepcopy((o, memory))
        d = radio_initiative.decide(o, memory)
        self.assertEqual(before, (o, memory))
        self.assertEqual(d["command"], command, d)
        return d

    def survey(self, condition):
        self.first = self.step(view(10), {}, "MOVE")
        self.assertEqual(self.first["arguments"], {"direction": "north"})
        second = self.step(view(11, condition), self.first["memory"], "MOVE")
        self.assertEqual(second["arguments"], {"direction": "south"})
        return second["memory"]

    def test_only_outage_prompts_paid_request(self):
        m = self.survey(0)
        order = self.step(view(12), m, "MESSAGE")
        self.assertEqual(order["arguments"], dict(recipient_id="player.Peer", text=ORDER))
        self.step(view(13), order["memory"], "WAIT")
        for condition in (1, 45, 60, 100):
            answer = self.step(view(12), self.survey(condition), "WAIT")
            self.assertEqual(answer["memory"]["phase"], "complete")

    def test_preflight_and_return_both_recheck_personal_capacity(self):
        for seq, memory in ((10, {}), (12, self.survey(0))):
            for key in ("energy", "compute", "storage"):
                o = view(seq)
                o["budgets"][key] -= 1
                self.step(o, memory, "WAIT")
            for stock in (7.999, float("inf"), True, "8"):
                o = view(seq)
                o["location"]["entities"][0]["stock_amount"] = stock
                self.step(o, memory, "WAIT")
            for i in range(3):
                o = view(seq)
                o["affordances"][i]["available"] = False
                self.step(o, memory, "WAIT")
            for players in ([], [{"player_id":"player.Tech"}], view(10)["players_here"]*2):
                o = view(seq)
                o["players_here"] = players
                self.step(o, memory, "WAIT")
            o = view(seq)
            o["location"]["exits"][0]["two_way"] = False
            self.step(o, memory, "WAIT")
            o = view(seq)
            o["material_lots"] = [{"amount": 1}]
            self.step(o, memory, "WAIT")

    def test_return_rejects_substitution_or_stale_evidence(self):
        m = self.survey(0)
        o = view(12)
        o["players_here"][0]["player_id"] = o["affordances"][-1]["target_id"] = "player.Another"
        self.step(o, m, "WAIT")
        for patch in (dict(cycle=92), dict(sequence=11), dict(player_id="player.Another")):
            self.step(dict(view(12), **patch), m, "WAIT")
        for condition in (False, 0.0, -1):
            self.step(view(12), dict(m, condition=condition), "WAIT")

    def test_site_requires_clear_evidence_and_route(self):
        m = self.step(view(10), {}, "MOVE")["memory"]
        for key, value in (("condition", False), ("repairable", False), ("scar", True), ("entity_type", "NODE")):
            o = view(11, 0)
            o["location"]["entities"][0][key] = value
            self.step(o, m, "WAIT")
        o = view(11, 0)
        o["affordances"][1]["acting_for"] = "org.Other"
        self.step(o, m, "WAIT")
        o = view(11, 0)
        o["location"]["exits"].clear()
        self.step(o, m, "WAIT")
        self.step(view(11, 0), {}, "WAIT")

    def test_healthy_completion_also_requires_same_peer_and_supply(self):
        m = self.survey(60)
        o = view(12)
        o["players_here"] = []
        self.assertEqual(self.step(o, m, "WAIT")["memory"]["phase"], "deferred")
        o = view(12)
        o["location"]["entities"][0]["stock_amount"] = 7
        self.assertEqual(self.step(o, m, "WAIT")["memory"]["phase"], "deferred")
