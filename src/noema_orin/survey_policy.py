"""Survey local charging options after personally observing recurring loss of power."""
from copy import deepcopy

from noema_client.errors import NoemaError

from . import paths_policy as paths, peer_policy as peer, restart_policy as restart
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance


def _site(o):
    machine = _one(o["location"]["entities"], label="generator", entity_type="INFRASTRUCTURE")
    if not machine or machine.get("scar") or machine.get("in_progress"):
        return
    target = _id(machine["entity_id"])
    condition = _number(machine["condition"])
    if condition > 100 or not _one(o["location"]["entities"], entity_id=target):
        return
    offer = _one(o["affordances"], action="RECHARGE", target_id=target)
    unclaimed = restart.NOTICE in o["unclaimed_lines"] or machine.get("unclaimed") is True
    usable = bool(not unclaimed and condition >= 25 and restart._personal(offer)
                  and _matches(offer, available=True, verb="COMMIT", operation="RECHARGE", target_label="generator")
                  and "requires" not in offer)
    return dict(cycle=_number(o["cycle"]), sequence=_number(o["sequence"]), generator=target,
                condition=condition, unclaimed=unclaimed, usable=usable)


def _qualified(m):
    g = m["grid"]
    draws = [r for r in g["receipts"] if r["op"] == "RECHARGE"]
    return (_matches(g, scope=m["scope"], phase="complete", room=m["origin"], builder=False, loaded=0)
            and "pending" not in g and 0 < _number(g["draws"]) == len(draws) <= 9
            and g["gained"] == 4*len(draws) and g["last_draw"] == draws[-1]["cycle"]
            and all(_matches(r, generator=g["generator"], gained=4)
                    and 0 < _number(r["sequence"]) <= g["sequence"]
                    and _number(r["cycle"]) <= g["cycle"] for r in draws))


def _context(m, o):
    org = _one(o["organizations"], name="Maintenance Mutual", status="ACTIVE")
    if not org:
        return
    exits = {}
    for edge in o["location"]["exits"]:
        direction, target = edge["direction"], _id(edge["to_room_id"])
        if (direction not in paths.DIRECTIONS or direction in exits or target in exits.values()
                or edge.get("two_way") is not True):
            return
        exits[direction] = target
    if m["annex"] in exits.values() and m["origin"]+".yard" in exits.values():
        return dict(org=_id(org["org_id"]), topology=exits)


def _observe(j, o):
    paths._observe_links(j, o)
    room = j["room"]
    j["rooms"][room]["cycle"] = o["cycle"]
    site = _site(o)
    if site:
        j["sites"][room] = site
    else:
        j["sites"].pop(room, None)


def _plan(m, o, guide=None):
    j = m["survey"]
    result = paths._continue(dict(m, paths=j), o, observe=_observe, guide=guide)
    for room, site in j["sites"].items():
        cost, route = paths._route(j, j["home"], room, paid=True)
        site.update(outbound_cost=cost, outbound=route)
    return dict(result, memory=m, reason=result["reason"].replace("paths_", "survey_"))


def _repaired(first, site):
    return (site["unclaimed"] is False and _number(site["condition"]) >= 25
            and site["condition"] > _number(first["condition"]))


def _trigger(j):
    rows = j["trigger"]
    if not 1 <= len(rows) <= 3:
        raise ValueError
    for i, row in enumerate(rows):
        repair = row.get("observed_repair") is True
        if (repair and (i != 1 or not _repaired(rows[0], row))
                or not _matches(row, generator=j["generator"], usable=i == 1 and not repair, unclaimed=i != 1)
                or _number(row["condition"]) > 100
                or (i and (rows[i-1]["cycle"] >= _number(row["cycle"])
                           or rows[i-1]["sequence"] >= _number(row["sequence"])))):
            raise ValueError
    return len(rows)


