"""Bounded personal relay handoff. Commit proposed memory only on matching receipts."""
import math
import re

from .radio_policy import CACHE, FLOOR, HOME, RELAY, SITE, _action, _check, _number, _one, _quote
from .radio_relief import _loss

REQUEST = "Relay Quarter duty complete. Can you take over repairs?"
ACCEPT = "I accept Relay Quarter repair duty."


def _receipt(r, actor, settled):
    view = r["observation"]
    _check(r["ok"] is True and r["settled"] is settled and view["in_world"] is True
           and view["player_id"] == actor == r["provenance"]["player_id"])
    events = r["events"]
    _check(type(events) is list and all(_number(e["sequence"]) == view["sequence"]-i
                                      for i, e in enumerate(reversed(events))))
    return events


def _received(o, peer, text, cycle, after):
    rows = [r for r in o["messages"] if r["sender_id"] == peer and _number(r["delivered_cycle"]) == cycle]
    if len(rows) != 1:
        return False
    row, = rows
    match = re.fullmatch(r"msg\.([1-9][0-9]{0,15})\.[0-9a-f]{8}", row["message_id"])
    return (row["text"] == text and row.get("recipient_id", o["player_id"]) == o["player_id"]
            and bool(match) and after < int(match[1]) < o["sequence"])


def _send(m, text):
    m["outgoing"] = text
    return _action(m, "sending", "MESSAGE", recipient_id=m["peer"], text=text)


def _sent(m, events):
    sent, delivered = events
    p = sent["payload"]
    _check(sent["event_type"] == "MESSAGE" and p["sender_id"] == m["actor"]
           and p["recipient_id"] == m["peer"] and p["text"] == m["outgoing"]
           and p["delayed"] is False and p["cost_paid"] == {"compute": 1}
           and re.fullmatch(r"msg\."+str(sent["sequence"])+r"\.[0-9a-f]{8}", p["message_id"])
           and delivered["event_type"] == "MESSAGE_DELIVERED"
           and delivered["payload"] == dict(message_id=p["message_id"], recipient_id=m["peer"],
                                             delivered_cycle=m["cycle"]))
    text = m.pop("outgoing")
    if text == REQUEST:
        return _action(m, "requested")
    if text == ACCEPT:
        return _action(m, "ready")
    m["reports"] += 1
    return _action(m, "observe")


def _site(o):
    site = _one(o["location"]["entities"], entity_id=RELAY)
    _check(site["entity_type"] == "INFRASTRUCTURE" and not site.get("scar")
           and not site.get("in_progress") and not site.get("unclaimed"))
    return _number(site["condition"], 100)


def _scout(o, m, closing, previous, can_send):
    c = m["cycle"]
    condition = _site(o)
    phase = m["phase"]
    m["condition"] = condition
    if phase == "watch":
        if condition == 60 and can_send:
            return _send(m, REQUEST)
        return _action(m, "inactive")
    if phase == "requested":
        accepted = _received(o, m["peer"], ACCEPT, c-1, previous)
        return _action(m, "observe" if accepted else "inactive")
    _check(phase == "observe")
    damage = m.pop("damage", None)
    if condition == 45:
        m["damage"] = c
    elif condition == 60 and damage == c-1 and can_send and _site(closing["observation"]) == 45:
        return _send(m, f"Relay Quarter inspection at cycle {c}. Condition 60.")
    return _action(m, "observe")


def _stock(o):
    cache = _one(o["location"]["entities"], entity_id=CACHE)
    stock = cache["stock_amount"]
    _check(cache["entity_type"] == "NODE" and cache["stock_resource"] == "materials"
           and cache["harvestable"] is True and type(stock) in (int, float)
           and math.isfinite(stock) and stock >= 0)
    return stock


def _route(o, north, energy):
    side, target = ("north", SITE) if north else ("south", HOME)
    exits = o["location"]["exits"]
    edge = _one(exits, direction=side)
    _check(edge["two_way"] is True and _one(exits, to_room_id=target) is edge)
    _quote(o, "MOVE", side, dict(energy=energy))


def _paid(events, m, reason, cost):
    first = events[0]
    p = first["payload"]
    _check(first["event_type"] == "BUDGET_CONSUMED" and p["player_id"] == m["actor"]
           and p["reason"] == reason and p["cost_paid"] == cost and not p.get("acting_for")
           and not p.get("office_id") and all(type(v) is int for v in p["cost_paid"].values()))


