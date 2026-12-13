"""Expand local power access after a witnessed generator service loss."""

import hashlib
import json
from copy import deepcopy

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from . import foundry_policy as foundry, grid_policy as grid, restart_policy as restart
from .annex_policy import SURVEY, EXTEND, _one, _same, _matches, _whole_stock
from . import navigation
from .construction_policy import COST, _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance, idle_fuel

SITE = "site.entry.south"
PROJECT = "project.entry.yard"
POWER = "infra.entry.yard.generator"
BUILD = {"SURVEY_SITE": SURVEY, "EXTEND": EXTEND, "BUILD_CONTRIBUTE": COST}


def _offer(o, op, peer):
    contribution = op == "BUILD_CONTRIBUTE"
    target = PROJECT if contribution else SITE
    a = _one(o["affordances"], action="BUILD", verb="BUILD", operation=op, target_id=target)
    if (
        not restart._personal(a)
        or type(a.get("available")) is not bool
        or not _matches(
            a,
            requires=BUILD[op],
            target_label="solar gantry" if contribution else "Solar Yard",
            direction="south",
        )
    ):
        return
    if contribution:
        e = _one(o["location"]["entities"], entity_id=target)
        if (
            not e
            or not _matches(e, label="solar gantry", entity_type="PROJECT")
            or a.get("player_id") != peer
            or peer == o["player_id"]
            or any(
                src.get(k, peer) != peer
                for src in (e, a)
                for k in ("owner_id", "creator_id", "player_id")
            )
        ):
            return
    return a


def _outage(g, o):
    machine = restart._generator(o)
    return machine and machine["entity_id"] == g["generator"] and restart._abandoned(o)


def _eligible(m, o):
    g = m["restart"]
    b = balance(o)
    if (
        not _matches(g, scope=m["scope"], phase="complete", room=m["origin"], balance=b, loaded=0)
        or b["room"] != m["origin"]
        or b["cargo"]
        or b["energy"] < grid.RESERVE
        or o["trades"]
        or not _outage(g, o)
        or not g["draws"]
        or g["last_draw"] >= o["cycle"]
        or not _matches(
            o["equipment"].get("TOOL_SLOT", {}),
            item_id=g["tool"],
            archetype_id=foundry.RECIPE,
            condition=g["condition"],
        )
        or any(e.get("direction") == "south" for e in o["location"]["exits"])
    ):
        return
    if g["side"] == "seller":
        paid = _one(g["receipts"], op="RESTORE", generator=g["generator"], cost=grid.PRICE)
        repair = _one(g["receipts"], op="REPAIR", generator=g["generator"], cost=grid.REPAIR)
        if (
            paid
            and repair
            and restart._owner(m, g)
            and _number(paid["sequence"]) < _number(repair["sequence"]) < o["sequence"]
        ):
            return "architect"
    elif g["side"] == "buyer" and _one(g["receipts"], op="MESSAGE", message_id=g["message_id"]):
        return "builder"


def _begin(data):
    base = restart.decide(data, extend_draws=True, preventive_repair=True)
    if base["reason"] != "restart_complete":
        return base
    m, o = base["memory"], data["observation"]
    g = m["restart"]
    role = _eligible(m, o)
    if not role:
        return base
    if not ClientPolicy(allowed_actions=["SURVEY_SITE"]).permits("SURVEY_SITE"):
        return _abstain("yard_sdk_unsupported", m)
    architect = role == "architect"
    pulls = 2 if architect else 1
    offer = _offer(o, "SURVEY_SITE" if architect else "BUILD_CONTRIBUTE", g["peer"])
    funds = g["balance"]
    if (
        not offer
        or offer["available"] != architect
        or g["condition"] <= 3 * pulls
        or _number(o["budgets"]["compute"]) < (6 if architect else 2)
        or funds["free"] < 3 * pulls
        or not foundry.harvest({}, o, "apply")
    ):
        return base
    if architect:
        # Leave a full equipped pull for a possible contributor.
        stock = sum(
            e["stock_amount"] // 3
            for e in _whole_stock(o)["location"]["entities"]
            if _matches(e, stock_resource="materials", harvestable=True) and not e.get("scar")
        )
        if stock < 3:
            return base
    m["yard"] = dict(
        scope=m["scope"],
        role=role,
        peer=g["peer"],
        home=m["origin"],
        destination=_id(m["origin"] + ".yard"),
        phase="survey" if architect else "gather",
        room=m["origin"],
        started=m["cycle"],
        sequence=m["sequence"],
        cycle=m["cycle"],
        initial=funds,
        balance=funds,
        tool=g["tool"],
        condition=g["condition"],
        loaded=0,
        harvests=0,
        draws=0,
        builder=False,
        generator=POWER,
        gained=0,
        spent=0,
        fuel_units=0,
        fuel_energy=0,
        receipts=[],
    )
    return _plan(m, o)


