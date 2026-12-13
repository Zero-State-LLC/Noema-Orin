"""Maintenance service must be earned and settlement must be personal."""
import importlib.util
import unittest
from copy import deepcopy

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_cooperative_policy import packet, PEERS, ORG, WORKS, PROFILE
else:
    from test_cooperative_policy import packet, PEERS, ORG, WORKS, PROFILE

from noema_orin import mutual_policy as mutual
from noema_orin.keeper import balance


def resident(role):
    p = packet(role)
    o = p["observation"]
    o.update(cycle=50, sequence=170)
    m = dict(version=1, scope=["w", "g", o["player_id"], "resident"], cycle=50, sequence=170,
             origin="room.start", annex="room.start.annex")
    g = dict(scope=m["scope"], phase="complete", room=m["origin"], trade_id="trade.1")
    m["restart"] = g
    if role == "founder":
        g.update(peer=PEERS["steward"], side="buyer")
        m["exchange"] = dict(g, phase="bought", observed_delivery=14, fuel_units=3,
                             receipts=[dict(op="propose", sequence=10, trade_id="trade.1")])
        signals = [dict(cycle=k, recovered=k+5, sequence=3*k) for k in (20, 30, 45)]
        rows = []
        for s in signals:
            for offset, (op, cost) in enumerate([("HARVEST", dict(energy=1, compute=1)),
                                               ("MOVE", dict(energy=2)), ("RESTORE", dict(mutual.RESTORE)),
                                               ("REPAIR", dict(energy=3, compute=2)), ("MOVE", dict(energy=2))]):
                rows.append(dict(op=op, cycle=s["cycle"], sequence=s["sequence"]+offset+1, cost=cost))
        m.update(active=dict(node="entity.plant"), replenish=dict(
            phase="complete", scope=m["scope"], signals=signals, receipts=rows, spent=45, fuel_energy=6,
            fuel_units=3, initial=79, balance=balance(o), loaded=0, harvests=3, node="entity.plant"))
    else:
        o["budgets"]["energy"] = 78
        g.update(peer=PEERS["founder"], side="seller")
        m["exchange"] = dict(g, phase="sold", receipts=[dict(op="accept", sequence=14, trade_id="trade.1")])
        m["yard"] = dict(phase="complete", role="architect", balance=balance(o))
    return dict(p, role="resident", memory=m)


