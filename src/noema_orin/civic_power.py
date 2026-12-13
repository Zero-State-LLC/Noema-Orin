"""One bounded reserve visit after a paid Yard assignment.

The host supplies only this actor's scoped work receipts. It validates WAIT
debits, orders turns, binds request IDs, and retains the earlier assignment.
An offer to restore and an observed power draw have separate meanings.
"""
import math
import re

HOME, SITE = "room.civic-exchange", "room.relay-quarter"
CACHE = "entity.salvage-cache"
YARD, SOLAR = HOME+".yard", "infra.entry.yard.generator"
REQUEST = "Can you reopen Civic power for four charges?"
OLD_REQUEST = "Can you maintain Solar Yard for seven charges?"
OLD_REPLY = "Solar Yard restored. Seven charges agreed."
NOTICE = ["The generator is unclaimed."]
REPAIR = dict(energy=3, compute=2, storage=1)
PRICE = dict(energy=8, compute=3, storage=4, influence=0)


def _check(test):
    if not test:
        raise ValueError


def _num(n, maximum=2**53-1):
    _check(type(n) is int and 0 <= n <= maximum)
    return n


def _one(rows, **criteria):
    match, = (e for e in rows if all(e.get(k) == v for k,v in criteria.items()))
    return match


def _act(command, **arguments):
    return dict(command=command, arguments=arguments)


def _receipt(row, actor, previous, latest):
    r = row["result"]
    v, events = r["observation"], r["events"]
    _check(r["ok"] is True and r["settled"] is True and v["in_world"] is True and
           v["player_id"] == r["provenance"]["player_id"] == actor and
           _num(v["cycle"]) <= latest["cycle"] and _num(v["sequence"]) <= latest["sequence"] and
           events and previous < events[0]["sequence"] and
           all(_num(e["sequence"]) == v["sequence"]-i for i,e in enumerate(reversed(events))))
    return v


def _sent(row, actor, peer, text):
    r = row["result"]
    send, delivery = r["events"]
    p = send["payload"]
    token = re.fullmatch(r"msg\.([1-9][0-9]{0,15})\.[a-f0-9]{8}", p["message_id"])
    _check(token and int(token[1]) == send["sequence"] and row["arguments"] == dict(recipient_id=peer, text=text)
           and send["event_type"] == "MESSAGE" and p["sender_id"] == actor
           and p["recipient_id"] == peer and p["text"] == text and p["delayed"] is False
           and p["cost_paid"] == dict(compute=1) and delivery["event_type"] == "MESSAGE_DELIVERED"
           and delivery["payload"] == dict(message_id=p["message_id"], recipient_id=peer,
                                            delivered_cycle=r["observation"]["cycle"]))


def _draw(row, actor, target, energy):
    ev, = row["result"]["events"]
    p = ev["payload"]
    before = _num(p["from"], 100)
    delta = min(4, 80-energy)
    _check(row["arguments"] == dict(entity_id=target) and ev["event_type"] == "ENTITY_UPDATE"
           and p["actor_id"] == actor and p["entity_id"] == target and p["field"] == "condition"
           and p["operation"] == "RECHARGE" and before >= 25 and _num(p["to"]) == before-2
           and _num(p["energy_delta"]) == delta > 0
           and row["result"]["observation"]["budgets"]["energy"] == energy+delta)
    return before


def _moved(row, actor, origin, destination, price):
    direction = "south" if origin == SITE or destination == YARD else "north"
    r = row["result"]
    event, = r["events"]
    _check(row["arguments"] == dict(direction=direction) and r["observation"]["location"]["room_id"] == destination
           and event["event_type"] == "MOVE" and event["payload"] == dict(
               {"from":origin}, to=destination, direction=direction, player_id=actor, cost_paid=dict(energy=price)))


