"""One personal response to a Guest's generator request in the four-person trial."""
from copy import deepcopy
import re

from noema_client.errors import NoemaError

from . import continuity_policy as continuity, mutual_policy as mutual, restart_policy as restart
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance, idle_fuel
from .replenish_policy import CACHE, SOURCE

GUEST = "player.Guest"
OWNER = "player.Atlas"
WINDOW = 4
OPS = ["HARVEST", "HARVEST", "RESTORE", "REPAIR", "REPAIR"]
PULL = dict(energy=1, compute=1)
COSTS = [PULL, PULL, restart.grid.PRICE, restart.grid.REPAIR, restart.grid.REPAIR]


def _history(m, g, previous=None, *, credit=0):
    """The local checkpoint must describe a paid prefix of this one job."""
    rows = g["receipts"]
    count = len(rows)
    initial = previous["balance"] if previous else m["mutual"]["balance"]
    tool_condition = previous["condition"] if previous else m["yard"]["condition"]
    if (count > len(OPS) or g["initial"] != initial
            or g["tool"] != m["yard"]["tool"] or _number(g["harvests"]) != min(count, 2)
            or _number(g["condition"]) != tool_condition - 3*g["harvests"]
            or _number(g["spent"]) != sum(cost["energy"] for cost in COSTS[:count])
            or _number(g["loaded"]) + _number(g.get("fuel_units", 0)) != (0, 3, 6, 2, 1, 0)[count]
            or _number(g["balance"]["energy"]) != g["initial"]["energy"] - g["spent"] + g.get("fuel_energy", 0) + credit
            or g["balance"]["cargo"] != g["loaded"]
            or g["balance"]["free"] + g["loaded"] != g["initial"]["free"]):
        return False
    seq, cycle = (previous["sequence"] if previous else m["mutual"]["sequence"]), g["started"]
    for i, row in enumerate(rows):
        if (not _matches(row, op=OPS[i], cost=COSTS[i])
                or not seq < _number(row["sequence"]) <= g["sequence"]
                or not cycle <= _number(row["cycle"]) <= g["cycle"]
                or (i < 2 and row["received"] != 3)
                or (i >= 2 and row["generator"] != g["generator"])):
            return False
        seq, cycle = row["sequence"], row["cycle"]
    if "pending" in g:
        p = g["pending"]
        if (count == len(OPS) or not _matches(p, op=OPS[count], cost=COSTS[count],
                                              sequence=g["sequence"], cycle=g["cycle"])
                or not _matches(p["before"], energy=g["balance"]["energy"], storage=g["balance"]["free"])):
            return False
        if count < 2:
            return (p["args"]["entity_id"] in (CACHE, SOURCE)
                    and _same(p["args"], dict(entity_id=p["args"]["entity_id"], amount=1))
                    and _matches(p, material=restart.foundry.SALVAGE, units=3))
        return _same(p["args"], dict(entity_id=g["generator"]))
    return True


def _office(m, o):
    role, peers = mutual._history(m)
    a = m["mutual"]
    rows = a["receipts"]
    if (role != "steward" or "pending" in a or not _matches(
            a, phase="supplied", scope=m["scope"][:3]+[role], origin=m["origin"], loaded=0,
            trade_id=m["exchange"]["trade_id"])
            or not _id(a["transfer"]) or not _id(a["office"]) or not _id(a["org"])
            or [r["op"] for r in rows] != ["MESSAGE", "HARVEST", "SUPPLY"]
            or not rows[0]["sequence"] < rows[1]["sequence"] < rows[2]["sequence"] <= a["sequence"]
            or any(not _same(r["cost"], mutual.coop.PRICE[r["op"]]) for r in rows)
            or any(_number(r["units"]) != 3 for r in rows[1:])):
        return False
    org = mutual.coop._organization(o, a, **mutual.TERMS)
    office = mutual.coop._works(org, a, "OCCUPIED") if org else None
    return office and office.get("holder_player_id") == OWNER and mutual.coop._member(org, peers, "member")


def _message(m, o, visit=1, *, peer=None):
    target = _id(m["grid"]["generator"])
    suffix = "" if visit == 1 else f" visit {visit}"
    sender, prefix = peer or (GUEST, restart.ASK)
    if peer:
        if not _one(o["players_here"], player_id=sender):
            return
        if visit == 1:
            if m["exchange"]["peer"] != sender:
                return
        elif visit == 2 and sender != m["exchange"]["peer"]:
            suffix = ""
        else:
            return
    msg = _one(o["messages"], sender_id=sender, text=prefix+target+suffix)
    if not msg:
        return
    match = re.fullmatch(r"msg\.([1-9][0-9]*)\.[0-9a-f]{8}", _id(msg["message_id"]))
    delivered = _number(msg["delivered_cycle"])
    supply = m["mutual"]["receipts"][-1]
    if (match and _number(supply["sequence"]) < int(match[1]) < o["sequence"]
            and _number(supply["cycle"]) <= delivered <= o["cycle"] < delivered + WINDOW
            and msg.get("recipient_id", OWNER) == OWNER):
        return msg


def _end(m, reason):
    g = m["call"]
    if reason == "complete":
        g["phase"] = reason
    else:
        g.update(phase="deferred", stop=reason)
    return _abstain("call_"+g["phase"], m)


