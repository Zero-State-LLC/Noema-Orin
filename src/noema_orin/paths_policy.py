"""Bounded personal route learning after a successful fuel purchase."""

import hashlib
import heapq
import json
from copy import deepcopy

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from . import exchange_policy
from .annex_policy import _matches, _one, _same, _whole_stock
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance

DIRECTIONS = set("north northeast east southeast south southwest west northwest up down".split())
FLOOR, MAX_MOVES = 12, 24


def _personal(a):
    return a and a.get("available") is True and "acting_for" not in a and "office_id" not in a


def _observe_links(j, o):
    room = j["room"]
    links = {}
    edges = o["location"]["exits"]
    for d in sorted(DIRECTIONS):
        matches = [e for e in edges if e.get("direction") == d]
        quotes = [a for a in o["affordances"] if _matches(a, action="MOVE", verb="MOVE", target_id=d)]
        if len(matches) > 1 or len(quotes) > 1:
            key = [room, d]
            if key not in j["ambiguities"]:
                j["ambiguities"].append(key)
            continue
        if not matches or not quotes or not _personal(quotes[0]):
            continue
        edge = matches[0]
        target = _id(edge["to_room_id"])
        cost = quotes[0]["requires"]
        if (
            edge.get("two_way") is True
            and target != room
            and _one(edges, to_room_id=target)
            and any(_same(cost, dict(energy=n)) for n in (1, 2))
        ):
            links[target] = dict(direction=d, energy=cost["energy"])
    j["rooms"][room] = dict(sequence=o["sequence"], exits=links)


def _observe(j, o):
    _observe_links(j, o)
    room = j["room"]
    if room == j["home"]:
        return
    sources = {}
    entities = _whole_stock(o)["location"]["entities"]
    for e in entities:
        if not _matches(e, stock_resource="materials", harvestable=True) or not e["stock_amount"]:
            continue
        target = _id(e["entity_id"])
        a = _one(o["affordances"], action="HARVEST", verb="COMMIT", operation="HARVEST", target_id=target)
        if (
            _one(entities, entity_id=target)
            and _personal(a)
            and any(_same(a["requires"], dict(energy=n, compute=1)) for n in (1, 2))
        ):
            sources[target] = dict(units=e["stock_amount"], requires=a["requires"])
    j["sites"].pop(room, None)
    if sources:
        j["sites"][room] = dict(
            sequence=o["sequence"],
            cycle=o["cycle"],
            sources=sources,
            stock=sum(s["units"] for s in sources.values()),
        )


def _route(j, start, end, paid=False):
    """Use observed reciprocal links. Published routes require actual directed payments."""
    queue = [(0, 0, (start,))]
    seen = set()
    while queue:
        cost, steps, path = heapq.heappop(queue)
        here = path[-1]
        if here in seen:
            continue
        seen.add(here)
        if here == end:
            return cost, list(path)
        for dest, q in j["rooms"][here]["exits"].items():
            if dest not in j["rooms"] or here not in j["rooms"][dest]["exits"]:
                continue
            if paid and not any(_matches(r, to=dest, **q, **{"from": here}) for r in j["receipts"]):
                continue
            heapq.heappush(queue, (cost + q["energy"], steps + 1, path + (dest,)))
    return None, []