def _stop(m, reason):
    j = m["yard"]
    j.update(phase="deferred" if j["room"] == j["home"] else "stranded", stop=reason)
    return _abstain("yard_" + j["phase"], m)


def _issue(m, o, op, args, cost, **extra):
    j = m["yard"]
    before = {k: _number(o["budgets"][k]) for k in ("energy", "compute", "storage")}
    if before["energy"] < 14 + cost.get("energy", 0) or before["compute"] < cost.get("compute", 0):
        return _stop(m, "reserve")
    validated = validate_proposal(
        ActionProposal(action=op, arguments={} if op in BUILD else args, target_id=args.get("entity_id")),
        to_observation(o),
        ClientPolicy(allowed_actions=[op]),
    )
    cmd = "BUILD" if op in BUILD else "COMMIT" if op == "HARVEST" else op
    wire = dict(command=cmd, arguments=args if cmd == op else dict(args, operation=op))
    if validated.command != cmd or not _same(validated.arguments, wire["arguments"]):
        raise ValueError
    key = json.dumps([m["scope"], j["sequence"], wire], sort_keys=True).encode()
    rid = "yard." + hashlib.sha256(key).hexdigest()[:32]
    j["pending"] = dict(
        op=op,
        id=rid,
        sequence=j["sequence"],
        cycle=j["cycle"],
        args=args,
        before=before,
        cost=cost,
        **extra,
    )
    return dict(proposal=wire, request_id=rid, memory=m, reason="yard_" + op.lower())


def _link(o, direction, dest):
    location = o["location"]
    if navigation.tagged(location):
        if direction not in ("south", "north") or not dest:
            return False
        kind = "solar_yard" if direction == "south" else "entry"
        return navigation.resolve(location, kind, direction=direction, destination=dest) is not None
    edges = o["location"]["exits"]
    e = _one(edges, direction=direction)
    return (
        e
        and _matches(e, two_way=True, to_room_id=dest)
        and _one(edges, to_room_id=dest)
        and (direction == "north" or e.get("to_room_name") == "Solar Yard")
    )


def _move(m, o):
    j = m["yard"]
    direction, dest = ("south", j["destination"]) if j["room"] == j["home"] else ("north", j["home"])
    a = _one(o["affordances"], action="MOVE", verb="MOVE", target_id=direction)
    if (
        not _link(o, direction, dest)
        or not restart._personal(a)
        or a.get("available") is not True
        or not any(_same(a["requires"], dict(energy=n)) for n in (1, 2))
        or j["loaded"]
    ):
        return _stop(m, "no_confirmed_route")
    return _issue(m, o, "MOVE", dict(direction=direction), a["requires"], dest=dest)


