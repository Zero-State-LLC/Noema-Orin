"""A single scoped two-resident visit. Only the host commits paid history."""
import math
import re

from .radio_policy import CACHE, HOME, SITE, _check, _number, _one, _quote

YARD, GEN = HOME+".yard", "infra.entry.yard.generator"
REQUEST = "Can you restore Solar Yard for four charges?"
REPLY = "Solar Yard restored. Four charges available."
UNCLAIMED = ["The generator is unclaimed."]
COST = dict(energy=8, compute=3, storage=4, influence=0)


def _do(command, **arguments):
    return dict(command=command, arguments=arguments)


SOUTH = _do("MOVE", direction="south")
NORTH = _do("MOVE", direction="north")
GET = _do("COMMIT", operation="HARVEST", entity_id=CACHE, amount=2)
RESTORE = _do("BUILD", operation="RESTORE", entity_id=GEN)
CHARGE = _do("RECHARGE", entity_id=GEN)


def _route(o, target, north=False, cost=1):
    direction = "north" if north else "south"
    exits = o["location"]["exits"]
    edge = _one(exits, direction=direction)
    _check(edge["two_way"] is True and _one(exits, to_room_id=target) is edge)
    _quote(o, "MOVE", direction, dict(energy=cost))
    _check(_number(o["budgets"]["energy"]) >= 20+cost)
    return NORTH if north else SOUTH


def _message(o, sender, text, after):
    matches = [r for r in o["messages"] if r["sender_id"] == sender and r["text"] == text]
    if not matches:
        return None
    row, = matches
    token = re.fullmatch(r"msg\.([1-9][0-9]{0,15})\.[0-9a-f]{8}",row["message_id"])
    _check(token and after < int(token[1]) < o["sequence"]
           and row.get("recipient_id", o["player_id"]) == o["player_id"])
    return _number(row["delivered_cycle"])


def _generator(o):
    g = _one(o["location"]["entities"], entity_id=GEN)
    _check(g["entity_type"] == "INFRASTRUCTURE" and g["label"] == "generator"
           and not g.get("scar") and not g.get("in_progress"))
    return _number(g["condition"], 100)


def _peer(o, target):
    _check(target != o["player_id"] and re.fullmatch(r"player\.[\w.:-]{1,120}",target,re.ASCII))
    _one(o["players_here"],player_id=target)
    return target


def _contact(o):
    # A general ability to message a neighbor does not identify a steward.
    try:
        _check(o["location"]["room_id"] == HOME)
        offer = _one(o["affordances"],action="MESSAGE",subject_id=GEN)
        peer = _peer(o,offer["target_id"])
        _quote(o,"MESSAGE",peer,dict(compute=1))
        return peer
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def _requester(o):
    _check(o["location"]["room_id"] == HOME)
    request = _one(o["messages"],text=REQUEST,delivered_cycle=o["cycle"])
    peer = _peer(o,request["sender_id"])
    _check(_message(o,peer,REQUEST,0) == o["cycle"])
    return peer


def _letter(peer, text):
    _check(peer is not None)
    return _do("MESSAGE",recipient_id=peer,text=text)


def _history(o, rows, scout, peer):
    plan = [SOUTH, _letter(peer,REQUEST) if peer else None, SOUTH] if scout else [
        GET, SOUTH, RESTORE, _letter(peer,REPLY)]
    _check(type(rows) is list and len(rows) <= len(plan)+4+1)
    previous, cycle, draws = 0, 0, 0
    views = []
    for i,row in enumerate(rows):
        r = row["result"]
        v = r["observation"]
        actor = o["player_id"]
        _check(r["ok"] is True and r["settled"] is True and v["in_world"] is True
               and v["player_id"] == r["provenance"]["player_id"] == actor
               and previous < _number(v["sequence"]) <= o["sequence"]
               and cycle <= _number(v["cycle"]) <= o["cycle"])
        previous,cycle = v["sequence"],v["cycle"]
        events = r["events"]
        _check(events and events[-1]["sequence"] == previous)
        cmd = _do(row["command"], **row["arguments"])
        if cmd == NORTH:
            _check(scout and i == len(rows)-1 and v["location"]["room_id"] == HOME)
        elif i < len(plan):
            _check(cmd == plan[i])
        else:
            _check(cmd == CHARGE and draws < 4)
            e = _one(events,event_type="ENTITY_UPDATE")["payload"]
            _check(e["operation"] == "RECHARGE" and e["entity_id"] == GEN and e["actor_id"] == actor
                   and e["from"]-2 == e["to"] == _generator(v) and 1 <= _number(e["energy_delta"]) <= 4)
            draws += 1
        if cmd["command"] == "MESSAGE":
            sent = _one(events,event_type="MESSAGE")["payload"]
            delivered = _one(events,event_type="MESSAGE_DELIVERED")["payload"]
            _check(sent["sender_id"] == actor and sent["recipient_id"] == delivered["recipient_id"] ==
                   cmd["arguments"]["recipient_id"] and sent["text"] == cmd["arguments"]["text"]
                   and sent["delayed"] is False and sent["cost_paid"] == dict(compute=1)
                   and sent["message_id"] == delivered["message_id"] and delivered["delivered_cycle"] == cycle)
        elif cmd == RESTORE:
            paid = _one(events,event_type="BUDGET_CONSUMED")["payload"]
            changed = _one(events,event_type="ENTITY_UPDATE")["payload"]
            _check(paid["reason"] == "RESTORE" and paid["player_id"] == actor and paid["cost_paid"] == COST
                   and changed["entity_id"] == GEN and changed["operation"] == "RESTORE"
                   and changed["set"]["condition"] == _generator(v) == 50 and changed["set"]["unclaimed"] is False)
        elif cmd == GET:
            transfer = _one(events,event_type="RESOURCE_TRANSFER")["payload"]
            _check(transfer["from_id"] == CACHE and transfer["to_id"] == actor and transfer["kind"] == "harvest"
                   and transfer["grade"] == "REFINED" and transfer["amount"] == 4)
        elif cmd in (NORTH,SOUTH):
            move = _one(events,event_type="MOVE")["payload"]
            _check(move["player_id"] == actor and move["direction"] == cmd["arguments"]["direction"]
                   and move["to"] == v["location"]["room_id"])
        views.append(v)
    return views, draws


