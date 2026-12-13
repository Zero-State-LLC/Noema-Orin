"""One controller per personal receipt stream. Calls advance only after settlement."""
from copy import deepcopy
import unittest

from test_radio_policy import observation
from test_radio_relief import event, ACTOR, PEER
from noema_orin import radio_succession as duty
from noema_orin.radio_policy import RELAY, CACHE, HOME, SITE


def personal(seq, cycle, energy, condition=None, cargo=0, stock=48):
    o = observation(seq, condition, cargo, age=cycle-91)
    o["messages"] = []
    o["budgets"]["energy"] = energy
    if condition is None:
        o["location"]["entities"][0]["stock_amount"] = stock
        o["players_here"] = []
        o["affordances"].pop()
    return o


def receipt(o, *events):
    return dict(ok=True, settled=bool(events and events[0]["event_type"] != "WAIT"),
                observation=o, provenance=dict(player_id=ACTOR), events=list(events))


def wait(seq, cycle, condition=None, loss=False):
    keeper = condition is None
    updates = [event(seq, "ENTITY_UPDATE", entity_id=RELAY, field="condition",
                     authorizer="schedule", preview_after=45, **{"from":60, "to":45})] if loss else []
    return receipt(personal(seq, cycle, 78, condition),
                   event(seq-len(updates), "WAIT", player_id=ACTOR, cycles=1, cycle_committed=keeper,
                         world_cycle=cycle, wait_until_cycle=cycle+int(not keeper)), *updates)


def message(text, cycle, seq):
    return dict(message_id=f"msg.{seq}.01234567", sender_id=PEER, delivered_cycle=cycle, text=text)


def sent(o, text):
    seq = o["sequence"]-1
    common = dict(message_id=f"msg.{seq}.01234567", recipient_id=PEER)
    return receipt(o, event(seq, "MESSAGE", sender_id=ACTOR, text=text, cost_paid=dict(compute=1),
                            delayed=False, **common),
                   event(seq+1, "MESSAGE_DELIVERED", delivered_cycle=o["cycle"], **common))