def _plan(m, o):
    j = m["yard"]
    phase = j["phase"]
    if phase in ("complete", "deferred", "stranded"):
        return _abstain("yard_" + phase, m)
    if o["trades"] or not _matches(
        o["equipment"].get("TOOL_SLOT", {}),
        item_id=j["tool"],
        archetype_id=foundry.RECIPE,
        condition=j["condition"],
    ):
        return _stop(m, "context_changed")
    age = j["cycle"] - j["started"]
    if phase in ("survey", "gather"):
        architect = j["role"] == "architect"
        if age >= 4 or not _outage(m["restart"], o):
            return _stop(m, "site_changed")
        op = "SURVEY_SITE" if phase == "survey" else "EXTEND" if architect else "BUILD_CONTRIBUTE"
        a = _offer(o, op, j["peer"])
        if not a or a["available"] != (j["loaded"] >= BUILD[op].get("storage", 0)):
            return _stop(m, "offer_changed")
        if not a["available"]:
            harvest = foundry.harvest(j, o, "apply")
            if not harvest or j["harvests"] >= (2 if architect else 1) or j["condition"] <= 3:
                return _stop(m, "no_material")
            verb, args, price, extra = harvest
            return _issue(m, o, verb, args, price, **extra)
        return _issue(m, o, op, dict(entity_id=a["target_id"]), BUILD[op])
    if phase == "awaiting":
        if age >= 10:
            return _stop(m, "commission_timeout")
        if j["loaded"] or not _link(o, "south", j["destination"]):
            return _abstain("yard_wait", m)
        j.setdefault("access_sequence", j["sequence"])
        if j["balance"]["energy"] >= grid.RESERVE:
            j["phase"] = "complete"
            return _abstain("yard_complete", m)
        return _move(m, o)
    if phase == "return":
        return _move(m, o)
    if phase == "charging":
        back = _one(o["affordances"], action="MOVE", verb="MOVE", target_id="north")
        if (
            not restart._personal(back)
            or back.get("available") is not True
            or not any(_same(back["requires"], dict(energy=n)) for n in (1, 2))
        ):
            return _stop(m, "no_confirmed_route")
        if (
            age >= 18
            or j["draws"] >= 3
            or j["balance"]["energy"] >= grid.RESERVE + back["requires"]["energy"]
            or not _link(o, "north", j["home"])
            or restart.NOTICE in o["unclaimed_lines"]
        ):
            return _move(m, o)
        machine = restart._generator(o)
        if not machine or machine["entity_id"] != POWER:
            return _move(m, o)
        offer = grid._select(j, o, grid.Limits())
        if offer:
            verb, args, price, extra = offer
            if verb != "RECHARGE":
                raise ValueError
            return _issue(m, o, verb, args, price, **extra)
        if j["cycle"] - j.get("last_draw", j["arrival"]) >= 4:
            return _move(m, o)
        return _abstain("yard_wait", m)
    raise ValueError


def _settle(j, r, seq, cycle):
    p = j["pending"]
    op = p["op"]
    if op == "HARVEST" or r["ok"] is False:
        grid._verify(j, r, seq, cycle)
        if r["ok"] is False and j["room"] != j["home"]:
            j["phase"] = "return" if op == "RECHARGE" else "stranded"
        return
    actor = j["scope"][2]
    after = r["observation"]
    events = r["events"]
    if (
        not _matches(r, request_id=p["id"], ok=True, settled=True)
        or r["provenance"]["player_id"] != actor
        or not _matches(after, player_id=actor, in_world=True)
        or any(after.get(k, v) != v for k, v in zip(("world_id", "genesis_id"), j["scope"]))
        or not p["cycle"] <= _number(after["cycle"]) <= cycle
        or not events
        or not p["sequence"] < _number(events[0]["sequence"])
        or not events[-1]["sequence"] == _number(after["sequence"]) <= seq
        or any(_number(e["sequence"]) != events[0]["sequence"] + i for i, e in enumerate(events))
    ):
        raise ValueError
    cost = p["cost"]
    kinds = [e["event_type"] for e in events]
    payload = [e["payload"] for e in events]
    before = p["before"]
    if op == "RECHARGE":
        gained = min(4, 80 - before["energy"])
        health = p["condition"]
        if (
            kinds != ["ENTITY_UPDATE"]
            or gained <= 0
            or health < 25
            or j["room"] != j["destination"]
            or p["args"]["entity_id"] != POWER
            or after["cycle"] - j.get("last_draw", -3) < 3
            or payload[0].get("acting_for")
            or payload[0].get("office_id")
            or after["location"]["room_id"] != j["room"]
            or grid._cargo(after)
            or not _matches(
                payload[0],
                entity_id=POWER,
                actor_id=actor,
                operation=op,
                field="condition",
                energy_delta=gained,
                to=health - 2,
                **{"from": health},
            )
            or not _matches(grid._machine(after, POWER), condition=health - 2)
            or not _matches(after["budgets"], **dict(before, energy=before["energy"] + gained))
        ):
            raise ValueError
        j.update(
            balance=balance(after),
            draws=j["draws"] + 1,
            gained=j["gained"] + gained,
            last_draw=after["cycle"],
        )
        j["receipts"].append(
            dict(
                op=op,
                sequence=events[-1]["sequence"],
                cycle=after["cycle"],
                gained=gained,
                generator=POWER,
                condition=health - 2,
            )
        )
        del j["pending"]
        return
    if (
        not _matches(
            after["budgets"],
            energy=before["energy"] - cost["energy"],
            compute=before["compute"] - cost.get("compute", 0),
            storage=before["storage"] + cost.get("storage", 0),
        )
        or grid._cargo(after) != j["loaded"] - cost.get("storage", 0)
        or not _matches(payload[0], player_id=actor, cost_paid=cost)
        or payload[0].get("office_id")
        or payload[0].get("acting_for")
    ):
        raise ValueError
    if op == "MOVE":
        if kinds != ["MOVE"] or not _matches(
            payload[0], direction=p["args"]["direction"], to=p["dest"], **{"from": j["room"]}
        ):
            raise ValueError
        j["room"] = p["dest"]
        if p["dest"] == j["destination"]:
            j.update(phase="charging", arrival=after["cycle"])
        elif j["draws"] and after["budgets"]["energy"] >= grid.RESERVE:
            j["phase"] = "complete"
        else:
            j.update(phase="deferred", stop="insufficient_power")
    elif (
        p["args"]["entity_id"] != (PROJECT if op == "BUILD_CONTRIBUTE" else SITE)
        or kinds[0] != "BUDGET_CONSUMED"
        or payload[0]["reason"] != op
        or not _same(cost, BUILD[op])
    ):
        raise ValueError
    elif op == "SURVEY_SITE":
        if kinds[1:] != ["SITE_SURVEYED"] or not _matches(
            payload[1], actor_id=actor, room_id=j["home"], direction="south", site_id=SITE
        ):
            raise ValueError
        j.update(phase="gather", site=SITE)
    elif op == "EXTEND":
        if kinds[1:] != ["ENTITY_CREATE"] or not _matches(
            payload[1],
            entity_id=PROJECT,
            room_id=j["home"],
            owner_id=actor,
            label="solar gantry",
            site_id=SITE,
        ):
            raise ValueError
        j.update(phase="awaiting", project=PROJECT)
    elif op == "BUILD_CONTRIBUTE":
        if (
            kinds[1:] != ["ENTITY_UPDATE", "ROOM_COMMISSIONED"]
            or not _matches(
                payload[1],
                entity_id=PROJECT,
                room_id=j["home"],
                actor_id=actor,
                operation=op,
                completed=True,
            )
            or payload[1]["set"]["in_progress"] is not False
            or not _matches(
                payload[2],
                actor_id=actor,
                project_id=PROJECT,
                parent_room_id=j["home"],
                room_id=j["destination"],
                direction="south",
            )
            or not _link(after, "south", j["destination"])
        ):
            raise ValueError
        j.update(phase="awaiting", project=PROJECT)
    else:
        raise ValueError
    if after["location"]["room_id"] != j["room"]:
        raise ValueError
    j.update(balance=balance(after), loaded=grid._cargo(after), spent=j["spent"] + cost["energy"])
    j["receipts"].append(
        dict(op=op, sequence=events[-1]["sequence"], cycle=after["cycle"], cost=cost, room=j["room"])
    )
    del j["pending"]


