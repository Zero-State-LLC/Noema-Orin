"""The longer power experiment is opt-in and depends on paid service evidence."""

from copy import deepcopy
import importlib.util
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_orin import grid_policy
from noema_orin.reserve_policy import decide

if __package__:
    from .test_grid_policy import ACTOR, GEN, PRICE, packet, generator, result
else:
    from test_grid_policy import ACTOR, GEN, PRICE, packet, generator, result


def worn(energy=67):
    p = packet(0, energy)
    p["memory"] = decide(p)["memory"]
    obs = p["observation"]
    obs.update(sequence=160, cycle=22)
    generator(obs, 94)
    obs["location"]["entities"][0]["repairable"] = True
    obs["location"]["entities"].append(
        dict(entity_id="entity.cache", stock_resource="materials", stock_amount=3.2, harvestable=True)
    )
    obs["affordances"][0]["available"] = False
    obs["affordances"] += [
        dict(
            action="REPAIR",
            operation="REPAIR",
            verb="COMMIT",
            target_id=GEN,
            target_label="generator",
            requires=grid_policy.REPAIR,
            available=False,
            reason="You do not have materials in hold.",
        ),
        dict(
            action="HARVEST",
            operation="HARVEST",
            verb="COMMIT",
            target_id="entity.cache",
            available=True,
            requires=dict(energy=1, compute=1),
        ),
    ]
    g = p["memory"]["grid"]
    rows = [dict(op="CONSTRUCT", sequence=50, cycle=6, cost=PRICE, generator=GEN)]
    for i in range(6):
        if i == 3:
            rows.append(
                dict(
                    op="REPAIR",
                    sequence=89,
                    cycle=13,
                    before=92,
                    condition=100,
                    generator=GEN,
                    cost=grid_policy.REPAIR,
                )
            )
        rows.append(
            dict(
                op="RECHARGE",
                sequence=60 + i * 10,
                cycle=7 + i * 3,
                condition=(96 - i * 2 if i < 3 else 98 - (i - 3) * 2),
                generator=GEN,
                gained=4,
            )
        )
    p["memory"].update(sequence=159, cycle=22)
    g.update(
        generator=GEN, sequence=159, cycle=22, last_draw=22, draws=6, gained=24, receipts=rows, harvests=1
    )
    return p


