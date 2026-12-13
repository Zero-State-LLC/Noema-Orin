"""Only local, paid workshop operations count as successful work."""

import importlib.util
import unittest
from copy import deepcopy

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("workshop proposals require the client SDK")

from noema_orin.foundry_policy import decide

A = "player.Kit"
ORIGIN = "room.civic-exchange"
SITE = ORIGIN + ".annex"


def entry():
    return {
        "world_id": "w",
        "genesis_id": "g",
        "role": "resident",
        "observation": {
            "sequence": 23,
            "cycle": 1,
            "in_world": True,
            "player_id": A,
            "trades": [],
            "equipment": {},
            "material_lots": [],
            "budgets": {"energy": 60, "compute": 30, "storage": 16},
            "location": {
                "room_id": ORIGIN,
                "entities": [],
                "exits": [
                    {
                        "direction": "up",
                        "to_room_id": SITE,
                        "two_way": True,
                        "to_room_name": "Workshop Annex",
                    }
                ],
            },
            "affordances": [
                {
                    "action": "MOVE",
                    "verb": "MOVE",
                    "target_id": "up",
                    "available": True,
                    "requires": {"energy": 1},
                }
            ],
        },
        "memory": {
            "scope": ["w", "g", A, "resident"],
            "version": 1,
            "origin": ORIGIN,
            "phase": "workshop_ready",
            "sequence": 21,
            "cycle": 0,
            "annex": SITE,
            "history": [],
        },
    }


