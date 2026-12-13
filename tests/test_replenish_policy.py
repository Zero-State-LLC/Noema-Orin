"""A local shortage signal should never authorize repeated harvesting."""
import importlib.util
import unittest
from copy import deepcopy
from unittest.mock import patch

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_orin import replenish_policy as policy
from noema_orin.keeper import balance

if __package__:
    from .test_grid_policy import packet, ROOM, ACTOR, result as from_result
else:
    from test_grid_policy import packet, ROOM, ACTOR, result as from_result


def signal():
    p = packet(0, 79)
    o, m = p["observation"], p["memory"]
    m.update(
        active=dict(node="entity.plant", annex=m["annex"], origin=ROOM,
                    scope=["w", "g", ACTOR, "steward"], built_cycle=1),
        yard=dict(role="builder", phase="complete", home=ROOM, balance=balance(o), scope=m["scope"],
                  tool="item.tool", condition=91, project="project.entry.yard"),
    )
    o["location"].update(
        entities=[dict(entity_id=t, stock_resource="materials", stock_amount=n, harvestable=True)
                  for t, n in (("entity.salvage-cache", 26), ("entity.production-node-ewm", 9))],
        exits=[dict(direction="up", two_way=True, to_room_id=m["annex"], to_room_name="Workshop Annex")],
    )
    o["affordances"] = [
        dict(action="HARVEST", operation="HARVEST", verb="COMMIT", target_id="entity.production-node-ewm",
             available=True, requires=dict(energy=1, compute=1)),
        dict(action="MOVE", verb="MOVE", target_id="up", available=True, requires=dict(energy=2)),
    ]
    with patch.object(policy.yard, "decide", return_value=dict(reason="yard_complete", memory=m)):
        first = policy.decide(p)
    assert not first["proposal"]
    p["memory"] = first["memory"]
    o.update(cycle=7, sequence=47)
    o["location"]["entities"][0]["stock_amount"] = 22.3473
    return p


