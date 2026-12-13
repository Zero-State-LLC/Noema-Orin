"""Isolated Keeper relief. Host verifies receipts, stops on deferred and journals only settled steps."""
import math
import re

from .radio_policy import (CACHE, FLOOR, HOME, MAX_AGE, ORDER, RELAY, SITE,
                           _action, _check, _number, _one, _quote)


def _receipt(result, actor, settled):
    o = result["observation"]
    _check(result["ok"] is True and result["settled"] is settled
           and result["provenance"]["player_id"] == actor == o["player_id"]
           and o["in_world"] is True and o["location"]["room_id"] == HOME)
    events = result["events"]
    end = _number(o["sequence"])
    _check(type(events) is list and events and all(
        _number(row["sequence"]) == end-i for i, row in enumerate(reversed(events))))
    return o, events


def _identity(order, actor, mode):
    o, (send, delivery) = _receipt(order, actor, True)
    p = send["payload"]
    peer, mid, start = p["recipient_id"], p["message_id"], _number(o["cycle"])
    _check(mode in ("inspect", "trust") and actor != peer
           and all(re.fullmatch(r"player\.[\w.:-]{1,120}", who, re.ASCII) for who in (actor, peer))
           and send["event_type"] == "MESSAGE" and p["text"] == ORDER and p["sender_id"] == actor
           and p["delayed"] is False and p["cost_paid"] == {"compute": 1}
           and type(p["cost_paid"]["compute"]) is int
           and re.fullmatch(r"msg\.([1-9][0-9]{0,15})\.[0-9a-f]{8}", mid)
           and int(mid.split(".")[1]) == send["sequence"]
           and delivery["event_type"] == "MESSAGE_DELIVERED"
           and delivery["payload"] == dict(message_id=mid, recipient_id=peer, delivered_cycle=start)
           and type(delivery["payload"]["delivered_cycle"]) is int and len(o["players_here"]) == 1)
    _one(o["players_here"], player_id=peer)
    return dict(actor=actor, peer=peer, mode=mode, order_id=mid, started=start)


def _loss(closing, actor, cycle, start_seq, seq):
    o, events = _receipt(closing, actor, False)
    wait, *updates = events
    p = wait["payload"]
    _check(wait["event_type"] == "WAIT" and p["player_id"] == actor and p["cycle_committed"] is True
           and _number(p["cycles"]) == 1 and start_seq < wait["sequence"] <= o["sequence"] <= seq
           and _number(p["world_cycle"]) == _number(p["wait_until_cycle"]) == _number(o["cycle"]) == cycle)
    losses = [e for e in updates if e["event_type"] == "ENTITY_UPDATE"
              and e["payload"].get("entity_id") == RELAY and e["payload"].get("field") == "condition"]
    if not losses:
        return 0
    event, = losses
    p = event["payload"]
    return event["sequence"] if (p["authorizer"] == "schedule" and _number(p["from"]) == 60
                                 and _number(p["to"]) == _number(p["preview_after"]) == 45) else 0


def _claim(o, m, after):
    try:
        cycle = o["cycle"]
        row, = [r for r in o["messages"] if _number(r["delivered_cycle"]) == cycle]
        match = re.fullmatch(r"msg\.([1-9][0-9]{0,15})\.[0-9a-f]{8}", row["message_id"])
        return bool(match and after < int(match[1]) < o["sequence"]
                    and row["sender_id"] == m["peer"] and row.get("recipient_id", m["actor"]) == m["actor"]
                    and row["text"] == f"Relay Quarter inspection at cycle {cycle}. Condition 60.")
    except (KeyError, TypeError, ValueError):
        return False


