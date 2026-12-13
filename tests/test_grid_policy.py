"""One paid local energy objective after the supplied foundry plan."""

from copy import deepcopy
import importlib.util
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_orin.grid_policy import decide
from noema_orin.foundry_policy import PLAN, SALVAGE
from noema_orin.keeper import balance

ACTOR, ROOM, GEN = "player.Pilot", "room.origin", "entity.power"
PRICE = dict(energy=8, compute=3, storage=4, influence=0)


def packet(units=4, energy=50, builder=True):
    obs = dict(
        player_id=ACTOR,
        in_world=True,
        sequence=44,
        cycle=6,
        trades=[],
        location=dict(room_id=ROOM, name="Civic Exchange", entities=[], exits=[]),
        budgets=dict(energy=energy, compute=50, storage=15 - units),
        material_lots=(
            [dict(material=SALVAGE, grade="REFINED", amount=units, origin_room_id=ROOM)] if units else []
        ),
        equipment=dict(TOOL_SLOT=dict(item_id="item.tool", archetype_id="plasma_cutter", condition=91)),
        affordances=[
            dict(
                action="BUILD",
                verb="BUILD",
                operation="CONSTRUCT",
                available=True,
                requires=dict(PRICE),
                **{"class": "generator"},
            )
        ],
    )
    scope = ["w", "g", ACTOR, "resident"]
    history = (
        [
            dict(status="selected", sequence=2, evidence=dict(selected=ACTOR, site="site.one")),
            dict(status="extended", sequence=5, project="project.annex"),
        ]
        if builder
        else []
    )
    job = dict(
        scope=scope,
        origin=ROOM,
        room=ROOM,
        annex="room.annex",
        tool="item.tool",
        condition=91,
        sequence=44,
        cycle=6,
        balance=balance(obs),
        loaded=units,
        cargo={SALVAGE: units} if units else {},
        receipts=[dict(step=step, sequence=i + 8, cycle=6) for i, step in enumerate(PLAN[:-1])],
        index=len(PLAN) - 1,
        **{"yield": 9},
    )
    return dict(
        world_id="w",
        genesis_id="g",
        role="resident",
        observation=obs,
        memory=dict(
            scope=scope,
            phase="supplied",
            sequence=44,
            cycle=6,
            version=1,
            job=job,
            origin=ROOM,
            annex="room.annex",
            history=history,
        ),
    )


def generator(obs, condition=100):
    obs["location"]["entities"] = [
        dict(label="generator", entity_id=GEN, entity_type="INFRASTRUCTURE", condition=condition)
    ]
    obs["affordances"] = [
        dict(
            action="RECHARGE",
            verb="COMMIT",
            operation="RECHARGE",
            available=True,
            target_id=GEN,
            target_label="generator",
        )
    ]


def result(first, obs, fields):
    return dict(
        request_id=first["request_id"],
        observation=deepcopy(obs),
        provenance=dict(player_id=ACTOR),
        ok=True,
        settled=True,
        events=[
            dict(event_type=k, sequence=obs["sequence"] - len(fields) + i + 1, payload=v)
            for i, (k, v) in enumerate(fields)
        ],
    )


