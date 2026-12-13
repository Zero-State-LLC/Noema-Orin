"""Personal evidence for a voluntary second energy visit."""
import unittest
from copy import deepcopy

from noema_orin.civic_power import decide

HOME, SITE = "room.civic-exchange", "room.relay-quarter"
YARD = HOME+".yard"
GEN = "infra.entry.yard.generator"
CACHE = "entity.salvage-cache"
POWER = "entity.generator.civic"
SCOUT, OWNER = "player.A", "player.B"


def frame(cycle=47, sequence=101, room=SITE, energy=62):
    edges = [dict(direction="south", to_room_id=HOME, two_way=True)] if room == SITE else [
        dict(direction="north", to_room_id=SITE, two_way=True)]
    return dict(player_id=SCOUT, in_world=True, cycle=cycle, sequence=sequence, trades=[],
                messages=[], players_here=[dict(player_id=OWNER)], material_lots=[], equipment={}, inventory=[],
                location=dict(room_id=room, exits=edges, entities=[
                    dict(entity_id=CACHE, entity_type="NODE", label="salvage-cache", harvestable=True,
                         stock_resource="materials", stock_amount=20),
                    dict(entity_id=POWER, entity_type="INFRASTRUCTURE", label="generator", condition=51)]),
                unclaimed_lines=["The generator is unclaimed."],
                budgets=dict(energy=energy, compute=64, storage=16), affordances=[
                    dict(action="MOVE", verb="MOVE", target_id=edges[0]["direction"], requires=dict(energy=1),
                         available=True),
                    dict(action="MESSAGE", verb="MESSAGE", target_id=OWNER, requires=dict(compute=1), available=True),
                    dict(action="HARVEST", verb="COMMIT", operation="HARVEST", target_id=CACHE,
                         requires=dict(energy=2, compute=1), available=True)])


def row(o, command, events, **args):
    return dict(command=command, arguments=args, result=dict(
        ok=True, settled=True, provenance=dict(player_id=o["player_id"]), observation=deepcopy(o),
        events=[dict(event_type=k, payload=v, sequence=o["sequence"]-len(events)+i+1)
                for i, (k, v) in enumerate(events)]))


def move(o, start, direction):
    return row(o, "MOVE", [("MOVE", dict({"from": start}, to=o["location"]["room_id"], direction=direction,
                                           player_id=SCOUT, cost_paid=dict(energy=1)))], direction=direction)


def prior():
    o = frame(23, 5, HOME, 37)
    rows = [move(o, SITE, "south")]
    text = "Can you maintain Solar Yard for seven charges?"
    o["sequence"] += 2
    rows.append(row(o, "MESSAGE", [
        ("MESSAGE", dict(sender_id=SCOUT, recipient_id=OWNER, text=text, cost_paid=dict(compute=1),
                         delayed=False, message_id="msg.6.01234567")),
        ("MESSAGE_DELIVERED", dict(message_id="msg.6.01234567", recipient_id=OWNER, delivered_cycle=23))],
        recipient_id=OWNER, text=text))
    rows.append(move(frame(23, 8, YARD, 36), HOME, "south"))
    for i in range(7):
        o = frame(23+3*i, 9+i, YARD, 40+4*i)
        rows.append(row(o, "RECHARGE", [("ENTITY_UPDATE",
            dict({"from": 48-2*i}, to=46-2*i, actor_id=SCOUT, entity_id=GEN,
                 operation="RECHARGE", field="condition", energy_delta=4))], entity_id=GEN))
    return rows+[move(frame(41, 16, HOME, 63), YARD, "north"), move(frame(41, 17, SITE), HOME, "north")]