class Reserve(unittest.TestCase):
    def test_only_fresh_wear_after_paid_owner_repair_unblocks_service(self):
        p = worn()
        self.assertEqual(decide(p)["reason"], "grid_harvest")
        self.assertIsNone(grid_policy.decide(p)["proposal"])
        for case in (
            "stock",
            "price",
            "owner",
            "wear",
            "duplicate",
            "old",
            "other",
            "payment",
            "quota",
            "age",
            "offer",
        ):
            alt = deepcopy(p)
            obs = alt["observation"]
            g = alt["memory"]["grid"]
            if case == "stock":
                obs["location"]["entities"][1]["stock_amount"] = 2.999
            if case == "price":
                obs["affordances"][1]["requires"]["storage"] = 2
            if case == "owner":
                g["builder"] = False
            if case == "wear":
                obs["location"]["entities"][0]["condition"] = 95
            if case == "duplicate":
                g["receipts"][-1] = g["receipts"][-2]
            if case == "old":
                g["receipts"][-3]["sequence"] = 88
            if case == "other":
                g["receipts"][-1]["generator"] = "entity.other"
            if case == "payment":
                g["receipts"][4]["cost"]["compute"] = 0
            if case == "quota":
                g["harvests"] = 2
            if case == "age":
                obs["cycle"] = 42
            if case == "offer":
                obs["affordances"].pop(1)
            self.assertIsNone(decide(alt)["proposal"], case)

    def test_observed_reserve_or_nine_draw_limit(self):
        for start, expected, stop in ((44, 8, "reserve_observed"), (38, 9, "draw_limit")):
            p = packet(0, start, False)
            obs = p["observation"]
            generator(obs)
            for i in range(expected):
                offer = decide(p)
                self.assertEqual(offer["reason"], "grid_recharge")
                obs["sequence"] += 1
                obs["budgets"]["energy"] += 4
                generator(obs, 98 - i * 2)
                receipt = result(
                    offer,
                    obs,
                    [
                        (
                            "ENTITY_UPDATE",
                            dict(
                                operation="RECHARGE",
                                entity_id=GEN,
                                actor_id=ACTOR,
                                field="condition",
                                to=98 - i * 2,
                                energy_delta=4,
                                **{"from": 100 - i * 2},
                            ),
                        )
                    ],
                )
                p["memory"] = decide(dict(p, memory=offer["memory"], outcome=receipt))["memory"]
                obs["cycle"] += 3
                obs["sequence"] += 1
            self.assertEqual(p["memory"]["grid"]["stop"], stop)
            self.assertIsNone(decide(p)["proposal"])

    def test_fuel_top_up_without_repair_authority(self):
        for energy in range(71, 76):
            p = worn(energy)
            p["observation"]["affordances"].pop(1)
            first = decide(p)
            self.assertEqual(first["reason"], "grid_harvest")
            self.assertEqual(first["memory"]["grid"]["pending"]["purpose"], "fuel_top_up")
        for case in (
            "loaded",
            "quota",
            "target",
            "deficit",
            "draws",
            "wear",
            "compute",
            "space",
            "stale",
            "replay",
        ):
            p = worn(71)
            obs = p["observation"]
            obs["affordances"].pop(1)
            g = p["memory"]["grid"]
            if case == "loaded":
                obs["material_lots"] = [
                    dict(
                        material="SALVAGE_COMPOSITE",
                        grade="REFINED",
                        origin_room_id="room.origin",
                        amount=1,
                    )
                ]
                g["loaded"] = g["balance"]["cargo"] = 1
            if case == "quota":
                g["harvests"] = 2
            if case == "target":
                obs["budgets"]["energy"] = g["balance"]["energy"] = 76
            if case == "deficit":
                obs["budgets"]["energy"] = g["balance"]["energy"] = 70
            if case == "draws":
                g["draws"] = 5
            if case == "wear":
                obs["equipment"]["TOOL_SLOT"]["condition"] = g["condition"] = 3
            if case == "compute":
                obs["budgets"]["compute"] = 0
            if case == "space":
                obs["budgets"]["storage"] = g["balance"]["free"] = 2
            if case == "stale":
                obs["cycle"] = 28
            if case == "replay":
                g["receipts"][-1] = g["receipts"][-2]
            self.assertIsNone(decide(p)["proposal"], case)
        p = worn(74)
        p["observation"]["cycle"] = 25
        p["observation"]["affordances"][0]["available"] = True
        self.assertEqual(decide(p)["reason"], "grid_recharge")

    def _settle_harvest(self, p):
        first = decide(p)
        obs = p["observation"]
        obs["sequence"] = 164
        obs["budgets"].update(energy=obs["budgets"]["energy"] - 1, compute=49, storage=12)
        obs["equipment"]["TOOL_SLOT"]["condition"] = 88
        obs["material_lots"] = [
            dict(material="SALVAGE_COMPOSITE", grade="REFINED", origin_room_id="room.origin", amount=3)
        ]
        obs["affordances"][1].update(available=True, reason=None)
        paid = result(
            first,
            obs,
            [
                (
                    "ENTITY_UPDATE",
                    dict(entity_id="item.tool", set=dict(condition=88, equipped_slot="TOOL_SLOT")),
                ),
                (
                    "BUDGET_CONSUMED",
                    dict(player_id=ACTOR, cost_paid=dict(energy=1, compute=1), reason="HARVEST"),
                ),
                (
                    "RESOURCE_TRANSFER",
                    dict(
                        kind="harvest",
                        resource="materials",
                        amount=3,
                        to_id=ACTOR,
                        from_id="entity.cache",
                        grade="REFINED",
                    ),
                ),
                (
                    "ENTITY_UPDATE",
                    dict(operation="HARVEST", field="stock_amount", entity_id="entity.cache"),
                ),
            ],
        )
        return decide(dict(p, memory=first["memory"], outcome=paid))

    def test_paid_fuel_waits_required_before_completion(self):
        p = worn(71)
        obs = p["observation"]
        paid = self._settle_harvest(p)
        self.assertEqual(paid["memory"]["grid"]["phase"], "fuel_reserved")
        self.assertEqual(paid["memory"]["grid"]["receipts"][-1]["purpose"], "fuel_top_up")
        for i in range(3):
            obs["cycle"] += 1
            obs["sequence"] += 2
            obs["budgets"]["energy"] += 2
            obs["budgets"]["storage"] += 1
            obs["material_lots"][0]["amount"] -= 1
            if i == 2:
                obs["material_lots"] = []
            receipt = result(
                dict(request_id=f"wait.{i}"),
                obs,
                [
                    ("WAIT", dict(player_id=ACTOR, cycles=1)),
                    (
                        "BUDGET_CONSUMED",
                        dict(
                            player_id=ACTOR,
                            reason="WAIT_FUEL",
                            cost_paid=dict(storage=1),
                            energy_gained=2,
                        ),
                    ),
                ],
            )
            paid = decide(dict(p, memory=paid["memory"], fuel_outcome=receipt))
            self.assertIsNone(paid["proposal"])
            self.assertEqual(paid["memory"]["grid"]["phase"], "complete" if i == 2 else "fuel_reserved")
        self.assertEqual(paid["memory"]["grid"]["gained"], 24)
        self.assertEqual(paid["memory"]["grid"]["fuel_energy"], 6)

    def test_second_service_after_an_equipped_harvest_with_larger_shortfall(self):
        p = worn(67)
        obs = p["observation"]
        repair = self._settle_harvest(p)
        self.assertEqual(repair["reason"], "grid_repair")
        obs.update(sequence=166, budgets=dict(energy=63, compute=47, storage=13))
        obs["location"]["entities"][0]["condition"] = 100
        obs["material_lots"][0]["amount"] = 2
        paid = result(
            repair,
            obs,
            [
                ("BUDGET_CONSUMED", dict(player_id=ACTOR, cost_paid=grid_policy.REPAIR, reason="REPAIR")),
                (
                    "ENTITY_UPDATE",
                    dict(
                        entity_id=GEN,
                        actor_id=ACTOR,
                        operation="REPAIR",
                        field="condition",
                        to=100,
                        **{"from": 94},
                    ),
                ),
            ],
        )
        after = decide(dict(p, memory=repair["memory"], outcome=paid))
        self.assertEqual(sum(r["op"] == "REPAIR" for r in after["memory"]["grid"]["receipts"]), 2)
        self.assertIsNone(after["proposal"])
