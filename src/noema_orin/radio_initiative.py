"""One isolated survey before relay/1. Only the host can confirm payment and advance memory."""
import math
import re

from .radio_policy import (CACHE, FLOOR, HOME, ORDER, RELAY, SITE,
                           _action, _check, _number, _one, _quote)

# Preserve three optional relief trips after paying for the survey and order.
RESERVE_ENERGY = FLOOR + 3 * 10
MIN_COMPUTE = 1 + 3 * 3


def _home_peer(o):
    peer, = o["players_here"]
    target = peer["player_id"]
    _check(target != o["player_id"] and re.fullmatch(r"player\.[\w.:-]{1,120}", target, re.ASCII))
    cache = _one(o["location"]["entities"], entity_id=CACHE)
    stock = cache["stock_amount"]
    # The peer independently checks its own authority and supply. This stock
    # reading is evidence of feasibility, never a reservation on its behalf.
    _check(cache["entity_type"] == "NODE" and cache["stock_resource"] == "materials"
           and cache["harvestable"] is True and type(stock) in (int, float)
           and math.isfinite(stock) and stock >= 4+4)
    _quote(o, "HARVEST", CACHE, dict(energy=2, compute=1))
    _quote(o, "MESSAGE", target, dict(compute=1))
    return target


def _decide(o, memory):
    _check(type(memory) is dict and o["in_world"] is True)
    cycle, seq = _number(o["cycle"]), _number(o["sequence"])
    actor = o["player_id"]
    _check(re.fullmatch(r"player\.[\w.:-]{1,120}", actor, re.ASCII))
    phase = memory["phase"] if memory else "new"
    if memory:
        _check(phase in ("inspect", "return") and memory["actor"] == actor
               and _number(memory["cycle"]) == cycle and _number(memory["sequence"]) < seq)
    remaining = {"new": 2, "inspect": 1, "return": 0}[phase]
    b = o["budgets"]
    _check(_number(b["energy"], 80) >= RESERVE_ENERGY+remaining and _number(b["compute"], 64) >= MIN_COMPUTE
           and _number(b["storage"]) == 16 and o["material_lots"] == [] and o["inventory"] == []
           and o["equipment"] == {} and o["trades"] == [])
    loc = o["location"]
    home = phase != "inspect"
    _check(loc["room_id"] == (HOME if home else SITE))
    direction, destination = ("north", SITE) if home else ("south", HOME)
    edge = _one(loc["exits"], direction=direction)
    _check(edge["two_way"] is True and _one(loc["exits"], to_room_id=destination) is edge)
    _quote(o, "MOVE", direction, dict(energy=1))
    m = dict(memory, actor=actor, cycle=cycle, sequence=seq)

    if phase == "new":
        m["peer"] = _home_peer(o)
        return _action(m, "inspect", "MOVE", direction=direction)
    if phase == "inspect":
        _check(o["players_here"] == [])
        relay = _one(loc["entities"], entity_id=RELAY)
        _check(relay["entity_type"] == "INFRASTRUCTURE" and not relay.get("scar")
               and not relay.get("in_progress") and not relay.get("unclaimed"))
        m["condition"] = _number(relay["condition"], 100)
        if m["condition"] == 0:
            _check(relay["repairable"] is True)
            _quote(o, "REPAIR", RELAY, dict(energy=3, compute=2, storage=1), available=False)
        return _action(m, "return", "MOVE", direction=direction)

    _check(_home_peer(o) == m["peer"])
    if _number(m["condition"], 100) != 0:
        return _action(m, "complete")
    return _action(m, "ordered", "MESSAGE", recipient_id=m["peer"], text=ORDER)


def decide(observation, memory):
    """Start with {}. Stop at MESSAGE or WAIT, including deferred proposals."""
    try:
        return _decide(observation, memory)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
        return _action(memory if type(memory) is dict else {}, "deferred")
