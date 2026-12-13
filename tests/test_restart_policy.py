"""One local service request linked to an earlier paid exchange."""

import importlib.util
import unittest
from copy import deepcopy

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_orin.restart_policy import decide
from noema_orin.keeper import balance

if __package__:
    from .test_grid_policy import ACTOR, ROOM, GEN, PRICE, packet, result
else:
    from test_grid_policy import ACTOR, ROOM, GEN, PRICE, packet, result

PEER, TRADE = "player.Partner", "trade.110"
TEXT = "Request generator service for " + TRADE


def local(seller=False):
    p = packet(0, 76 if seller else 54)
    o, m = p["observation"], p["memory"]
    o.update(
        unclaimed_lines=["The generator is unclaimed."],
        messages=[],
        affordances=[],
        cycle=32,
        sequence=200,
    )
    o["location"]["entities"] = [
        dict(entity_type="INFRASTRUCTURE", entity_id=GEN, label="generator", condition=92)
    ]
    m.update(sequence=200, cycle=32, phase="grid" if seller else "steward")
    x = dict(
        scope=m["scope"],
        peer=PEER,
        room=ROOM,
        trade_id=TRADE,
        cycle=32,
        sequence=200,
        loaded=0,
        balance=balance(o),
        tool="item.tool",
        condition=91,
        receipts=[],
    )
    m["exchange"] = x
    if seller:
        x.update(
            side="seller",
            phase="sold",
            receipts=[dict(op="accept", trade_id=TRADE, cycle=20, sequence=110)],
        )
        m["grid"] = dict(
            scope=m["scope"],
            phase="complete",
            builder=True,
            room=ROOM,
            generator=GEN,
            receipts=[dict(op="CONSTRUCT", generator=GEN, cost=PRICE, cycle=5, sequence=30)],
        )
        o["messages"] = [dict(sender_id=PEER, message_id="msg.1", text=TEXT, delivered_cycle=32)]
        o["location"]["entities"].append(
            dict(entity_id="source", stock_resource="materials", stock_amount=12, harvestable=True)
        )
        o["affordances"] = [
            dict(
                action="HARVEST",
                verb="COMMIT",
                operation="HARVEST",
                target_id="source",
                available=True,
                requires=dict(energy=1, compute=1),
            )
        ]
    else:
        x.update(side="buyer", phase="bought", observed_delivery=110)
        m["paths"] = dict(phase="complete", home=ROOM, scope=m["scope"], balance=balance(o))
        m["provision"] = dict(
            annex=m["annex"],
            scope=m["scope"],
            origin=ROOM,
            room=ROOM,
            phase="complete",
            loaded=0,
            balance=balance(o),
            cycle=32,
            sequence=200,
            tool="item.tool",
            condition=91,
            initial=balance(o),
            uses=7,
            moves=6,
            receipts=[],
            index=0,
            fuel_units=0,
            site=None,
        )
        o["affordances"] = [
            dict(
                action="MESSAGE", verb="MESSAGE", target_id=PEER, available=True, requires=dict(compute=1)
            )
        ]
    return p


def quote(units=5, ready=False):
    return dict(
        action="BUILD",
        verb="BUILD",
        operation="RESTORE",
        target_id=GEN,
        target_label="generator",
        available=ready,
        requires=dict(PRICE, storage=units),
    )


