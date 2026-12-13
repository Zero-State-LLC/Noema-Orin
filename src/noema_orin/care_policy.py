"""An opt-in, one-trip cutter service using only a paid personal reserve pull."""
from noema_client.errors import NoemaError

from . import balance_policy, continuity_policy as continuity, replenish_policy as service
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, run_stdio
from .keeper import balance

PRICE = dict(energy=2, compute=1, storage=1)
PURPOSE = "tool_care"
WEAR = 55
GAIN = 35


def _history(j):
    c = j["care"]
    rows = c["receipts"]
    trigger = _one(j["receipts"], sequence=c["trigger_sequence"], op="HARVEST", purpose="fuel_top_up",
                   source=service.CACHE, received=3)
    stages = {"outbound": [], "repair": ["MOVE"], "return": ["MOVE", "REPAIR"],
              "complete": ["MOVE", "REPAIR", "MOVE"], "deferred": [], "stranded": ["MOVE"]}
    ops = stages[c["phase"]]
    if c["phase"] == "return" and not c["restored"]:
        ops = ["MOVE"]
    if c["phase"] == "deferred" and rows:
        ops = ["MOVE", "MOVE"]
    if c["phase"] == "stranded" and c["restored"]:
        ops = ["MOVE", "REPAIR"]
    if (not trigger or c["tool"] != j["tool"] or not 0 < _number(c["before"]) <= WEAR
            or not _same(rows, [r for r in j["receipts"] if r.get("purpose") == PURPOSE])
            or not _same(rows, j["receipts"][j["receipts"].index(trigger)+1:][:len(rows)])
            or [r["op"] for r in rows] != ops or _number(c["restored"]) != (GAIN if "REPAIR" in ops else 0)):
        raise ValueError
    previous = trigger
    for i, row in enumerate(rows):
        if (not _id(row["request_id"]) or not previous["sequence"] < _number(row["sequence"]) <= j["sequence"]
                or not previous["cycle"] <= _number(row["cycle"]) <= j["cycle"]):
            raise ValueError
        if row["op"] == "REPAIR":
            if not _matches(row, cost=PRICE, room=j["annex"], item_id=c["tool"],
                            before=c["before"], condition=c["before"]+GAIN):
                raise ValueError
        elif (row["room"] != (j["annex"] if i == 0 else j["home"])
              or not any(_same(row["cost"], dict(energy=n)) for n in (1, 2))):
            raise ValueError
        previous = row
    return c["restored"]


def _repair(j, receipt, seq, cycle):
    row = service._checked_row(j, receipt, seq, cycle)
    after, events = receipt["observation"], receipt["events"]
    condition = j["condition"] + GAIN
    if ([e["event_type"] for e in events] != ["BUDGET_CONSUMED", "ENTITY_UPDATE"]
            or not _matches(events[0]["payload"], reason="REPAIR_ITEM", player_id=j["scope"][2], cost_paid=PRICE)
            or not _matches(events[1]["payload"], entity_id=j["tool"], set=dict(condition=condition), unset=[])
            or not _matches(after["equipment"]["TOOL_SLOT"], item_id=j["tool"],
                            archetype_id=service.foundry.RECIPE, condition=condition)
            or not _same(after["material_lots"], [dict(material=service.foundry.SALVAGE, grade="REFINED",
                                                       origin_room_id=j["home"], amount=2)])):
        raise ValueError
    row.update(before=j["condition"], condition=condition, item_id=j["tool"])
    j["receipts"].append(row)
    j.update(balance=balance(after), loaded=2, spent=j["spent"]+PRICE["energy"], condition=condition)
    j["care"].update(restored=GAIN, phase="return")
    del j["pending"]


