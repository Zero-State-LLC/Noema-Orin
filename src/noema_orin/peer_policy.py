"""One personal maintenance request after the final plant recovery in a residents-only trial."""
from copy import deepcopy
import re

from noema_client.errors import NoemaError

from . import balance_policy as owner, care_policy as care, continuity_policy as continuity
from . import restart_policy as restart
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance

FOUNDER = "player.Cinder"
STEWARD = owner.call.OWNER
ASK = "Maintenance power request for "
WINDOW = 15


def _ready(m):
    j = m["continuity"]
    return (_matches(j, phase="complete", loaded=0, room=m["origin"], scope=m["scope"])
            and "pending" not in j and m["exchange"]["peer"] == STEWARD
            and len(j["signals"]) == continuity.TRIPS
            and all(_number(s["cycle"]) <= _number(s["recovered"]) <= j["cycle"] for s in j["signals"])
            and sum(r["op"] == "RESTORE" for r in j["receipts"]) == continuity.TRIPS
            and 12 <= _number(j["balance"]["energy"]) <= 40)


def _issue(m, o, op, args, cost, **extra):
    action = restart._issue(dict(restart=m["peer"]), o, op, args, cost, **extra)
    return dict(action, memory=m, reason="peer_"+op.lower())


def _begin(base, o):
    m = base["memory"]
    if not _ready(m) or not restart._abandoned(o):
        return base
    machine = restart._generator(o)
    offer = _one(o["affordances"], action="MESSAGE", verb="MESSAGE", target_id=STEWARD)
    if (not machine or machine["entity_id"] != m["restart"]["generator"]
            or not _one(o["players_here"], player_id=STEWARD) or not restart._personal(offer)
            or not _matches(offer, available=True, requires=restart.FEE) or _number(o["budgets"]["compute"]) < 1):
        return base
    m["peer"] = dict(initial_condition=machine["condition"], scope=m["scope"], room=m["origin"], origin=m["origin"], side="buyer", peer=STEWARD,
                     trade_id=m["exchange"]["trade_id"], generator=machine["entity_id"], started=m["cycle"],
                     cycle=m["cycle"], sequence=m["sequence"], phase="requesting", balance=balance(o),
                     initial=balance(o), loaded=0, spent=0, draws=0, gained=0, receipts=[])
    return _issue(m, o, "MESSAGE", dict(recipient_id=STEWARD, text=ASK+machine["entity_id"]), restart.FEE,
                  condition=machine["condition"])


def _usable(g, condition, previous):
    if _number(condition) < owner.MIN_BEFORE:
        return False
    if previous:
        return condition <= previous["condition"]
    # Worker RESTORE_CONDITION_CAP, repairConditionDelta and RECHARGE_GENERATOR_WEAR.
    # A condition observation is a scheduling signal. The host verifies both repair receipts.
    restored = min(50, _number(g["initial_condition"]))
    return condition in {restored+a+b-wear for a in (15, 20) for b in (15, 20) for wear in (0, owner.WEAR)}


def _eligible(g, cycle, condition):
    return (g["phase"] == "waiting" and g["draws"] < owner.MAX_DRAWS
            and g["started"] <= cycle <= g["started"]+WINDOW
            and (not g["draws"] or cycle >= g["receipts"][-1]["cycle"]+owner.COOLDOWN)
            and _usable(g, condition, g["receipts"][-1] if g["draws"] else None))


def _history(m, g):
    j = m["continuity"]
    if (not _ready(m) or not 25 <= _number(g["initial_condition"]) <= 100
            or not _matches(g, scope=m["scope"], room=m["origin"], origin=m["origin"],
                                     generator=m["restart"]["generator"], trade_id=m["exchange"]["trade_id"],
                                     side="buyer", peer=STEWARD, started=j["cycle"], initial=j["balance"],
                                     cycle=m["cycle"], sequence=m["sequence"], loaded=0, spent=0)):
        raise ValueError
    _journal(g, j["sequence"])