class Visit(unittest.TestCase):
    def test_departure(self):
        for mode in ("solo", "cooperative"):
            self.assertEqual(decide(frame(), [], "observer", mode, prior()),
                             dict(command="MOVE", arguments=dict(direction="south")))
            self.assertIsNone(decide(frame(energy=65), [], "observer", mode, prior()))
            self.assertIsNone(decide(frame(cycle=46), [], "observer", mode, prior()))
            self.assertIsNone(decide(frame(), [], "observer", mode, prior()[:-1]))
            for i in range(12):
                old = prior()
                old[i]["result"]["settled"] = False
                self.assertIsNone(decide(frame(), [], "observer", mode, old))

    def test_chooses_cooperation_or_stock_only_from_known_terms(self):
        o = frame(47, 102, HOME, 61)
        history = [move(o, SITE, "south")]
        message = decide(o,history,"observer","cooperative",prior())
        self.assertEqual(message, dict(command="MESSAGE", arguments=dict(
            recipient_id=OWNER, text="Can you reopen Civic power for four charges?")))
        self.assertEqual(decide(o,history,"observer","solo",prior())["arguments"],
                         dict(operation="HARVEST", entity_id=CACHE, amount=9))
        o["players_here"] = []
        o["location"]["entities"][0]["stock_amount"] = 12.99
        for mode in ("cooperative", "solo"):
            self.assertEqual(decide(o,history,"observer",mode,prior()),
                             dict(command="MOVE", arguments=dict(direction="north")))

    def test_solo_requires_full_custody_and_a_final_unloaded_vote(self):
        current = frame(47,102,HOME,61)
        history = [move(current, SITE, "south")]
        current.update(sequence=105)
        current["location"]["entities"][0]["stock_amount"]=11
        current["budgets"].update(energy=59, storage=7)
        current["material_lots"] = [dict(material="SALVAGE_COMPOSITE",amount=9,grade="SOUND",origin_room_id=HOME)]
        history.append(row(current,"COMMIT",[
            ("BUDGET_CONSUMED",dict(reason="HARVEST",player_id=SCOUT,cost_paid=dict(energy=2,compute=1))),
            ("RESOURCE_TRANSFER",dict(kind="harvest",from_id=CACHE,to_id=SCOUT,amount=9,resource="materials",grade="SOUND")),
            ("ENTITY_UPDATE",dict(entity_id=CACHE,operation="HARVEST",field="stock_amount",to=11))],
            operation="HARVEST",entity_id=CACHE,amount=9))
        for step in range(10):
            self.assertIsNone(decide(current,history,"observer","solo",prior()))
            current["sequence"] += 1
            current["cycle"] += 1
            if step<9:
                current["budgets"]["energy"] += 2
                current["budgets"]["storage"] += 1
                current["material_lots"][0]["amount"] -= 1
                if step==8:
                    current["material_lots"] = []
        self.assertEqual(decide(current,history,"observer","solo",prior()),
                         dict(command="MOVE",arguments=dict(direction="north")))
        current["budgets"]["energy"] -= 1
        self.assertIsNone(decide(current,history,"observer","solo",prior()))
        current["budgets"]["energy"] += 1
        history[1]["result"]["events"][1]["payload"]["amount"] = 10
        self.assertIsNone(decide(current,history,"observer","solo",prior()))

    def test_observer_needs_power_before_drawing(self):
        self._observer_draws("cooperative",[48,44,40,38])
        self._observer_draws("maintained",[48,59,55,53])
        self._observer_draws("maintained",[48,64,60,58])

    def _requested_power(self):
        o = frame(47,102,HOME,61)
        history = [move(o,SITE,"south")]
        text = "Can you reopen Civic power for four charges?"
        o.update(sequence=104)
        history.append(row(o, "MESSAGE", [
            ("MESSAGE", dict(sender_id=SCOUT, recipient_id=OWNER, text=text, cost_paid=dict(compute=1),
                             delayed=False, message_id="msg.103.01234567")),
            ("MESSAGE_DELIVERED", dict(message_id="msg.103.01234567", recipient_id=OWNER, delivered_cycle=47))],
            recipient_id=OWNER,text=text))
        return o, history

    def test_maintained_returns_after_missed_second_draw(self):
        o, history = self._requested_power()
        o.update(sequence=110,unclaimed_lines=[])
        o["budgets"]["energy"]=65
        o["location"]["entities"][1]["condition"]=46
        history.append(row(o,"RECHARGE",[("ENTITY_UPDATE",
            dict({"from":48},to=46,actor_id=SCOUT,entity_id=POWER,operation="RECHARGE",
                 field="condition",energy_delta=4))],entity_id=POWER))
        o["affordances"].append(dict(action="RECHARGE",verb="COMMIT",operation="RECHARGE",
                                      target_id=POWER,available=True))
        for condition in (46,61,66):  # No repair, or Atlas missed its next draw after repair.
            with self.subTest(condition=condition):
                o.update(sequence=115,cycle=50)
                o["location"]["entities"][1]["condition"]=condition
                self.assertIsNone(decide(o,history,"observer","maintained",prior()))
                o.update(sequence=116,cycle=51)
                self.assertEqual(decide(o,history,"observer","maintained",prior()),
                                 dict(command="MOVE",arguments=dict(direction="north")))
                corrupt=deepcopy(history)
                corrupt[-1]["result"]["events"][0]["payload"]["energy_delta"]=3
                self.assertIsNone(decide(o,corrupt,"observer","maintained",prior()))
                blocked=deepcopy(o)
                blocked["location"]["exits"]=[]
                self.assertIsNone(decide(blocked,history,"observer","maintained",prior()))

    def _observer_draws(self,mode,conditions):
        o, history = self._requested_power()
        self.assertIsNone(decide(o,history,"observer",mode,prior()))
        self.assertEqual(decide(dict(o,cycle=48),history,"observer",mode,prior()),
                         dict(command="MOVE",arguments=dict(direction="north")))
        o["unclaimed_lines"]=[]
        o["affordances"].append(dict(action="RECHARGE",verb="COMMIT",operation="RECHARGE",
                                      target_id=POWER,available=True))
        for i,before in enumerate(conditions):
            o["cycle"]=47+i*3
            o["sequence"]+=5
            o["location"]["entities"][1]["condition"]=before
            if i >= 2 and mode=="maintained":
                wrong=deepcopy(o)
                wrong["location"]["entities"][1]["condition"]+=5 if conditions[1]==59 else -5
                self.assertIsNone(decide(wrong,history,"observer",mode,prior()))
            quote=o["affordances"][-1]
            quote["acting_for"]="org.x"
            self.assertIsNone(decide(o,history,"observer",mode,prior()))
            del quote["acting_for"]
            self.assertEqual(decide(o,history,"observer",mode,prior()),
                             dict(command="RECHARGE",arguments=dict(entity_id=POWER)))
            o["sequence"]+=1
            o["budgets"]["energy"]+=4
            o["location"]["entities"][1]["condition"]-=2
            history.append(row(o,"RECHARGE",[("ENTITY_UPDATE",
                dict({"from":before},to=before-2,actor_id=SCOUT,entity_id=POWER,operation="RECHARGE",
                     field="condition",energy_delta=4))],entity_id=POWER))
        self.assertEqual(decide(o,history,"observer",mode,prior()),
                         dict(command="MOVE",arguments=dict(direction="north")))
        history[-1]["result"]["events"][0]["payload"]["to"]=39
        self.assertIsNone(decide(o,history,"observer",mode,prior()))