def _stewardship(prior, actor, start):
    pull, _, restore = prior[:3]
    _check(pull["arguments"] == dict(operation="HARVEST", entity_id=CACHE, amount=3))
    _check(_one(pull["result"]["events"],event_type="RESOURCE_TRANSFER")["payload"] == dict(
        kind="harvest", from_id=CACHE, to_id=actor, resource="materials", grade="REFINED", amount=5))
    for row, operation, cost in [(restore,"RESTORE",PRICE),(prior[8],"REPAIR",dict(energy=3,compute=2,storage=1))]:
        debit, update = row["result"]["events"]
        payment, change = debit["payload"], update["payload"]
        _check(row["arguments"] == dict(operation=operation,entity_id=SOLAR)
               and debit["event_type"] == "BUDGET_CONSUMED" and payment["player_id"] == actor
               and payment["reason"] == operation and payment["cost_paid"] == cost
               and update["event_type"] == "ENTITY_UPDATE" and change["entity_id"] == SOLAR
               and change["operation"] == operation)
        if operation == "RESTORE":
            _check(change["set"] == dict(condition=50,unclaimed=False,last_steward_cycle=start))
        else:
            _check(change["field"] == "condition" and change["actor_id"] == actor
                   and change["from"] == 34 and _num(change["to"]) in (49,54))


def _prior(o, prior, observer):
    actor = o["player_id"]
    plan = (["MOVE","MESSAGE","MOVE"] + ["RECHARGE"]*7 + ["MOVE","MOVE"] if observer else
            ["COMMIT","MOVE","BUILD","MESSAGE"] + ["RECHARGE"]*4 + ["COMMIT","RECHARGE","MOVE"])
    _check(type(prior) is list and [r["command"] for r in prior] == plan)
    previous = start = 0
    views = []
    for i,row in enumerate(prior):
        v = _receipt(row, actor, previous, o)
        views.append(v)
        if not i:
            start = v["cycle"]
        elapsed = min(18, max(0, i-3)*3) if observer else min(12, max(0,i-4-int(i>=8))*3)
        _check(v["cycle"] == start+elapsed)
        if row["command"] == "RECHARGE":
            _check(v["location"]["room_id"] == YARD)
            _draw(row, actor, SOLAR, views[-2]["budgets"]["energy"])
        previous = v["sequence"]
    letter = prior[1 if observer else 3]
    peer = letter["arguments"]["recipient_id"]
    _check(peer != actor and re.fullmatch(r"player\.[\w.:-]{1,120}",peer,re.ASCII))
    _sent(letter, actor, peer, OLD_REQUEST if observer else OLD_REPLY)
    if observer:
        _moved(prior[0],actor,SITE,HOME,1)
        _moved(prior[2],actor,HOME,YARD,1)
        _moved(prior[-2],actor,YARD,HOME,1)
        _moved(prior[-1],actor,HOME,SITE,1)
    else:
        _moved(prior[1],actor,HOME,YARD,2)
        _moved(prior[-1],actor,YARD,HOME,2)
        _stewardship(prior,actor,start)
    return peer, start+24, previous


def _quote(o, action, target, price, available=True):
    operation = None if action in ("MOVE","MESSAGE") else action
    rows = [a for a in o["affordances"] if a.get("target_id") == target and
            a.get("operation") == operation and a.get("action") == (
                "BUILD" if action=="RESTORE" else action)]
    if len(rows) != 1:
        return False
    a = rows[0]
    return (a["available"] is available and not {"acting_for","office_id","extent","item_id"}.intersection(a)
            and a["verb"] == ("BUILD" if action=="RESTORE" else "COMMIT" if operation else action)
            and a.get("requires",{}) == price and all(type(n) is int for n in a.get("requires",{}).values())
            and (available or a.get("reason") == "You do not have materials in hold."))


def _move(o, direction):
    destination = SITE if direction == "north" else HOME
    edge = _one(o["location"]["exits"], direction=direction)
    _check(edge["two_way"] is True and _one(o["location"]["exits"],to_room_id=destination) is edge
           and _quote(o,"MOVE",direction,dict(energy=1)) and o["budgets"]["energy"] >= 21)
    return _act("MOVE", direction=direction)


def _stock(o, solo, reserve=0):
    cache = _one(o["location"]["entities"], entity_id=CACHE)
    stock = cache["stock_amount"]
    return (cache["entity_type"] == "NODE" and cache["harvestable"] is True
            and cache["stock_resource"] == "materials" and type(stock) in (int,float)
            and math.isfinite(stock) and stock >= (13 if solo else 8+reserve)
            and _quote(o,"HARVEST",CACHE,dict(energy=2 if solo else 1,compute=1)))