class Mutual(unittest.TestCase):
    def test_formation_requires_three_real_recoveries_and_funded_terms(self):
        p = resident("founder")
        a = mutual._begin(p)
        self.assertEqual(a["proposal"]["arguments"], dict(operation="ORG_CREATE", name=mutual.NAME,
                                                           charter=mutual.CHARTER))
        for case in ("price", "influence", "funds", "burden", "missing", "duplicate"):
            q = deepcopy(p)
            o, j = q["observation"], q["memory"]["replenish"]
            if case == "price":
                o["affordances"][-1]["requires"]["influence"] = 1
            elif case == "influence":
                o["budgets"]["influence"] = 6
            elif case == "funds":
                o["budgets"]["energy"] = 70
            elif case == "burden":
                j["receipts"].pop()
            elif case == "missing":
                del j["signals"][-1]["recovered"]
            else:
                o["affordances"].append(deepcopy(o["affordances"][-1]))
            self.assertIsNone(mutual.decide(q)["proposal"], case)

    def test_invite_only_from_known_trade_peer_then_await_office(self):
        p = resident("steward")
        o = p["observation"]
        o["organizations"] = [dict(org_id=ORG, **mutual.TERMS, created_cycle=50, status="ACTIVE",
                                   my_role=None, offices=[], members=[])]
        o["affordances"].append(dict(action="MESSAGE", verb="MESSAGE", target_id=PEERS["founder"],
                                     available=True, requires=dict(compute=1)))
        o["messages"] = [dict(sender_id=PEERS["founder"], message_id="msg.168.abc", delivered_cycle=50,
                              text="Please serve Works for "+ORG)]
        for case in ("unknown", "title", "stale", "office", "duplicate", "creator", "role"):
            q = deepcopy(p)
            view = q["observation"]
            org, msg = view["organizations"][0], view["messages"][0]
            if case == "unknown":
                msg["sender_id"] = PEERS["receiver"]
            elif case == "title":
                org["charter"] += " and more"
            elif case == "stale":
                msg["delivered_cycle"] = 49
            elif case == "office":
                org["offices"].append(dict(office_id="other"))
            elif case == "duplicate":
                view["messages"] *= 2
            elif case == "creator":
                org["creator_id"] = "player.other"
            else:
                org["my_role"] = "member"
            self.assertIsNone(mutual._begin(q)["proposal"], case)
        acceptance = mutual._begin(p)
        self.assertEqual(acceptance["proposal"], dict(command="MESSAGE", arguments=dict(
            recipient_id=PEERS["founder"], text="I accept Works for "+ORG)))
        p["memory"] = acceptance["memory"]
        self.assertEqual(mutual.decide(p)["reason"], "pending")
        o["budgets"]["compute"] -= 1
        o["sequence"] += 2
        payload = dict(message_id="msg.171.abc", sender_id=PEERS["steward"], cost_paid=dict(compute=1),
                       **acceptance["proposal"]["arguments"])
        p["outcome"] = dict(request_id=acceptance["request_id"], ok=True, settled=True,
                            provenance=dict(player_id=PEERS["steward"]), observation=deepcopy(o),
                            events=[dict(sequence=171, event_type="MESSAGE", payload=payload),
                                    dict(sequence=172, event_type="MESSAGE_DELIVERED", payload=dict(
                                        message_id=payload["message_id"], recipient_id=PEERS["founder"]))])
        accepted = mutual.decide(p)
        self.assertIsNone(accepted["proposal"])
        self.assertEqual(accepted["memory"]["mutual"]["phase"], "accepted")
        p["memory"] = accepted["memory"]
        del p["outcome"]
        o.update(sequence=200, cycle=56)
        self.assertEqual(mutual.decide(p)["reason"], "mutual_expired")

    def test_only_an_occupied_office_can_move_three_units_and_only_once(self):
        p = resident("steward")
        o, m = p["observation"], p["memory"]
        org = packet("steward", "accepted")["observation"]["organizations"][0]
        org.update(**mutual.TERMS, created_cycle=50)
        o["organizations"] = [org]
        m["mutual"] = dict(scope=m["scope"][:3]+["steward"], origin=m["origin"], org=ORG,
                           sequence=170, cycle=50, started=50, phase="accepted", trade_id="trade.1",
                           balance=balance(o), initial=balance(o), loaded=0,
                           receipts=[dict(op="MESSAGE", sequence=168, cycle=50, message_id="msg.167.aa")])
        grant = dict(acting_for=ORG, office_id=WORKS)
        o["location"]["entities"] = [dict(entity_id=mutual.SOURCE, stock_amount=9,
                                          stock_resource="materials", harvestable=True)]
        o["affordances"] = [dict(action="HARVEST", verb="COMMIT", operation="HARVEST", target_id=mutual.SOURCE,
                                 requires=dict(energy=2, compute=1), available=True, **grant)]
        for case in ("personal", "missing", "vacant", "funded", "authority", "low", "wrong"):
            q = deepcopy(p)
            view = q["observation"]
            current = view["organizations"][0]
            if case == "personal":
                del view["affordances"][0]["office_id"]
            elif case == "missing":
                current["offices"] = []
            elif case == "vacant":
                current["offices"][0]["status"] = "VACANT"
            elif case == "funded":
                current["treasury"]["storage"] = 1
            elif case == "authority":
                current["offices"][0]["authority_profile"] = "PUBLISH_NOTICE"
            elif case == "low":
                view["location"]["entities"][0]["stock_amount"] = 2
            else:
                current["offices"][0]["holder_player_id"] = "player.other"
            self.assertIsNone(mutual.decide(q)["proposal"], case)
        pull = mutual.decide(p)
        self.assertEqual(pull["proposal"]["arguments"], dict(operation="HARVEST",
                         entity_id=mutual.SOURCE, amount=3, **grant))
        p["memory"] = pull["memory"]
        org["treasury"]["storage"] = 3
        o["location"]["entities"][0]["stock_amount"] = 6
        o.update(sequence=173)
        o["budgets"].update(energy=76, compute=39)
        o["affordances"] = [dict(action="SUPPLY", verb="COMMIT", operation="SUPPLY",
                                 target_id=PEERS["founder"], player_id=PEERS["founder"],
                                 resource="storage", available=True, requires=dict(compute=1), **grant)]
        p["outcome"] = dict(request_id=pull["request_id"], ok=True, settled=True, observation=deepcopy(o),
                            provenance=dict(player_id=PEERS["steward"]), events=[
            dict(event_type="BUDGET_CONSUMED", sequence=171, payload=dict(
                player_id=PEERS["steward"], reason="HARVEST", cost_paid=dict(energy=2, compute=1))),
            dict(event_type="RESOURCE_TRANSFER", sequence=172, payload=dict(
                from_id=mutual.SOURCE, to_id=ORG, kind="harvest", resource="storage", amount=3)),
            dict(event_type="ENTITY_UPDATE", sequence=173, payload=dict(
                operation="HARVEST", entity_id=mutual.SOURCE, field="stock_amount", to=6)),
        ])
        for case in ("refused", "under", "vault", "stock"):
            q = deepcopy(p)
            r = q["outcome"]
            if case == "refused":
                r["settled"] = False
            elif case == "under":
                r["events"][1]["payload"]["amount"] = 1
            elif case == "vault":
                r["observation"]["organizations"][0]["treasury"]["storage"] = 1
            else:
                r["events"][2]["payload"]["to"] = 8
            self.assertEqual(mutual.decide(q)["reason"], "invalid_input", case)
        serve = mutual.decide(p)
        self.assertEqual(serve["proposal"]["arguments"], dict(operation="SUPPLY", amount=3, resource="storage",
                                                              player_id=PEERS["founder"], **grant))
        p["memory"] = serve["memory"]
        o["budgets"]["compute"] -= 1
        o["sequence"] += 2
        org["treasury"]["storage"] = 0
        p["outcome"] = dict(request_id=serve["request_id"], ok=True, settled=True, observation=deepcopy(o),
                            provenance=dict(player_id=PEERS["steward"]), events=[
            dict(event_type="BUDGET_CONSUMED", sequence=174, payload=dict(
                player_id=PEERS["steward"], reason="SUPPLY", cost_paid=dict(compute=1))),
            dict(event_type="RESOURCE_TRANSFER", sequence=175, payload=dict(
                transfer_id="supply."+serve["request_id"], from_id=ORG,
                to_id=PEERS["founder"], resource="storage", amount=3))])
        short = deepcopy(p)
        short["outcome"]["events"][1]["payload"]["amount"] = 1
        self.assertEqual(mutual.decide(short)["reason"], "invalid_input")
        done = mutual.decide(p)
        self.assertEqual(done["reason"], "mutual_supplied")
        self.assertIsNone(done["proposal"])
        p["memory"] = done["memory"]
        self.assertEqual(mutual.decide(p)["reason"], "unmatched_result")

    def test_founder_rejects_consent_predating_personal_invitation(self):
        p = resident("founder")
        o, m = p["observation"], p["memory"]
        org = packet("founder", "invited")["observation"]["organizations"][0]
        org.update(**mutual.TERMS, created_cycle=50)
        o["organizations"] = [org]
        o["affordances"].append(dict(action="ORG_INVITE", verb="COMMIT", operation="ORG_MEMBER_ADD",
                                     org_id=ORG, target_id=ORG, role="member", agent_id=PEERS["steward"],
                                     available=True, requires=dict(influence=1, compute=2)))
        o["sequence"] = 174
        m["mutual"] = dict(scope=m["scope"][:3]+["founder"], origin=m["origin"], org=ORG,
                           sequence=170, cycle=50, started=50, phase="invited", trade_id="trade.1",
                           balance=balance(o), initial=balance(o), loaded=0,
                           receipts=[dict(op="ORG_CREATE", sequence=168, cycle=50),
                                     dict(op="MESSAGE", sequence=170, cycle=50, message_id="msg.169.aa")])
        for sender, sequence in (("steward", 166), ("receiver", 171), ("steward", 175)):
            o["messages"] = [dict(message_id=f"msg.{sequence}.ab", sender_id=PEERS[sender], delivered_cycle=50,
                                  text="I accept Works for "+ORG)]
            self.assertIsNone(mutual.decide(p)["proposal"])
        o["messages"][0]["message_id"] = "msg.171.ab"
        self.assertEqual(mutual.decide(p)["proposal"]["arguments"]["operation"], "ORG_MEMBER_ADD")

    def test_delivery_alone_never_credits_fuel(self):
        p = resident("founder")
        o, m = p["observation"], p["memory"]
        org = packet("steward", "accepted")["observation"]["organizations"][0]
        org.update(**mutual.TERMS, created_cycle=50, my_role="founder")
        del org["treasury"]
        o["organizations"] = [org]
        m["mutual"] = dict(scope=m["scope"][:3]+["founder"], origin=m["origin"], org=ORG, office=WORKS,
                           sequence=170, cycle=50, started=50, phase="assigned", trade_id="trade.1",
                           balance=balance(o), initial=balance(o), loaded=0,
                           receipts=[dict(op="ORG_OFFICE_ASSIGN", sequence=170, cycle=50)])
        o["budgets"]["storage"] -= 3
        o["sequence"] = 175
        o["material_lots"] = [dict(material="SALVAGE_COMPOSITE", grade="SOUND",
                                   origin_room_id=m["origin"], amount=3)]
        credited = mutual.decide(p)
        self.assertEqual(credited["reason"], "mutual_fuel")
        self.assertNotIn("transfer", credited["memory"]["mutual"])
        self.assertNotIn("fuel_energy", credited["memory"]["mutual"])
        p["memory"] = credited["memory"]
        for i in range(3):
            o["sequence"] += 2
            o["budgets"]["energy"] += 2
            o["budgets"]["storage"] += 1
            o["material_lots"][0]["amount"] -= 1
            if not o["material_lots"][0]["amount"]:
                o["material_lots"] = []
            p["fuel_outcome"] = dict(ok=True, settled=True, observation=deepcopy(o),
                                     request_id=f"fuel.{i}", provenance=dict(player_id=PEERS["founder"]), events=[
                dict(event_type="WAIT", sequence=o["sequence"]-1, payload=dict(player_id=PEERS["founder"], cycles=1)),
                dict(event_type="BUDGET_CONSUMED", sequence=o["sequence"], payload=dict(
                    player_id=PEERS["founder"], cost_paid=dict(storage=1), reason="WAIT_FUEL", energy_gained=2))])
            changed = deepcopy(p)
            changed["fuel_outcome"]["events"][-1]["payload"]["energy_gained"] = 4
            self.assertEqual(mutual.decide(changed)["reason"], "invalid_input")
            receipt = mutual.decide(p)
            p["memory"] = receipt["memory"]
            self.assertEqual(p["memory"]["mutual"]["fuel_energy"], (i+1)*2)
        self.assertEqual(receipt["reason"], "mutual_complete")
        self.assertEqual(p["memory"]["mutual"]["balance"], balance(o))