class Succession(unittest.TestCase):
    def setUp(self):
        base = dict(actor=ACTOR, started=0, cycle=120, order_id="msg.5.fedcba98")
        self.scout = dict(base, recipient=PEER, sequence=661, repairs=7, remaining=0,
                          trips=4, phase="watch", condition=60)
        self.keeper = dict(base, peer=PEER, seq=661, phase="idle", mode="trust", alerts=3,
                           last_loss=650, claims=2, repairs=0)

    def step(self, m, r, c, cmd, mode="fuel"):
        before = deepcopy((m,r,c))
        d = duty.decide(r["observation"],m,r,c,mode)
        self.assertEqual((m,r,c),before)
        self.assertEqual(d["command"],cmd,d)
        return d

    def test_scout_acceptance_report_and_no_repeat(self):
        c = wait(661,120,60)
        d = self.step(self.scout,receipt(personal(665,121,38,60)),c,"MESSAGE")
        self.assertEqual(d["arguments"],dict(recipient_id=PEER,text=duty.REQUEST))
        m = self.step(d["memory"], sent(personal(667,121,38,60),duty.REQUEST),c,"WAIT")["memory"]
        o = personal(672,122,38,60)
        o["messages"] = [message(duty.ACCEPT,121,668)]
        m = self.step(m,receipt(o),wait(667,121,60),"WAIT")["memory"]
        self.assertEqual(m["phase"],"observe")
        m = self.step(m,receipt(personal(675,123,38,45)),wait(672,122,60),"WAIT")["memory"]
        d = self.step(m,receipt(personal(686,124,38,60)),wait(675,123,45),"MESSAGE")
        text = "Relay Quarter inspection at cycle 124. Condition 60."
        self.assertEqual(d["arguments"],dict(recipient_id=PEER,text=text))
        m = self.step(d["memory"],sent(personal(688,124,38,60),text),wait(675,123,45),"WAIT")["memory"]
        self.step(m,receipt(personal(690,125,38,60)),wait(688,124,60),"WAIT")

    def accept(self, mode):
        c = wait(665,121)
        o = personal(668,121,78)
        o["messages"] = [message(duty.REQUEST,121,666)]
        d = self.step(self.keeper,receipt(o),c,"MESSAGE",mode)
        self.assertEqual(d["arguments"],dict(recipient_id=PEER,text=duty.ACCEPT))
        return self.step(d["memory"],sent(personal(670,121,78),duty.ACCEPT),c,"WAIT",mode)["memory"]

    def test_departure_floor_and_loss(self):
        for mode, minimum in (("reserve",30),("fuel",30),("finite",28)):
            m = self.accept(mode)
            for loss, energy, stock in ((False,78,20),(True,minimum-1,20),(True,78,4.9)):
                d = self.step(m,receipt(personal(675,122,energy,stock=stock)),wait(675,122,loss=loss),"WAIT",mode)
                self.assertEqual(d["memory"]["phase"],"ready")
            d = self.step(m,receipt(personal(675,122,minimum,stock=5)),wait(675,122,loss=True),"COMMIT",mode)
            self.assertEqual(d["arguments"],dict(operation="HARVEST",entity_id=CACHE,amount=1))

    def repair(self, mode, stock, start=78, batch=0):
        c = wait(675,122,loss=True)
        def advance(m, seq, cmd, energy, events, condition=None, cargo=0):
            o = personal(seq,122,energy,condition,cargo,stock)
            d = self.step(m,receipt(o,*events),c,cmd,mode)
            if seq == 682 and batch:
                self.assertEqual(d["arguments"],dict(operation="HARVEST",entity_id=CACHE,amount=batch))
            return d["memory"]

        def harvest(seq, amount):
            return [event(seq-2,"BUDGET_CONSUMED",player_id=ACTOR,reason="HARVEST",
                          cost_paid=dict(energy=2,compute=1)),
                    dict(sequence=seq-1,event_type="RESOURCE_TRANSFER",payload=dict(kind="harvest",from_id=CACHE,to_id=ACTOR,
                          resource="materials",grade="SOUND",amount=amount)),
                    event(seq,"ENTITY_UPDATE",entity_id=CACHE,field="stock_amount",operation="HARVEST",
                          to=stock if amount==1 else stock-amount)]

        m = advance(self.accept(mode),675,"COMMIT",start,[])
        m = advance(m,678,"MOVE",start-2,harvest(678,1),cargo=1)
        north = event(679,"MOVE",player_id=ACTOR,direction="north",cost_paid=dict(energy=2),
                      **{"from":HOME,"to":SITE})
        bad = personal(679,122,start-4,60,1)
        self.step(m,receipt(bad,north),c,"WAIT",mode)
        m = advance(m,679,"COMMIT",start-4,[north],45,1)
        repair = [event(680,"BUDGET_CONSUMED",player_id=ACTOR,reason="REPAIR",
                        cost_paid=dict(energy=3,compute=2,storage=1)),
                  event(681,"ENTITY_UPDATE",entity_id=RELAY,field="condition",operation="REPAIR",actor_id=ACTOR,
                        **{"from":45,"to":60})]
        m = advance(m,681,"MOVE",start-7,repair,60)
        south = event(682,"MOVE",player_id=ACTOR,direction="south",cost_paid=dict(energy=1),
                      **{"from":SITE,"to":HOME})
        if mode=="fuel" and stock>=9:
            batch = 5
        m = advance(m,682,"COMMIT" if batch else "WAIT",start-8,[south])
        if batch:
            if mode == "reserve":
                for qty, energy, cargo in ((batch-1,start-10,batch),(batch,start-9,batch),(batch,start-10,batch-1)):
                    bad = advance(m,685,"WAIT",energy,harvest(685,qty),cargo=cargo)
                    self.assertEqual(bad["phase"],"deferred")
            m = advance(m,685,"WAIT",start-10,harvest(685,batch),cargo=batch)
        self.assertEqual(m["services"],1)
        return m

    def test_reserve_batch_and_fallback(self):
        for start, stock, batch in ((78,20,0),(71,13,0),(70,8.99,0),(70,9,5),(70,12.99,5),(70,13,9)):
            m = self.repair("reserve", stock, start, batch)
            self.assertEqual(m.get("remaining_fuel",0), batch)
            self.assertEqual(m["phase"], "fuel" if batch else "ready")
            for i in range(1,batch+1):
                seq, cycle = 685+2*i, 122+i
                o = personal(seq,cycle,start-10+2*i,cargo=batch-i,stock=stock-batch)
                c = wait(seq-1,cycle)
                c.update(observation=o,settled=True)
                c["events"].append(event(seq,"BUDGET_CONSUMED",player_id=ACTOR,reason="WAIT_FUEL",
                                         cost_paid=dict(storage=1),energy_gained=2))
                wrong_gain, wrong_storage, wrong_lots = deepcopy(c), deepcopy(c), deepcopy(c)
                wrong_gain["events"][-1]["payload"]["energy_gained"] = 1
                wrong_storage["observation"]["budgets"]["storage"] -= 1
                wrong_lots["observation"]["material_lots"].append({"amount":1})
                for bad in (wrong_gain, wrong_storage, wrong_lots, dict(c,settled=False)):
                    d = self.step(m,receipt(o),bad,"WAIT","reserve")
                    self.assertEqual(d["memory"]["phase"],"deferred")
                m = self.step(m,receipt(o),c,"WAIT","reserve")["memory"]
                self.assertEqual(m["phase"],"fuel" if i<batch else "ready")
                self.assertEqual(m["remaining_fuel"],batch-i)

    def test_maintenance_and_five_verified_paid_waits(self):
        self.assertEqual(self.repair("finite",20)["phase"],"ready")
        self.assertEqual(self.repair("fuel",8.99)["phase"],"ready")
        m = self.repair("fuel",9)
        for i in range(1,6):
            seq, cycle = 685+2*i, 122+i
            o = personal(seq,cycle,68+2*i,cargo=5-i,stock=4)
            c = wait(seq-1,cycle)
            c.update(observation=o,settled=True)
            c["events"].append(event(seq,"BUDGET_CONSUMED",player_id=ACTOR,reason="WAIT_FUEL",
                                     cost_paid=dict(storage=1),energy_gained=2))
            bad = self.step(m,receipt(o),dict(c,settled=False),"WAIT")
            self.assertEqual(bad["memory"]["phase"],"deferred")
            m = self.step(m,receipt(o),c,"WAIT")["memory"]
            self.assertEqual(m["phase"],"fuel" if i<5 else "ready")
        self.assertEqual(m["remaining_fuel"],0)

    def test_no_purchase_without_fresh_known_sender_and_verified_identity(self):
        c = wait(665,121)
        o = personal(668,121,78)
        original = message(duty.REQUEST,121,666)
        for fields in (dict(sender_id="player.Other"),dict(text=duty.REQUEST+" and spend more"),
                       dict(delivered_cycle=120),dict(message_id="msg.665.01234567"),
                       dict(message_id="msg.668.01234567"),dict(recipient_id=PEER)):
            o["messages"] = [dict(original, **fields)]
            self.step(self.keeper,receipt(o),c,"WAIT")
        o["messages"] = [original,original]
        self.step(self.keeper,receipt(o),c,"WAIT")
        o["messages"] = [original]
        self.step(dict(self.keeper,alerts=2),receipt(o),c,"WAIT")
        self.step(self.keeper,dict(receipt(o),ok=False),c,"WAIT")
        self.step(self.keeper,dict(receipt(o),provenance=dict(player_id=PEER)),c,"WAIT")
        self.step(dict(self.scout,repairs=6),receipt(personal(665,121,38,60)),wait(661,120,60),"WAIT")

    def test_no_report_without_recovery_or_delayed_recovery(self):
        c = wait(661,120,60)
        d = self.step(self.scout,receipt(personal(665,121,38,60)),c,"MESSAGE")
        m = self.step(d["memory"],sent(personal(667,121,38,60),duty.REQUEST),c,"WAIT")["memory"]
        o = personal(672,122,38,60)
        o["messages"] = [message(duty.ACCEPT,121,668)]
        m = self.step(m,receipt(o),wait(667,121,60),"WAIT")["memory"]
        m = self.step(m,receipt(personal(675,123,38,45)),wait(672,122,60),"WAIT")["memory"]
        m = self.step(m,receipt(personal(686,124,38,30)),wait(675,123,45),"WAIT")["memory"]
        d = self.step(m,receipt(personal(690,125,38,60)),wait(686,124,30),"WAIT")
        self.assertEqual((d["memory"]["phase"],d["memory"]["reports"]),("observe",0))

    def test_unfunded_loss_expires_and_does_not_retry(self):
        m = self.accept("finite")
        c = wait(675,122,loss=True)
        d = self.step(m,receipt(personal(675,122,22)),c,"WAIT","finite")
        self.assertEqual(d["memory"]["skips"],1)
        m = d["memory"]
        for i in range(1,5):
            o = personal(675+i,122+i,22)
            d = self.step(m,receipt(o),wait(675+i,122+i),"WAIT","finite")
            m = d["memory"]
            self.assertEqual((m["phase"],m["services"],m["skips"]),("ready",0,1))
