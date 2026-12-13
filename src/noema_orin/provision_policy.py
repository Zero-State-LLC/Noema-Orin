"""Build a personal cutter using local survey evidence, then replenish energy."""

from copy import deepcopy
import hashlib
import json

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from . import foundry_policy as workshop, paths_policy as paths
from .annex_policy import _same, _matches, _one
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance, idle_fuel

TARGET, USES, MAX_MOVES = 52, 8, 14


def _select(m):
    survey = m["paths"]
    choices = []
    for room, site in survey["sites"].items():
        cost, route = paths._route(survey, room, m["origin"], True)
        if (
            cost
            and _matches(site, cost=cost, route=route)
            and _number(site["sequence"]) <= m["sequence"]
            and any(_number(s["units"]) >= 2 for s in site["sources"].values())
        ):
            choices.append((cost, room))
    return min(choices)[1] if choices else None


def _start(data):
    base = paths.decide(data)
    if base["reason"] != "paths_complete":
        return base
    m, o = base["memory"], data["observation"]
    b = balance(o)
    if (
        b["room"] != m["origin"]
        or b != m["paths"]["balance"]
        or b["cargo"]
        or o["trades"]
        or o["equipment"].get("TOOL_SLOT")
        or b["energy"] >= TARGET
    ):
        return _abstain("provision_ineligible", m)
    site = _select(m)
    j = dict(
        scope=m["scope"],
        phase="ore",
        origin=m["origin"],
        room=m["origin"],
        annex=m["annex"],
        site=site,
        rooms=deepcopy(m["paths"]["rooms"]),
        initial=b,
        balance=b,
        loaded=0,
        uses=0,
        receipts=[],
        moves=0,
        index=0,
        cargo={},
        sequence=m["sequence"],
        cycle=m["cycle"],
        spent=0,
        compute=_number(o["budgets"]["compute"]),
        fuel_units=0,
        fuel_energy=0,
    )
    m["provision"] = j
    if not site or m["annex"] not in j["rooms"]:
        j.update(phase="deferred", stop="no_verified_source")
    else:
        out, trip = paths._route(j, j["origin"], site)
        back, ret = paths._route(j, site, j["origin"])
        # Budget both harvests, one craft, heavy haul and annex round trip,
        # then allow one paid cutter use above the return reserve.
        if (
            not trip
            or not ret
            or m["annex"] not in j["rooms"][j["origin"]]["exits"]
            or j["origin"] not in j["rooms"][j["annex"]]["exits"]
            or b["free"] < 4
            or j["compute"] < 4 + USES
            or b["energy"] < paths.FLOOR + out + 2 * (len(ret) - 1) + 9 + 4 + 1
            or len(trip) + len(ret) > MAX_MOVES
        ):
            j.update(phase="deferred", stop="capacity")
    return _plan(m, o)


def _links(j, o):
    # Keep survey evidence frozen. Refresh only the current room in our working graph.
    room = j["room"]
    view = dict(room=room, home=room, rooms={}, ambiguities=[])
    paths._observe(view, o)
    learned = j["rooms"][room]["exits"]
    live = view["rooms"][room]["exits"]
    j["rooms"][room]["exits"] = {
        k: q
        for k, q in live.items()
        if k in learned and learned[k]["direction"] == q["direction"] and k in j["rooms"]
    }


def _harvest(j, m, o):
    if j["phase"] == "ore":
        sources = m["paths"]["sites"][j["site"]]["sources"]
        eligible = [
            e
            for e in o["location"]["entities"]
            if e.get("entity_id") in sources
            and _one(o["location"]["entities"], entity_id=e["entity_id"])
            and e.get("label") == "ferrous seam"
            and sources[e["entity_id"]]["units"] >= 2
        ]
        o = dict(o, location=dict(o["location"], entities=eligible))
    phase = "apply" if j["phase"] == "refuel" else j["phase"]
    return workshop.harvest(j, o, phase)