def _cargo(o, count, solo):
    lots = o["material_lots"]
    return (_num(o["budgets"]["storage"],16) == (16 if solo else 15)-count and
            lots == ([dict(amount=count, material="SALVAGE_COMPOSITE", origin_room_id=HOME,
                           grade="SOUND" if solo else "REFINED")] if count else [])
            and (not count or type(lots[0]["amount"]) is int))


def _harvest(row, actor, solo, reserve=0):
    r = row["result"]
    v = r["observation"]
    amount = 9 if solo else 2+reserve
    units = 9 if solo else 4+reserve
    _check(len(r["events"]) == (3 if solo else 4))
    if not solo:
        gear = v["equipment"]["TOOL_SLOT"]
        wear = r["events"][0]
        _check(gear["archetype_id"] == "plasma_cutter" and wear["event_type"] == "ENTITY_UPDATE"
               and wear["payload"]["entity_id"] == gear["item_id"]
               and wear["payload"]["set"] == dict(condition=_num(gear["condition"],97),equipped_slot="TOOL_SLOT"))
    debit, transfer, change = r["events"][-3:]
    _check(row["arguments"] == dict(operation="HARVEST", entity_id=CACHE, amount=amount)
           and debit["event_type"] == "BUDGET_CONSUMED" and debit["payload"] == dict(
               reason="HARVEST", player_id=actor, cost_paid=dict(energy=2 if solo else 1,compute=1))
           and transfer["event_type"] == "RESOURCE_TRANSFER" and transfer["payload"] == dict(
               kind="harvest", from_id=CACHE, to_id=actor, resource="materials", amount=units,
               grade="SOUND" if solo else "REFINED")
           and change["event_type"] == "ENTITY_UPDATE" and change["payload"]["entity_id"] == CACHE
           and change["payload"]["operation"] == "HARVEST" and change["payload"]["field"] == "stock_amount"
           and change["payload"]["to"] == _one(v["location"]["entities"],entity_id=CACHE)["stock_amount"] >= 4
           and _cargo(v,units,solo))


def _machine(o):
    g = _one(o["location"]["entities"], label="generator")
    _check(g["entity_type"] == "INFRASTRUCTURE" and not g.get("in_progress") and not g.get("scar")
           and re.fullmatch(r"entity\.generator\.[a-zA-Z0-9_-]{1,64}",g["entity_id"]))
    return g["entity_id"], _num(g["condition"],100)


