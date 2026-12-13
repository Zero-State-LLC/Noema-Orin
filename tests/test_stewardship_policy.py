"""Independent observation and repair controls in a single service episode."""

from copy import deepcopy
import unittest
import importlib.util

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_orin.restart_policy import decide
from noema_orin.keeper import balance

if __package__:
    from .test_restart_policy import local, ACTOR, GEN, PRICE, ROOM, result
else:
    from test_restart_policy import local, ACTOR, GEN, PRICE, ROOM, result

REPAIR = dict(energy=3, compute=2, storage=1)


def seller(condition=38):
    p = local(True)
    m, o = p["memory"], p["observation"]
    m = decide(p, preventive_repair=True)["memory"]
    p["memory"] = m
    g = m["restart"]
    o.update(cycle=42, sequence=246, unclaimed_lines=[])
    o["budgets"]["energy"] = 78
    o["location"]["entities"][0].update(condition=condition, repairable=True)
    o["affordances"].append(
        dict(
            action="REPAIR",
            verb="COMMIT",
            operation="REPAIR",
            target_id=GEN,
            target_label="generator",
            available=False,
            requires=REPAIR,
            reason="You do not have materials in hold.",
        )
    )
    m.update(cycle=42, sequence=246)
    g.update(
        phase="monitoring",
        online=32,
        cycle=42,
        sequence=246,
        draws=2,
        gained=8,
        fuel_units=2,
        fuel_energy=4,
        spent=10,
        harvests=2,
        balance=balance(o),
        receipts=[
            dict(op="HARVEST", sequence=204),
            dict(op="HARVEST", sequence=208),
            dict(op="RESTORE", cost=PRICE, condition=50, sequence=210, cycle=32, generator=GEN),
            dict(op="WAIT_FUEL", sequence=212),
            dict(op="WAIT_FUEL", sequence=214),
            dict(op="RECHARGE", gained=4, sequence=215, generator=GEN, condition=46),
            dict(op="RECHARGE", gained=4, sequence=232, generator=GEN, condition=42),
        ],
    )
    return p