class Foundry(unittest.TestCase):
    def test_inspect_requires_unique_route_and_spare_capacity(self):
        self.assertEqual(
            decide(entry())["proposal"],
            {"command": "MOVE", "arguments": {"direction": "up"}},
        )
        for change in (
            "trade",
            "cargo",
            "ambiguous",
            "impersonated",
            "wrong_scope",
            "reserve",
            "blocked",
        ):
            p = entry()
            obs = p["observation"]
            if change == "trade":
                obs["trades"] = [{}]
            if change == "cargo":
                obs["material_lots"] = [{"material": "FERROUS_ORE", "amount": 2}]
            if change == "ambiguous":
                obs["location"]["exits"] *= 2
            if change == "impersonated":
                obs["affordances"][0]["acting_for"] = "org.false"
            if change == "wrong_scope":
                p["memory"]["scope"][2] = "player.Fake"
            if change == "reserve":
                obs["budgets"]["energy"] = 12
            if change == "blocked":
                obs["location"]["exits"][0]["two_way"] = False
            self.assertIsNone(decide(p)["proposal"], change)

    def test_paid_move_and_exact_recipe_before_return(self):
        p = entry()
        first = decide(p)
        p["memory"] = first["memory"]
        self.assertIsNone(decide(p)["proposal"])
        obs = p["observation"]
        obs.update(
            sequence=24,
            location={
                "room_id": SITE,
                "entities": [],
                "exits": [
                    {
                        "direction": "down",
                        "two_way": True,
                        "to_room_id": ORIGIN,
                        "to_room_name": "Civic Exchange",
                    }
                ],
            },
        )
        obs["budgets"]["energy"] = 59
        obs["affordances"][0]["target_id"] = "down"
        obs["affordances"].append(
            {
                "action": "CRAFT",
                "verb": "COMMIT",
                "operation": "CRAFT",
                "recipe_id": "plasma_cutter",
                "available": False,
                "requires": {"energy": 5, "compute": 2},
                "craft_lots": {"FERROUS_ORE": 2, "SALVAGE_COMPOSITE": 2},
            }
        )
        p["outcome"] = {
            "request_id": first["request_id"],
            "ok": True,
            "settled": True,
            "provenance": {"player_id": A},
            "observation": deepcopy(obs),
            "events": [
                {
                    "sequence": 24,
                    "event_type": "MOVE",
                    "payload": dict(
                        player_id=A,
                        direction="up",
                        to=SITE,
                        cost_paid={"energy": 1},
                        **{"from": ORIGIN},
                    ),
                }
            ],
        }
        self.assertEqual(decide(p)["proposal"]["arguments"], {"direction": "down"})
        for key, value in [("settled", False), ("request_id", "other"), ("events", [])]:
            broken = deepcopy(p)
            broken["outcome"][key] = value
            self.assertEqual(decide(broken)["reason"], "invalid_receipt")
        obs["affordances"][-1]["craft_lots"]["FERROUS_ORE"] = 1
        retreat = decide(p)
        self.assertEqual(retreat["memory"]["job"]["blocked"], "no_recipe")
        self.assertEqual(retreat["proposal"]["arguments"], {"direction": "down"})

    def test_no_unsettled_or_substituted_craft_is_credited(self):
        from noema_orin.foundry_policy import PLAN, verify

        lots = [
            {
                "material": "FERROUS_ORE",
                "grade": "SOUND",
                "origin_room_id": "room.mine",
                "amount": 2,
            },
            {
                "material": "SALVAGE_COMPOSITE",
                "grade": "SOUND",
                "origin_room_id": ORIGIN,
                "amount": 2,
            },
        ]
        equip = {
            "item_id": "item.tool",
            "archetype_id": "plasma_cutter",
            "condition": 100,
        }
        item = {
            "entity_id": "item.tool",
            "entity_type": "OBJECT",
            "owner_id": A,
            "properties": {
                "archetype": "plasma_cutter",
                "creator_id": A,
                "origin_room_id": SITE,
                "equipped_bulk": 1,
            },
            "state": {"equipped_slot": "TOOL_SLOT", "condition": 100},
        }
        cost = {"energy": 5, "compute": 2}
        after = {
            "sequence": 12,
            "cycle": 1,
            "player_id": A,
            "location": {"room_id": SITE},
            "material_lots": [],
            "budgets": {"energy": 30, "compute": 19, "storage": 15},
            "equipment": {"TOOL_SLOT": equip},
        }
        job = {
            "index": PLAN.index("craft"),
            "annex": SITE,
            "room": SITE,
            "inputs": lots,
            "receipts": [],
            "cargo": {"FERROUS_ORE": 2, "SALVAGE_COMPOSITE": 2},
            "pending": {
                "op": "CRAFT",
                "id": "x",
                "args": {"recipe_id": "plasma_cutter"},
                "cycle": 1,
                "sequence": 10,
                "cost": cost,
                "before": {"energy": 35, "compute": 21, "storage": 12},
            },
        }
        receipt = {
            "request_id": "x",
            "ok": True,
            "settled": True,
            "provenance": {"player_id": A},
            "observation": after,
            "events": [
                {
                    "sequence": 11,
                    "event_type": "BUDGET_CONSUMED",
                    "payload": {
                        "player_id": A,
                        "cost_paid": cost,
                        "consumed_lots": lots,
                        "reason": "CRAFT",
                    },
                },
                {"sequence": 12, "event_type": "ENTITY_CREATE", "payload": item},
            ],
        }
        for field in (
            "owner",
            "source",
            "grade",
            "equipment",
            "wrong_cost",
            "receipt",
            "repeated",
        ):
            r = deepcopy(receipt)
            debit = r["events"][0]["payload"]
            if field == "owner":
                r["events"][1]["payload"]["owner_id"] = "player.Other"
            if field == "source":
                debit["consumed_lots"][0]["origin_room_id"] = "room.elsewhere"
            if field == "grade":
                debit["consumed_lots"][1]["grade"] = "REFINED"
            if field == "equipment":
                r["observation"]["equipment"]["TOOL_SLOT"]["item_id"] = (
                    "item.substitute"
                )
            if field == "wrong_cost":
                debit["cost_paid"]["energy"] = 4
            if field == "receipt":
                r["settled"] = False
            if field == "repeated":
                r["events"][0]["sequence"] = 12
            with self.assertRaises(ValueError, msg=field):
                verify(deepcopy(job), r, A, 12, 1)
        verify(job, receipt, A, 12, 1)
        self.assertEqual(job["tool"], "item.tool")
        self.assertEqual(job["cargo"], {})
