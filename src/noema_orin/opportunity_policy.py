"""Offline opportunity discovery on private observations of the grid trial.

The trusted caller binds the world, actor, OBSERVE and matched outcome via
its durable outbox. This function only ranks needs and proposes a next step.
No free-form message, public label or old repair grants permission.
"""
from __future__ import annotations

from copy import deepcopy
import math
import re

HOME = "room.civic-exchange"
CACHE = "entity.salvage-cache"
REPAIR = dict(energy=3, compute=2, storage=1)
HARVEST = dict(energy=1, compute=1)
FLOOR = 20
MIN_GENERATION = 25
TRIGGER = 55


def _check(ok):
    if not ok:
        raise ValueError


def _id(v):
    _check(type(v) is str and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", v))
    return v


def _int(v, cap=2**53-1):
    _check(type(v) is int and 0 <= v <= cap)
    return v


def _cost(price, expected):
    return price == expected and all(type(v) is int for v in price.values())


def _entity(o, target):
    row, = (e for e in o["location"]["entities"] if e["entity_id"] == target)
    return row


def _quote(o, op, entity, price):
    rows = [a for a in o["affordances"] if a.get("operation") == op and a.get("target_id") == entity["entity_id"]]
    if len(rows) != 1:
        return None
    a = rows[0]
    if (a.get("action") == op and a.get("verb") == "COMMIT" and a.get("target_label") == entity["label"]
            and not {"acting_for", "office_id", "extent", "item_id", "overhaul"}.intersection(a)
            and (("requires" not in a) if price is None else _cost(a.get("requires"), price))):
        return a
    return None


def _tool(o):
    if len(o["inventory"]) != 1 or set(o["equipment"]) != {"TOOL_SLOT"}:
        return None
    item, = o["inventory"]
    slot = o["equipment"]["TOOL_SLOT"]
    if (item.get("equipped_slot") == "TOOL_SLOT" and item["archetype_id"] == slot["archetype_id"] == "plasma_cutter"
            and item["item_id"] == slot["item_id"] and _int(item["condition"], 100) == _int(slot["condition"], 100)):
        return (_id(item["item_id"]), item["condition"])
    return None


def _funds(o):
    return {k: _int(o["budgets"][k], cap) for k, cap in (("energy", 80), ("compute", 64), ("storage", 16))}


def _cargo(o, count):
    lot, = o["material_lots"]
    return (lot == dict(material="SALVAGE_COMPOSITE", grade="REFINED", amount=count, origin_room_id=HOME)
            and type(lot["amount"]) is int)


def _condition(o, target):
    machine = _entity(o, target)
    _check(machine["entity_type"] == "INFRASTRUCTURE" and machine["label"] == "generator")
    return _int(machine["condition"], 100)


def _paid(m, result, current):
    p = m["pending"]
    actor, target, op = m["actor"], p["target"], p["operation"]
    after = result["observation"]
    _check(result["ok"] is True and result["settled"] is True and result["provenance"]["player_id"] == actor
           and after["player_id"] == actor and after["in_world"] is True and after["location"]["room_id"] == HOME
           and _int(after["cycle"]) == m["cycle"] and _int(after["sequence"]) <= current["sequence"])
    events = result["events"]
    harvest = op == "HARVEST"
    kinds = ["BUDGET_CONSUMED", "ENTITY_UPDATE"]
    if harvest:
        kinds = ["ENTITY_UPDATE", "BUDGET_CONSUMED", "RESOURCE_TRANSFER", "ENTITY_UPDATE"]
    _check([e["event_type"] for e in events] == kinds and after["sequence"] == m["sequence"]+len(kinds)
           and all(_int(e["sequence"]) == m["sequence"]+i for i, e in enumerate(events, 1)))
    payloads = [e["payload"] for e in events]
    debit = payloads[int(harvest)]
    price = HARVEST if harvest else REPAIR
    _check(debit["reason"] == op and debit["player_id"] == actor and _cost(debit["cost_paid"], price)
           and debit.get("acting_for") is None and debit.get("office_id") is None)
    expected = dict(energy=p["energy"]-price["energy"], compute=p["compute"]-price["compute"],
                    storage=12 if harvest else 13)
    _check(_funds(after) == expected and _cargo(after, 3 if harvest else 2))
    wear = p["wear"]-3 if harvest else p["wear"]
    _check(_tool(after) == (p["tool"], wear))
    change = payloads[-1]
    if harvest:
        _check(_int(payloads[0]["set"]["condition"], 100) == wear and _int(payloads[2]["amount"]) == 3)
        _check(payloads[0] == dict(entity_id=p["tool"], set=dict(condition=wear, equipped_slot="TOOL_SLOT"), unset=[])
               and payloads[2] == dict(kind="harvest", from_id=CACHE, to_id=actor, resource="materials",
                                       amount=3, grade="REFINED")
               and change == dict(entity_id=CACHE, field="stock_amount", operation=op, to=p["stock"]-3)
               and change["to"] >= 4 and _entity(after, CACHE)["stock_amount"] == change["to"])
        # A later head can invalidate the repair while leaving a real, paid
        # harvest in custody. Missing personal evidence cannot establish this.
        _check(_condition(after, target) == p["before"] and current["cycle"] == m["cycle"]
               and current["location"]["room_id"] == HOME and _funds(current) == expected
               and current["budgets"] == after["budgets"] and _cargo(current, 3)
               and _tool(current) == (p["tool"], wear) and current["equipment"] == after["equipment"]
               and current["inventory"] == after["inventory"])
        if _condition(current, target) != p["before"]:
            _check(current["sequence"] > after["sequence"])
            return dict(status="interrupted", target=target, before=p["before"],
                        cycle=m["cycle"], sequence=after["sequence"])
        return dict(phase="collected", target=target)
    value = _int(change["to"], 100)
    _check(op == "REPAIR" and change["actor_id"] == actor and change["entity_id"] == target
           and change["operation"] == op and change["field"] == "condition"
           and change.get("acting_for") is None and change.get("office_id") is None
           and _int(change["from"]) == p["before"] < value and _entity(after, target)["condition"] == value)
    return dict(status="completed", target=target, before=p["before"], after=value,
                cycle=m["cycle"], sequence=after["sequence"])


def _repair(o, machine, m, collected, unique):
    condition = _int(machine["condition"], 100)
    target = _id(machine["entity_id"])
    room = o["location"]["room_id"]
    generator = machine.get("label") == "generator"
    threshold = MIN_GENERATION if generator else 50
    goal = dict(goal="restore_service" if condition < threshold else "prevent_outage", target=target, room=room,
                reason="unverified_duty", rank=200-condition, cost=dict(REPAIR), proposal=None)
    if (not generator or room != HOME or not unique or condition < MIN_GENERATION
            or o["unclaimed_lines"] != [] or machine.get("repairable") is not True
            or any(machine.get(k) for k in ("scar", "in_progress", "unclaimed")) or o["trades"] != []):
        return goal
    # REPAIR alone can be quoted for a lapsed generator. Require positive
    # evidence of live personal service before both collection and repair.
    power = _quote(o, "RECHARGE", machine, None)
    if not power or power["available"] is not True:
        return dict(goal, reason="service_unconfirmed")
    if m.get("refused") == [target, condition]:
        return dict(goal, reason="previous_refusal")
    quote = _quote(o, "REPAIR", machine, REPAIR)
    if not quote:
        return dict(goal, reason="terms")
    b = _funds(o)
    tool = _tool(o)
    if not tool:
        return dict(goal, reason="tool")
    if collected:
        if not (target == collected["target"] and quote["available"] is True
                and b["energy"] >= FLOOR+3 and b["compute"] >= 2):
            return dict(goal, reason="changed")
        args = dict(operation="REPAIR", entity_id=target)
        stock = None
    else:
        goal["cost"] = dict(energy=4, compute=3, storage=1, wear=3, withdrawal=3)
        if (quote["available"] is not False or quote.get("reason") != "You do not have materials in hold."
                or o["material_lots"] != [] or b["storage"] != 15):
            return dict(goal, reason="unallocated_cargo")
        if b["energy"] < FLOOR+4 or b["compute"] < 3 or tool[1] <= 3:
            return dict(goal, reason="budget")
        source = _entity(o, CACHE)
        stock = source["stock_amount"]
        pull = _quote(o, "HARVEST", source, HARVEST)
        if not (source["entity_type"] == "NODE" and source["harvestable"] is True
                and source["stock_resource"] == "materials" and source["label"] == "salvage-cache"
                and type(stock) in (int, float) and math.isfinite(stock) and stock >= 7
                and pull and pull["available"] is True):
            return dict(goal, reason="reserve")
        args = dict(operation="HARVEST", entity_id=CACHE, amount=1)
    m["pending"] = dict(target=target, before=condition, tool=tool[0], wear=tool[1], stock=stock,
                        operation=args["operation"], energy=b["energy"], compute=b["compute"])
    return dict(goal, reason="personal_quote", proposal=dict(command="COMMIT", arguments=args))


def discover(receipt, *, actor, world, memory=None, outcome=None, rejected=None):
    """Rank local needs, emitting at most one scoped proposal per observation.

    An unresolved proposal stays pending across replay. A rejection is latched
    against the same target and condition. Only a paid repair closes a goal.
    """
    invalid = dict(status="invalid", opportunities=[], claims=0, proposal=None, memory=memory)
    try:
        o = receipt["observation"]
        _check(_id(actor).startswith("player.") and type(world) is str and 0 < len(world) <= 256
               and receipt["ok"] is True and receipt["settled"] is False and receipt["events"] == []
               and _id(receipt["request_id"]) and receipt["provenance"]["player_id"] == o["player_id"] == actor
               and o["in_world"] is True and _id(o["location"]["room_id"]))
        seq, cycle = _int(o["sequence"]), _int(o["cycle"])
        entities = o["location"]["entities"]
        _check(type(entities) is list and len(entities) <= 512 and type(o["messages"]) is list
               and type(o["affordances"]) is list and len(o["affordances"]) <= 2048
               and len({_id(e["entity_id"]) for e in entities}) == len(entities))
        m = (dict(version="opportunity/1", actor=actor, world=world, sequence=seq, cycle=cycle)
             if memory is None else deepcopy(memory))
        _check(m["version"] == "opportunity/1" and m["actor"] == actor and m["world"] == world
               and _int(m["sequence"]) <= seq and _int(m["cycle"]) <= cycle)
        result = dict(status="idle", opportunities=[], proposal=None, claims=len(o["messages"]), memory=m)
        collected = None
        if "pending" in m:
            if outcome is None and rejected is None:
                return dict(result, status="blocked")
            if rejected is not None:
                _check(outcome is None and rejected["ok"] is False and not rejected.get("settled")
                       and rejected.get("events") == [] and rejected["provenance"]["player_id"] == actor)
                p = m["pending"]
                m["refused"] = [p["target"], p["before"]]
                m["last"] = dict(status="refused", target=p["target"], sequence=seq, cycle=cycle)
            else:
                evidence = _paid(m, outcome, o)
                if evidence.get("phase") == "collected":
                    collected = evidence
                else:
                    m["last"] = evidence
                    m.pop("refused", None)
            del m["pending"]
        else:
            _check(outcome is None and rejected is None)
        m.update(sequence=seq, cycle=cycle)
        # Defer through the interruption cycle, including replay after restart.
        if m.get("last", {}).get("status") == "interrupted" and cycle == m["last"]["cycle"]:
            return dict(result, status="blocked")
        machines = [e for e in entities if e.get("entity_type") == "INFRASTRUCTURE"]
        unique = sum(e.get("label") == "generator" for e in entities) == 1
        needs = [_repair(o, e, m, collected, unique) for e in machines if _int(e["condition"], 100) <= TRIGGER]
        needs.sort(key=lambda g: (g["proposal"] is None, -g["rank"], g["target"]))
        if needs:
            result.update(opportunities=needs, proposal=needs[0]["proposal"],
                          status="ready" if needs[0]["proposal"] else "blocked")
        return result
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return invalid
