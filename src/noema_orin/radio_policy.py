"""Isolated relay/1. The host commits returned memory only with matching settlement."""
import math
import re

HOME = "room.civic-exchange"
SITE = "room.relay-quarter"
CACHE = "entity.salvage-cache"
RELAY = "entity.relay-7"
ORDER = "Inspect Relay Quarter. Report condition after service and at each scheduled inspection."
MAX_AGE, MAX_REPAIRS, MAX_TRIPS, FLOOR = 180, 7, 4, 20


def _check(value):
    if not value:
        raise ValueError


def _number(value, limit=2**53-1):
    _check(type(value) is int and 0 <= value <= limit)
    return value


def _needed(condition):
    return min(4, max(0, (50-condition+14)//15))


def _one(rows, **criteria):
    _check(type(rows) is list)
    row, = [r for r in rows if all(r.get(key) == value for key, value in criteria.items())]
    return row


def _quote(o, action, target, price, available=True):
    a = _one(o["affordances"], action=action, target_id=target)
    commit = action in ("HARVEST", "REPAIR")
    _check(a["verb"] == ("COMMIT" if commit else action) and a["available"] is available
           and a.get("operation") == (action if commit else None)
           and not {"acting_for", "office_id", "item_id", "extent"}.intersection(a)
           and a["requires"] == price and all(type(n) is int for n in a["requires"].values()))


def _action(m, phase, command="WAIT", **arguments):
    return dict(memory=dict(m, phase=phase), command=command, arguments=arguments)


def _decide(o, memory, shared):
    _check(type(memory) is dict and o["in_world"] is True)
    if memory.get("phase") in ("deferred", "complete"):
        return _action(memory, memory["phase"])
    cycle, seq = _number(o["cycle"]), _number(o["sequence"])
    actor = o["player_id"]
    order = _one(o["messages"], text=ORDER)
    _check(len(o["messages"]) == 1)
    sender, started = order["sender_id"], _number(order["delivered_cycle"])
    message = re.fullmatch(r"msg\.([1-9][0-9]{0,15})\.[0-9a-f]{8}", order["message_id"])
    _check(message and int(message[1]) < seq and order.get("recipient_id", actor) == actor
           and all(re.fullmatch(r"player\.[\w.:-]{1,120}", who, re.ASCII) for who in (actor, sender))
           and sender != actor and started <= cycle)
    identity = dict(actor=actor, recipient=sender, started=started, order_id=order["message_id"])
    if not memory:
        _check(cycle == started and len(o["players_here"]) == 1)
        _one(o["players_here"], player_id=sender)
        _quote(o, "MESSAGE", sender, dict(compute=1))
        memory = dict(identity, phase="new", remaining=0, trips=0, repairs=0, condition=None)
    else:
        _check(all(memory[k] == v for k, v in identity.items())
               and started <= _number(memory["cycle"]) <= cycle and _number(memory["sequence"]) < seq)
    m = dict(memory, cycle=cycle, sequence=seq)
    if cycle-started > MAX_AGE:
        return _action(m, "complete")

    phase = m["phase"]
    trips = _number(m["trips"], MAX_TRIPS)
    repairs = _number(m["repairs"], MAX_REPAIRS)
    remaining = _number(m["remaining"], 4)
    loaded = remaining if phase in ("carry", "repair") else 0
    b = o["budgets"]
    energy, compute = _number(b["energy"], 80), _number(b["compute"], 64)
    _check(o["trades"] == [] and o["equipment"] == {} and o["inventory"] == []
           and _number(b["storage"]) == 16-loaded and repairs+remaining <= MAX_REPAIRS)
    lots = [] if not loaded else [dict(material="SALVAGE_COMPOSITE", grade="SOUND",
                                       amount=loaded, origin_room_id=HOME)]
    _check(o["material_lots"] == lots and (not loaded or type(o["material_lots"][0]["amount"]) is int))
    loc = o["location"]
    at_home = phase in ("new", "gather", "carry")
    _check(loc["room_id"] == (HOME if at_home else SITE))
    direction, target = ("north", SITE) if at_home else ("south", HOME)
    edge = _one(loc["exits"], direction=direction)
    _check(edge["two_way"] is True and _one(loc["exits"], to_room_id=target) is edge)
    _quote(o, "MOVE", direction, dict(energy=2 if loaded else 1))

    if phase == "new":
        _check(energy >= FLOOR+2 and compute >= 1)
        return _action(m, "inspect", "MOVE", direction=direction)

    if at_home:
        _check(remaining and trips and remaining == _needed(_number(m["condition"], 49)))
        _check(energy >= FLOOR+3+3*remaining and compute >= 1+2*remaining)
        if phase == "carry":
            m["expected"] = m["condition"]
            return _action(m, "repair", "MOVE", direction=direction)
        cache = _one(loc["entities"], entity_id=CACHE)
        stock = cache["stock_amount"]
        _check(cache["entity_type"] == "NODE" and cache["stock_resource"] == "materials"
               and type(stock) in (int, float) and math.isfinite(stock) and stock >= 0)
        if shared and repairs >= 4 and stock < 4+remaining:
            # Keep the outstanding repair. Retry only on fresh evidence and
            # never take the four units reserved for other local work.
            return _action(m, "gather")
        _check(cache["harvestable"] is True and stock >= 4+remaining)
        _quote(o, "HARVEST", CACHE, dict(energy=2, compute=1))
        _check(energy >= FLOOR+5+3*remaining and compute >= 2+2*remaining)
        return _action(m, "carry", "COMMIT", operation="HARVEST", entity_id=CACHE, amount=remaining)

    _check(phase in ("inspect", "repair", "watch") and o["players_here"] == [])
    site = _one(loc["entities"], entity_id=RELAY)
    _check(site["entity_type"] == "INFRASTRUCTURE" and not site.get("scar")
           and not site.get("in_progress") and not site.get("unclaimed"))
    condition = _number(site["condition"], 100)
    previous = m["condition"]
    if phase == "inspect":
        _check(previous is None and not (trips or repairs or remaining))
    else:
        _number(previous, 100)
    m["condition"] = condition
    if phase == "watch":
        _check(previous >= 50 and not remaining)
        if condition >= 50:
            return _action(m, "watch")
        _check(cycle > memory["cycle"] and condition < previous)
    if phase == "repair":
        _check(trips > 0 and condition == _number(m.pop("expected"), 100)
               and condition-previous in (0, 15) and remaining == _needed(condition))
    if condition >= 50:
        _check(compute >= 1 and energy >= FLOOR+1+bool(loaded))
        m["remaining"] = 0
        return _action(m, "watch", "MESSAGE", recipient_id=sender,
                       text=f"Relay Quarter inspection at cycle {cycle}. Condition {condition}.")
    _check(site["repairable"] is True)
    _quote(o, "REPAIR", RELAY, dict(energy=3, compute=2, storage=1), available=bool(loaded))
    if phase == "repair":
        _check(loaded and energy >= FLOOR+1+3*remaining and compute >= 1+2*remaining)
        m.update(repairs=repairs+1, remaining=remaining-1, expected=condition+15)
        return _action(m, "repair", "COMMIT", operation="REPAIR", entity_id=RELAY)
    needed = _needed(condition)
    if trips == MAX_TRIPS or repairs+needed > MAX_REPAIRS:
        return _action(m, "complete")
    _check(energy >= FLOOR+6+3*needed and compute >= 2+2*needed)
    m.update(trips=trips+1, remaining=needed)
    return _action(m, "gather", "MOVE", direction=direction)


def decide(observation, memory, *, shared=False):
    """Return one proposal. Malformed or unsafe evidence ends this assignment."""
    try:
        return _decide(observation, memory, shared is True)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError):
        return _action(memory if type(memory) is dict else {}, "deferred")