def _verify(j, r, actor, seq, cycle):
    q = j["pending"]
    if r["request_id"] != q["id"] or r["provenance"]["player_id"] != actor or q["from"] != j["room"]:
        raise ValueError
    if r["ok"] is False and r.get("settled") is False and r["events"] == []:
        j.update(stop="refused", phase="returning")
        j.setdefault("blocked", []).append([q["from"], q["to"]])
        del j["pending"]
        return
    after = r["observation"]
    (event,) = r["events"]
    expected = dict(j["balance"], room=q["to"], energy=j["balance"]["energy"] - q["energy"])
    if (
        not _matches(r, ok=True, settled=True)
        or after["player_id"] != actor
        or any(after.get(k, v) != v for k, v in zip(("world_id", "genesis_id"), j["scope"]))
        or "acting_for" in event["payload"]
        or "office_id" in event["payload"]
        or after["in_world"] is not True
        or not q["cycle"] <= _number(after["cycle"]) <= cycle
        or not q["sequence"] < _number(event["sequence"]) <= _number(after["sequence"]) <= seq
        or event["event_type"] != "MOVE"
        or not _matches(
            event["payload"],
            player_id=actor,
            direction=q["direction"],
            to=q["to"],
            cost_paid=dict(energy=q["energy"]),
            **{"from": j["room"]},
        )
        or balance(after) != expected
    ):
        raise ValueError
    j["receipts"].append(dict(q, sequence=event["sequence"], cycle=after["cycle"]))
    j.update(room=q["to"], balance=expected, moves=j["moves"] + 1, spent=j["spent"] + q["energy"])
    del j["pending"]


def _begin(data):
    base = exchange_policy.decide(data)
    if base["reason"] != "exchange_bought":
        return base
    m = base["memory"]
    x = m["exchange"]
    first, *fuel = x["receipts"]
    if (
        not _matches(x, side="buyer", phase="bought", loaded=0, fuel_energy=6, fuel_units=3)
        or not _matches(first, op="propose", trade_id=x["trade_id"])
        or len(fuel) != 3
        or any(not _matches(f, op="WAIT_FUEL", gained=2) for f in fuel)
        or not _number(first["sequence"])
        < _number(x["observed_delivery"])
        < _number(fuel[0]["sequence"])
        < _number(fuel[1]["sequence"])
        < _number(fuel[2]["sequence"])
        <= m["sequence"]
    ):
        return _abstain("paths_ineligible", m)
    m["paths"] = dict(
        scope=m["scope"],
        home=m["origin"],
        room=m["origin"],
        balance=x["balance"],
        phase="exploring",
        rooms={},
        sites={},
        moves=0,
        spent=0,
        receipts=[],
        ambiguities=[],
    )
    return _continue(m, data["observation"])


