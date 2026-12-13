"""Private budget, inventory and receipt evidence for the local exchange."""

from copy import deepcopy
import importlib.util
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_orin.exchange_policy import decide
from noema_orin.reserve_policy import decide as reserve
from noema_orin.keeper import balance

if __package__:
    from .test_grid_policy import ACTOR, ROOM, packet, result
else:
    from test_grid_policy import ACTOR, ROOM, packet, result

PEER = "player.A"
TRADE = "trade.001"


def market(seller=False):
    p = packet(0, 76 if seller else 52)
    o = p["observation"]
    o["players_here"] = [dict(player_id="player.Z"), dict(player_id=PEER)]
    o["unclaimed_lines"] = ["The generator is unclaimed."]
    o["location"]["entities"] = [
        dict(entity_id="entity.gen", label="generator", entity_type="INFRASTRUCTURE", condition=94),
        dict(entity_id="entity.source", harvestable=True, stock_resource="materials", stock_amount=10),
    ]
    o["affordances"] = [
        dict(action="TRADE", verb="TRADE", target_id=PEER, requires=dict(compute=1), available=True)
    ]
    if seller:
        p["memory"] = reserve(p)["memory"]
        o["sequence"] += 1
        o["trades"] = [row(True)]
        o["affordances"] += [
            dict(
                action="TRADE_ACCEPT",
                verb="TRADE",
                target_id=TRADE,
                requires=dict(compute=1),
                available=True,
            ),
            dict(
                action="HARVEST",
                verb="COMMIT",
                operation="HARVEST",
                target_id="entity.source",
                available=True,
                requires=dict(energy=1, compute=1),
            ),
        ]
    else:
        m = p["memory"]
        m.pop("job")
        o["equipment"] = {}
        m.update(
            phase="steward",
            history=[dict(status="commissioned", annex=m["annex"])],
            active=dict(
                version=1,
                origin=ROOM,
                annex=m["annex"],
                phase="demand",
                loaded=0,
                balance=balance(o),
                scope=m["scope"][:3] + ["steward"],
                sequence=44,
                cycle=6,
                restore_quote={},
                repairs=2,
                abandonment=dict(sequence=42, cycle=5),
            ),
        )
    return p


def row(seller=False):
    return dict(
        trade_id=TRADE,
        status="OPEN",
        role="counterparty" if seller else "proposer",
        proposer_id=PEER if seller else ACTOR,
        counterparty_id=ACTOR if seller else PEER,
        offered=dict(energy=1),
        requested=dict(storage=3),
    )


