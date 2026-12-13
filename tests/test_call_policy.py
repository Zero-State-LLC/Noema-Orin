"""The opt-in generator call gets no additional authority from a Guest message."""
from copy import deepcopy
import importlib.util
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_restart_policy import local, quote, GEN, PEER, TRADE, ROOM
else:
    from test_restart_policy import local, quote, GEN, PEER, TRADE, ROOM

from noema_orin import call_policy, mutual_policy as mutual
from noema_orin.keeper import balance


def request():
    p = local(True)
    o, m = p["observation"], p["memory"]
    actor = "player.Atlas"
    m["scope"][2] = o["player_id"] = actor
    o["messages"] = [dict(message_id="msg.199.1234abcd", delivered_cycle=32, sender_id="player.Guest",
                          text="Request generator service for "+GEN)]
    o["location"]["entities"][0]["condition"] = 49
    o["location"]["entities"][1]["entity_id"] = o["affordances"][0]["target_id"] = "entity.salvage-cache"
    o["affordances"].append(quote())
    office = dict(office_id="office.works", display_name="Works", status="OCCUPIED",
                  authority_profile=mutual.coop.PROFILE, holder_player_id=actor)
    o["organizations"] = [dict(**mutual.TERMS, status="ACTIVE", org_id="org.mutual", my_role="member",
                               offices=[office], creator_id=PEER, members=[dict(agent_id=PEER, role="founder"),
                               dict(agent_id=actor, role="member")])]
    m["restart"] = dict(scope=m["scope"], side="seller", peer=PEER, phase="complete", room=ROOM,
                        generator=GEN, trade_id=TRADE)
    m["yard"] = dict(phase="complete", role="architect", scope=m["scope"], tool="item.tool", condition=91)
    m["mutual"] = dict(scope=m["scope"][:3]+["steward"], origin=ROOM, phase="supplied", sequence=200,
                       cycle=32, loaded=0, trade_id=TRADE, org="org.mutual", office="office.works",
                       transfer="supply.1", balance=balance(o), receipts=[
                           dict(op=op, cost=mutual.coop.PRICE[op], sequence=120+i, cycle=28, units=3)
                           for i, op in enumerate(["MESSAGE", "HARVEST", "SUPPLY"])])
    return p


class CallTests(unittest.TestCase):
    def test_personal_pull_and_restart(self):
        p = request()
        before = deepcopy(p)
        first = call_policy.decide(p)
        self.assertEqual(first["proposal"], dict(command="COMMIT", arguments=dict(
                         operation="HARVEST", entity_id="entity.salvage-cache", amount=1)))
        self.assertEqual(p, before)
        self.assertEqual(first["memory"]["restart"], p["memory"]["restart"])
        self.assertEqual(call_policy.decide(dict(p, memory=first["memory"]))["reason"], "pending")

    def test_untrusted_request_or_lost_authority_never_spends(self):
        for change in ("sender", "target", "expired", "early", "duplicate", "recipient", "foreign",
                       "office", "supply", "owner", "source", "treasury", "ambiguous", "scar", "missing_tool"):
            p = request()
            m, o = p["memory"], p["observation"]
            msg = o["messages"][0]
            if change == "sender":
                msg["sender_id"] = "player.other"
            elif change == "target":
                msg["text"] += " now"
            elif change == "expired":
                msg["delivered_cycle"] -= 5
            elif change == "early":
                msg["message_id"] = "msg.110.abcdef12"
            elif change == "duplicate":
                o["messages"] *= 2
            elif change == "recipient":
                msg["recipient_id"] = "player.other"
            elif change == "foreign":
                p["world_id"] = "test.other"
            elif change == "office":
                o["organizations"][0]["offices"][0]["holder_player_id"] = PEER
            elif change == "supply":
                m["mutual"]["receipts"][-1]["units"] = 0
            elif change == "owner":
                m["grid"]["builder"] = False
            elif change == "source":
                o["location"]["entities"][1]["entity_id"] = o["affordances"][0]["target_id"] = "entity.foreign"
            elif change == "treasury":
                o["affordances"][0]["acting_for"] = "org.mutual"
            elif change == "ambiguous":
                o["affordances"].append(quote())
            elif change == "scar":
                o["location"]["entities"][0]["scar"] = True
            elif change == "missing_tool":
                o["equipment"].clear()
            self.assertIsNone(call_policy.decide(p)["proposal"], change)

    def test_charged_personal_receipts_drive_one_call_without_a_draw(self):
        p = request()
        before = deepcopy(p["memory"])
        for step, op in enumerate(["HARVEST", "HARVEST", "RESTORE", "REPAIR", "REPAIR"]):
            action = call_policy.decide(p)
            self.assertEqual(action["proposal"]["arguments"]["operation"], op)
            self.assertNotIn("acting_for", action["proposal"]["arguments"])
            p = settle(p, action, step)
        done = call_policy.decide(p)
        self.assertEqual(done["reason"], "call_complete")
        self.assertEqual(done["memory"]["call"]["loaded"], 0)
        self.assertEqual(done["memory"]["call"]["spent"], 16)
        self.assertEqual(done["memory"]["call"]["receipts"][-1]["condition"], 79)
        for key in ["mutual", "yard", "restart", "grid", "history"]:
            self.assertEqual(done["memory"][key], before[key])
        p.update(memory=done["memory"], outcome=None)
        self.assertEqual(call_policy.decide(p), done)

    def test_guest_draw_between_paid_updates_uses_fresh_condition(self):
        for draw_after in (2, 3):
            p = request()
            for step in range(5):
                action = call_policy.decide(p)
                self.assertNotEqual(action["proposal"]["command"], "RECHARGE")
                p = settle(p, action, step)
                if step == draw_after:
                    # Guest action changes the new observation, never the prior receipt.
                    p["observation"]["sequence"] += 1
                    p["observation"]["location"]["entities"][0]["condition"] -= 2
            done = call_policy.decide(p)
            self.assertEqual(done["reason"], "call_complete")
            self.assertEqual(done["memory"]["call"]["receipts"][-1]["condition"], 77)

    def test_one_repair_then_no_second_offer_reconciles_remaining_wait_fuel(self):
        p = request()
        for step in range(4):
            p = settle(p, call_policy.decide(p), step)
        o = p["observation"]
        o["affordances"] = []
        done = call_policy.decide(p)
        self.assertEqual(done["reason"], "call_complete")
        o["sequence"] += 2
        o["budgets"].update(energy=o["budgets"]["energy"]+2, storage=15)
        o["material_lots"] = []
        fuel = dict(ok=True, settled=True, request_id="wait.1", observation=deepcopy(o),
                    provenance=dict(player_id=o["player_id"]), events=[
            dict(sequence=o["sequence"]-1, event_type="WAIT", payload=dict(player_id=o["player_id"], cycles=1)),
            dict(sequence=o["sequence"], event_type="BUDGET_CONSUMED", payload=dict(
                player_id=o["player_id"], reason="WAIT_FUEL", cost_paid=dict(storage=1), energy_gained=2))])
        p.update(memory=done["memory"], outcome=None, fuel_outcome=fuel)
        resumed = call_policy.decide(p)
        self.assertEqual(resumed["reason"], "call_complete")
        self.assertEqual(resumed["memory"]["call"]["loaded"], 0)

    def test_interrupted_or_unsettled_harvest_cannot_fund_a_restore(self):
        p = request()
        first = call_policy.decide(p)
        paid = settle(p, first, 0)
        for field, value in (("settled", False), ("request_id", "stale"), ("provenance", {"player_id": PEER})):
            bad = dict(paid, outcome=dict(paid["outcome"], **{field: value}))
            next_step = call_policy.decide(bad)
            self.assertIsNone(next_step["proposal"])
            self.assertEqual(next_step["memory"], first["memory"])
        paid["observation"]["affordances"][-1]["requires"]["storage"] = 5
        self.assertEqual(call_policy.decide(paid)["reason"], "call_deferred")

    def test_evidence_cannot_be_replaced_with_unearned_stages(self):
        p = request()
        first = call_policy.decide(p)
        paid = settle(p, first, 0)
        paid["memory"]["call"]["receipts"] = [dict(op="HARVEST")] * 2
        del paid["memory"]["call"]["pending"]
        paid["outcome"] = None
        paid["observation"] = p["observation"]
        self.assertIsNone(call_policy.decide(paid)["proposal"])