class FormationWindow(unittest.TestCase):
    def missing(self):
        packet = resident("founder")
        self.offer = packet["observation"]["affordances"].pop()
        waiting = mutual._begin(packet)
        self.assertEqual(waiting["reason"], "mutual_await_offer")
        self.assertIsNone(waiting["proposal"])
        packet["memory"] = waiting["memory"]
        return packet

    def test_only_next_two_cycles_and_only_one_request(self):
        for delay in (1, 2):
            p = self.missing()
            o = p["observation"]
            o["affordances"].append(self.offer)
            o["sequence"] += 1
            same_cycle = mutual.decide(p)
            self.assertIsNone(same_cycle["proposal"])
            p["memory"] = same_cycle["memory"]
            o.update(cycle=50+delay, sequence=180)
            a = mutual.decide(p)
            self.assertEqual(a["proposal"]["arguments"], dict(operation="ORG_CREATE", **mutual.TERMS))
            self.assertEqual(mutual.decide(p), a)
            p["memory"] = a["memory"]
            self.assertEqual(mutual.decide(p)["reason"], "pending")
            p["outcome"] = dict(request_id=a["request_id"], ok=False, settled=False, events=[],
                                provenance=dict(player_id=PEERS["founder"]))
            refused = mutual.decide(p)
            self.assertEqual(refused["reason"], "mutual_rejected")
            p["memory"] = refused["memory"]
            del p["outcome"]
            o.update(cycle=53, sequence=190)
            self.assertEqual(mutual.decide(p)["reason"], "mutual_rejected")

    def test_missing_offer_never_moves_deadline(self):
        p = self.missing()
        for delay in (1, 2, 3, 4):
            o = p["observation"]
            o.update(cycle=50+delay, sequence=170+delay)
            if delay == 3:
                o["affordances"].append(self.offer)
            a = mutual.decide(p)
            self.assertEqual(a["reason"], "mutual_await_offer" if delay < 3 else "mutual_expired")
            self.assertIsNone(a["proposal"])
            self.assertEqual(a["memory"]["mutual"]["recovered"], 50)
            p["memory"] = a["memory"]
        stale = resident("founder")
        stale["observation"]["cycle"] += 1
        self.assertIsNone(mutual._begin(stale)["proposal"])

    def test_revalidate_history_terms_and_context(self):
        for case in ("proof", "anchor", "stale", "peer", "cargo", "funds", "terms", "duplicate",
                     "acting_for", "privilege", "formed", "trading", "absence", "offer"):
            p = self.missing()
            o, m = p["observation"], p["memory"]
            o.update(cycle=51, sequence=177)
            o["affordances"].append(self.offer)
            if case == "proof":
                m["replenish"]["receipts"].pop()
            elif case == "anchor":
                m["replenish"]["signals"][-1]["recovered"] += 1
            elif case == "stale":
                o["sequence"] = 170
            elif case == "peer":
                m["restart"]["peer"] = m["exchange"]["peer"] = PEERS["receiver"]
            elif case == "cargo":
                o["material_lots"] = [dict(amount=1)]
            elif case == "funds":
                o["budgets"]["influence"] = 6
            elif case == "terms":
                self.offer["requires"]["compute"] = 1
            elif case == "duplicate":
                o["affordances"].append(deepcopy(self.offer))
            elif case == "acting_for":
                self.offer["acting_for"] = "org.other"
            elif case == "privilege":
                p["role"] = "not_resident"
            elif case == "formed":
                o["organizations"].append(dict(name=mutual.NAME))
            elif case == "trading":
                o["trades"] = [dict(status="OPEN")]
            elif case == "absence":
                o["players_here"] = []
            else:
                self.offer["available"] = False
            self.assertIsNone(mutual.decide(p)["proposal"], case)

    def test_six_cycle_service_deadline_uses_settled_charter(self):
        p = self.missing()
        o = p["observation"]
        o.update(cycle=52, sequence=180)
        o["affordances"].append(self.offer)
        a = mutual.decide(p)
        p["memory"] = a["memory"]
        members = [dict(agent_id=PEERS["founder"], role="founder")]
        o["organizations"] = [dict(org_id=ORG, **mutual.TERMS, status="ACTIVE", my_role="founder",
                                    creator_id=PEERS["founder"], created_cycle=52, members=members, offices=[])]
        o["sequence"] += 2
        o["budgets"].update(influence=35, compute=38)
        p["outcome"] = dict(ok=True, settled=True, provenance=dict(player_id=PEERS["founder"]),
                            observation=deepcopy(o), request_id=a["request_id"], events=[
            dict(event_type="BUDGET_CONSUMED", sequence=181, payload=dict(player_id=PEERS["founder"],
                 cost_paid=dict(influence=5, compute=2), reason="ORG_CREATE")),
            dict(event_type="ORG_CREATE", sequence=182, payload=dict(org_id=ORG, **mutual.TERMS,
                 creator_id=PEERS["founder"], members=members))])
        wrong = deepcopy(p)
        wrong["outcome"]["observation"]["organizations"][0]["created_cycle"] = 50
        self.assertEqual(mutual.decide(wrong)["reason"], "invalid_input")
        created = mutual.decide(p)
        self.assertEqual(created["memory"]["mutual"]["started"], 52)
        p["memory"] = created["memory"]
        del p["outcome"]
        o.update(cycle=57, sequence=193)
        self.assertEqual(mutual.decide(p)["reason"], "mutual_created")
        o.update(cycle=58, sequence=195)
        self.assertEqual(mutual.decide(p)["reason"], "mutual_expired")

    def test_invalid_initial_offer_is_not_a_missing_offer(self):
        for case in ("duplicate", "price", "unavailable", "organization"):
            p = resident("founder")
            o = p["observation"]
            good = deepcopy(o["affordances"])
            if case == "duplicate":
                o["affordances"].append(deepcopy(o["affordances"][-1]))
            elif case == "price":
                o["affordances"][-1]["requires"]["compute"] = 1
            elif case == "unavailable":
                o["affordances"][-1]["available"] = False
            else:
                o["affordances"][-1]["acting_for"] = ORG
            result = mutual._begin(p)
            self.assertEqual(result["reason"], "mutual_withheld")
            p["memory"] = result["memory"]
            o.update(cycle=51, sequence=173, affordances=good)
            self.assertEqual(mutual.decide(p)["reason"], "mutual_withheld")