def _harvest(o, m, amount):
    _quote(o, "HARVEST", CACHE, dict(energy=2, compute=1))
    return _action(m, "collect" if amount == 1 else "refuel", "COMMIT",
                   operation="HARVEST", entity_id=CACHE, amount=amount)


def _collected(events, m, amount):
    _paid(events, m, "HARVEST", dict(energy=2, compute=1))
    _, transfer, update = events
    p, u = transfer["payload"], update["payload"]
    _check(transfer["event_type"] == "RESOURCE_TRANSFER" and p["kind"] == "harvest"
           and p["from_id"] == CACHE and p["to_id"] == m["actor"] and p["resource"] == "materials"
           and p["grade"] == "SOUND" and _number(p["amount"]) == amount
           and update["event_type"] == "ENTITY_UPDATE" and u["entity_id"] == CACHE
           and u["field"] == "stock_amount" and u["operation"] == "HARVEST" and u["to"] >= 4)


def _moved(events, actor, north):
    event, = events
    p = event["payload"]
    _check(event["event_type"] == "MOVE" and p["player_id"] == actor
           and (p["from"], p["to"], p["direction"]) ==
           ((HOME, SITE, "north") if north else (SITE, HOME, "south"))
           and p["cost_paid"] == dict(energy=2 if north else 1))


def _keeper(o, m, events, loss, closing, energy, compute):
    phase = m["phase"]
    reserve = m["succession"] == "reserve"
    fuel = reserve or m["succession"] == "fuel"
    if phase == "fuel":
        burn = _one(closing["events"], event_type="BUDGET_CONSUMED")["payload"]
        _check(burn["player_id"] == m["actor"] and burn["reason"] == "WAIT_FUEL"
               and burn["cost_paid"] == {"storage": 1} and _number(burn["energy_gained"]) == 2
               and energy == m["fuel_energy"]+2)
        m["fuel_energy"] = energy
        m["remaining_fuel"] -= 1
        if m["remaining_fuel"]:
            return _action(m, "fuel")
        return _action(m, "ready")
    if phase in ("idle", "ready"):
        if phase == "ready":
            if loss <= m["last_alert"]:
                return _action(m, "ready")
            m["last_alert"] = loss
        funded = energy >= FLOOR+8+2*fuel and compute >= 3+fuel+(phase == "idle") and _stock(o) >= 5
        if not funded:
            m["skips"] += 1
            return _action(m, "ready" if phase == "ready" else "inactive")
        _route(o, True, 1)
        _quote(o, "HARVEST", CACHE, dict(energy=2, compute=1))
        if phase == "idle":
            if _received(o, m["peer"], REQUEST, m["cycle"], closing["observation"]["sequence"]):
                return _send(m, ACCEPT)
            return _action(m, "inactive")
        return _harvest(o, m, 1)
    if phase == "collect":
        _collected(events, m, 1)
        _check(energy >= FLOOR+6 and compute >= 2)
        _route(o, True, 2)
        return _action(m, "arrive", "MOVE", direction="north")
    if phase == "arrive":
        _moved(events, m["actor"], True)
        _route(o, False, 2)
        _check(_site(o) == 45 and energy >= FLOOR+4 and compute >= 2
               and _one(o["location"]["entities"], entity_id=RELAY)["repairable"] is True)
        _quote(o, "REPAIR", RELAY, dict(energy=3, compute=2, storage=1))
        return _action(m, "verify", "COMMIT", operation="REPAIR", entity_id=RELAY)
    if phase == "verify":
        _paid(events, m, "REPAIR", dict(energy=3, compute=2, storage=1))
        _, update = events
        u = update["payload"]
        _check(update["event_type"] == "ENTITY_UPDATE" and u["actor_id"] == m["actor"]
               and u["entity_id"] == RELAY and u["field"] == "condition" and u["operation"] == "REPAIR"
               and u["from"] == 45 and u["to"] == _site(o) == 60 and energy >= FLOOR+1)
        _route(o, False, 1)
        return _action(m, "return", "MOVE", direction="south")
    if phase == "return":
        _moved(events, m["actor"], False)
        m["services"] += 1
        if reserve and energy > 62:
            return _action(m, "ready")
        if fuel and energy >= FLOOR+2 and compute >= 1 and _stock(o) >= 9:
            # At most nine burns restore the cost of two trips and one pull.
            amount = 9 if reserve and _stock(o) >= 13 else 5
            if reserve:
                m.update(batch=amount, expected_energy=energy-2)
            return _harvest(o, m, amount)
        return _action(m, "ready")
    _check(phase == "refuel" and fuel)
    amount = m.pop("batch") if reserve else 5
    if reserve:
        _check(energy == _number(m.pop("expected_energy"), 60) and energy >= FLOOR)
    _collected(events, m, amount)
    m.update(remaining_fuel=amount, fuel_energy=energy)
    return _action(m, "fuel")