def _provider(o, history, peer, start, age, maintained):
    reserve = int(maintained)
    actor = o["player_id"]
    _one(o["players_here"],player_id=peer)
    message = _one(o["messages"],sender_id=peer,text=REQUEST,delivered_cycle=start)
    token = re.fullmatch(r"msg\.([1-9][0-9]{0,15})\.[a-f0-9]{8}",message["message_id"])
    _check(token and int(token[1]) < o["sequence"] and message.get("recipient_id",actor) == actor)
    target, condition = _machine(o)
    n = len(history)
    if not n:
        gear = o["equipment"]["TOOL_SLOT"]
        item, = o["inventory"]
        _check(age == 0 and item["item_id"] == gear["item_id"] and item["equipped_slot"] == "TOOL_SLOT"
               and gear["archetype_id"] == item["archetype_id"] == "plasma_cutter"
               and _num(gear["condition"]) == item["condition"] > 3 and _cargo(o,0,False)
               and (o["budgets"]["energy"] == 78 if maintained else o["budgets"]["energy"] >= 29)
               and o["budgets"]["compute"] >= 4+2*reserve
               and condition >= 50 and o["unclaimed_lines"] == NOTICE and _stock(o,False,reserve)
               and _quote(o,"RESTORE",target,dict(PRICE,storage=5),False))
        return _act("COMMIT",operation="HARVEST",entity_id=CACHE,amount=2+reserve)
    _check(history[0]["command"] == "COMMIT")
    _harvest(history[0],actor,False,reserve)
    first = history[0]["result"]["observation"]
    _check(_machine(first)[0] == target and (not maintained or first["budgets"]["energy"] == 77))
    if n == 1:
        _check(age == 0 and _cargo(o,4+reserve,False) and o["equipment"] == first["equipment"]
               and o["budgets"] == first["budgets"] and condition >= 50 and o["unclaimed_lines"] == NOTICE
               and _quote(o,"RESTORE",target,PRICE) and o["budgets"]["energy"] >= 28
               and o["budgets"]["compute"] >= 3+2*reserve)
        return _act("BUILD",operation="RESTORE",entity_id=target)
    restore = history[1]
    debit, update = restore["result"]["events"]
    v = restore["result"]["observation"]
    _check(restore["command"] == "BUILD" and restore["arguments"] == dict(operation="RESTORE",entity_id=target)
           and debit["event_type"] == "BUDGET_CONSUMED" and debit["payload"]["player_id"] == actor
           and debit["payload"]["reason"] == "RESTORE" and debit["payload"]["cost_paid"] == PRICE
           and update["event_type"] == "ENTITY_UPDATE" and update["payload"]["entity_id"] == target
           and update["payload"]["operation"] == "RESTORE" and update["payload"]["set"] == dict(
               unclaimed=False, condition=50,last_steward_cycle=start)
           and _cargo(v,reserve,False) and _cargo(o,reserve if n <= 3 else 0,False) and v["cycle"] == start
           and v["budgets"]["energy"] == first["budgets"]["energy"]-8)
    if maintained and n >= 3:
        first_draw = history[2]
        charged = first_draw["result"]["observation"]
        _check(first_draw["command"] == "RECHARGE" and charged["cycle"] == start
               and _draw(first_draw,actor,target,69) == 50 and _cargo(charged,1,False)
               and _machine(charged) == (target,48))
        if n == 3:
            _check(age == 0 and condition == 46 and o["sequence"] > charged["sequence"]
                   and not o["unclaimed_lines"] and o["budgets"]["energy"] == 73
                   and o["budgets"]["compute"] >= 2 and _quote(o,"REPAIR",target,REPAIR))
            return _act("COMMIT",operation="REPAIR",entity_id=target)
        repair = history[3]
        debit, update = repair["result"]["events"]
        v = repair["result"]["observation"]
        payment, change = debit["payload"], update["payload"]
        if "quality_bonus" in change:
            _check(_num(change["quality_bonus"]) == 5)
        gain = 15 + change.get("quality_bonus",0)
        _check(repair["command"] == "COMMIT" and repair["arguments"] == dict(operation="REPAIR",entity_id=target)
               and debit["event_type"] == "BUDGET_CONSUMED" and payment["reason"] == "REPAIR"
               and payment["player_id"] == actor and payment["cost_paid"] == REPAIR
               and all(p.get(k) is None for p in (payment,change) for k in ("acting_for","office_id","extent"))
               and update["event_type"] == "ENTITY_UPDATE" and change["entity_id"] == target
               and change["actor_id"] == actor and change["operation"] == "REPAIR"
               and change["field"] == "condition" and _num(change["from"]) == 46 and _num(change["to"]) == 46+gain
               and _machine(v) == (target,46+gain) and _cargo(v,0,False) and v["cycle"] == start
               and v["budgets"]["energy"] == 70)
        return _power(o,history[4:],v,False,start,age,target,condition,gain,1)
    return _power(o,history[2:],v,False,start,age,target,condition,0)


def _power(o, draws, previous, observer, start, age, target, condition, gain, offset=0):
    def expected(i):
        base = max(38,48-4*i) if observer else 50-4*i
        return base + (gain if i else 0)

    limit = 4 if observer else 3
    _check(offset+len(draws) <= limit)
    for i,row in enumerate(draws,offset):
        v = row["result"]["observation"]
        _check(row["command"] == "RECHARGE" and v["cycle"] == start+3*i)
        before = _draw(row,o["player_id"],target,previous["budgets"]["energy"])
        _check(before == expected(i))
        previous = v
    energy = o["budgets"]["energy"]
    _check(energy == previous["budgets"]["energy"])
    count = offset+len(draws)
    if count == limit or energy == 80 or age > count*3:
        return _move(o,"north") if observer else None
    if age < count*3:
        return None
    if condition != expected(count) or o["unclaimed_lines"] or not _quote(o,"RECHARGE",target,{}):
        return None
    return _act("RECHARGE",entity_id=target)


