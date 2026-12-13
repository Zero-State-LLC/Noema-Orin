from copy import deepcopy
import unittest

from test_radio_policy import observation
from noema_orin import yard_return as job


OBSERVER = "player.Sora"
PROVIDER = "player.Fern"
ASK = dict(command="MESSAGE", arguments=dict(recipient_id=PROVIDER,text=job.REQUEST))


def observer(o, rows):
    return job.decide(o,rows,"observer")


def provider(o, rows):
    return job.decide(o,rows,"provider")


def view(actor, room, energy):
    o = observation(100, 60 if room == job.SITE else None)
    o.update(player_id=actor, messages=[], unclaimed_lines=["The generator is unclaimed."])
    o["budgets"]["energy"] = energy
    loc = o["location"]
    loc["room_id"] = room
    loc["exits"] = [dict(direction="south", to_room_id=job.HOME if room==job.SITE else job.YARD, two_way=True)]
    o["affordances"][0]["target_id"] = "south"
    return o


class Return(unittest.TestCase):
    def test_low_energy_departure(self):
        o = view(OBSERVER,job.SITE,38)
        self.assertEqual(observer(o,[]),dict(command="MOVE",arguments=dict(direction="south")))
        for energy in [23,41,True]:
            o["budgets"]["energy"] = energy
            self.assertIsNone(observer(o,[]))

    def test_provider_requires_local_delivery_tool_and_stock(self):
        o = view(PROVIDER,job.HOME,78)
        tool = dict(archetype_id="plasma_cutter",condition=67,item_id="tool.1")
        o.update(players_here=[dict(player_id=OBSERVER)],equipment=dict(TOOL_SLOT=tool),
                 inventory=[dict(tool,equipped_slot="TOOL_SLOT")],
                 messages=[dict(sender_id=OBSERVER,text=job.REQUEST,delivered_cycle=91,message_id="msg.99.0123abcd")])
        o["budgets"]["storage"] = 15
        o["affordances"][0]["requires"]["energy"] = 2
        o["affordances"][1]["requires"]["energy"] = 1
        self.assertEqual(provider(o,[]),dict(command="COMMIT",arguments=dict(operation="HARVEST",entity_id=job.CACHE,amount=2)))
        ambiguous = deepcopy(o)
        ambiguous["messages"].append(dict(o["messages"][0],sender_id="player.Other"))
        self.assertIsNone(provider(ambiguous,[]))
        self.assertIsNone(observer(o,[]))
        for patch in (dict(messages=[]),dict(players_here=[]),dict(unclaimed_lines=[]),dict(equipment={})):
            self.assertIsNone(provider(dict(o,**patch),[]))
        for k,v in (("sender_id","player.Other"),("delivered_cycle",90),("text","other"),("message_id","msg.101.0123abcd")):
            bad = deepcopy(o)
            bad["messages"][0][k] = v
            self.assertIsNone(provider(bad,[]))
        o["location"]["entities"][0]["stock_amount"] = 7.99
        self.assertIsNone(provider(o,[]))

    def append(self, rows, action, o, events):
        frames = [dict(event_type=kind, payload=payload, sequence=o["sequence"]-len(events)+i+1)
                  for i,(kind,payload) in enumerate(events)]
        r = dict(ok=True,settled=True,events=frames,observation=o,
                 provenance=dict(player_id=o["player_id"]))
        rows.append(dict(action,result=r))

    def ask(self):
        rows = []
        o = view(OBSERVER,job.HOME,37)
        o["players_here"] = [dict(player_id=PROVIDER)]
        o["affordances"][-1].update(target_id=PROVIDER,subject_id=job.GEN)
        o["location"]["exits"].append(dict(direction="north",to_room_id=job.SITE,two_way=True))
        o["affordances"].append(dict(o["affordances"][0],target_id="north"))
        move = dict(player_id=OBSERVER,direction="south",cost_paid=dict(energy=1),
                    **{"from":job.SITE,"to":job.HOME})
        self.append(rows,job.SOUTH,o,[("MOVE",move)])
        self.assertEqual(observer(o,rows),ASK)
        self.assertIsNone(observer(dict(o,unclaimed_lines=[]),rows))
        common = dict(recipient_id=PROVIDER,message_id="msg.101.01234567")
        self.append(rows,ASK,dict(o,sequence=102),[
            ("MESSAGE",dict(sender_id=OBSERVER,delayed=False,text=job.REQUEST,
                            cost_paid=dict(compute=1),**common)),
            ("MESSAGE_DELIVERED",dict(delivered_cycle=91,**common))])
        return rows

    def test_timeout_no_duplicate_and_invalid_reply(self):
        rows = self.ask()
        o = view(OBSERVER,job.HOME,37)
        o["sequence"] = 120
        o["location"]["exits"].append(dict(direction="north",to_room_id=job.SITE,two_way=True))
        o["affordances"].append(dict(o["affordances"][0],target_id="north"))
        self.assertIsNone(observer(o,rows))
        self.assertEqual(observer(dict(o,cycle=93),rows),job.NORTH)
        reply = dict(text=job.REPLY,sender_id=PROVIDER,delivered_cycle=91,message_id="msg.111.cafed00d")
        o["messages"] = [reply]
        self.assertEqual(observer(o,rows),job.SOUTH)
        for patch in (dict(sender_id="player.Other"),dict(text="pay"),dict(delivered_cycle=92)):
            self.assertIsNone(observer(dict(o,messages=[dict(reply,**patch)]),rows))
        rows[-1]["result"]["settled"] = False
        self.assertIsNone(observer(o,rows))

    def test_charge_cadence_wear_and_return(self):
        rows = self.ask()
        o = view(OBSERVER,job.YARD,36)
        o.update(sequence=120,unclaimed_lines=[])
        unit = dict(entity_id=job.GEN, label="generator",entity_type="INFRASTRUCTURE",condition=50)
        o["location"].update(entities=[unit], exits=[dict(direction="north",to_room_id=job.HOME,two_way=True)])
        o["affordances"] = [dict(action="RECHARGE",target_id=job.GEN,operation="RECHARGE",
                                 verb="COMMIT",available=True),dict(o["affordances"][0],target_id="north")]
        move = dict(player_id=OBSERVER,direction="south",cost_paid=dict(energy=1),
                    **{"from":job.HOME,"to":job.YARD})
        self.append(rows,job.SOUTH,deepcopy(o),[("MOVE",move)])
        self.assertEqual(observer(dict(o,cycle=101),rows),job.NORTH)
        for i in range(4):
            o["cycle"] = 91+3*i
            unit["condition"] = 48-4*i
            self.assertEqual(observer(o,rows),job.CHARGE)
            o["sequence"] += 2
            unit["condition"] -= 2
            o["budgets"]["energy"] += 4
            payload = dict(operation="RECHARGE",actor_id=OBSERVER,entity_id=job.GEN,
                           energy_delta=4,**{"from":unit["condition"]+2,"to":unit["condition"]})
            self.append(rows,job.CHARGE,deepcopy(o),[("ENTITY_UPDATE",payload)])
            if i < 3:
                self.assertIsNone(observer(o,rows))
                self.assertIsNone(observer(dict(o,cycle=o["cycle"]+2),rows))
        self.assertEqual(unit["condition"],34)
        self.assertEqual(observer(o,rows),job.NORTH)

    def test_missing_ambiguous_and_unusable_contact_return_once(self):
        for case in ("absent","ambiguous","cost","compute","unavailable","elsewhere","substitution","history","self"):
            rows = self.ask()[:1]
            source = rows[0]["result"]["observation"]
            o = deepcopy(source)
            offer = o["affordances"][2]
            if case == "absent":
                offer.pop("subject_id")
            elif case == "ambiguous":
                o["affordances"].append(dict(offer,target_id="player.Other"))
                o["players_here"].append(dict(player_id="player.Other"))
            elif case == "cost":
                offer["requires"]["compute"] = 2
            elif case == "compute":
                o["budgets"]["compute"] = 0
            elif case == "unavailable":
                offer["available"] = False
            elif case == "elsewhere":
                o["players_here"] = []
            elif case == "substitution":
                offer["target_id"] = "player.Other"
                o["players_here"] = [dict(player_id="player.Other")]
            elif case == "history":
                source["affordances"][2].pop("subject_id")
            else:
                offer["target_id"] = OBSERVER
                o["players_here"] = [dict(player_id=OBSERVER)]
            self.assertEqual(observer(o,rows),job.NORTH,case)
            site = view(OBSERVER,job.SITE,36)
            site["sequence"] = 101
            self.append(rows,job.NORTH,site,[("MOVE",dict(player_id=OBSERVER,direction="north",
                        **{"from":job.HOME,"to":job.SITE}))])
            self.assertIsNone(observer(site,rows))

    def test_no_correspondent_substitution_via_history(self):
        rows = self.ask()
        o = view(OBSERVER,job.HOME,37)
        o.update(sequence=120,players_here=[],messages=[dict(text=job.REPLY,sender_id=PROVIDER,
                 delivered_cycle=91,message_id="msg.110.12345678")])
        self.assertEqual(observer(o,rows),job.SOUTH)
        self.assertIsNone(job.decide(o,rows,"player.Other"))
        rows[0]["result"]["observation"]["affordances"][2]["target_id"] = "player.Other"
        self.assertIsNone(observer(o,rows))

    def test_provider_replies_using_its_first_paid_receipt(self):
        home = view(PROVIDER,job.HOME,77)
        home.update(players_here=[dict(player_id=OBSERVER)],
                    messages=[dict(sender_id=OBSERVER,text=job.REQUEST,delivered_cycle=91,message_id="msg.96.0123abcd")])
        home["material_lots"] = [dict(material="SALVAGE_COMPOSITE",grade="REFINED",
                                      amount=4,origin_room_id=job.HOME)]
        home["budgets"]["storage"] = 11
        rows = []
        self.append(rows,job.GET,home,[("RESOURCE_TRANSFER",dict(from_id=job.CACHE,to_id=PROVIDER,
                                kind="harvest",grade="REFINED",amount=4))])
        yard = view(PROVIDER,job.YARD,75)
        yard.update(sequence=101,material_lots=home["material_lots"],players_here=[])
        yard["budgets"]["storage"] = 11
        self.append(rows,job.SOUTH,yard,[("MOVE",dict(player_id=PROVIDER,direction="south",
                     **{"from":job.HOME,"to":job.YARD}))])
        o = view(PROVIDER,job.YARD,67)
        o.update(sequence=103,players_here=[],unclaimed_lines=[],messages=[])
        o["location"]["entities"] = [dict(entity_id=job.GEN,label="generator",
                                         entity_type="INFRASTRUCTURE",condition=50)]
        o["budgets"]["storage"] = 15
        self.append(rows,job.RESTORE,o,[("BUDGET_CONSUMED",dict(reason="RESTORE",player_id=PROVIDER,
                                           cost_paid=job.COST)),
                    ("ENTITY_UPDATE",dict(entity_id=job.GEN,operation="RESTORE",set=dict(condition=50,unclaimed=False)))])
        self.assertEqual(provider(o,rows),dict(command="MESSAGE",
                         arguments=dict(recipient_id=OBSERVER,text=job.REPLY)))
        home["messages"][0]["sender_id"] = "player.Other"
        self.assertIsNone(provider(o,rows))