class Exchange(unittest.TestCase):
    def test_one_sorted_local_peer_only_when_needed(self):
        p = market()
        self.assertEqual(
            decide(p)["proposal"],
            dict(
                command="TRADE",
                arguments=dict(
                    phase="propose",
                    counterparty_id=PEER,
                    offered=dict(energy=1),
                    requested=dict(storage=3),
                    expires_cycle=9,
                ),
            ),
        )
        for case in ("generator", "absent", "permission", "demand", "scope"):
            copy = deepcopy(p)
            o = copy["observation"]
            if case == "generator":
                o["unclaimed_lines"] = []
            if case == "absent":
                o["players_here"] = []
            if case == "permission":
                o["affordances"][0]["available"] = False
            if case == "demand":
                o["budgets"]["energy"] = copy["memory"]["active"]["balance"]["energy"] = 71
            if case == "scope":
                copy["genesis_id"] = "other"
            self.assertIsNone(decide(copy)["proposal"], case)

    def test_seller_requires_local_affordances_and_exact_terms(self):
        p = market(True)
        self.assertEqual(decide(p)["proposal"]["arguments"]["amount"], 1)
        for case in ("amount", "foreign", "absent", "stock", "cost", "ambiguous"):
            alt = deepcopy(p)
            o = alt["observation"]
            if case == "amount":
                o["trades"][0]["requested"]["storage"] = 2
            if case == "foreign":
                o["trades"][0]["acting_for"] = "org.charter"
            if case == "absent":
                o["players_here"].pop()
            if case == "stock":
                o["affordances"].pop()
            if case == "cost":
                o["affordances"][1]["requires"]["compute"] = 2
            if case == "ambiguous":
                o["trades"] *= 2
            self.assertIsNone(decide(alt)["proposal"], case)

    def _open(self, delivery=False):
        p = market()
        proposal = decide(p)
        p["memory"] = proposal["memory"]
        self.assertEqual(decide(p)["reason"], "pending")
        o = p["observation"]
        o.update(sequence=45, trades=[row()])
        if delivery:
            o["trade_deliveries"] = []
        o["affordances"].append(
            dict(action="TRADE_CANCEL", verb="TRADE", available=True, target_id=TRADE)
        )
        o["budgets"].update(energy=51, compute=49)
        paid = result(
            proposal,
            o,
            [
                (
                    "TRADE_PROPOSED",
                    dict(
                        trade_id=TRADE,
                        offered={"energy": 1},
                        requested={"storage": 3},
                        proposer_id=ACTOR,
                        counterparty_id=PEER,
                        cost_paid={"compute": 1},
                    ),
                )
            ],
        )
        self.assertIsNone(decide(dict(p, outcome=dict(paid, settled=False)))["proposal"])
        p["memory"] = decide(dict(p, outcome=paid))["memory"]
        self.assertEqual(p["memory"]["exchange"]["phase"], "open")
        return p

    def test_cancel_verified_refund_without_retry(self):
        p = self._open()
        o = p["observation"]
        o.update(sequence=47, cycle=7)
        self.assertIsNone(decide(p)["proposal"])
        o.update(sequence=49, cycle=8, players_here=[])
        cancel = decide(p)
        self.assertEqual(
            cancel["proposal"], dict(command="TRADE", arguments=dict(phase="cancel", trade_id=TRADE))
        )
        o.update(sequence=50, trades=[])
        o["budgets"]["energy"] = 52
        r = result(cancel, o, [("TRADE_CANCELLED", dict(trade_id=TRADE, reason="CANCELLED", by=ACTOR))])
        p["memory"] = cancel["memory"]
        bad = deepcopy(r)
        bad["observation"]["budgets"]["energy"] = 51
        self.assertEqual(decide(dict(p, outcome=bad))["memory"], p["memory"])
        p["memory"] = decide(dict(p, outcome=r))["memory"]
        self.assertEqual(p["memory"]["exchange"]["phase"], "cancelled")
        o["players_here"] = [dict(player_id=PEER)]
        self.assertIsNone(decide(p)["proposal"])

    def test_paid_delivery_record_is_required_once_advertised(self):
        packet = self._open(True)
        view = packet["observation"]
        view.update(sequence=49, trades=[])
        view["budgets"]["storage"] -= 3
        view["material_lots"] = [
            dict(material="SALVAGE_COMPOSITE", origin_room_id=ROOM, grade="REFINED", amount=3)
        ]
        proof = dict(trade_id=TRADE, proposer_id=ACTOR, counterparty_id=PEER,
                     offered={"energy": 1}, requested={"storage": 3}, cycle=6, sequence=48)
        for records in (None, [], [proof, proof], [dict(proof, cycle=9)], [dict(proof, sequence=47)],
                        [dict(proof, sequence=50)], [dict(proof, proposer_id=PEER)],
                        [dict(proof, offered={"energy": True})], [dict(proof, requested={})]):
            if records is None:
                view.pop("trade_deliveries")
            else:
                view["trade_deliveries"] = records
            state = decide(packet)["memory"]["exchange"]
            self.assertEqual(state.get("stop"), "unverified_closure")
            self.assertNotIn("observed_delivery", state)
        view["trade_deliveries"] = [proof]
        state = decide(packet)["memory"]["exchange"]
        self.assertEqual(state["delivery"], proof)
        self.assertEqual(state["observed_delivery"], 49)

    def test_missing_trade_does_not_prove_delivery(self):
        p = self._open()
        o = p["observation"]
        o.update(sequence=49, trades=[])
        o["budgets"]["storage"] -= 3
        o["material_lots"] = [
            dict(material="SALVAGE_COMPOSITE", origin_room_id=ROOM, grade="REFINED", amount=3)
        ]
        for case in ("lot", "origin", "energy", "storage", "sequence", "late", "identity"):
            alt = deepcopy(p)
            a = alt["observation"]
            if case == "lot":
                a["material_lots"] = []
            if case == "origin":
                a["material_lots"][0]["origin_room_id"] = "room.foreign"
            if case == "energy":
                a["budgets"]["energy"] += 1
            if case == "storage":
                a["budgets"]["storage"] += 1
            if case == "sequence":
                a["sequence"] = 46
            if case == "late":
                a["cycle"] = 10
            if case == "identity":
                alt["world_id"] = "elsewhere"
            self.assertNotIn("observed_delivery", decide(alt)["memory"]["exchange"], case)
        p["memory"] = decide(p)["memory"]
        self.assertEqual(p["memory"]["exchange"]["observed_delivery"], 49)
        for i in range(3):
            o["cycle"] += 1
            o["sequence"] += 2
            o["budgets"]["energy"] += 2
            o["budgets"]["storage"] += 1
            o["material_lots"][0]["amount"] -= 1
            if i == 2:
                o["material_lots"] = []
            paid = result(
                dict(request_id=f"wait.{i}"),
                o,
                [
                    ("WAIT", dict(player_id=ACTOR, cycles=1)),
                    (
                        "BUDGET_CONSUMED",
                        dict(
                            player_id=ACTOR,
                            cost_paid=dict(storage=1),
                            energy_gained=2,
                            reason="WAIT_FUEL",
                        ),
                    ),
                ],
            )
            self.assertEqual(decide(p)["memory"], p["memory"])
            self.assertEqual(
                decide(dict(p, fuel_outcome=dict(paid, settled=False)))["memory"], p["memory"]
            )
            p["memory"] = decide(dict(p, fuel_outcome=paid))["memory"]
            self.assertEqual(p["memory"]["exchange"]["phase"], "bought" if i == 2 else "fuel")
        self.assertEqual(p["memory"]["exchange"]["fuel_energy"], 6)
        self.assertIsNone(decide(p)["proposal"])

    def _harvest(self):
        p = market(True)
        gather = decide(p)
        p["memory"] = gather["memory"]
        o = p["observation"]
        o.update(
            sequence=49,
            material_lots=[
                dict(material="SALVAGE_COMPOSITE", origin_room_id=ROOM, grade="REFINED", amount=3)
            ],
        )
        o["budgets"].update(energy=75, compute=49, storage=12)
        o["equipment"]["TOOL_SLOT"]["condition"] = 88
        paid = result(
            gather,
            o,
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
                        from_id="entity.source",
                        to_id=ACTOR,
                        resource="materials",
                        amount=3,
                        grade="REFINED",
                    ),
                ),
                (
                    "ENTITY_UPDATE",
                    dict(entity_id="entity.source", field="stock_amount", operation="HARVEST"),
                ),
            ],
        )
        return p, paid

    def test_missed_sale_accounts_for_clipped_fuel_without_retry(self):
        p, paid = self._harvest()
        o = p["observation"]
        accept = o["affordances"].pop(1)
        held = decide(dict(p, outcome=paid))
        self.assertIsNone(held["proposal"])
        self.assertEqual(held["memory"]["exchange"]["phase"], "deferred")
        o["affordances"].append(accept)
        self.assertIsNone(decide(dict(p, memory=held["memory"]))["proposal"])
        for i, gained in enumerate((2, 2, 1)):
            o["cycle"] += 1
            o["sequence"] += 2
            o["budgets"]["energy"] += gained
            o["budgets"]["storage"] += 1
            o["material_lots"][0]["amount"] -= 1
            if i == 2:
                o["material_lots"] = []
                o["trades"] = []
            wait = result(
                dict(request_id=f"burn.{i}"),
                o,
                [
                    ("WAIT", dict(player_id=ACTOR, cycles=1)),
                    (
                        "BUDGET_CONSUMED",
                        dict(
                            player_id=ACTOR,
                            cost_paid=dict(storage=1),
                            energy_gained=gained,
                            reason="WAIT_FUEL",
                        ),
                    ),
                ],
            )
            held = decide(dict(p, memory=held["memory"], fuel_outcome=wait))
            self.assertIsNone(held["proposal"])
            memory = held["memory"]["exchange"]
            self.assertEqual(memory["phase"], "deferred")
            self.assertEqual(memory["loaded"], 2 - i)
            self.assertEqual(memory["balance"], balance(o))
        self.assertEqual(memory["fuel_energy"], 5)
        self.assertEqual(memory["fuel_units"], 3)
        self.assertEqual([r["op"] for r in memory["receipts"]], ["HARVEST"] + ["WAIT_FUEL"] * 3)

    def test_seller_demands_paid_equipped_harvest_and_both_legs(self):
        p, paid = self._harvest()
        o = p["observation"]
        for case in ("changed", "missing", "actor", "late", "unsettled", "wear"):
            alt = deepcopy(dict(p, outcome=paid))
            if case == "changed":
                alt["observation"]["trades"][0]["offered"]["energy"] = 2
            if case == "missing":
                alt["observation"]["trades"] = []
            if case == "actor":
                alt["outcome"]["provenance"]["player_id"] = PEER
            if case == "late":
                alt["observation"]["cycle"] += 1
            if case == "unsettled":
                alt["outcome"]["settled"] = False
            if case == "wear":
                alt["outcome"]["events"][0]["payload"]["set"]["condition"] = 90
            self.assertIsNone(decide(alt)["proposal"], case)
        accept = decide(dict(p, outcome=paid))
        self.assertEqual(
            accept["proposal"], dict(command="TRADE", arguments=dict(phase="accept", trade_id=TRADE))
        )
        p["memory"] = accept["memory"]
        o.update(sequence=52, trades=[], material_lots=[])
        o["budgets"].update(energy=76, compute=48, storage=15)
        r = result(
            accept,
            o,
            [
                ("TRADE_ACCEPTED", dict(trade_id=TRADE, accepted_by=ACTOR)),
                (
                    "RESOURCE_TRANSFER",
                    dict(
                        trade_id=TRADE,
                        leg="requested",
                        from_id=ACTOR,
                        to_id=PEER,
                        resources=dict(storage=3),
                    ),
                ),
                (
                    "RESOURCE_TRANSFER",
                    dict(
                        trade_id=TRADE, leg="offered", from_id=PEER, to_id=ACTOR, resources=dict(energy=1)
                    ),
                ),
            ],
        )
        for case in ("one", "amount", "actor", "fee", "later"):
            alt = deepcopy(dict(p, outcome=r))
            if case == "one":
                alt["outcome"]["events"].pop()
            if case == "amount":
                alt["outcome"]["events"][1]["payload"]["resources"]["storage"] = 2
            if case == "actor":
                alt["outcome"]["events"][2]["payload"]["to_id"] = PEER
            if case == "fee":
                alt["outcome"]["observation"]["budgets"]["compute"] = 49
            if case == "later":
                alt["observation"]["budgets"]["energy"] = 75
            self.assertEqual(decide(alt)["memory"], p["memory"], case)
        done = decide(dict(p, outcome=r))
        self.assertEqual(done["memory"]["exchange"]["phase"], "sold")
        o["trades"] = [row(True)]
        self.assertIsNone(decide(dict(p, memory=done["memory"]))["proposal"])