def _continue(m, o, *, observe=_observe, guide=None):
    j = m["paths"]
    room = j["room"]
    if balance(o) != j["balance"] or j["balance"]["cargo"]:
        raise ValueError
    observe(j, o)
    links = j["rooms"][room]["exits"]
    for source, destination in j.get("blocked", []):
        if source == room:
            links.pop(destination, None)
    for site, evidence in j["sites"].items():
        cost, path = _route(j, site, j["home"], True)
        evidence.update(cost=cost, route=path)
    cost, home = _route(j, room, j["home"])
    remaining = MAX_MOVES - j["moves"]
    budget = j["balance"]["energy"] - FLOOR
    if not home or cost > budget or len(home) - 1 > remaining:
        j.update(phase="stranded", stop="no_safe_return")
        return _abstain("paths_stranded", m)
    target = None
    if room == j["home"]:
        j.pop("delivering", None)
    elif room in j["sites"] and not j["sites"][room]["route"]:
        j["delivering"] = room
    prefer, satisfied = guide(j, o) if guide else (None, False)
    if satisfied:
        j["phase"] = "returning"
    if j["phase"] == "exploring":
        candidates = sorted(
            (v["energy"], sum(dest in r["exits"] for r in j["rooms"].values()), dest)
            for dest, v in links.items()
            if dest not in j["rooms"]
        )
        if candidates and not j.get("delivering"):
            price, _, dest = next((row for row in candidates if row[2] == prefer), candidates[0])
            if price + 2 + cost <= budget and remaining >= len(home) + 1:
                target = dest
            else:
                j.update(phase="returning", stop="reserve")
    if target is None and room == j["home"] and j["phase"] == "exploring":
        # A shorter way home may have bypassed a branch with unseen targets.
        options = []
        for via, row in j["rooms"].items():
            unseen = [link["energy"] for dest, link in row["exits"].items() if dest not in j["rooms"]]
            if not unseen or via == room:
                continue
            outbound, path = _route(j, room, via)
            back, ret = _route(j, via, room)
            if (
                path
                and ret
                and outbound + min(unseen) + 2 + back <= budget
                and len(path) + len(ret) <= remaining
            ):
                options.append((outbound, path))
        if options:
            target = min(options)[1][1]
            j["via"] = min(options)[1][-1]
    elif j.get("via") and j["phase"] == "exploring":
        via = j["via"]
        if via == room or target or j.get("delivering"):
            j.pop("via")
        else:
            outbound, path = _route(j, room, via)
            back, ret = _route(j, via, j["home"])
            if path and ret and outbound + back <= budget and len(path) + len(ret) - 2 <= remaining:
                target = path[1]
            else:
                j.update(phase="returning", stop="detour")
    if target is None:
        if room == j["home"]:
            if not satisfied and not j.get("stop") and any(
                t not in j["rooms"] for r in j["rooms"].values() for t in r["exits"]
            ):
                j.update(stop="unreached")
            if not j["moves"] and not j.get("stop"):
                j.update(stop="no_route")
            j["phase"] = "deferred" if j.get("stop") else "complete"
            return _abstain("paths_" + j["phase"], m)
        target = home[1]
    q = links[target]
    args = dict(direction=q["direction"])
    action = validate_proposal(
        ActionProposal(action="MOVE", arguments=args),
        to_observation(o),
        ClientPolicy(allowed_actions=["MOVE"]),
    )
    if action.command != "MOVE" or not _same(action.arguments, args):
        raise ValueError
    key = json.dumps([m["scope"], o["sequence"], room, target, args], sort_keys=True).encode()
    rid = "paths." + hashlib.sha256(key).hexdigest()[:32]
    j["pending"] = dict(
        id=rid, sequence=m["sequence"], cycle=m["cycle"], to=target, **q, **{"from": room}
    )
    return dict(
        proposal=dict(command="MOVE", arguments=args),
        reason="paths_home" if target in j["rooms"] else "paths_survey",
        memory=m,
        request_id=rid,
    )


def _decide(data):
    saved = data.get("memory") or {}
    if "paths" not in saved:
        return _begin(data)
    scope, seq, room = observation_key(data)
    o = data["observation"]
    cycle = _number(o["cycle"])
    m = deepcopy(saved)
    j = m["paths"]
    if (
        m["scope"] != scope + ["resident"]
        or j["scope"] != m["scope"]
        or data["role"] != "resident"
        or j["phase"] not in {"exploring", "returning", "complete", "deferred", "stranded"}
        or not _matches(m["exchange"], phase="bought", side="buyer", room=m["origin"], scope=m["scope"])
        or _number(j["spent"]) + _number(j["balance"]["energy"]) != m["exchange"]["balance"]["energy"]
        or _number(m["version"]) != 1
        or o["in_world"] is not True
        or j["home"] != m["origin"]
        or seq < _number(m["sequence"])
        or cycle < _number(m["cycle"])
        or seq == m["sequence"]
        and cycle != m["cycle"]
        or _number(j["moves"]) != len(j["receipts"])
        or j["moves"] > MAX_MOVES
        or data.get("fuel_outcome") is not None
    ):
        return _abstain("scope_conflict", saved)
    if "pending" in j:
        if data.get("outcome") is None:
            return _abstain("pending", saved)
        _verify(j, data["outcome"], scope[2], seq, cycle)
    elif data.get("outcome") is not None:
        raise ValueError
    if room != j["room"]:
        raise ValueError
    m.update(sequence=seq, cycle=cycle)
    if j["phase"] in ("complete", "deferred", "stranded"):
        return _abstain("paths_" + j["phase"], m)
    return _continue(m, o)


def decide(data):
    try:
        return _decide(data)
    except (
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        AttributeError,
        NoemaError,
        OverflowError,
        RecursionError,
    ):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