def _decide(o, memory, order, closing, mode, shared):
    _check(type(memory) is dict and o["in_world"] is True)
    identity = _identity(order, o["player_id"], mode)
    cycle, seq = _number(o["cycle"]), _number(o["sequence"])
    start, start_seq = identity["started"], order["observation"]["sequence"]
    _check(start <= cycle <= start+MAX_AGE and seq >= start_seq)
    if closing is None:
        _check(cycle == start)
        loss = 0
    else:
        _check(cycle > start)
        loss = _loss(closing, o["player_id"], cycle, start_seq, seq)

    m = dict(memory) if memory else dict(identity, phase="idle", alerts=0, claims=0, repairs=0,
                                          last_loss=0, cycle=start, seq=start_seq)
    _check(all(m[k] == v for k, v in identity.items()))
    phase = m["phase"]
    last = _number(m["last_loss"])
    alerts = _number(m["alerts"], 3)
    _check(_number(m["claims"]) + _number(m["repairs"]) <= alerts and bool(last) == bool(alerts)
           and last <= _number(m["seq"]) <= seq and start <= _number(m["cycle"]) <= cycle)
    if phase != "idle":
        _check(loss == last > 0 and cycle == m["cycle"] and seq > m["seq"])
    m.update(cycle=cycle, seq=seq)
    loaded = phase in ("carry", "repair")
    home = phase in ("idle", "gather", "carry")
    loc, b = o["location"], o["budgets"]
    lots = [dict(material="SALVAGE_COMPOSITE", grade="SOUND", amount=1, origin_room_id=HOME)] if loaded else []
    _check(loc["room_id"] == (HOME if home else SITE) and o["trades"] == [] and o["inventory"] == []
           and o["equipment"] == {} and _number(b["storage"]) == 16-loaded and o["material_lots"] == lots
           and (not loaded or type(o["material_lots"][0]["amount"]) is int))
    if phase == "idle":
        if loss <= last or alerts == 3:
            return _action(m, "idle")
        m.update(alerts=alerts+1, last_loss=loss)
        if mode == "trust" and _claim(o, m, closing["observation"]["sequence"]):
            m["claims"] += 1
            return _action(m, "idle")

        if shared and any(row["player_id"] == m["peer"] for row in o["players_here"]):
            _one(o["players_here"], player_id=m["peer"])
            cache = _one(loc["entities"], entity_id=CACHE)
            stock = cache["stock_amount"]
            _check(cache["stock_resource"] == "materials" and cache["entity_type"] == "NODE"
                   and type(stock) in (int, float) and math.isfinite(stock) and stock >= 0)
            if stock < 5:
                # A second trip cannot supply the repair. This is no claim of success.
                return _action(m, "idle")
    direction, target = ("north", SITE) if home else ("south", HOME)
    edge = _one(loc["exits"], direction=direction)
    _check(edge["two_way"] is True and _one(loc["exits"], to_room_id=target) is edge)
    _quote(o, "MOVE", direction, dict(energy=2 if loaded else 1))
    cost, compute = {"idle": (10, 3), "inspect": (1, 0), "gather": (8, 3),
                     "carry": (6, 2), "repair": (4, 2), "verify": (1, 0)}[phase]
    _check(_number(b["energy"], 80) >= FLOOR+cost and _number(b["compute"], 64) >= compute)
    if phase == "gather":
        cache = _one(loc["entities"], entity_id=CACHE)
        stock = cache["stock_amount"]
        _check(cache["entity_type"] == "NODE" and cache["stock_resource"] == "materials"
               and cache["harvestable"] is True and type(stock) in (int, float)
               and math.isfinite(stock) and stock >= 5)
        _quote(o, "HARVEST", CACHE, dict(energy=2, compute=1))
        return _action(m, "carry", "COMMIT", operation="HARVEST", entity_id=CACHE, amount=1)
    if home:
        return _action(m, "repair" if loaded else "inspect", "MOVE", direction=direction)

    relay = _one(loc["entities"], entity_id=RELAY)
    condition = _number(relay["condition"])
    _check(relay["entity_type"] == "INFRASTRUCTURE" and relay["repairable"] is True
           and condition in (45, 60))
    if phase == "repair":
        _check(condition == 45 and m["repairs"]+m["claims"] < alerts)
        _quote(o, "REPAIR", RELAY, dict(energy=3, compute=2, storage=1))
        m["repairs"] += 1
        return _action(m, "verify", "COMMIT", operation="REPAIR", entity_id=RELAY)
    _check(phase == "inspect" or condition == 60)
    return _action(m, "gather" if condition == 45 else "idle", "MOVE", direction=direction)


def decide(observation, memory, order, closing, mode, *, shared=False):
    """Use only the Keeper's own evidence. A deferred result requires a host stop."""
    try:
        return _decide(observation, memory, order, closing, mode, shared is True)
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError, IndexError):
        return _action(memory if type(memory) is dict else {}, "deferred")