def _reconcile(j, data, seq, cycle):
    p = j.get("pending", {})
    if "care" not in j:
        if p.get("purpose") == PURPOSE or any(r.get("purpose") == PURPOSE for r in j["receipts"]):
            raise ValueError
        return data, 0
    c = j["care"]
    credit = _history(j)
    if p.get("purpose") != PURPOSE:
        if c["phase"] in ("outbound", "repair", "return"):
            raise ValueError
        return data, credit
    stage = c["phase"]
    up = stage == "outbound"
    repair = stage == "repair"
    dest = j["annex"] if up else j["home"]
    if (stage not in ("outbound", "repair", "return") or j["phase"] != "burn"
            or not _matches(j, room=j["home"] if up else j["annex"], loaded=2 if credit else 3,
                            condition=c["before"]+credit)
            or not _matches(p, sequence=j["sequence"], cycle=j["cycle"])
            or (repair and not _matches(p, op="REPAIR", args=dict(entity_id=j["tool"]), cost=PRICE))
            or (not repair and not _matches(p, op="MOVE", args=dict(direction="up" if up else "down"), dest=dest))):
        raise ValueError
    receipt = data.get("outcome")
    if receipt is None:
        return data, credit
    if data.get("fuel_outcome") is not None:
        raise ValueError
    if receipt["ok"] is False:
        service._settle(j, receipt, seq, cycle)
        c["phase"] = "deferred" if up else "return" if repair else "stranded"
        c["stop"] = "refused"
        j.pop("stop", None)
    else:
        if repair:
            _repair(j, receipt, seq, cycle)
        else:
            service._settle(j, receipt, seq, cycle)
            c["phase"] = "repair" if up else "complete" if credit else "deferred"
        row = j["receipts"][-1]
        row.update(purpose=PURPOSE, request_id=p["id"])
        c["receipts"].append(row.copy())
    j["phase"] = "stranded" if c["phase"] == "stranded" else "burn"
    return dict(data, outcome=None), _history(dict(j, sequence=seq, cycle=cycle))


def _available(j, o):
    bench = _one(o["location"]["entities"], entity_type="INFRASTRUCTURE", label="workshop")
    offer = _one(o["affordances"], action="REPAIR", target_id=j["tool"])
    return (bench and not bench.get("scar") and _number(bench["condition"]) > 0
            and offer and not {"acting_for", "office_id", "extent"}.intersection(offer)
            and _matches(offer, item_id=j["tool"], verb="COMMIT", operation="REPAIR", available=True, requires=PRICE)
            and _number(o["budgets"]["compute"]) >= 1 and j["loaded"] == 3)


def _decide(data, floor, watch):
    saved = (data.get("memory") or {}).get("continuity")
    if not saved:
        return balance_policy.decide(data, floor=floor, watch=watch)
    result = continuity._decide(data, floor, watch, care=_reconcile)
    if result["reason"] != "continuity_burn":
        return result
    m, o = result["memory"], data["observation"]
    paid_pull = saved.get("pending", {}).get("purpose") == "fuel_top_up"
    return _plan(m, m["continuity"], o, paid_pull=paid_pull) or result


def _plan(m, j, o, *, paid_pull):
    """Only a freshly settled personal pull can fund an optional workshop diversion."""
    def issue(op, args, cost, **extra):
        action = service._issue(dict(replenish=j), o, op, args, cost, purpose=PURPOSE, **extra)
        return dict(action, memory=m, reason="care_"+op.lower())

    if "care" not in j:
        if (not paid_pull or not 0 < j["condition"] <= WEAR
                or j["loaded"] != 3 or j["room"] != j["home"] or j["balance"]["energy"] < 18
                or _number(o["budgets"]["compute"]) < 1):
            return None
        up = service._route(j, o, "up", j["annex"])
        if not up:
            return None
        j["care"] = dict(phase="outbound", trigger_sequence=j["receipts"][-1]["sequence"],
                         tool=j["tool"], before=j["condition"], restored=0, receipts=[])
        return issue("MOVE", dict(direction="up"), up, dest=j["annex"])
    c = j["care"]
    if c["phase"] not in ("repair", "return"):
        return None
    down = service._route(j, o, "down", j["home"])
    if not down:
        c.update(phase="stranded", stop="route")
        j["phase"] = "stranded"
        return _abstain("continuity_stranded", m)
    if c["phase"] == "repair":
        if _available(j, o):
            return issue("REPAIR", dict(entity_id=j["tool"]), PRICE)
        c.update(phase="return", stop="unavailable")
    return issue("MOVE", dict(direction="down"), down, dest=j["home"])


def decide(data, *, floor=False, watch=False):
    try:
        return _decide(data, floor, watch)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