def _plan(m, o):
    j = m["provision"]
    if j["phase"] in ("deferred", "stranded", "complete"):
        return _abstain("provision_" + j["phase"], m)
    _links(j, o)
    room, home = j["room"], j["origin"]
    if j["phase"] == "refuel" and room == home and j["loaded"]:
        return _abstain("provision_fuel", m)
    if j["phase"] == "refuel" and room == home and j["balance"]["energy"] >= TARGET:
        j.update(phase="complete")
        return _abstain("provision_complete", m)
    selected = None
    dest = {"ore": j["site"], "craft": j["annex"]}.get(j["phase"], home)
    if o["trades"]:
        j["stop"] = "occupied"
    elif room == dest and not j.get("stop"):
        if j["phase"] == "craft":
            a = workshop.recipe(o)
            if a and a["available"] and j["cargo"] == workshop.LOTS:
                selected = "CRAFT", dict(recipe_id=workshop.RECIPE), workshop.COST, {}
        elif j["phase"] == "refuel" and (j["uses"] >= USES or j["condition"] <= 3):
            j["stop"] = "limit"
        elif j["phase"] in ("ore", "salvage", "refuel"):
            selected = _harvest(j, m, o)
        if not selected:
            j.setdefault("stop", j["phase"] + "_unavailable")
    if not selected:
        if not j.get("stop"):
            _, route = paths._route(j, room, dest)
            if not route:
                j["stop"] = "lost_route"
        if j.get("stop"):
            j["phase"] = "returning"
            if room == home:
                j.update(phase="deferred")
                return _abstain("provision_deferred", m)
            _, route = paths._route(j, room, home)
        if not route or j["moves"] >= MAX_MOVES:
            j.update(phase="stranded", stop="no_safe_return")
            return _abstain("provision_stranded", m)
        target = route[1]
        link = j["rooms"][room]["exits"][target]
        selected = (
            "MOVE",
            dict(direction=link["direction"]),
            dict(energy=link["energy"]),
            dict(dest=target, key="room"),
        )
    op, args, cost, details = selected
    before = {k: _number(o["budgets"][k]) for k in ("energy", "compute", "storage")}
    _, ret = paths._route(j, details.get("dest", room), home)
    if (
        not ret
        or before["energy"] < paths.FLOOR + cost["energy"] + 2 * (len(ret) - 1)
        or before["compute"] < cost.get("compute", 0)
        or before["storage"] < details.get("units", 0)
        or j["moves"] + int(op == "MOVE") + len(ret) - 1 > MAX_MOVES
    ):
        if j["phase"] != "returning":
            j.update(stop="reserve", phase="returning")
            return _plan(m, o)
        j.update(phase="stranded", stop="reserve")
        return _abstain("provision_stranded", m)
    action = validate_proposal(
        ActionProposal(action=op, arguments=args, target_id=args.get("entity_id")),
        to_observation(o),
        ClientPolicy(allowed_actions=[op]),
    )
    wire = dict(
        command="MOVE" if op == "MOVE" else "COMMIT",
        arguments=args if op == "MOVE" else dict(operation=op, **args),
    )
    if action.command != wire["command"] or not _same(action.arguments, wire["arguments"]):
        raise ValueError
    key = json.dumps([m["scope"], m["sequence"], room, wire], sort_keys=True).encode()
    rid = "provision." + hashlib.sha256(key).hexdigest()[:32]
    j["pending"] = dict(
        id=rid,
        before=before,
        cycle=m["cycle"],
        sequence=m["sequence"],
        op=op,
        args=args,
        cost=cost,
        **details,
    )
    return dict(proposal=wire, request_id=rid, memory=m, reason="provision_" + j["phase"])


def _settle(j, o, r):
    p = j["pending"]
    op = p["op"]
    room = j["room"]
    workshop.verify(j, r, o["player_id"], o["sequence"], o["cycle"], step=j["phase"])
    if j.pop("blocked", None):
        if op == "MOVE":
            j["rooms"][room]["exits"].pop(p["dest"])
        j.update(stop="refused", phase="returning")
        return
    after = r["observation"]
    if (
        after["in_world"] is not True
        or balance(after) != balance(o)
        or any(after.get(k, v) != v for k, v in zip(("world_id", "genesis_id"), j["scope"]))
        or not _same(after["equipment"].get("TOOL_SLOT"), o["equipment"].get("TOOL_SLOT"))
        or any(e["payload"].get("acting_for") or e["payload"].get("office_id") for e in r["events"])
        or not _same(after["material_lots"], o["material_lots"])
        or after["budgets"]["compute"] != o["budgets"]["compute"]
    ):
        raise ValueError
    j["spent"] += p["cost"]["energy"]
    j["receipts"][-1].update(op=op, energy=p["cost"]["energy"], room=j["room"], id=p["id"])
    if op == "MOVE":
        j["moves"] += 1
    elif op == "CRAFT":
        j["phase"] = "refuel"
    elif j["phase"] == "refuel":
        j["uses"] += 1
    else:
        j["phase"] = "salvage" if j["phase"] == "ore" else "craft"
    j.update(balance=balance(after), compute=after["budgets"]["compute"], loaded=sum(j["cargo"].values()))