def _history(j, m):
    g = m["restart"]
    role = "architect" if g["side"] == "seller" else "builder"
    rows = j["receipts"]
    if (
        j["role"] != role
        or not restart._authorized(g, m)
        or len(rows) > 15
        or sum(r["op"] == "HARVEST" for r in rows) != _number(j["harvests"])
        or sum(r["op"] == "RECHARGE" for r in rows) != _number(j["draws"])
        or sum(r["op"] == "WAIT_FUEL" for r in rows) != _number(j["fuel_units"])
        or sum(r["op"] == "MOVE" for r in rows) > 2
        or any(_number(a["sequence"]) >= _number(b["sequence"]) for a, b in zip(rows, rows[1:]))
    ):
        return False
    if role == "architect":
        if not _one(g["receipts"], op="REPAIR", generator=g["generator"], cost=grid.REPAIR):
            return False
        if j["phase"] == "gather" and not _one(rows, op="SURVEY_SITE"):
            return False
    if j["phase"] in ("awaiting", "charging", "return", "complete"):
        op = "EXTEND" if role == "architect" else "BUILD_CONTRIBUTE"
        return j["project"] == PROJECT and _one(rows, op=op)
    return True


def _service_delta(m, o):
    """Reconcile the host's single paid Civic handover without rewriting Yard history."""
    if "service_account" not in m:
        return 0
    account, j, g = m["service_account"], m["yard"], m["restart"]
    world, genesis, actor, _ = m["scope"]
    seq, cycle = _number(account["sequence"]), _number(account["cycle"])
    last = j["receipts"][-1]
    spent, received = _number(account["spent"]), _number(account["received"])
    status = {}
    if "status" in account:
        # The host verifies the provider receipt and Scout's paid return.
        # The Yard cursor may advance beyond that receipt, never precede it.
        if (spent, received) not in ((12, 4), (12, 8)) or seq > j["sequence"] or cycle > j["cycle"]:
            raise ValueError
        status["status"] = "interrupted"
    elif (spent, received) not in ((9, 11), (12, 12)):
        raise ValueError
    if (
        not _same(account, dict(
            actor=actor, world_id=world, genesis_id=genesis, tool=g["tool"],
            sequence=seq, cycle=cycle, prior_wear=3, wear=3, spent=spent, received=received, **status,
        ))
        or not _matches(last, op="MOVE", room=m["origin"])
        or not _number(last["sequence"]) < seq <= o["sequence"]
        or not _number(last["cycle"]) < cycle <= o["cycle"]
        or not _matches(j, role="architect", phase="complete", room=m["origin"],
                        tool=g["tool"], harvests=2, draws=3, loaded=0)
        or "pending" in j
        or _number(j["balance"]["energy"]) != 78+received-spent
    ):
        raise ValueError
    condition = _number(g["condition"]) - 3 * j["harvests"] - account["prior_wear"] - account["wear"]
    tool = dict(item_id=g["tool"], archetype_id=foundry.RECIPE, condition=condition)
    item, = o["inventory"]
    if (
        not 0 < _number(j["condition"]) == condition
        or not _matches(o["equipment"]["TOOL_SLOT"], **tool)
        or not _matches(item, equipped_slot="TOOL_SLOT", **tool)
    ):
        raise ValueError
    return account["received"] - account["spent"]