class Stewardship(unittest.TestCase):
    def test_standing_request_waits_for_observed_external_wear(self):
        self.assertIsNone(decide(seller(40), preventive_repair=True)["proposal"])
        self.assertEqual(
            decide(seller(), preventive_repair=True)["proposal"],
            dict(command="COMMIT", arguments=dict(operation="HARVEST", entity_id="source", amount=1)),
        )

    def test_flags_pinned_and_independent(self):
        p = seller()
        for flags in (
            {},
            {"extend_draws": True},
            {"extend_draws": True, "preventive_repair": True},
            {"preventive_repair": "true"},
        ):
            a = decide(p, **flags)
            self.assertIsNone(a["proposal"])
            self.assertEqual(a["memory"], p["memory"])

    def test_missing_evidence_or_bad_terms(self):
        for case in (
            "stale",
            "outage",
            "wrong",
            "owner",
            "duplicate",
            "no_use",
            "cheap",
            "bulk",
            "tool",
            "late",
            "actor",
        ):
            p = seller()
            o, m = p["observation"], p["memory"]
            g = m["restart"]
            a = o["affordances"][-1]
            if case == "stale":
                o["sequence"] -= 1
            elif case == "outage":
                o["unclaimed_lines"] = ["The generator is unclaimed."]
            elif case == "wrong":
                o["location"]["entities"][0]["entity_id"] = "other"
            elif case == "owner":
                m["grid"]["builder"] = False
            elif case == "duplicate":
                o["affordances"].append(a)
            elif case == "no_use":
                g["receipts"][-1]["gained"] = 0
            elif case == "cheap":
                a["requires"] = dict(REPAIR, energy=1)
            elif case == "bulk":
                a["extent"] = "overhaul"
            elif case == "tool":
                o["equipment"]["TOOL_SLOT"]["condition"] = 3
            elif case == "late":
                o.update(cycle=44, sequence=248)
            else:
                o["player_id"] = "player.Other"
            self.assertIsNone(decide(p, preventive_repair=True)["proposal"], case)

    def _loaded(self):
        p = seller()
        a = decide(p, preventive_repair=True)
        p["memory"] = a["memory"]
        o = p["observation"]
        o["sequence"] += 4
        o["equipment"]["TOOL_SLOT"]["condition"] -= 3
        o["budgets"].update(energy=77, compute=49, storage=12)
        o["material_lots"] = [
            dict(material="SALVAGE_COMPOSITE", grade="REFINED", origin_room_id=ROOM, amount=3)
        ]
        offer = o["affordances"][-1]
        offer.update(available=True)
        offer.pop("reason")
        p["outcome"] = result(
            a,
            o,
            [
                (
                    "ENTITY_UPDATE",
                    dict(entity_id="item.tool", set=dict(equipped_slot="TOOL_SLOT", condition=88)),
                ),
                (
                    "BUDGET_CONSUMED",
                    dict(reason="HARVEST", cost_paid=dict(energy=1, compute=1), player_id=ACTOR),
                ),
                (
                    "RESOURCE_TRANSFER",
                    dict(
                        kind="harvest",
                        from_id="source",
                        to_id=ACTOR,
                        resource="materials",
                        amount=3,
                        grade="REFINED",
                    ),
                ),
                ("ENTITY_UPDATE", dict(operation="HARVEST", field="stock_amount", entity_id="source")),
            ],
        )
        return p

    def test_paid_harvest_cannot_force_bad_repair(self):
        p = self._loaded()
        p["observation"]["affordances"] = []
        a = decide(p, preventive_repair=True)
        self.assertIsNone(a["proposal"])
        g = a["memory"]["restart"]
        self.assertEqual((g["phase"], g["loaded"], g["harvests"]), ("deferred", 3, 3))

    def test_paid_repair_verified_and_not_repeated(self):
        p = self._loaded()
        a = decide(p, preventive_repair=True)
        self.assertEqual(
            a["proposal"], dict(command="COMMIT", arguments=dict(operation="REPAIR", entity_id=GEN))
        )
        p["memory"] = a["memory"]
        o = p["observation"]
        o["sequence"] += 2
        o["budgets"].update(energy=74, compute=47, storage=13)
        o["material_lots"][0]["amount"] = 2
        o["location"]["entities"][0]["condition"] = 58
        p["outcome"] = result(
            a,
            o,
            [
                ("BUDGET_CONSUMED", dict(reason="REPAIR", cost_paid=REPAIR, player_id=ACTOR)),
                (
                    "ENTITY_UPDATE",
                    dict(
                        operation="REPAIR",
                        field="condition",
                        entity_id=GEN,
                        actor_id=ACTOR,
                        to=58,
                        **{"from": 38},
                    ),
                ),
            ],
        )
        for case in ("target", "actor", "cost", "gain", "missing", "stale"):
            q = deepcopy(p)
            debit, change = [e["payload"] for e in q["outcome"]["events"]]
            if case == "target":
                change["entity_id"] = "other"
            elif case == "actor":
                change["actor_id"] = "player.Other"
            elif case == "cost":
                debit["cost_paid"]["energy"] = 0
            elif case == "gain":
                change["to"] = 38
            elif case == "missing":
                q.pop("outcome")
            else:
                q["outcome"]["events"][0]["sequence"] -= 1
            self.assertEqual(decide(q, preventive_repair=True)["memory"], p["memory"], case)
        b = decide(p, preventive_repair=True)
        self.assertEqual(b["memory"]["restart"]["phase"], "refueling")
        p.pop("outcome")
        for i in (1, 2):
            p["memory"] = b["memory"]
            o["sequence"] += 2
            o["budgets"].update(energy=74 + 2 * i, storage=13 + i)
            if i == 1:
                o["material_lots"][0]["amount"] = 1
            else:
                o["material_lots"] = []
            p["fuel_outcome"] = result(
                dict(request_id="wait." + str(i)),
                o,
                [
                    ("WAIT", dict(player_id=ACTOR, cycles=1)),
                    (
                        "BUDGET_CONSUMED",
                        dict(
                            reason="WAIT_FUEL",
                            player_id=ACTOR,
                            cost_paid=dict(storage=1),
                            energy_gained=2,
                        ),
                    ),
                ],
            )
            b = decide(p, preventive_repair=True)
            self.assertIsNone(b["proposal"])
        g = b["memory"]["restart"]
        self.assertEqual((g["phase"], g["spent"], g["balance"]["energy"]), ("complete", 14, 78))
        self.assertEqual(sum(row["op"] == "REPAIR" for row in g["receipts"]), 1)

    def test_extended_buyer_still_requires_live_service(self):
        p = local()
        a = decide(p, extend_draws=True)
        p["memory"] = a["memory"]
        o = p["observation"]
        g = p["memory"]["restart"]
        g.pop("pending")
        g.update(
            phase="charging",
            online=32,
            message_id="msg.1",
            draws=4,
            gained=16,
            last_draw=41,
            receipts=[dict(op="MESSAGE", message_id="msg.1", cost=dict(compute=1))]
            + [dict(op="RECHARGE", generator=GEN, gained=4) for i in range(4)],
        )
        o["budgets"]["energy"] = 70
        g["balance"] = balance(o)
        o.update(
            sequence=260,
            cycle=44,
            affordances=[
                dict(
                    action="RECHARGE",
                    verb="COMMIT",
                    operation="RECHARGE",
                    target_id=GEN,
                    target_label="generator",
                    available=True,
                )
            ],
        )
        self.assertIsNone(decide(p, extend_draws=True)["proposal"])
        o["unclaimed_lines"] = []
        self.assertEqual(
            decide(p, extend_draws=True)["proposal"],
            dict(command="RECHARGE", arguments=dict(entity_id=GEN)),
        )
        o.update(cycle=50, sequence=272)
        self.assertIsNone(decide(p, extend_draws=True)["proposal"])