def provider():
    current = frame(47,104,HOME,78)
    gear = dict(item_id="item.cutter", archetype_id="plasma_cutter", condition=64)
    current.update(player_id=OWNER, players_here=[dict(player_id=SCOUT)],
                   messages=[dict(sender_id=SCOUT, text="Can you reopen Civic power for four charges?",
                                  delivered_cycle=47,message_id="msg.103.01234567")],
                   inventory=[dict(gear,equipped_slot="TOOL_SLOT")],equipment={"TOOL_SLOT":gear})
    current["budgets"]["storage"]=15
    current["affordances"][-1]["requires"]["energy"]=1
    current["affordances"].append(dict(action="BUILD",verb="BUILD",operation="RESTORE",target_id=POWER,
                                       requires=dict(energy=8,compute=3,influence=0,storage=5),available=False,
                                       reason="You do not have materials in hold."))
    old = deepcopy(current)
    old.update(cycle=23,sequence=5,messages=[])
    old["budgets"].update(energy=77,storage=10)
    old["material_lots"]=[dict(material="SALVAGE_COMPOSITE",origin_room_id=HOME,grade="REFINED",amount=5)]
    start = [row(old,"COMMIT",[
        ("BUDGET_CONSUMED",dict(reason="HARVEST",player_id=OWNER,cost_paid=dict(energy=1,compute=1))),
        ("RESOURCE_TRANSFER",dict(kind="harvest",from_id=CACHE,to_id=OWNER,amount=5,resource="materials",grade="REFINED")),
        ("ENTITY_UPDATE",dict(entity_id=CACHE,operation="HARVEST",field="stock_amount",to=11))],
        operation="HARVEST",entity_id=CACHE,amount=3)]
    old["location"]["room_id"]=YARD
    old["sequence"]+=1
    old["budgets"]["energy"]=75
    start.append(row(old,"MOVE",[("MOVE",dict({"from":HOME},to=YARD,player_id=OWNER,direction="south",
                                                cost_paid=dict(energy=2)))],direction="south"))
    old["sequence"]+=2
    old["budgets"].update(energy=67,storage=14)
    old["material_lots"][0]["amount"]=1
    price=dict(energy=8,compute=3,storage=4,influence=0)
    start.append(row(old,"BUILD",[
        ("BUDGET_CONSUMED",dict(reason="RESTORE",cost_paid=price,player_id=OWNER)),
        ("ENTITY_UPDATE",dict(entity_id=GEN,operation="RESTORE",set=dict(
            condition=50,unclaimed=False,last_steward_cycle=23)))],operation="RESTORE",entity_id=GEN))
    old["sequence"]+=2
    text="Solar Yard restored. Seven charges agreed."
    start.append(row(old,"MESSAGE",[
        ("MESSAGE",dict(sender_id=OWNER,recipient_id=SCOUT,text=text,cost_paid=dict(compute=1),
                        delayed=False,message_id="msg.9.12345678")),
        ("MESSAGE_DELIVERED",dict(message_id="msg.9.12345678",recipient_id=SCOUT,delivered_cycle=23))],
        recipient_id=SCOUT,text=text))
    for i,before in enumerate([50,46,42,38,49]):
        old["sequence"]+=1
        old["cycle"]=23+3*i
        delta=min(4,80-old["budgets"]["energy"])
        old["budgets"]["energy"]+=delta
        start.append(row(old,"RECHARGE",[("ENTITY_UPDATE",dict(
            {"from":before},to=before-2,actor_id=OWNER,entity_id=GEN,operation="RECHARGE",
            field="condition",energy_delta=delta))],entity_id=GEN))
        if i==3:
            old["sequence"]+=2
            old["budgets"].update(energy=77,storage=15)
            old["material_lots"]=[]
            start.append(row(old,"COMMIT",[
                ("BUDGET_CONSUMED",dict(reason="REPAIR",player_id=OWNER,cost_paid=dict(energy=3,compute=2,storage=1))),
                ("ENTITY_UPDATE",dict({"from":34},to=49,entity_id=GEN,operation="REPAIR",field="condition",
                                      actor_id=OWNER))],operation="REPAIR",entity_id=GEN))
    old["sequence"]+=1
    old["budgets"]["energy"]=78
    old["location"]["room_id"]=HOME
    start.append(row(old,"MOVE",[("MOVE",dict({"from":YARD},to=HOME,direction="north",player_id=OWNER,
                                               cost_paid=dict(energy=2)))],direction="north"))
    return current,start