def _decide(data):
    saved = data.get("memory") or {}
    if "yard" not in saved:
        if "service_account" in saved:
            raise ValueError
        return _begin(data)
    scope, seq, room = observation_key(data)
    o = data["observation"]
    cycle = _number(o["cycle"])
    m = deepcopy(saved)
    j = m["yard"]
    if (
        data["role"] != "resident"
        or _number(m["version"]) != 1
        or m["scope"] != scope + ["resident"]
        or not _matches(
            j,
            scope=m["scope"],
            home=m["origin"],
            sequence=m["sequence"],
            cycle=m["cycle"],
            destination=m["origin"] + ".yard",
            generator=POWER,
            peer=m["restart"]["peer"],
            initial=m["restart"]["balance"],
        )
        or not _matches(m["restart"], scope=m["scope"], room=m["origin"], phase="complete")
        or o["in_world"] is not True
        or seq < _number(m["sequence"])
        or cycle < _number(m["cycle"])
        or seq == m["sequence"]
        and cycle != m["cycle"]
        or not _history(j, m)
        or _number(j["draws"]) > 3
        or _number(j["harvests"]) > 2
    ):
        return _abstain("scope_conflict", saved)
    delta = _service_delta(m, o)
    fuel = data.get("fuel_outcome")
    if "service_account" in m and fuel is not None:
        raise ValueError
    if "pending" in j:
        if data.get("outcome") is None:
            return _abstain("pending", saved)
        if fuel is not None:
            raise ValueError
        r = data["outcome"]
        _settle(j, r, seq, cycle)
        if r["ok"] and (
            not _same(r["observation"]["material_lots"], o["material_lots"])
            or r["observation"]["budgets"]["compute"] != o["budgets"]["compute"]
        ):
            raise ValueError
    elif data.get("outcome") is not None:
        raise ValueError
    if room != j["room"] or not idle_fuel(j, o, fuel):
        raise ValueError
    if fuel is not None:
        if not _same(fuel["observation"]["material_lots"], o["material_lots"]):
            raise ValueError
        debit = fuel["events"][-1]
        j["receipts"].append(
            dict(
                op="WAIT_FUEL",
                sequence=debit["sequence"],
                cycle=fuel["observation"]["cycle"],
                gained=debit["payload"]["energy_gained"],
            )
        )
    j.update(sequence=seq, cycle=cycle, balance=balance(o), loaded=grid._cargo(o))
    m.update(sequence=seq, cycle=cycle)
    if j["initial"]["energy"] - j["spent"] + j["fuel_energy"] + j["gained"] + delta != j["balance"]["energy"]:
        raise ValueError
    return _plan(m, o)


def decide(data):
    try:
        return _decide(data)
    except (
        KeyError,
        ValueError,
        TypeError,
        IndexError,
        NoemaError,
        AttributeError,
        RecursionError,
        OverflowError,
    ):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