def _journal(g, previous_sequence, *, prefix=ASK):
    """Verify the paid personal request and draw history independently of its motivation."""
    rows = g["receipts"]
    if (_number(g["draws"]) != max(0, len(rows)-1) or len(rows) > 1+owner.MAX_DRAWS
            or _number(g["gained"]) != owner.GRANT*g["draws"]
            or not _same(g["balance"], dict(g["initial"], energy=g["initial"]["energy"]+g["gained"]))):
        raise ValueError
    prev, first = previous_sequence, g["started"]
    ids = set()
    for i, r in enumerate(rows):
        rid = _id(r["request_id"])
        if (rid in ids or not re.fullmatch(r"restart\.[0-9a-f]{32}", rid)
                or not prev < _number(r["sequence"]) <= g["sequence"]
                or not first <= _number(r["cycle"]) <= min(g["cycle"], g["started"]+WINDOW)):
            raise ValueError
        if i == 0:
            if (not _matches(r, op="MESSAGE", recipient_id=STEWARD, text=prefix+g["generator"],
                             cost=restart.FEE, message_id=g["message_id"], cycle=g["started"],
                             condition=g["initial_condition"])
                    or not re.fullmatch(rf'msg\.{r["sequence"]-1}\.[0-9a-f]{{8}}', _id(g["message_id"]))):
                raise ValueError
        else:
            if (not _matches(r, op="RECHARGE", generator=g["generator"], gained=owner.GRANT,
                             condition=_number(r["before"])-owner.WEAR)
                    or not _usable(g, r["before"], None if i == 1 else rows[i-1])):
                raise ValueError
            first = r["cycle"]+owner.COOLDOWN
        ids.add(rid)
        prev = r["sequence"]
    expected = "requesting" if not rows else "complete" if g["draws"] == owner.MAX_DRAWS else "waiting"
    if g["phase"] != expected and not (g["phase"] == "deferred" and g.get("stop") in ("expired", "refused")):
        raise ValueError


def _settle(g, result, seq, cycle, *, prefix=ASK):
    p = g["pending"]
    asking = g["phase"] == "requesting"
    text = prefix+g["generator"]
    args = dict(recipient_id=STEWARD, text=text) if asking else dict(entity_id=g["generator"])
    op = "MESSAGE" if asking else "RECHARGE"
    if (not _matches(p, op=op, cost=restart.FEE if asking else {}, args=args, cycle=g["cycle"],
                     sequence=g["sequence"], id=restart._request_id(g, dict(command=op, arguments=args)))
            or not _matches(p["before"], energy=g["balance"]["energy"], storage=g["balance"]["free"])
            or (asking and (g["cycle"] != g["started"] or p["condition"] != g["initial_condition"]))
            or (not asking and not _eligible(g, p["cycle"], p["condition"]))):
        raise ValueError
    restart._settle(g, result, seq, cycle, message_text=text)
    if result["ok"] is False:
        return
    row = g["receipts"][-1]
    row.update(request_id=p["id"])
    if asking:
        observed = restart._generator(result["observation"])
        if not observed or not _matches(observed, entity_id=g["generator"], condition=p["condition"]):
            raise ValueError
        row.update(condition=p["condition"], **args)
    else:
        if not restart._personal(result["events"][0]["payload"]):
            raise ValueError
        row.update(before=p["condition"])
        g["phase"] = "complete" if g["draws"] == owner.MAX_DRAWS else "waiting"


def _resume(data):
    m, o = deepcopy(data["memory"]), data["observation"]
    g = m["peer"]
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    if (data["role"] != "resident" or o["in_world"] is not True or scope[2] != FOUNDER
            or m["scope"] != scope+["resident"] or room != m["origin"] or data.get("fuel_outcome") is not None
            or seq < _number(g["sequence"]) or cycle < _number(g["cycle"])
            or (seq == g["sequence"] and cycle != g["cycle"])):
        return _abstain("scope_conflict", data["memory"])
    _history(m, g)
    if "pending" in g:
        if data.get("outcome") is None:
            return _abstain("pending", data["memory"])
        _settle(g, data["outcome"], seq, cycle)
    elif data.get("outcome") is not None or g["phase"] == "requesting":
        raise ValueError
    g.update(sequence=seq, cycle=cycle)
    m.update(sequence=seq, cycle=cycle)
    _history(m, g)
    if not _same(g["balance"], balance(o)):
        raise ValueError
    if g["phase"] == "waiting" and cycle > g["started"] + WINDOW:
        g.update(phase="deferred", stop="expired")
    machine = restart._generator(o)
    target = g["generator"]
    offer = _one(o["affordances"], action="RECHARGE", verb="COMMIT", operation="RECHARGE",
                 target_id=target, target_label="generator")
    if (machine and machine["entity_id"] == target and not machine.get("unclaimed")
            and restart.NOTICE not in o["unclaimed_lines"] and not o["trades"]
            and restart._personal(offer) and offer.get("available") is True and "requires" not in offer
            and _eligible(g, cycle, machine["condition"]) and continuity._proof(m, o)):
        return _issue(m, o, "RECHARGE", dict(entity_id=target), {}, condition=machine["condition"])
    return _abstain("peer_"+g["phase"], m)


def decide(data, *, floor=False, watch=False):
    try:
        m = data.get("memory") or {}
        o = data["observation"]
        if "peer" in m:
            return _resume(data)
        if o["player_id"] == STEWARD:
            return owner._decide(data, floor, watch, peer=(FOUNDER, ASK))
        base = care.decide(data, floor=floor, watch=watch)
        if o["player_id"] == FOUNDER and base["reason"] == "continuity_complete":
            return _begin(base, o)
        return base
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