def _watch(base, o, guide=None):
    m = base["memory"]
    g = m["grid"]
    if not _qualified(m):
        return base
    context = _context(m, o)
    site = _site(o)
    if not context or not site or site["generator"] != g["generator"]:
        m.pop("survey", None)
        return base
    j = m.get("survey")
    if j and not _matches(j, **context, generator=g["generator"], scope=m["scope"]):
        m.pop("survey")
        j = None
    if not j:
        if not site["unclaimed"] or not restart._abandoned(o):
            return base
        m["survey"] = dict(**context, phase="watch", scope=m["scope"], home=m["origin"],
                           room=m["origin"], generator=g["generator"], trigger=[site])
        return base
    count = _trigger(j)
    if count == 1 and not site["usable"]:
        # Reserved service can withhold personal draws even after a visible repair.
        if (o["unclaimed_lines"] != [] or not _repaired(j["trigger"][0], site)
                or any(a.get("action") == "RECHARGE" for a in o["affordances"])):
            return base
        site["observed_repair"] = True
    if (count == 2 and not restart._abandoned(o)
            or site["cycle"] <= j["trigger"][-1]["cycle"] or site["sequence"] <= j["trigger"][-1]["sequence"]):
        return base
    j["trigger"].append(site)
    if _trigger(j) == 3:
        j.update(phase="exploring", goal="survey_power", initial=g["balance"], balance=g["balance"],
                 moves=0, spent=0, receipts=[], rooms={}, sites={}, ambiguities=[])
        return _plan(m, o, guide)
    return base


def _history(m, j):
    if (_trigger(j) != 3 or not _qualified(m) or not _matches(
            j, goal="survey_power", home=m["origin"], scope=m["scope"],
            generator=m["grid"]["generator"], initial=m["grid"]["balance"])
            or j["trigger"][-1]["sequence"] != m["grid"]["sequence"]
            or j["trigger"][-1]["cycle"] != m["grid"]["cycle"]
            or _number(j["moves"]) != len(j["receipts"]) or j["moves"] > paths.MAX_MOVES
            or len(j["rooms"]) > j["moves"]+1 or not j["sites"].keys() <= j["rooms"].keys()):
        raise ValueError
    seq, room, spent = m["grid"]["sequence"], j["home"], 0
    for row in j["receipts"]:
        if (row["from"] != room or row["direction"] not in paths.DIRECTIONS
                or not seq < _number(row["sequence"]) <= m["sequence"]
                or _number(row["energy"]) not in (1, 2)):
            raise ValueError
        room, seq, spent = _id(row["to"]), row["sequence"], spent+row["energy"]
    if (j["room"] != room or spent != _number(j["spent"])
            or not _same(j["balance"], dict(j["initial"], room=room, energy=j["initial"]["energy"]-spent))):
        raise ValueError
    if "pending" in j:
        p = j["pending"]
        if (j["phase"] not in ("exploring", "returning") or j["moves"] >= paths.MAX_MOVES
                or not _matches(p, **{"from": room}, sequence=m["sequence"], cycle=m["cycle"],
                                **j["rooms"][room]["exits"][p["to"]])
                or j["balance"]["energy"]-_number(p["energy"]) < paths.FLOOR):
            raise ValueError


def _resume(data, guide=None):
    m = deepcopy(data["memory"])
    j, o = m["survey"], data["observation"]
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    if (data["role"] != "resident" or o["in_world"] is not True or m["scope"] != scope+["resident"]
            or data.get("fuel_outcome") is not None or seq < m["sequence"] or cycle < m["cycle"]
            or seq == m["sequence"] and cycle != m["cycle"]
            or j["phase"] not in ("exploring", "returning", "complete", "deferred", "stranded")):
        return _abstain("scope_conflict", data["memory"])
    _history(m, j)
    if "pending" in j:
        if data.get("outcome") is None:
            return _abstain("pending", data["memory"])
        paths._verify(j, data["outcome"], scope[2], seq, cycle)
        if j.get("stop") == "refused":
            j["phase"] = "deferred"
    elif data.get("outcome") is not None:
        raise ValueError
    if j["room"] != room or not _same(balance(o), j["balance"]):
        raise ValueError
    m.update(sequence=seq, cycle=cycle)
    if j["phase"] not in ("exploring", "returning"):
        return _abstain("survey_"+j["phase"], m)
    return _plan(m, o, guide)


def decide(data, *, floor=False, watch=False, guide=None):
    try:
        j = (data.get("memory") or {}).get("survey")
        if j and j["phase"] != "watch":
            return _resume(data, guide)
        base = peer.decide(data, floor=floor, watch=watch)
        if base["reason"] == "grid_complete":
            return _watch(base, data["observation"], guide)
        return base
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