def _observer(o, history, peer, start, age, mode):
    solo = mode == "solo"
    actor = o["player_id"]
    _check(not o["inventory"] and not o["equipment"])
    if not history:
        _check(o["location"]["room_id"] == SITE and _cargo(o,0,True)
               and 24 <= o["budgets"]["energy"] <= 64 and o["budgets"]["compute"] >= 1)
        return _move(o,"south")
    first = history[0]
    arrival = first["result"]["observation"]
    _moved(first,actor,SITE,HOME,1)
    _check(first["command"] == "MOVE" and _cargo(arrival,0,True) and 23 <= arrival["budgets"]["energy"] <= 63)
    if len(history) == 1:
        _check(_cargo(o,0,True) and o["budgets"]["energy"] == arrival["budgets"]["energy"])
        if age or o["budgets"]["compute"] < 1:
            return _move(o,"north")
        if solo:
            if _stock(o,True):
                return _act("COMMIT",operation="HARVEST",entity_id=CACHE,amount=9)
        elif (sum(p["player_id"]==peer for p in o["players_here"]) == 1
              and _quote(o,"MESSAGE",peer,dict(compute=1)) and o["unclaimed_lines"] == NOTICE
              and _machine(o)[1] >= 50):
            return _act("MESSAGE",recipient_id=peer,text=REQUEST)
        return _move(o,"north")
    second = history[1]
    v = second["result"]["observation"]
    _check(v["cycle"] == start)
    if solo:
        _check(len(history)==2 and second["command"] == "COMMIT")
        _harvest(second,actor,True)
        burns = min(9,age)
        _check(_cargo(o,9-burns,True) and v["budgets"]["energy"] == arrival["budgets"]["energy"]-2
               and o["budgets"]["energy"] == min(80,v["budgets"]["energy"]+2*burns))
        return _move(o,"north") if age >= 10 else None
    _check(second["command"] == "MESSAGE" and _cargo(o,0,True)
           and v["budgets"]["energy"] == arrival["budgets"]["energy"])
    _sent(second,actor,peer,REQUEST)
    target, condition = _machine(o)
    _check(_machine(v)[0] == target)
    draws = history[2:]
    gain = 0
    # A second draw needs evidence of the repair at its due cycle. If that
    # cycle passed without a draw, let _power verify the first receipt and
    # route home even if Atlas never repaired or never drew again.
    if mode == "maintained" and draws and (len(draws) > 1 or age == 3):
        seen = condition if len(draws)==1 else _num(draws[1]["result"]["events"][0]["payload"]["from"])
        gain = seen - 44
        _check(gain in (15,20))
    return _power(o,draws,v,True,start,age,target,condition,gain)


def decide(observation, history, job_role, mode, prior):
    """Return one proposal or abstain. The authority settles all effects."""
    try:
        o = observation
        _check(job_role in ("observer","provider") and mode in ("cooperative","solo","maintained")
               and o["in_world"] is True and o["trades"] == [] and type(history) is list
               and len(history) <= 7 and re.fullmatch(r"player\.[\w.:-]{1,120}",o["player_id"],re.ASCII))
        observer = job_role == "observer"
        if not observer and mode == "solo":
            return None
        cycle = _num(o["cycle"])
        _num(o["sequence"])
        _num(o["budgets"]["energy"],80)
        _num(o["budgets"]["compute"],64)
        peer, earliest, previous = _prior(o,prior,observer)
        start = history[0]["result"]["observation"]["cycle"] if history else cycle
        _check(earliest <= start <= cycle < earliest+16 and previous < o["sequence"])
        if history and history[-1]["command"] == "MOVE" and history[-1]["arguments"] == dict(direction="north"):
            return None
        for row in history:
            v = _receipt(row,o["player_id"],previous,o)
            _check(v["location"]["room_id"] == HOME)
            previous = v["sequence"]
        if observer and not history:
            return _observer(o,history,peer,start,0,mode)
        _check(o["location"]["room_id"] == HOME)
        if observer:
            return _observer(o,history,peer,start,cycle-start,mode)
        return _provider(o,history,peer,start,cycle-start,mode=="maintained")
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, OverflowError):
        return None
