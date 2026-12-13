from copy import deepcopy
import unittest

from test_radio_policy import observation
from noema_orin import yard_return as job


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
        o = view(job.SCOUT,job.SITE,38)
        self.assertEqual(job.decide(o,[]),dict(command="MOVE",arguments=dict(direction="south")))
        for energy in [23,41,True]:
            o["budgets"]["energy"] = energy
            self.assertIsNone(job.decide(o,[]))

    def test_atlas_requires_local_delivery_tool_and_stock(self):
        o = view(job.ATLAS,job.HOME,78)
        tool = dict(archetype_id="plasma_cutter",condition=67,item_id="tool.1")
        o.update(players_here=[dict(player_id=job.SCOUT)],equipment=dict(TOOL_SLOT=tool),
                 inventory=[dict(tool,equipped_slot="TOOL_SLOT")],
                 messages=[dict(sender_id=job.SCOUT,text=job.REQUEST,delivered_cycle=91,message_id="msg.99.0123abcd")])
        o["budgets"]["storage"] = 15
        o["affordances"][0]["requires"]["energy"] = 2
        o["affordances"][1]["requires"]["energy"] = 1
        self.assertEqual(job.decide(o,[]),dict(command="COMMIT",arguments=dict(operation="HARVEST",entity_id=job.CACHE,amount=2)))
        for patch in (dict(messages=[]),dict(players_here=[]),dict(unclaimed_lines=[]),dict(equipment={})):
            self.assertIsNone(job.decide(dict(o,**patch),[]))
        for k,v in (("sender_id","player.Other"),("delivered_cycle",90),("text","other"),("message_id","msg.101.0123abcd")):
            bad = deepcopy(o)
            bad["messages"][0][k] = v
            self.assertIsNone(job.decide(bad,[]))
        o["location"]["entities"][0]["stock_amount"] = 7.99
        self.assertIsNone(job.decide(o,[]))

    def append(self, rows, action, o, events):
        frames = [dict(event_type=kind, payload=payload, sequence=o["sequence"]-len(events)+i+1)
                  for i,(kind,payload) in enumerate(events)]
        r = dict(ok=True,settled=True,events=frames,observation=o,
                 provenance=dict(player_id=o["player_id"]))
        rows.append(dict(action,result=r))

    def ask(self):
        rows = []
        o = view(job.SCOUT,job.HOME,37)
        o["players_here"] = [dict(player_id=job.ATLAS)]
        o["affordances"][-1]["target_id"] = job.ATLAS
        move = dict(player_id=job.SCOUT,direction="south",cost_paid=dict(energy=1),
                    **{"from":job.SITE,"to":job.HOME})
        self.append(rows,job.SOUTH,o,[("MOVE",move)])
        self.assertEqual(job.decide(o,rows),job.ASK)
        self.assertIsNone(job.decide(dict(o,unclaimed_lines=[]),rows))
        common = dict(recipient_id=job.ATLAS,message_id="msg.101.01234567")
        self.append(rows,job.ASK,dict(o,sequence=102),[
            ("MESSAGE",dict(sender_id=job.SCOUT,delayed=False,text=job.REQUEST,
                            cost_paid=dict(compute=1),**common)),
            ("MESSAGE_DELIVERED",dict(delivered_cycle=91,**common))])
        return rows

    def test_timeout_no_duplicate_and_invalid_reply(self):
        rows = self.ask()
        o = view(job.SCOUT,job.HOME,37)
        o["sequence"] = 120
        o["location"]["exits"].append(dict(direction="north",to_room_id=job.SITE,two_way=True))
        o["affordances"].append(dict(o["affordances"][0],target_id="north"))
        self.assertIsNone(job.decide(o,rows))
        self.assertEqual(job.decide(dict(o,cycle=93),rows),job.NORTH)
        reply = dict(text=job.REPLY,sender_id=job.ATLAS,delivered_cycle=91,message_id="msg.111.cafed00d")
        o["messages"] = [reply]
        self.assertEqual(job.decide(o,rows),job.SOUTH)
        for patch in (dict(sender_id="player.Other"),dict(text="pay"),dict(delivered_cycle=92)):
            self.assertIsNone(job.decide(dict(o,messages=[dict(reply,**patch)]),rows))
        rows[-1]["result"]["settled"] = False
        self.assertIsNone(job.decide(o,rows))

    def test_charge_cadence_wear_and_return(self):
        rows = self.ask()
        o = view(job.SCOUT,job.YARD,36)
        o.update(sequence=120,unclaimed_lines=[])
        unit = dict(entity_id=job.GEN, label="generator",entity_type="INFRASTRUCTURE",condition=50)
        o["location"].update(entities=[unit], exits=[dict(direction="north",to_room_id=job.HOME,two_way=True)])
        o["affordances"] = [dict(action="RECHARGE",target_id=job.GEN,operation="RECHARGE",
                                 verb="COMMIT",available=True),dict(o["affordances"][0],target_id="north")]
        move = dict(player_id=job.SCOUT,direction="south",cost_paid=dict(energy=1),
                    **{"from":job.HOME,"to":job.YARD})
        self.append(rows,job.SOUTH,deepcopy(o),[("MOVE",move)])
        self.assertEqual(job.decide(dict(o,cycle=101),rows),job.NORTH)
        for i in range(4):
            o["cycle"] = 91+3*i
            unit["condition"] = 48-4*i
            self.assertEqual(job.decide(o,rows),job.CHARGE)
            o["sequence"] += 2
            unit["condition"] -= 2
            o["budgets"]["energy"] += 4
            payload = dict(operation="RECHARGE",actor_id=job.SCOUT,entity_id=job.GEN,
                           energy_delta=4,**{"from":unit["condition"]+2,"to":unit["condition"]})
            self.append(rows,job.CHARGE,deepcopy(o),[("ENTITY_UPDATE",payload)])
            if i < 3:
                self.assertIsNone(job.decide(o,rows))
                self.assertIsNone(job.decide(dict(o,cycle=o["cycle"]+2),rows))
        self.assertEqual(unit["condition"],34)
        self.assertEqual(job.decide(o,rows),job.NORTH)