def _decide(o, history, role):
    actor = o["player_id"]
    _check(role in ("observer","provider") and o["in_world"] is True and o["trades"] == []
           and re.fullmatch(r"player\.[\w.:-]{1,120}",actor,re.ASCII))
    scout = role == "observer"
    c, seq = _number(o["cycle"]), _number(o["sequence"])
    energy,compute = _number(o["budgets"]["energy"],80),_number(o["budgets"]["compute"],64)
    room = o["location"]["room_id"]
    # Once either participant travels, the offer and co-presence can disappear.
    # Anchor the conversation to the first paid Civic observation, never a roster.
    initial = history[0]["result"]["observation"] if history else o
    peer = _contact(initial) if scout else _requester(initial)
    views, draws = _history(o,history,scout,peer)
    n = len(views)
    loaded = not scout and n in (1,2)
    lots = [dict(material="SALVAGE_COMPOSITE",grade="REFINED",amount=4,origin_room_id=HOME)] if loaded else []
    _check(o["material_lots"] == lots and _number(o["budgets"]["storage"]) == 15+scout-4*loaded)
    if scout:
        _check(o["inventory"] == [] and o["equipment"] == {})
        if not n:
            _check(room == SITE and 24 <= energy <= 40 and compute >= 1)
            return _route(o,HOME)
        if history[-1]["arguments"] == NORTH["arguments"]:
            _check(room == HOME)
            return _route(o,SITE,True)
        if n == 1:
            _check(room == HOME and c == views[0]["cycle"])
            if energy < 23 or compute < 1 or not peer or _contact(o) != peer:
                return _route(o,SITE,True)
            _check(o["unclaimed_lines"] == UNCLAIMED)
            _route(o,YARD)
            return _letter(peer,REQUEST)
        if n == 2:
            _check(room == HOME)
            reply = _message(o,peer,REPLY,views[1]["sequence"])
            if reply == c and c <= views[1]["cycle"]+2:
                return _route(o,YARD)
            return _route(o,SITE,True) if c >= views[1]["cycle"]+2 else None
    elif n == 0:
        _check(room == HOME and energy >= 33 and compute >= 5 and o["unclaimed_lines"] == UNCLAIMED)
        tool = o["equipment"]["TOOL_SLOT"]
        item = _one(o["inventory"], item_id=tool["item_id"])
        _check(item["equipped_slot"] == "TOOL_SLOT" and item["archetype_id"] == tool["archetype_id"] == "plasma_cutter"
               and _number(item["condition"]) == _number(tool["condition"]) > 3)
        cache = _one(o["location"]["entities"],entity_id=CACHE)
        stock = cache["stock_amount"]
        _check(cache["entity_type"] == "NODE" and cache["stock_resource"] == "materials"
               and cache["harvestable"] is True and type(stock) in (float,int) and math.isfinite(stock) and stock >= 8)
        _quote(o,"HARVEST",CACHE,dict(energy=1,compute=1))
        _route(o,YARD,cost=2)
        return GET
    elif n == 1:
        _check(room == HOME and c == views[0]["cycle"] and energy >= 32 and compute >= 4)
        return _route(o,YARD,cost=2)
    _check(room == YARD)
    if not scout and n == 2:
        _check(c == views[0]["cycle"] and energy >= 30 and compute >= 4
               and o["unclaimed_lines"] == UNCLAIMED and _generator(o) > 0)
        a = _one(o["affordances"],action="BUILD",operation="RESTORE",target_id=GEN)
        _check(a["verb"] == "BUILD" and a["available"] is True and a["requires"] == COST
               and not {"acting_for","office_id","item_id","extent"}.intersection(a))
        return RESTORE
    start = views[2]["cycle"]
    if not scout and n == 3:
        _check(c == start and compute >= 1 and not o["unclaimed_lines"] and _generator(o) == 50)
        return _letter(peer,REPLY)
    if draws == 4 or c >= start+10:
        return _route(o,HOME,True,cost=1 if scout else 2)
    if c != start+draws*3:
        return None
    _check(not o["unclaimed_lines"] and 25 <= _generator(o) <= 50 and energy < 80)
    a = _one(o["affordances"],action="RECHARGE",target_id=GEN)
    _check(a["available"] is True and a["verb"] == "COMMIT" and a["operation"] == "RECHARGE"
           and not a.get("requires") and not {"acting_for","office_id","item_id","extent"}.intersection(a))
    return CHARGE


def decide(o, history, role):
    """Use personal receipts only. Absence of a proposal leaves normal WAIT scheduling intact."""
    try:
        d = _decide(o,history,role)
        return dict(command=d["command"],arguments=d["arguments"].copy()) if d else None
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError):
        return None