class Replenish(unittest.TestCase):
    def test_exhausted_allowance_after_recovered_watch(self):
        p = signal()
        p["memory"]["replenish"]["signals"] = [{"cycle": i} for i in range(policy.LIMIT)]
        response = policy.decide(p)
        self.assertIsNone(response["proposal"])
        self.assertEqual(response["reason"], "replenish_complete")

    def test_trigger_and_missing_receipt(self):
        p = signal()
        chosen = policy.decide(p)
        self.assertEqual(chosen["proposal"], dict(command="COMMIT", arguments=dict(
            operation="HARVEST", entity_id="entity.production-node-ewm", amount=1)))
        self.assertEqual(policy.decide(p), chosen)
        p["memory"] = chosen["memory"]
        self.assertEqual(policy.decide(p)["reason"], "pending")
        p["outcome"] = dict(ok=False, settled=False, events=[], request_id=chosen["request_id"],
                            provenance=dict(player_id=ACTOR))
        held = policy.decide(p)
        self.assertIsNone(held["proposal"])
        self.assertFalse(held["memory"]["replenish"].get("pending"))

    def test_no_spending_on_ambiguous_or_stale_drop(self):
        for case in ("small", "unchanged", "source", "gap", "guest", "ambiguous", "shared", "exit"):
            p = signal()
            o = p["observation"]
            entities = o["location"]["entities"]
            if case == "small":
                entities[0]["stock_amount"] = 23
            elif case == "unchanged":
                entities[0]["stock_amount"] = 26
            elif case == "source":
                entities[1]["stock_amount"] = 7
            elif case == "gap":
                o["cycle"] += 1
            elif case == "guest":
                o["player_id"] = "player.Guest"
            elif case == "ambiguous":
                o["affordances"].append(deepcopy(o["affordances"][0]))
            elif case == "shared":
                o["affordances"][0]["acting_for"] = "org.one"
            else:
                o["location"]["exits"][0]["two_way"] = False
            self.assertIsNone(policy.decide(p)["proposal"], case)

    def test_receipt_gated_round_trip_and_matching_restoration_only(self):
        p = signal()
        o = p["observation"]
        first = policy.decide(p)
        p["memory"] = first["memory"]
        o["sequence"] += 4
        o["budgets"].update(energy=78, storage=12, compute=49)
        o["material_lots"] = [dict(material="SALVAGE_COMPOSITE", grade="REFINED",
                                   origin_room_id=ROOM, amount=3)]
        o["equipment"]["TOOL_SLOT"]["condition"] = 88
        o["location"]["entities"][1]["stock_amount"] = 6
        p["outcome"] = from_result(first, o, [
            ("ENTITY_UPDATE", dict(entity_id="item.tool", set=dict(condition=88, equipped_slot="TOOL_SLOT"))),
            ("BUDGET_CONSUMED", dict(player_id=ACTOR, reason="HARVEST", cost_paid=dict(energy=1, compute=1))),
            ("RESOURCE_TRANSFER", dict(kind="harvest", resource="materials", amount=3, to_id=ACTOR,
                                       from_id=policy.SOURCE, grade="REFINED")),
            ("ENTITY_UPDATE", dict(entity_id=policy.SOURCE, field="stock_amount", operation="HARVEST")),
        ])
        for case in ("settlement", "actor", "grade", "amount", "target"):
            q = deepcopy(p)
            receipt = q["outcome"]
            if case == "settlement":
                receipt["settled"] = False
            elif case == "actor":
                receipt["provenance"]["player_id"] = "player.other"
            elif case == "grade":
                receipt["events"][2]["payload"]["grade"] = "SOUND"
            elif case == "amount":
                receipt["events"][2]["payload"]["amount"] = 2
            else:
                receipt["events"][2]["payload"]["from_id"] = policy.CACHE
            self.assertEqual(policy.decide(q)["reason"], "invalid_input")
        up = policy.decide(p)
        self.assertEqual(up["proposal"]["arguments"], dict(direction="up"))
        p["memory"] = up["memory"]
        dest = p["memory"]["annex"]
        o["sequence"] += 1
        o["budgets"]["energy"] -= 2
        o["location"] = dict(room_id=dest, name="Workshop Annex",
                             entities=[dict(entity_type="INFRASTRUCTURE", label="production-node",
                                            entity_id="entity.plant", condition=25)],
                             exits=[dict(direction="down", two_way=True, to_room_id=ROOM)])
        o["affordances"] = [
            dict(action="MOVE", verb="MOVE", target_id="down", available=True, requires=dict(energy=2)),
            dict(action="BUILD", verb="BUILD", operation="RESTORE", target_id="entity.plant",
                 available=True, requires=dict(policy.RESTORE)),
        ]
        p["outcome"] = from_result(up, o, [
            ("MOVE", dict(player_id=ACTOR, direction="up", to=dest, cost_paid=dict(energy=2), **{"from": ROOM}))
        ])
        for case in ("price", "target", "duplicate", "masked"):
            q = deepcopy(p)
            offers = q["observation"]["affordances"]
            if case == "price":
                offers[-1]["requires"]["storage"] += 1
            elif case == "target":
                offers[-1]["target_id"] = "entity.other"
            elif case == "duplicate":
                offers.append(deepcopy(offers[-1]))
            else:
                offers.pop()
            self.assertEqual(policy.decide(q)["proposal"]["arguments"], dict(direction="down"))
        restore = policy.decide(p)
        self.assertEqual(restore["proposal"], dict(command="BUILD", arguments=dict(
            operation="RESTORE", entity_id="entity.plant")))
        p["memory"] = restore["memory"]
        o["budgets"].update(energy=69, storage=14, compute=46)
        o["material_lots"][0]["amount"] = 1
        o["sequence"] += 2
        o["location"]["entities"][0]["repairable"] = True
        o["affordances"][-1].update(action="REPAIR", operation="REPAIR", verb="COMMIT",
                                     requires=dict(policy.REPAIR))
        p["outcome"] = from_result(restore, o, [
            ("BUDGET_CONSUMED", dict(player_id=ACTOR, reason="RESTORE", cost_paid=policy.RESTORE,
                                     **{"class": "production_node"})),
            ("ENTITY_UPDATE", dict(entity_id="entity.plant", operation="RESTORE", unset=["unclaimed"],
                                   set=dict(unclaimed=False, condition=25, last_steward_cycle=7))),
        ])
        altered = deepcopy(p)
        altered["outcome"]["events"][1]["payload"]["entity_id"] = "entity.other"
        self.assertEqual(policy.decide(altered)["reason"], "invalid_input")
        for health in (25, 40):
            repair = policy.decide(p)
            self.assertEqual(repair["proposal"]["arguments"], dict(operation="REPAIR", entity_id="entity.plant"))
            p["memory"] = repair["memory"]
            o["budgets"]["energy"] -= 3
            o["budgets"]["compute"] -= 2
            o["sequence"] += 2
            o["location"]["entities"][0]["condition"] = health + 15
            p["outcome"] = from_result(repair, o, [
                ("BUDGET_CONSUMED", dict(player_id=ACTOR, reason="REPAIR", cost_paid=policy.REPAIR)),
                ("ENTITY_UPDATE", dict(entity_id="entity.plant", operation="REPAIR", actor_id=ACTOR,
                                       field="condition", to=health+15, **{"from": health})),
            ])
        self.assertEqual(policy.decide(p)["proposal"]["arguments"], dict(direction="down"))