def settle(packet, action, step):
    p = deepcopy(packet)
    o, actor = p["observation"], "player.Atlas"
    node, source = o["location"]["entities"]
    op = action["proposal"]["arguments"]["operation"]
    def event(event_type, **payload):
        o["sequence"] += 1
        return dict(event_type=event_type, sequence=o["sequence"], payload=payload)
    if op == "HARVEST":
        slot = o["equipment"]["TOOL_SLOT"]
        slot["condition"] -= 3
        source["stock_amount"] -= 3
        cost = dict(energy=1, compute=1)
        events = [event("ENTITY_UPDATE", entity_id=slot["item_id"],
                        set=dict(condition=slot["condition"], equipped_slot="TOOL_SLOT")),
                  event("BUDGET_CONSUMED", player_id=actor, reason=op, cost_paid=cost),
                  event("RESOURCE_TRANSFER", kind="harvest", resource="materials", amount=3,
                        grade="REFINED", from_id=source["entity_id"], to_id=actor),
                  event("ENTITY_UPDATE", entity_id=source["entity_id"], field="stock_amount",
                        operation=op, to=source["stock_amount"])]
        o["affordances"][-1] = quote(4, ready=step == 1)
    else:
        if op == "RESTORE":
            node["repairable"] = True
            o["unclaimed_lines"] = []
            o["affordances"] = [dict(action="REPAIR", verb="COMMIT", operation="REPAIR",
                                     target_id=GEN, target_label="generator", available=True,
                                     requires=dict(energy=3, compute=2, storage=1))]
            cost = dict(energy=8, compute=3, storage=4, influence=0)
            change = dict(unset=["unclaimed"], set=dict(unclaimed=False, condition=49,
                                                        last_steward_cycle=o["cycle"]))
        else:
            cost = dict(energy=3, compute=2, storage=1)
            old = node["condition"]
            node["condition"] += 15
            change = dict(field="condition", actor_id=actor, to=node["condition"], **{"from": old})
        events = [event("BUDGET_CONSUMED", player_id=actor, reason=op, cost_paid=cost,
                        **{"class": "generator"}),
                  event("ENTITY_UPDATE", entity_id=GEN, operation=op, **change)]
    loaded = [3, 6, 2, 1, 0][step]
    o["material_lots"] = ([dict(material="SALVAGE_COMPOSITE", origin_room_id=ROOM, amount=loaded,
                                grade="REFINED")] if loaded else [])
    b = o["budgets"]
    b.update(energy=b["energy"]-cost["energy"], compute=b["compute"]-cost["compute"], storage=15-loaded)
    p["memory"] = deepcopy(action["memory"])
    p["outcome"] = dict(request_id=action["request_id"], provenance=dict(player_id=actor),
                        ok=True, settled=True, events=events, observation=deepcopy(o))
    return p