class Grid(unittest.TestCase):
    def test_builder_checks(self):
        for change in ("borrow", "dear", "ambiguous", "missing", "full", "poor", "other", "blocked"):
            p = packet(energy={"full": 76, "poor": 18}.get(change, 50), builder=change != "other")
            obs = p["observation"]
            offer = obs["affordances"][0]
            if change == "borrow":
                offer["acting_for"] = "org.fake"
            if change == "dear":
                offer["requires"]["energy"] += 1
            if change == "ambiguous":
                obs["affordances"] *= 2
            if change == "missing":
                obs["affordances"].clear()
            if change == "blocked":
                offer["available"] = False
            self.assertIsNone(decide(p)["proposal"], change)

    def test_builder_waits_for_active_offer(self):
        p = packet()
        first = decide(p)
        self.assertEqual(
            first["proposal"],
            dict(command="BUILD", arguments={"operation": "CONSTRUCT", "class": "generator"}),
        )
        p["memory"] = first["memory"]
        self.assertEqual(decide(p)["reason"], "pending")
        obs = p["observation"]
        obs.update(sequence=46, material_lots=[], budgets=dict(energy=42, compute=47, storage=15))
        generator(obs)
        obs["affordances"] = []
        r = result(
            first,
            obs,
            [
                (
                    "BUDGET_CONSUMED",
                    dict(player_id=ACTOR, cost_paid=PRICE, reason="CONSTRUCT", **{"class": "generator"}),
                ),
                (
                    "ENTITY_CREATE",
                    dict(
                        entity_id=GEN,
                        entity_type="INFRASTRUCTURE",
                        owner_id=ACTOR,
                        room_id=ROOM,
                        label="generator",
                        properties=dict(infra_type="generator", creator_id=ACTOR, in_progress=True),
                        state=dict(condition=100, steward_id=ACTOR),
                    ),
                ),
            ],
        )
        for bad in [dict(r, settled=False), dict(r, events=r["events"][1:]), dict(r, request_id="wrong")]:
            self.assertEqual(decide(dict(p, outcome=bad))["memory"], p["memory"])
        wait = decide(dict(p, outcome=r))
        self.assertIsNone(wait["proposal"])
        obs.update(sequence=49, cycle=7)
        generator(obs)
        self.assertEqual(decide(dict(p, memory=wait["memory"]))["proposal"]["command"], "RECHARGE")

    def test_recharge_complete_only_from_matching_evidence(self):
        p = packet(0, 72, False)
        obs = p["observation"]
        generator(obs)
        first = decide(p)
        self.assertEqual(first["proposal"], dict(command="RECHARGE", arguments=dict(entity_id=GEN)))
        p["memory"] = first["memory"]
        obs.update(sequence=45)
        obs["budgets"]["energy"] += 4
        generator(obs, 98)
        r = result(
            first,
            obs,
            [
                (
                    "ENTITY_UPDATE",
                    {
                        "entity_id": GEN,
                        "operation": "RECHARGE",
                        "actor_id": ACTOR,
                        "field": "condition",
                        "from": 100,
                        "to": 98,
                        "energy_delta": 4,
                    },
                )
            ],
        )
        for key, value in [("actor_id", "player.Other"), ("from", 99), ("to", 99), ("energy_delta", 2)]:
            bad = deepcopy(r)
            bad["events"][0]["payload"][key] = value
            self.assertEqual(decide(dict(p, outcome=bad))["memory"], p["memory"])
        done = decide(dict(p, outcome=r))
        self.assertIsNone(done["proposal"])
        self.assertEqual(done["memory"]["grid"]["gained"], 4)

    def test_paid_owner_can_restore_once_after_wear(self):
        p = packet(1, 59)
        obs = p["observation"]
        generator(obs, 92)
        obs["location"]["entities"][0]["repairable"] = True
        obs["affordances"][0]["available"] = False
        price = dict(energy=3, compute=2, storage=1)
        obs["affordances"].append(
            dict(
                action="REPAIR",
                operation="REPAIR",
                verb="COMMIT",
                available=True,
                requires=price,
                target_id=GEN,
                target_label="generator",
            )
        )
        p["memory"] = decide(p)["memory"]
        g = p["memory"]["grid"]
        g.update(draws=3, gained=12, last_draw=6)
        self.assertIsNone(decide(p)["proposal"])
        g["receipts"] = [dict(op="CONSTRUCT", sequence=23, cost=PRICE, generator=GEN)] + [
            dict(op="RECHARGE", generator=GEN, gained=4, sequence=i + 31, cycle=i * 3) for i in range(3)
        ]
        first = decide(p)
        self.assertEqual(
            first["proposal"], dict(command="COMMIT", arguments=dict(operation="REPAIR", entity_id=GEN))
        )
        p["memory"] = first["memory"]
        obs.update(sequence=46, budgets=dict(energy=56, compute=48, storage=15), material_lots=[])
        generator(obs, 100)
        r = result(
            first,
            obs,
            [
                ("BUDGET_CONSUMED", dict(player_id=ACTOR, cost_paid=price, reason="REPAIR")),
                (
                    "ENTITY_UPDATE",
                    {
                        "operation": "REPAIR",
                        "entity_id": GEN,
                        "actor_id": ACTOR,
                        "field": "condition",
                        "from": 92,
                        "to": 100,
                    },
                ),
            ],
        )
        bad = deepcopy(r)
        bad["events"][1]["payload"]["from"] = 90
        self.assertEqual(decide(dict(p, outcome=bad))["memory"], p["memory"])
        reply = decide(dict(p, outcome=r))
        self.assertIsNone(reply["proposal"])
        self.assertEqual(reply["memory"]["grid"]["receipts"][-1]["condition"], 100)

    def test_draw_requires_current_valid_offer_and_reserve_need(self):
        for case in (
            "claimed",
            "scar",
            "cooldown",
            "spent",
            "wrong",
            "duplicated",
            "office",
            "paid",
            "fuel",
        ):
            p = packet(units=2, energy=72 if case == "fuel" else 50, builder=False)
            obs = p["observation"]
            generator(obs, 24 if case == "spent" else 88)
            machine = obs["location"]["entities"][0]
            offer = obs["affordances"][0]
            if case == "claimed":
                machine["unclaimed"] = True
            elif case == "scar":
                machine["scar"] = True
            elif case == "cooldown":
                offer["available"] = False
            elif case == "wrong":
                offer["target_id"] = "entity.other"
            elif case == "duplicated":
                obs["affordances"] *= 2
            elif case == "office":
                offer["office_id"] = "office.power"
            elif case == "paid":
                offer["requires"] = dict(energy=1)
            self.assertIsNone(decide(p)["proposal"], case)

    def test_legacy_quote_and_harvest_requires_full_source_and_budget(self):
        p = packet(4, 50)
        obs = p["observation"]
        obs["affordances"][0].update(
            requires=dict(PRICE, storage=5), available=False, reason="You do not have materials in hold."
        )
        obs["location"]["entities"].append(
            dict(
                entity_id="entity.source", stock_resource="materials", stock_amount=2.99, harvestable=True
            )
        )
        obs["affordances"].append(
            dict(
                action="HARVEST",
                verb="COMMIT",
                operation="HARVEST",
                available=True,
                target_id="entity.source",
                requires=dict(energy=1, compute=1),
            )
        )
        self.assertIsNone(decide(p)["proposal"])
        obs["location"]["entities"][0]["stock_amount"] = 3.1
        first = decide(p)
        self.assertEqual(first["proposal"]["arguments"]["amount"], 1)
        bad = deepcopy(p)
        bad["observation"]["budgets"]["compute"] = 3
        self.assertIsNone(decide(bad)["proposal"])
        p["memory"] = first["memory"]
        self.assertEqual(decide(p)["reason"], "pending")
        r = dict(
            request_id=first["request_id"],
            provenance=dict(player_id=ACTOR),
            ok=False,
            settled=False,
            events=[],
        )
        refused = decide(dict(p, outcome=r))
        self.assertEqual(refused["reason"], "grid_deferred")
        self.assertIsNone(decide(dict(p, memory=refused["memory"]))["proposal"])

    def test_five_draw_budget_and_cooldown_across_scope_and_restarts(self):
        p = packet(0, 35, False)
        obs = p["observation"]
        generator(obs)
        for i in range(5):
            first = decide(p)
            self.assertEqual(first["proposal"]["command"], "RECHARGE")
            self.assertIsNone(decide(dict(p, memory=first["memory"], genesis_id="foreign"))["proposal"])
            before = 100 - 2 * i
            obs["sequence"] += 1
            obs["budgets"]["energy"] += 4
            generator(obs, before - 2)
            r = result(
                first,
                obs,
                [
                    (
                        "ENTITY_UPDATE",
                        {
                            "entity_id": GEN,
                            "field": "condition",
                            "from": before,
                            "to": before - 2,
                            "actor_id": ACTOR,
                            "operation": "RECHARGE",
                            "energy_delta": 4,
                        },
                    )
                ],
            )
            settled = decide(dict(p, memory=first["memory"], outcome=r))
            self.assertIsNone(settled["proposal"])
            p["memory"] = deepcopy(settled["memory"])
            obs["sequence"] += 2
            obs["cycle"] += 2
            self.assertIsNone(decide(p)["proposal"])
            obs["sequence"] += 1
            obs["cycle"] += 1
        self.assertEqual(p["memory"]["grid"]["gained"], 20)
        self.assertEqual(p["memory"]["grid"]["fuel_energy"], 0)
        self.assertEqual(decide(p)["reason"], "grid_deferred")

    def test_wait_fuel_needs_personal_settlement_and_never_counts_as_draw(self):
        p = packet(1, 52, False)
        first = decide(p)
        p["memory"] = first["memory"]
        obs = p["observation"]
        obs.update(sequence=46, cycle=7, material_lots=[])
        obs["budgets"].update(energy=54, storage=15)
        r = result(
            dict(request_id="wait.1"),
            obs,
            [
                ("WAIT", dict(player_id=ACTOR, cycles=1)),
                (
                    "BUDGET_CONSUMED",
                    dict(player_id=ACTOR, reason="WAIT_FUEL", cost_paid=dict(storage=1), energy_gained=2),
                ),
            ],
        )
        self.assertEqual(decide(p)["memory"], p["memory"])
        self.assertEqual(decide(dict(p, fuel_outcome=dict(r, settled=False)))["memory"], p["memory"])
        reply = decide(dict(p, fuel_outcome=r))
        self.assertEqual(reply["memory"]["grid"]["fuel_energy"], 2)
        self.assertEqual(reply["memory"]["grid"]["gained"], 0)

    def test_no_service_after_two_cooldowns_retires_objective(self):
        p = packet(0, 50, False)
        obs = p["observation"]
        generator(obs)
        first = decide(p)
        obs.update(sequence=45)
        obs["budgets"]["energy"] += 4
        generator(obs, 98)
        event = dict(
            entity_id=GEN,
            actor_id=ACTOR,
            operation="RECHARGE",
            field="condition",
            energy_delta=4,
            to=98,
            **{"from": 100},
        )
        paid = result(first, obs, [("ENTITY_UPDATE", event)])
        p["memory"] = decide(dict(p, memory=first["memory"], outcome=paid))["memory"]
        obs.update(sequence=60, cycle=12, affordances=[])
        done = decide(p)
        self.assertEqual(done["memory"]["grid"]["stop"], "no_service_after_cooldown")
        generator(obs)
        obs.update(sequence=61)
        self.assertIsNone(decide(dict(p, memory=done["memory"]))["proposal"])