class Restart(unittest.TestCase):
    def test_ask_once(self):
        p = local()
        a = decide(p)
        self.assertEqual(
            a["proposal"], dict(command="MESSAGE", arguments=dict(recipient_id=PEER, text=TEXT))
        )
        self.assertIsNone(decide(dict(p, memory=a["memory"]))["proposal"])

    def test_quote_may_arrive_late(self):
        p = local(True)
        a = decide(p)
        self.assertIsNone(a["proposal"])
        p["memory"] = a["memory"]
        p["observation"].update(cycle=34, sequence=209)
        p["observation"]["affordances"].append(quote())
        self.assertEqual(
            decide(p)["proposal"],
            dict(command="COMMIT", arguments=dict(operation="HARVEST", entity_id="source", amount=1)),
        )

    def test_seller_rejects_untrusted_or_unrelated_requests(self):
        for case in (
            "author",
            "trade",
            "duplicate",
            "stale",
            "future",
            "owner",
            "sale",
            "target",
            "terms",
            "borrowed",
            "tool",
            "ineligible",
        ):
            p = local(True)
            o, m = p["observation"], p["memory"]
            letter = o["messages"][0]
            a = quote()
            o["affordances"].append(a)
            if case == "author":
                letter["sender_id"] = "player.other"
            elif case == "trade":
                letter["text"] += " please"
            elif case == "duplicate":
                o["messages"].append(letter)
            elif case == "stale":
                letter["delivered_cycle"] = 30
            elif case == "future":
                letter["delivered_cycle"] = 33
            elif case == "owner":
                m["grid"]["receipts"] = []
            elif case == "sale":
                m["exchange"]["receipts"][0]["trade_id"] = "trade.other"
            elif case == "target":
                a["target_id"] = "entity.other"
            elif case == "terms":
                a["requires"]["storage"] = 4
            elif case == "borrowed":
                a["office_id"] = "org.office"
            elif case == "tool":
                o["equipment"]["TOOL_SLOT"]["condition"] = 5
            else:
                o["unclaimed_lines"] = []
            self.assertIsNone(decide(p)["proposal"], case)

    def test_seller_window_is_bounded(self):
        p = local(True)
        p["memory"] = decide(p)["memory"]
        p["observation"].update(cycle=36, sequence=212)
        a = decide(p)
        self.assertEqual(a["memory"]["restart"]["phase"], "deferred")
        p["memory"] = a["memory"]
        p["observation"]["affordances"].append(quote())
        self.assertIsNone(decide(p)["proposal"])

    def _message(self):
        p = local()
        a = decide(p)
        p["memory"] = a["memory"]
        o = p["observation"]
        o.update(sequence=202)
        o["budgets"]["compute"] -= 1
        p["outcome"] = result(
            a,
            o,
            [
                (
                    "MESSAGE",
                    dict(
                        message_id="msg.1",
                        sender_id=ACTOR,
                        recipient_id=PEER,
                        text=TEXT,
                        cost_paid={"compute": 1},
                        delayed=False,
                    ),
                ),
                ("MESSAGE_DELIVERED", dict(message_id="msg.1", recipient_id=PEER, delivered_cycle=32)),
            ],
        )
        return p

    def test_only_settled_matching_delivery_can_open_draws(self):
        p = self._message()
        for case in (
            "recipient",
            "text",
            "actor",
            "price",
            "delayed",
            "unsettled",
            "order",
            "provenance",
        ):
            alt = deepcopy(p)
            r = alt["outcome"]
            msg, end = [e["payload"] for e in r["events"]]
            if case == "recipient":
                end["recipient_id"] = "player.other"
            elif case == "text":
                msg["text"] = "other"
            elif case == "actor":
                msg["sender_id"] = PEER
            elif case == "price":
                msg["cost_paid"]["compute"] = 0
            elif case == "delayed":
                msg["delayed"] = True
            elif case == "unsettled":
                r["settled"] = False
            elif case == "order":
                r["events"].reverse()
            else:
                r["provenance"]["player_id"] = PEER
            self.assertEqual(decide(alt)["memory"], p["memory"], case)
        a = decide(p)
        self.assertEqual(a["memory"]["restart"]["phase"], "waiting")
        p.pop("outcome")
        p["memory"] = a["memory"]
        o = p["observation"]
        o.update(sequence=203, cycle=33, unclaimed_lines=[])
        o["affordances"] = [
            dict(
                action="RECHARGE",
                verb="COMMIT",
                operation="RECHARGE",
                target_id=GEN,
                target_label="generator",
                available=True,
            )
        ]
        for case in ("generator", "receipt", "quote", "late", "scope"):
            alt = deepcopy(p)
            if case == "generator":
                alt["observation"]["location"]["entities"][0]["entity_id"] = "entity.other"
            elif case == "receipt":
                alt["memory"]["restart"]["receipts"] = []
            elif case == "quote":
                alt["observation"]["affordances"][0]["available"] = False
            elif case == "late":
                alt["observation"]["cycle"] = 39
            else:
                alt["world_id"] = "other"
            self.assertIsNone(decide(alt)["proposal"], case)
        for i in range(4):
            draw = decide(p)
            self.assertEqual(draw["proposal"], dict(command="RECHARGE", arguments={"entity_id": GEN}))
            p["memory"] = draw["memory"]
            o["sequence"] += 1
            o["budgets"]["energy"] += 4
            entity = o["location"]["entities"][0]
            entity["condition"] -= 2
            fields = dict(
                entity_id=GEN,
                actor_id=ACTOR,
                operation="RECHARGE",
                field="condition",
                energy_delta=4,
                to=entity["condition"],
                **{"from": entity["condition"] + 2},
            )
            r = result(draw, o, [("ENTITY_UPDATE", fields)])
            paid = decide(dict(p, outcome=r))
            self.assertIsNone(paid["proposal"])
            p["memory"] = paid["memory"]
            o["sequence"] += 1
            o["cycle"] += 3
        g = p["memory"]["restart"]
        self.assertEqual((g["phase"], g["draws"], g["balance"]["energy"]), ("deferred", 4, 70))

    def test_owner_must_pay_live_refined_terms_and_reconcile_surplus(self):
        p = local(True)
        o = p["observation"]
        o["affordances"].append(quote())
        for i in (1, 2):
            a = decide(p)
            p["memory"] = a["memory"]
            tool = o["equipment"]["TOOL_SLOT"]
            tool["condition"] -= 3
            o["sequence"] += 4
            o["budgets"].update(energy=76 - i, storage=15 - 3 * i, compute=50 - i)
            o["material_lots"] = [
                dict(origin_room_id=ROOM, grade="REFINED", material="SALVAGE_COMPOSITE", amount=3 * i)
            ]
            o["affordances"][-1] = quote(4, i == 2)
            p["outcome"] = result(
                a,
                o,
                [
                    (
                        "ENTITY_UPDATE",
                        dict(
                            entity_id="item.tool",
                            set=dict(condition=tool["condition"], equipped_slot="TOOL_SLOT"),
                        ),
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
                            from_id="source",
                            to_id=ACTOR,
                            amount=3,
                            grade="REFINED",
                        ),
                    ),
                    (
                        "ENTITY_UPDATE",
                        dict(entity_id="source", field="stock_amount", operation="HARVEST"),
                    ),
                ],
            )
        a = decide(p)
        self.assertEqual(
            a["proposal"], dict(command="BUILD", arguments=dict(operation="RESTORE", entity_id=GEN))
        )
        p["memory"] = a["memory"]
        o.update(sequence=210, unclaimed_lines=[], affordances=[])
        o["location"]["entities"][0]["condition"] = 50
        o["budgets"].update(energy=66, storage=13, compute=45)
        o["material_lots"][0]["amount"] = 2
        p["outcome"] = result(
            a,
            o,
            [
                (
                    "BUDGET_CONSUMED",
                    dict(player_id=ACTOR, reason="RESTORE", cost_paid=PRICE, **{"class": "generator"}),
                ),
                (
                    "ENTITY_UPDATE",
                    dict(
                        entity_id=GEN,
                        operation="RESTORE",
                        unset=["unclaimed"],
                        set=dict(unclaimed=False, condition=50, last_steward_cycle=32),
                    ),
                ),
            ],
        )
        for case in ("fee", "target", "residual", "condition"):
            alt = deepcopy(p)
            debit, restored = [e["payload"] for e in alt["outcome"]["events"]]
            if case == "fee":
                debit["cost_paid"]["storage"] = 5
            elif case == "target":
                restored["entity_id"] = "entity.other"
            elif case == "residual":
                alt["observation"]["material_lots"][0]["amount"] = 1
            else:
                restored["set"]["condition"] = 100
            self.assertEqual(decide(alt)["memory"], p["memory"], case)
        b = decide(p)
        self.assertEqual(b["memory"]["restart"]["loaded"], 2)
        p.pop("outcome")
        p["memory"] = b["memory"]
        o["material_lots"][0]["amount"] = 1
        o["budgets"].update(energy=68, storage=14)
        o["sequence"] += 2
        self.assertEqual(decide(p)["memory"], b["memory"])
        p["fuel_outcome"] = result(
            dict(request_id="wait.1"),
            o,
            [
                ("WAIT", dict(player_id=ACTOR, cycles=1)),
                (
                    "BUDGET_CONSUMED",
                    dict(player_id=ACTOR, reason="WAIT_FUEL", cost_paid=dict(storage=1), energy_gained=2),
                ),
            ],
        )
        self.assertEqual(decide(p)["memory"]["restart"]["loaded"], 1)
