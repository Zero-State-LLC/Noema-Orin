"""Survey evidence to local supply actions without route constants."""

import importlib.util
import unittest
from copy import deepcopy

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_orin.provision_policy import decide
from noema_orin.keeper import balance

if __package__:
    from .test_paths_policy import survey, links, ACTOR, ROOM, result
else:
    from test_paths_policy import survey, links, ACTOR, ROOM, result

SITE = "room.basin"


def setup():
    p = survey()
    m, o = p["memory"], p["observation"]
    o["budgets"]["energy"] = 38
    links(o, ("west", SITE, 1), ("up", m["annex"], 1))
    home = {SITE: dict(direction="west", energy=1), m["annex"]: dict(direction="up", energy=1)}
    ore = {ROOM: dict(direction="east", energy=1)}
    rooms = {
        ROOM: dict(exits=home),
        SITE: dict(exits=ore),
        m["annex"]: dict(exits={ROOM: dict(direction="down", energy=1)}),
    }
    row = dict(to=ROOM, sequence=43, **ore[ROOM], **{"from": SITE})
    site = dict(
        sequence=42,
        cost=1,
        route=[SITE, ROOM],
        stock=4,
        sources={"source": dict(units=4, requires=dict(energy=2, compute=1))},
    )
    m["paths"] = dict(
        scope=m["scope"],
        home=ROOM,
        room=ROOM,
        phase="complete",
        rooms=rooms,
        sites={SITE: site},
        spent=19,
        balance=balance(o),
        moves=1,
        receipts=[row],
    )
    return p


def arrive(p, a, to, d, dest):
    p = deepcopy(p)
    p["memory"] = a["memory"]
    o = p["observation"]
    o["sequence"] += 1
    o["budgets"]["energy"] -= 1
    prev = o["location"]["room_id"]
    o["location"].update(room_id=to, entities=[])
    links(o, (d, dest, 1))
    payload = dict(
        player_id=ACTOR,
        to=to,
        direction=a["proposal"]["arguments"]["direction"],
        cost_paid=dict(energy=1),
        **{"from": prev},
    )
    p["outcome"] = result(a, o, [("MOVE", payload)])
    return p