def _decide(data):
    saved = data.get("memory") or {}
    if "provision" not in saved:
        return _start(data)
    m = deepcopy(saved)
    j = m["provision"]
    scope, seq, room = observation_key(data)
    o = data["observation"]
    cycle = _number(o["cycle"])
    if (
        data["role"] != "resident"
        or _number(m["version"]) != 1
        or m["scope"] != scope + ["resident"]
        or not _matches(
            j,
            scope=m["scope"],
            origin=m["origin"],
            annex=m["annex"],
            cycle=m["cycle"],
            sequence=m["sequence"],
            initial=m["paths"]["balance"],
        )
        or not _matches(m["paths"], phase="complete", home=m["origin"], scope=m["scope"])
        or seq < _number(m["sequence"])
        or cycle < _number(m["cycle"])
        or seq == m["sequence"]
        and cycle != m["cycle"]
        or o["in_world"] is not True
        or j["phase"]
        not in {"ore", "salvage", "craft", "refuel", "returning", "deferred", "stranded", "complete"}
        or j["site"] is not None
        and j["site"] != _select(m)
        or _number(j["uses"]) > USES
        or _number(j["moves"]) > MAX_MOVES
        or _number(j["index"]) + _number(j["fuel_units"]) != len(j["receipts"])
        or len(j["receipts"]) > MAX_MOVES + 3 + 4 * USES
    ):
        return _abstain("scope_conflict", saved)
    fuel = data.get("fuel_outcome")
    if "pending" in j:
        if data.get("outcome") is None:
            return _abstain("pending", saved)
        if fuel is not None:
            raise ValueError
        _settle(j, o, data["outcome"])
    elif data.get("outcome") is not None:
        raise ValueError
    elif j["phase"] in ("deferred", "complete", "stranded") and not j["loaded"] and fuel is None:
        # Ordinary idle waits may restore compute after this goal has ended.
        m.update(sequence=seq, cycle=cycle)
        j.update(sequence=seq, cycle=cycle)
        return _abstain("provision_" + j["phase"], m)
    if not idle_fuel(j, o, fuel):
        raise ValueError
    if fuel is not None:
        if (
            _number(fuel["observation"]["budgets"]["compute"]) != min(64, j["compute"] + 4)
            or not _same(fuel["observation"]["material_lots"], o["material_lots"])
            or not _same(
                fuel["observation"]["equipment"].get("TOOL_SLOT"), o["equipment"].get("TOOL_SLOT")
            )
        ):
            raise ValueError
        j["compute"] = _number(fuel["observation"]["budgets"]["compute"])
        j["cargo"] = workshop.amounts(o["material_lots"])
        j["receipts"].append(
            dict(
                op="WAIT_FUEL",
                sequence=fuel["events"][-1]["sequence"],
                cycle=fuel["observation"]["cycle"],
                id=fuel["request_id"],
            )
        )
    slot = o["equipment"].get("TOOL_SLOT")
    if (
        j["room"] != room
        or workshop.amounts(o["material_lots"]) != j["cargo"]
        or _number(o["budgets"]["compute"]) != j["compute"]
        or (
            slot is not None
            if "tool" not in j
            else not _matches(
                slot, item_id=j["tool"], archetype_id=workshop.RECIPE, condition=j["condition"]
            )
        )
        or balance(o)["energy"] != j["initial"]["energy"] + j["fuel_energy"] - j["spent"]
    ):
        raise ValueError
    m.update(sequence=seq, cycle=cycle)
    j.update(sequence=seq, cycle=cycle, balance=balance(o))
    return _plan(m, o)


def decide(data):
    try:
        return _decide(data)
    except (
        KeyError,
        ValueError,
        IndexError,
        TypeError,
        NoemaError,
        OverflowError,
        AttributeError,
        RecursionError,
    ):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