def _decide(o, memory, prior, closing, mode):
    _check(type(memory) is dict and mode in ("fuel", "finite", "reserve") and prior["observation"] == o)
    m = memory.copy()
    actor, c, seq = o["player_id"], _number(o["cycle"]), _number(o["sequence"])
    phase = m["phase"]
    _check(m["actor"] == actor)
    if "succession" not in m:
        if phase == "watch":
            _check(m["repairs"] == 7 and m["remaining"] == 0 and m["condition"] == 60)
            m.update(peer=m["recipient"], role="observer", seq=m["sequence"])
        else:
            _check(phase == "idle" and m["alerts"] == 3)
            m["role"] = "maintainer"
        m.update(succession=mode, services=0, reports=0, skips=0, last_alert=0)
    _check(m["succession"] == mode and m["peer"] != actor
           and all(re.fullmatch(r"player\.[\w.:-]{1,120}", who, re.ASCII) for who in (actor, m["peer"])))
    if phase in ("inactive", "deferred"):
        return _action(m, phase)
    keeper = m["role"] == "maintainer"
    _check(keeper or m["role"] == "observer")
    previous = _number(m["seq"])
    paid = phase in ("sending", "collect", "arrive", "verify", "return", "refuel")
    events = _receipt(prior, actor, paid)
    _check((bool(events) == paid) and seq > previous and c == _number(m["cycle"])+int(not paid))
    m.update(cycle=c, seq=seq)
    b = o["budgets"]
    energy, compute = _number(b["energy"], 80), _number(b["compute"], 64)
    cargo = 1 if phase in ("collect", "arrive") else 5 if phase == "refuel" else 0
    if phase == "refuel" and mode == "reserve":
        cargo = _number(m["batch"])
        _check(cargo in (5, 9))
    if phase == "fuel":
        _check(mode != "finite" and 1 <= _number(m["remaining_fuel"], 9 if mode == "reserve" else 5))
        cargo = m["remaining_fuel"]-1
    lots = [dict(material="SALVAGE_COMPOSITE", grade="SOUND", origin_room_id=HOME, amount=cargo)] if cargo else []
    home = keeper and phase not in ("arrive", "verify")
    _check(o["location"]["room_id"] == (HOME if home else SITE)
           and o["inventory"] == [] and o["trades"] == [] and o["equipment"] == {}
           and _number(b["storage"]) == 16-cargo and o["material_lots"] == lots
           and (not cargo or type(o["material_lots"][0]["amount"]) is int))
    if phase == "sending":
        return _sent(m, events)
    if keeper:
        if phase == "fuel":
            # Fuel consumption settles. Empty, observation-only closes do not.
            wait = _receipt(closing, actor, True)[0]
            p = wait["payload"]
            close = closing["observation"]
            _check(wait["event_type"] == "WAIT" and p["player_id"] == actor
                   and p["cycle_committed"] is True and _number(p["cycles"]) == 1
                   and _number(p["wait_until_cycle"]) == _number(p["world_cycle"]) == close["cycle"] == c
                   and previous < wait["sequence"] <= close["sequence"] <= seq
                   and close["location"]["room_id"] == HOME
                   and close["material_lots"] == lots and close["budgets"]["energy"] == energy)
            if mode == "reserve":
                _check(close["budgets"]["storage"] == 16-cargo)
            return _keeper(o, m, events, 0, closing, energy, compute)
        loss = _loss(closing, actor, c, 0, seq)
        if paid:
            _check(loss == m["last_alert"] > 0)
        return _keeper(o, m, events, loss, closing, energy, compute)
    wait = _receipt(closing, actor, False)[0]
    p = wait["payload"]
    _check(wait["event_type"] == "WAIT" and p["player_id"] == actor and p["cycle_committed"] is False
           and p["cycles"] == 1 and p["wait_until_cycle"] == c and p["world_cycle"] == c-1
           and closing["observation"]["cycle"] == c-1 and previous <= closing["observation"]["sequence"] < seq)
    return _scout(o, m, closing, previous, energy >= FLOOR and compute >= 1)


def decide(o, memory, prior, closing, mode):
    """Use only this resident's prior duty, latest result and last WAIT."""
    try:
        return _decide(o, memory, prior, closing, mode)
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError):
        return _action(memory if type(memory) is dict else {}, "deferred")