def _plan(m, o, visit=1, *, peer=None):
    g = m["call"]
    if g["phase"] in ("complete", "deferred"):
        return _abstain("call_"+g["phase"], m)
    message = _message(m, o, visit, peer=peer)
    if (not _office(m, o) or o["trades"] or not message
            or not _matches(message, message_id=g["message_id"], delivered_cycle=g["delivered"])
            or not _matches(o["equipment"].get("TOOL_SLOT") or {}, item_id=g["tool"],
                            archetype_id=restart.foundry.RECIPE, condition=g["condition"])):
        return _end(m, "terms_changed")
    machine = restart._generator(o)
    if not machine or machine["entity_id"] != g["generator"]:
        return _end(m, "machine_changed")
    # The restart helper writes only the provided job. Preserve the original trade journal.
    work = {"restart": g}
    if len(g["receipts"]) < 3:
        personal = [a for a in o["affordances"] if restart._personal(a)
                    and (a.get("operation") != "HARVEST" or a.get("target_id") in (CACHE, SOURCE))]
        # Prefer the local cache over production stock. Never spend the office's grant.
        cache = [a for a in personal if a.get("operation") != "HARVEST" or a.get("target_id") == CACHE]
        offers = cache if restart.foundry.harvest(g, dict(o, affordances=cache), "apply") else personal
        # The original one-off study retains its 64 energy admission rule.
        minimum = 64 if visit == 1 else 12 + sum(cost["energy"] for cost in COSTS)
        choice = restart._gather(work, dict(o, affordances=offers), machine, minimum_energy=minimum)
    else:
        if restart.NOTICE in o["unclaimed_lines"]:
            return _end(m, "abandoned")
        condition = machine["condition"]
        offer = _one([a for a in o["affordances"] if restart._personal(a)], action="REPAIR",
                     verb="COMMIT", operation="REPAIR", target_id=g["generator"], target_label="generator")
        if len(g["receipts"]) >= len(OPS) or condition == 100 or not (
                machine.get("repairable") is True and g["loaded"] and offer
                and _matches(offer, available=True, requires=restart.grid.REPAIR)):
            return _end(m, "complete" if len(g["receipts"]) >= 4 and condition >= 25 else "no_repair")
        choice = restart._issue(work, o, "REPAIR", dict(entity_id=g["generator"]),
                                restart.grid.REPAIR, condition=condition)
    return dict(choice, memory=m, reason=choice["reason"].replace("restart_", "call_"))


def _decide(data, floor, watch, *, previous=None, visit=1, credit=0, peer=None):
    saved = data.get("memory") or {}
    if "call" not in saved:
        base = continuity.decide(data, floor=floor, watch=watch)
        if base["reason"] != "mutual_supplied" or data["observation"]["player_id"] != OWNER:
            return base
        m, o = base["memory"], data["observation"]
        msg = _message(m, o, peer=peer)
        if not msg or not _office(m, o) or o["trades"] or not _same(m["mutual"]["balance"], balance(o)):
            return base
        g = dict(scope=m["scope"], room=m["origin"], side="seller", started=m["cycle"],
                 sequence=m["sequence"], cycle=m["cycle"], generator=m["grid"]["generator"],
                 trade_id=m["exchange"]["trade_id"], message_id=msg["message_id"], delivered=msg["delivered_cycle"],
                 initial=balance(o), balance=balance(o), loaded=0, tool=m["yard"]["tool"],
                 condition=m["yard"]["condition"], harvests=0, spent=0, receipts=[], phase="gathering")
        if not restart._owner(m, g) or g["generator"] != m["restart"]["generator"]:
            return base
        if peer:
            g["requester"] = peer[0]
        m["call"] = g
        return _plan(m, o, visit, peer=peer)
    m, o = deepcopy(saved), data["observation"]
    g = m["call"]
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    if (data["role"] != "resident" or scope[2] != OWNER or m["scope"] != scope+["resident"]
            or g.get("requester") != (peer[0] if peer else None)
            or room != m["origin"] or o["in_world"] is not True or m["version"] != 1
            or not _matches(g, scope=m["scope"], room=room, side="seller", generator=m["grid"]["generator"],
                            sequence=m["sequence"], cycle=m["cycle"], trade_id=m["exchange"]["trade_id"])
            or not restart._owner(m, g) or not _history(m, g, previous, credit=credit) or seq < g["sequence"] or cycle < g["cycle"]
            or seq == g["sequence"] and cycle != g["cycle"]):
        return _abstain("scope_conflict", saved)
    fuel = data.get("fuel_outcome")
    if "pending" in g:
        if data.get("outcome") is None:
            return _abstain("pending", saved)
        p = g["pending"]
        if fuel or p["op"] != OPS[len(g["receipts"])]:
            raise ValueError
        outcome = data["outcome"]
        if p["op"] == "REPAIR":
            restart.grid._verify(g, outcome, seq, cycle)
        else:
            restart._settle(g, outcome, seq, cycle)
        if outcome["ok"] and g["phase"] == "charging":
            g["phase"] = "repairing"
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", saved)
    if not idle_fuel(g, o, fuel):
        if fuel is not None:
            raise ValueError
        return _end(m, "balance_changed")
    g.update(sequence=seq, cycle=cycle, balance=balance(o))
    m.update(sequence=seq, cycle=cycle)
    if not _history(m, g, previous, credit=credit):
        raise ValueError
    if fuel is not None and g["phase"] not in ("complete", "deferred"):
        return _end(m, "interrupted")
    return _plan(m, o, visit, peer=peer)


def decide(data, *, floor=False, watch=False):
    try:
        return _decide(data, floor, watch)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