class Provision(unittest.TestCase):
    def test_lost_ore_returns_home(self):
        p = setup()
        a = decide(p)
        self.assertEqual(a["proposal"], dict(command="MOVE", arguments=dict(direction="west")))
        q = arrive(p, a, SITE, "east", ROOM)
        b = decide(q)
        self.assertEqual(b["proposal"], dict(command="MOVE", arguments=dict(direction="east")))
        done = decide(arrive(q, b, ROOM, "west", SITE))
        self.assertIsNone(done["proposal"])
        self.assertEqual(done["memory"]["provision"]["phase"], "deferred")
        self.assertEqual(done["memory"]["paths"], p["memory"]["paths"])

    def test_verified_site_and_sufficient_haul_reserve_required(self):
        for case in ("paid", "cost", "direction", "energy", "cargo", "trade", "role", "closed"):
            p = setup()
            o = p["observation"]
            if case == "paid":
                p["memory"]["paths"]["receipts"][0]["energy"] = 2
            elif case == "cost":
                p["memory"]["paths"]["sites"][SITE]["cost"] = 2
            elif case == "direction":
                o["location"]["exits"] *= 2
            elif case == "energy":
                o["budgets"]["energy"] = 25
                p["memory"]["paths"].update(balance=balance(o), spent=32)
            elif case == "cargo":
                o["material_lots"] = [dict(amount=1)]
            elif case == "trade":
                o["trades"] = [{}]
            elif case == "role":
                p["role"] = "architect"
            else:
                o["affordances"] = []
            self.assertIsNone(decide(p)["proposal"], case)

    def test_stale_or_alien_settlement_never_updates_position(self):
        p = setup()
        a = decide(p)
        q = arrive(p, a, SITE, "east", ROOM)
        for case in ("energy", "stale", "actor", "genesis", "amount", "missing"):
            x = deepcopy(q)
            if case == "energy":
                x["observation"]["budgets"]["energy"] -= 1
            elif case == "stale":
                x["outcome"]["events"][0]["sequence"] -= 1
            elif case == "actor":
                x["outcome"]["provenance"]["player_id"] = "player.Z"
            elif case == "genesis":
                x["outcome"]["observation"]["genesis_id"] = "other"
            elif case == "amount":
                x["outcome"]["events"][0]["payload"]["cost_paid"]["energy"] = 2
            else:
                x.pop("outcome")
            reply = decide(x)
            self.assertIsNone(reply["proposal"], case)
            self.assertEqual(reply["memory"], q["memory"], case)

    def test_fresh_matching_ore_only(self):
        p = setup()
        q = arrive(p, decide(p), SITE, "east", ROOM)
        o = q["observation"]
        o["location"]["entities"] = [
            dict(
                entity_id="source",
                label="ferrous seam",
                harvestable=True,
                stock_resource="materials",
                stock_amount=2,
            )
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
        self.assertEqual(
            decide(q)["proposal"],
            dict(command="COMMIT", arguments=dict(operation="HARVEST", entity_id="source", amount=2)),
        )
        for case in ("foreign", "wrong", "stock", "duplicate", "cost"):
            alt = deepcopy(q)
            obs = alt["observation"]
            a = obs["affordances"][-1]
            if case == "foreign":
                a["acting_for"] = "org"
            elif case == "wrong":
                obs["location"]["entities"][0]["label"] = "other"
            elif case == "stock":
                obs["location"]["entities"][0]["stock_amount"] = 1.99
            elif case == "duplicate":
                obs["affordances"].append(a)
            else:
                a["requires"]["energy"] = 1
            self.assertEqual(decide(alt)["proposal"]["command"], "MOVE", case)

    def _fuel(self):
        p = setup()
        m, o = p["memory"], p["observation"]
        m["provision"] = decide(p)["memory"]["provision"]
        j = m["provision"]
        j.pop("pending")
        o["equipment"]["TOOL_SLOT"] = dict(
            archetype_id="plasma_cutter", item_id="item.tool", condition=85
        )
        o["budgets"].update(energy=50, storage=14, compute=64)
        o["material_lots"] = [dict(material="SALVAGE_COMPOSITE", amount=1, origin_room_id=ROOM)]
        j.update(
            phase="refuel",
            balance=balance(o),
            loaded=1,
            spent=16,
            compute=64,
            uses=5,
            condition=85,
            tool="item.tool",
            cargo={"SALVAGE_COMPOSITE": 1},
            fuel_energy=28,
            fuel_units=14,
            receipts=[{} for _ in range(24)],
            index=10,
        )
        return p

    def test_final_wait_requires_actual_paid_fuel_and_tool(self):
        p = self._fuel()
        self.assertEqual(decide(p)["reason"], "provision_fuel")
        o = p["observation"]
        o.update(sequence=46, material_lots=[])
        o["budgets"].update(energy=52, storage=15)
        self.assertEqual(decide(p)["memory"], p["memory"])
        p["fuel_outcome"] = result(
            dict(request_id="wait.1"),
            o,
            [
                ("WAIT", dict(player_id=ACTOR, cycles=1)),
                (
                    "BUDGET_CONSUMED",
                    dict(player_id=ACTOR, cost_paid=dict(storage=1), energy_gained=2, reason="WAIT_FUEL"),
                ),
            ],
        )
        self.assertEqual(decide(p)["memory"]["provision"]["phase"], "complete")
        for case in ("debit", "wear", "duplicate", "compute"):
            x = deepcopy(p)
            if case == "debit":
                x["fuel_outcome"]["events"][-1]["payload"]["cost_paid"]["storage"] = 0
            elif case == "wear":
                x["observation"]["equipment"]["TOOL_SLOT"]["condition"] = 84
            elif case == "duplicate":
                x["memory"]["provision"]["last_fuel_id"] = "wait.1"
            else:
                x["observation"]["budgets"]["compute"] = 61
            self.assertEqual(decide(x)["memory"], x["memory"], case)
