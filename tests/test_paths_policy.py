"""Personal observations with independently settled movement."""

import importlib.util
import unittest
from copy import deepcopy

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_orin.paths_policy import decide
from noema_orin.keeper import balance

if __package__:
    from .test_exchange_policy import ACTOR, ROOM, PEER, TRADE, market, result
else:
    from test_exchange_policy import ACTOR, ROOM, PEER, TRADE, market, result


def survey(energy=57):
    p = market()
    o, m = p["observation"], p["memory"]
    o["budgets"]["energy"] = energy
    m["exchange"] = dict(
        scope=m["scope"],
        side="buyer",
        phase="bought",
        room=ROOM,
        sequence=44,
        cycle=6,
        peer=PEER,
        trade_id=TRADE,
        balance=balance(o),
        observed_delivery=40,
        loaded=0,
        fuel_energy=6,
        fuel_units=3,
        receipts=[dict(op="propose", trade_id=TRADE, sequence=38)]
        + [dict(op="WAIT_FUEL", sequence=s, gained=2) for s in (41, 42, 43)],
    )
    return p


def links(o, *edges):
    o["location"]["exits"] = []
    o["affordances"] = []
    for direction, target, energy in edges:
        o["location"]["exits"].append(dict(direction=direction, to_room_id=target, two_way=True))
        o["affordances"].append(
            dict(
                action="MOVE",
                verb="MOVE",
                target_id=direction,
                available=True,
                requires=dict(energy=energy),
            )
        )


def step(p, a, *edges):
    p = deepcopy(p)
    o = p["observation"]
    q = a["memory"]["paths"]["pending"]
    p["memory"] = a["memory"]
    o["sequence"] += 1
    o["location"].update(room_id=q["to"], entities=[])
    o["budgets"]["energy"] -= q["energy"]
    links(o, *edges)
    fields = dict(
        player_id=ACTOR,
        to=q["to"],
        direction=q["direction"],
        cost_paid=dict(energy=q["energy"]),
        **{"from": q["from"]},
    )
    p["outcome"] = result(a, o, [("MOVE", fields)])
    return p


class Survey(unittest.TestCase):
    def test_paid_round_trip(self):
        p = survey()
        links(p["observation"], ("northeast", "mine", 1))
        a = decide(p)
        self.assertEqual(a["proposal"], dict(command="MOVE", arguments=dict(direction="northeast")))
        nextp = step(p, a, ("southwest", ROOM, 2))
        o = nextp["observation"]
        o["location"]["entities"] = [
            dict(entity_id="source", harvestable=True, stock_resource="materials", stock_amount=4.9)
        ]
        o["affordances"].append(
            dict(
                action="HARVEST",
                verb="COMMIT",
                operation="HARVEST",
                target_id="source",
                available=True,
                requires=dict(energy=2, compute=1),
            )
        )
        b = decide(nextp)
        done = decide(step(nextp, b, ("northeast", "mine", 1)))["memory"]
        j = done["paths"]
        self.assertEqual((j["phase"], j["moves"], j["spent"]), ("complete", 2, 3))
        self.assertEqual((j["sites"]["mine"]["stock"], j["sites"]["mine"]["cost"]), (4, 2))
        self.assertEqual(done["exchange"], p["memory"]["exchange"])

    def test_ambiguous_and_floor(self):
        for energy, edges in [
            (14, [("north", "mine", 1)]),
            (57, [("north", "mine", 1), ("north", "gate", 1)]),
        ]:
            p = survey(energy)
            links(p["observation"], *edges)
            self.assertIsNone(decide(p)["proposal"])

    def test_closed_home_and_unsupported_quotes_defer(self):
        for case in ("none", "duplicate", "closed", "borrowed", "oneway", "expensive", "invalid"):
            p = survey()
            o = p["observation"]
            links(o, ("east", "a", 1))
            a = o["affordances"][0]
            if case == "none":
                o["affordances"] = []
            elif case == "duplicate":
                o["affordances"].append(a)
            elif case == "closed":
                a["available"] = False
            elif case == "borrowed":
                a["acting_for"] = "org"
            elif case == "oneway":
                o["location"]["exits"][0]["two_way"] = False
            elif case == "expensive":
                a["requires"]["energy"] = 3
            else:
                a["requires"]["energy"] = True
            reply = decide(p)
            self.assertIsNone(reply["proposal"])
            self.assertEqual(reply["memory"]["paths"]["phase"], "deferred")

    def test_ambiguous_reverse_paid_arrival_only(self):
        p = survey()
        links(p["observation"], ("south", "a", 1))
        q = step(p, decide(p), ("north", ROOM, 1), ("north", "b", 1))
        a = decide(q)
        j = a["memory"]["paths"]
        self.assertIsNone(a["proposal"])
        self.assertEqual((j["phase"], j["moves"], j["spent"]), ("stranded", 1, 1))
        self.assertEqual(j["ambiguities"], [["a", "north"]])
        self.assertIsNone(decide(dict(q, memory=a["memory"], outcome=None))["proposal"])

    def test_invalid_settlement_or_snapshot_never_advances(self):
        p = survey()
        links(p["observation"], ("east", "a", 1))
        q = step(p, decide(p), ("west", ROOM, 1))
        for case in (
            "actor",
            "world",
            "direction",
            "cost",
            "target",
            "energy",
            "replay",
            "early",
            "unsettled",
            "unrelated",
            "missing",
        ):
            x = deepcopy(q)
            r = x["outcome"]
            event = r["events"][0]
            if case == "actor":
                r["provenance"]["player_id"] = PEER
            elif case == "world":
                x["world_id"] = "other"
            elif case == "direction":
                event["payload"]["direction"] = "west"
            elif case == "cost":
                event["payload"]["cost_paid"]["energy"] = 2
            elif case == "target":
                event["payload"]["to"] = "b"
            elif case == "energy":
                x["observation"]["budgets"]["energy"] += 1
            elif case == "replay":
                event["sequence"] -= 1
            elif case == "early":
                x["observation"]["cycle"] -= 1
            elif case == "unsettled":
                r["settled"] = False
            elif case == "unrelated":
                r["request_id"] = "other"
            else:
                x.pop("outcome")
            a = decide(x)
            self.assertIsNone(a["proposal"], case)
            self.assertEqual(a["memory"], q["memory"], case)

    def test_rejected_move_is_not_repeated(self):
        p = survey()
        links(p["observation"], ("west", "a", 1))
        a = decide(p)
        p["memory"] = a["memory"]
        p["outcome"] = dict(
            request_id=a["request_id"],
            ok=False,
            settled=False,
            events=[],
            provenance=dict(player_id=ACTOR),
        )
        b = decide(p)
        self.assertIsNone(b["proposal"])
        self.assertEqual(b["memory"]["paths"]["stop"], "refused")

    def test_access_loss_uses_already_seen_detour(self):
        p = survey()
        links(p["observation"], ("east", "a", 1), ("north", "b", 2))
        q = step(p, decide(p), ("west", ROOM, 1), ("north", "b", 1))
        # The second room no longer offers the direct southern link.
        r = step(q, decide(q), ("west", "a", 1))
        a = decide(r)
        self.assertEqual(a["proposal"]["arguments"], dict(direction="west"))
        back = step(r, a, ("west", ROOM, 1), ("north", "b", 1))
        self.assertEqual(decide(back)["memory"]["paths"]["pending"]["to"], ROOM)

    def test_paid_fuel_history_required(self):
        p = survey()
        links(p["observation"], ("east", "a", 1))
        p["memory"]["exchange"]["receipts"][1]["gained"] = 1
        self.assertIsNone(decide(p)["proposal"])