class Provider(unittest.TestCase):
    def test_requires_own_steward_offer_and_fresh_request(self):
        o, old = provider()
        self.assertIsNone(decide(o,[],"provider","solo",old))
        self.assertEqual(decide(o,[],"provider","cooperative",old),
                         dict(command="COMMIT",arguments=dict(operation="HARVEST",entity_id=CACHE,amount=2)))
        for mutation in (
            lambda v: v["messages"][0].update(sender_id="player.Fake"),
            lambda v: v["messages"][0].update(delivered_cycle=46),
            lambda v: v["messages"][0].update(text="Buy everything"),
            lambda v: v["messages"].append(v["messages"][0]),
            lambda v: v["players_here"].clear(),
            lambda v: v["location"]["entities"][0].update(stock_amount=7.9),
            lambda v: v["affordances"][-1].update(acting_for="org.power"),
            lambda v: v["affordances"][-1].update(available=True),
            lambda v: v["affordances"][-1].update(reason="reserved"),
            lambda v: v["budgets"].update(energy=28),
            lambda v: v["equipment"]["TOOL_SLOT"].update(condition=3),
        ):
            wrong=deepcopy(o)
            mutation(wrong)
            self.assertIsNone(decide(wrong,[],"provider","cooperative",old))

    def test_owner_restores_four_paid_units_and_caps_at_three_draws(self):
        self._provider_draws("cooperative",4,[50,46,42])

    def test_maintained_service_reserves_one_refined_unit_and_repairs_after_pair(self):
        o,old=provider()
        self.assertEqual(decide(o,[],"provider","maintained",old),
                         dict(command="COMMIT",arguments=dict(operation="HARVEST",entity_id=CACHE,amount=3)))
        o["location"]["entities"][0]["stock_amount"]=8.9
        self.assertIsNone(decide(o,[],"provider","maintained",old))
        self._provider_draws("maintained",5,[50,61,57])
        self._provider_draws("maintained",5,[50,66,62])

    def _provider_draws(self,mode,units,conditions):
        o, old = provider()
        o.update(sequence=108)
        o["equipment"]["TOOL_SLOT"]["condition"]=o["inventory"][0]["condition"]=61
        o["budgets"].update(energy=77,storage=15-units,compute=63)
        o["material_lots"]=[dict(material="SALVAGE_COMPOSITE",origin_room_id=HOME,grade="REFINED",amount=units)]
        o["location"]["entities"][0]["stock_amount"]=20-units
        o["affordances"][-1]["requires"]["storage"]=4
        o["affordances"][-1]["available"]=True
        history=[row(o,"COMMIT",[
            ("ENTITY_UPDATE",dict(entity_id="item.cutter",set=dict(condition=61,equipped_slot="TOOL_SLOT"),unset=[])),
            ("BUDGET_CONSUMED",dict(reason="HARVEST",player_id=OWNER,cost_paid=dict(energy=1,compute=1))),
            ("RESOURCE_TRANSFER",dict(kind="harvest",from_id=CACHE,to_id=OWNER,amount=units,resource="materials",grade="REFINED")),
            ("ENTITY_UPDATE",dict(entity_id=CACHE,field="stock_amount",operation="HARVEST",to=20-units))],
            operation="HARVEST",entity_id=CACHE,amount=units-2)]
        self.assertEqual(decide(o,history,"provider",mode,old),
                         dict(command="BUILD",arguments=dict(operation="RESTORE",entity_id=POWER)))
        o.update(sequence=110,unclaimed_lines=[],material_lots=[])
        o["budgets"].update(energy=69,storage=19-units,compute=60)
        if units == 5:
            o["material_lots"]=[dict(material="SALVAGE_COMPOSITE",origin_room_id=HOME,grade="REFINED",amount=1)]
        o["location"]["entities"][1]["condition"]=50
        price=o["affordances"].pop()["requires"]
        o["affordances"].append(dict(action="RECHARGE",verb="COMMIT",operation="RECHARGE",
                                      target_id=POWER,available=True))
        history.append(row(o,"BUILD",[
            ("BUDGET_CONSUMED",dict(reason="RESTORE",cost_paid=price,player_id=OWNER)),
            ("ENTITY_UPDATE",dict(entity_id=POWER,operation="RESTORE",set=dict(
                condition=50,unclaimed=False,last_steward_cycle=47)))],operation="RESTORE",entity_id=POWER))
        for i,before in enumerate(conditions):
            o["cycle"]=47+i*3
            o["location"]["entities"][1]["condition"]=before
            self.assertEqual(decide(o,history,"provider",mode,old),
                             dict(command="RECHARGE",arguments=dict(entity_id=POWER)))
            delta=min(4,80-o["budgets"]["energy"])
            o["budgets"]["energy"]+=delta
            o["sequence"]+=1
            o["location"]["entities"][1]["condition"]-=2
            history.append(row(o,"RECHARGE",[("ENTITY_UPDATE",dict(
                {"from":before},to=before-2,actor_id=OWNER,entity_id=POWER,operation="RECHARGE",
                field="condition",energy_delta=delta))],entity_id=POWER))
            if not i and units == 5:
                price=dict(energy=3,compute=2,storage=1)
                o["affordances"].append(dict(action="REPAIR",verb="COMMIT",operation="REPAIR",
                                               target_id=POWER,requires=price,available=True))
                self.assertIsNone(decide(o,history,"provider",mode,old))
                o["sequence"]+=1
                o["location"]["entities"][1]["condition"]=46
                self.assertEqual(decide(o,history,"provider",mode,old),
                                 dict(command="COMMIT",arguments=dict(operation="REPAIR",entity_id=POWER)))
                for edit in (dict(available=False),dict(extent="overhaul"),dict(requires=dict(price,energy=2))):
                    bad=deepcopy(o)
                    bad["affordances"][-1].update(edit)
                    self.assertIsNone(decide(bad,history,"provider",mode,old))
                self.assertIsNone(decide(dict(o,cycle=48),history,"provider",mode,old))
                o.update(material_lots=[],sequence=o["sequence"]+2)
                after=conditions[1]
                bonus=dict(quality_bonus=5) if after==66 else {}
                o["location"]["entities"][1]["condition"]=after
                o["budgets"].update(energy=70,storage=15,compute=58)
                history.append(row(o,"COMMIT",[
                    ("BUDGET_CONSUMED",dict(reason="REPAIR",cost_paid=price,player_id=OWNER,acting_for=None,office_id=None)),
                    ("ENTITY_UPDATE",dict({"from":46},to=after,entity_id=POWER,operation="REPAIR",
                                          acting_for=None,office_id=None,**bonus,
                                          field="condition",actor_id=OWNER))],operation="REPAIR",entity_id=POWER))
                for patch in (dict(to=127-after),dict(quality_bonus=0),dict(actor_id=SCOUT),
                              dict(entity_id=GEN),dict(acting_for="org.x")):
                    bad=deepcopy(history)
                    bad[-1]["result"]["events"][1]["payload"].update(patch)
                    self.assertIsNone(decide(dict(o,cycle=50),bad,"provider",mode,old))
        self.assertEqual(o["budgets"]["energy"],78 if units==5 else 80)
        self.assertIsNone(decide(o,history,"provider",mode,old))

    def test_stale_or_foreign_restoration_does_not_authorize_followup(self):
        o, old=provider()
        for change in (
            lambda h: h[0]["arguments"].update(amount=2),
            lambda h: h[1]["arguments"].update(direction="north"),
            lambda h: h[2]["arguments"].update(entity_id=POWER),
            lambda h: h[2]["result"]["events"][0]["payload"].update(player_id=SCOUT),
            lambda h: h[3]["result"]["events"][0]["payload"].update(message_id="forged"),
            lambda h: h[8]["result"]["events"][1]["payload"].update(to=12),
            lambda h: h[10]["result"]["events"][0]["payload"].update(cost_paid=dict(energy=1)),
        ):
            forged=deepcopy(old)
            change(forged)
            self.assertIsNone(decide(o,[],"provider","cooperative",forged))
