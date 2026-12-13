"""One local generator service request between former trade partners."""

from copy import deepcopy
import hashlib
import json

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from . import foundry_policy as foundry, grid_policy as grid, provision_policy
from .annex_policy import _one, _same, _matches
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance, idle_fuel

ASK = "Request generator service for "
NOTICE = "The generator is unclaimed."
FEE = dict(compute=1)
BASE = dict(grid.PRICE, storage=5)


def _abandoned(o):
    lines = o["unclaimed_lines"]
    return (
        isinstance(lines, list)
        and lines.count(NOTICE) == 1
        and not any(a.get("action") == "RECHARGE" for a in o["affordances"])
    )


def _generator(o):
    g = _one(o["location"]["entities"], label="generator")
    if (
        g
        and g.get("entity_type") == "INFRASTRUCTURE"
        and not g.get("scar")
        and not g.get("in_progress")
        and 25 <= _number(g["condition"]) <= 100
    ):
        return g


def _personal(a):
    return a and not {"acting_for", "office_id", "item_id", "extent"}.intersection(a)


def _owner(m, g):
    old = m["grid"]
    build = _one(old["receipts"], op="CONSTRUCT", generator=g["generator"], cost=grid.PRICE)
    sale = _one(m["exchange"]["receipts"], op="accept", trade_id=g["trade_id"])
    return (
        _matches(
            old,
            scope=m["scope"],
            room=m["origin"],
            generator=g["generator"],
            builder=True,
            phase="complete",
        )
        and build
        and sale
        and _number(build["sequence"]) < _number(sale["sequence"]) <= g["sequence"]
        and _number(sale["cycle"]) < g["delivered"] <= g["started"]
    )


def _begin(data, flags):
    base = provision_policy.decide(data)
    if base["reason"] not in ("exchange_sold", "provision_complete"):
        return base
    m, o = base["memory"], data["observation"]
    x = m["exchange"]
    machine = _generator(o)
    b = balance(o)
    buyer = base["reason"] == "provision_complete"
    side = "buyer" if buyer else "seller"
    source = m["provision"] if buyer else x
    if (
        not _matches(
            x, side=side, phase="bought" if buyer else "sold", scope=m["scope"], room=m["origin"]
        )
        or not _matches(source, scope=m["scope"], balance=b, room=m["origin"], loaded=0)
        or b["room"] != m["origin"]
        or not machine
        or not _abandoned(o)
        or b["cargo"]
        or o["trades"]
        or not _id(x["peer"]).startswith("player.")
        or x["peer"] == o["player_id"]
        or not _id(x["trade_id"]).startswith("trade.")
    ):
        return base
    g = dict(
        scope=m["scope"],
        room=m["origin"],
        side=side,
        started=m["cycle"],
        cycle=m["cycle"],
        sequence=m["sequence"],
        generator=_id(machine["entity_id"]),
        peer=x["peer"],
        trade_id=x["trade_id"],
        initial=b,
        builder=False,
        balance=b,
        loaded=0,
        harvests=0,
        fuel_units=0,
        fuel_energy=0,
        spent=0,
        draws=0,
        gained=0,
        receipts=[],
        tool=_id(source["tool"]),
        condition=_number(source["condition"]),
    )
    if buyer:
        if not 52 <= b["energy"] <= grid.RESERVE - 12:
            return base
        g.update(phase="requesting")
    else:
        msg = _one(o["messages"], sender_id=x["peer"], text=ASK + x["trade_id"])
        if not msg or not 0 <= m["cycle"] - _number(msg["delivered_cycle"]) <= 1:
            return base
        g.update(phase="gathering", message_id=_id(msg["message_id"]), delivered=msg["delivered_cycle"])
        if not _owner(m, g):
            return base
    if flags:
        g["flags"] = flags
    m["restart"] = g
    return _plan(m, o)


def _request_id(g, wire):
    key = json.dumps([g["scope"], g["trade_id"], g["sequence"], wire], sort_keys=True).encode()
    return "restart." + hashlib.sha256(key).hexdigest()[:32]


def _issue(m, o, op, args, cost, **extra):
    g = m["restart"]
    before = {k: _number(o["budgets"][k]) for k in ("energy", "compute", "storage")}
    if before["energy"] < 12 + cost.get("energy", 0) or before["compute"] < cost.get("compute", 0):
        return _stop(m, "reserve")
    target = args.get("entity_id", args.get("recipient_id"))
    validated = validate_proposal(
        ActionProposal(action=op, arguments=args, target_id=target),
        to_observation(o),
        ClientPolicy(allowed_actions=[op]),
    )
    cmd = {
        "MESSAGE": "MESSAGE",
        "HARVEST": "COMMIT",
        "RESTORE": "BUILD",
        "REPAIR": "COMMIT",
        "RECHARGE": "RECHARGE",
    }[op]
    wire = dict(command=cmd, arguments=args if cmd == op else dict(args, operation=op))
    if validated.command != cmd or not _same(validated.arguments, wire["arguments"]):
        raise ValueError
    rid = _request_id(g, wire)
    g["pending"] = dict(
        id=rid,
        op=op,
        args=args,
        cost=cost,
        before=before,
        cycle=g["cycle"],
        sequence=g["sequence"],
        **extra,
    )
    return dict(memory=m, request_id=rid, proposal=wire, reason="restart_" + op.lower())


def _stop(m, reason):
    m["restart"].update(phase="deferred", stop=reason)
    return _abstain("restart_deferred", m)


def _gather(m, o, machine, *, minimum_energy=64):
    g = m["restart"]
    if not _abandoned(o) or g["cycle"] - g["delivered"] >= 4:
        return _stop(m, "no_service_terms")
    a = _one(
        o["affordances"],
        action="BUILD",
        verb="BUILD",
        operation="RESTORE",
        target_id=g["generator"],
        target_label="generator",
    )
    if not a and not g["harvests"]:
        return _abstain("restart_wait", m)
    # The price drops by one when the first refined materials are in hand.
    cost = grid.PRICE if g["harvests"] else BASE
    if (
        not _personal(a)
        or not _matches(a, requires=cost, available=g["loaded"] >= cost["storage"])
        or g["loaded"] != g["harvests"] * 3
        or g["condition"] <= 3 * (2 - g["harvests"])
        or g["initial"]["free"] < 6
        or g["initial"]["energy"] < minimum_energy
        or _number(o["budgets"]["compute"]) < 5 - g["harvests"]
    ):
        return _stop(m, "terms_changed")
    if g["harvests"] == 2:
        return _issue(
            m, o, "RESTORE", dict(entity_id=g["generator"]), cost, condition=machine["condition"]
        )
    offer = foundry.harvest(g, o, "apply")
    if not offer:
        return _stop(m, "no_materials")
    op, args, price, extra = offer
    return _issue(m, o, op, args, price, **extra)


def _limits(g):
    if g["side"] == "buyer" and g.get("flags", {}).get("extend_draws"):
        return 6, 18
    return 4, 12


def _preventive(g):
    return g["side"] == "seller" and g.get("flags", {}).get("preventive_repair", False)


def _authorized(g, m):
    # Authority comes from the personal history and current offer. A request
    # only suggests work. A paid delivery or restore must precede any draw.
    rows = g["receipts"]
    if (
        len(rows) > (14 if _preventive(g) else 12)
        or _number(g["draws"]) > _limits(g)[0]
        or _number(g["harvests"]) > (3 if _preventive(g) else 2)
        or sum(r["op"] == "REPAIR" for r in rows) > int(_preventive(g))
        or sum(r["op"] == "HARVEST" for r in rows) != g["harvests"]
        or sum(r["op"] == "RECHARGE" for r in rows) != g["draws"]
        or sum(r["op"] == "WAIT_FUEL" for r in rows) != g["fuel_units"]
        or any(r["op"] == "RECHARGE" and r["generator"] != g["generator"] for r in rows)
    ):
        return False
    if g["side"] == "buyer":
        if (
            m["exchange"]["phase"] != "bought"
            or not _matches(
                m["provision"], scope=g["scope"], phase="complete", room=g["room"], balance=g["initial"]
            )
            or g["harvests"]
            or g["fuel_units"]
        ):
            return False
        if g["phase"] == "requesting":
            return not rows and g.get("pending", {}).get("op") == "MESSAGE"
        if g["phase"] == "deferred" and not rows:
            return True
        return g["phase"] in {"waiting", "charging", "complete", "deferred"} and _matches(
            rows[0], op="MESSAGE", message_id=g["message_id"], cost=FEE
        )
    if (
        g["side"] != "seller"
        or m["exchange"]["phase"] != "sold"
        or not _owner(m, g)
        or m["exchange"]["balance"] != g["initial"]
        or not _id(g["message_id"])
    ):
        return False
    if g["phase"] == "gathering":
        return not g["draws"] and not any(r["op"] == "RESTORE" for r in rows)
    return g["phase"] == "deferred" or (
        (
            g["phase"] in {"charging", "complete"}
            or _preventive(g)
            and g["phase"] in {"monitoring", "repairing", "refueling"}
        )
        and _one(rows, op="RESTORE", generator=g["generator"], cost=grid.PRICE, cycle=g["online"])
    )


def _maintain(m, o, machine):
    """Infer aggregate external usage without claiming who drew the power."""
    g = m["restart"]
    if g["phase"] == "refueling":
        if not _one(g["receipts"], op="REPAIR", generator=g["generator"], cost=grid.REPAIR):
            raise ValueError
        if not g["loaded"]:
            if g["balance"]["energy"] < grid.RESERVE:
                return _stop(m, "reserve_shortfall")
            g.update(phase="complete")
            return _abstain("restart_complete", m)
        if g["cycle"] - g["online"] >= 16:
            return _stop(m, "fuel_timeout")
        return _abstain("restart_wait", m)
    if (
        g["cycle"] - g["online"] >= 12
        or not isinstance(o["unclaimed_lines"], list)
        or NOTICE in o["unclaimed_lines"]
    ):
        return _stop(m, "service_ended")
    target = g["generator"]
    restored = _one(g["receipts"], op="RESTORE", generator=target, cost=grid.PRICE, cycle=g["online"])
    draws = [r for r in g["receipts"] if _matches(r, op="RECHARGE", generator=target, gained=4)]
    if (
        not restored
        or g["draws"] != 2
        or len(draws) != 2
        or not _number(restored["sequence"])
        < _number(draws[0]["sequence"])
        < _number(draws[1]["sequence"])
        <= g["sequence"]
        or any(r["op"] == "REPAIR" for r in g["receipts"])
        or not machine["condition"]
        <= _number(draws[1]["condition"])
        <= _number(draws[0]["condition"]) - 2
        or _number(draws[0]["condition"]) > _number(restored["condition"]) - 2
    ):
        return _stop(m, "usage_unverified")
    condition = machine["condition"]
    external = _number(restored["condition"]) - 2 * len(draws) - condition
    if condition > 38 or external < 8:
        if g["phase"] == "repairing":
            return _stop(m, "need_changed")
        g.update(phase="monitoring")
        return _abstain("restart_wait", m)
    offer = _one(
        o["affordances"],
        action="REPAIR",
        verb="COMMIT",
        operation="REPAIR",
        target_id=target,
        target_label="generator",
    )
    if (
        machine.get("repairable") is not True
        or not _personal(offer)
        or not _same(offer["requires"], grid.REPAIR)
    ):
        return _stop(m, "no_repair_terms")
    if g["phase"] == "repairing":
        if (
            g["harvests"] != 3
            or g["loaded"] != 3
            or offer["available"] is not True
            or not _matches(g["receipts"][-1], op="HARVEST", received=3)
            or not _number(g["usage"]["sequence"])
            < _number(g["receipts"][-1]["sequence"])
            <= g["sequence"]
            or not condition <= g["usage"]["condition"] <= 38
        ):
            return _stop(m, "repair_changed")
        return _issue(m, o, "REPAIR", dict(entity_id=target), grid.REPAIR, condition=condition)
    if (
        g["harvests"] != 2
        or g["loaded"]
        or g["condition"] <= 3
        or g["balance"]["free"] < 3
        or _number(o["budgets"]["compute"]) < 3
        or g["balance"]["energy"] < grid.RESERVE
        or not _matches(offer, available=False, reason="You do not have materials in hold.")
    ):
        return _stop(m, "repair_capacity")
    harvest = foundry.harvest(g, o, "apply")
    if not harvest:
        return _stop(m, "no_repair_material")
    g.update(
        phase="repairing",
        usage=dict(
            sequence=g["sequence"],
            cycle=g["cycle"],
            condition=condition,
            own_draws=len(draws),
            external_wear=external,
        ),
    )
    op, args, cost, extra = harvest
    return _issue(m, o, op, args, cost, **extra)


def _plan(m, o):
    g = m["restart"]
    if g["phase"] in ("complete", "deferred"):
        return _abstain("restart_" + g["phase"], m)
    machine = _generator(o)
    if (
        not machine
        or machine["entity_id"] != g["generator"]
        or o["trades"]
        or not _matches(
            o["equipment"].get("TOOL_SLOT", {}),
            item_id=g["tool"],
            archetype_id=foundry.RECIPE,
            condition=g["condition"],
        )
    ):
        return _stop(m, "context_changed")
    if g["phase"] == "requesting":
        a = _one(o["affordances"], action="MESSAGE", verb="MESSAGE", target_id=g["peer"])
        if not _personal(a) or not _matches(a, available=True, requires=FEE):
            return _stop(m, "no_channel")
        return _issue(m, o, "MESSAGE", dict(recipient_id=g["peer"], text=ASK + g["trade_id"]), FEE)
    if g["phase"] == "gathering":
        return _gather(m, o, machine)
    if _preventive(g) and (
        g["phase"] in {"monitoring", "repairing", "refueling"}
        or g["balance"]["energy"] >= grid.RESERVE
        and not g["loaded"]
    ):
        return _maintain(m, o, machine)
    if g["balance"]["energy"] >= grid.RESERVE:
        g.update(phase="complete")
        return _abstain("restart_complete", m)
    if g["phase"] == "waiting":
        if g["cycle"] - g["started"] >= 7:
            return _stop(m, "no_recovery")
        if _abandoned(o):
            return _abstain("restart_wait", m)
        if not _one(
            o["affordances"],
            action="RECHARGE",
            verb="COMMIT",
            operation="RECHARGE",
            target_id=g["generator"],
        ):
            return _abstain("restart_wait", m)
        g.update(phase="charging", online=g["cycle"])
    draws, window = _limits(g)
    if g["draws"] >= draws or g["cycle"] - g["online"] >= window or NOTICE in o["unclaimed_lines"]:
        return _stop(m, "service_ended")
    if not g["loaded"]:
        offer = grid._select(g, o, grid.Limits())
        if offer:
            op, args, price, extra = offer
            if op != "RECHARGE":
                raise ValueError
            return _issue(m, o, op, args, price, **extra)
    return _abstain("restart_wait", m)


def _settle(g, r, seq, cycle, *, message_text=None):
    p = g["pending"]
    op = p["op"]
    if op in ("HARVEST", "RECHARGE", "REPAIR") or r["ok"] is False:
        if op == "REPAIR" and (
            not _preventive(g)
            or g["phase"] != "repairing"
            or not _same(p["cost"], grid.REPAIR)
            or p["args"]["entity_id"] != g["generator"]
            or g["loaded"] != 3
            or g["harvests"] != 3
        ):
            raise ValueError
        grid._verify(g, r, seq, cycle)
        if op == "REPAIR" and r["ok"] is True:
            g.update(phase="refueling")
        return
    actor = g["scope"][2]
    after = r["observation"]
    first, last = r["events"]
    payload, end = first["payload"], last["payload"]
    paid = p["cost"]
    expected = dict(
        energy=p["before"]["energy"] - paid.get("energy", 0),
        storage=p["before"]["storage"] + paid.get("storage", 0),
        compute=p["before"]["compute"] - paid["compute"],
    )
    if (
        not _matches(r, ok=True, settled=True, request_id=p["id"])
        or r["provenance"]["player_id"] != actor
        or not _matches(after, in_world=True, player_id=actor)
        or after["location"]["room_id"] != g["room"]
        or any(after.get(k, v) != v for k, v in zip(("world_id", "genesis_id"), g["scope"]))
        or not p["cycle"] <= _number(after["cycle"]) <= cycle
        or not p["sequence"] < _number(first["sequence"])
        or _number(last["sequence"]) != first["sequence"] + 1
        or not last["sequence"] == _number(after["sequence"]) <= seq
        or not _matches(payload, cost_paid=paid)
        or not _personal(payload)
        or not _matches(after["budgets"], **expected)
    ):
        raise ValueError
    row = dict(op=op, sequence=last["sequence"], cycle=after["cycle"], cost=paid)
    kinds = (first["event_type"], last["event_type"])
    if op == "MESSAGE":
        msg = _id(payload["message_id"])
        if (
            g["side"] != "buyer"
            or kinds != ("MESSAGE", "MESSAGE_DELIVERED")
            or not _same(paid, FEE)
            or not _matches(
                payload, sender_id=actor, recipient_id=g["peer"], text=message_text or ASK + g["trade_id"], delayed=False
            )
            or not _matches(end, message_id=msg, recipient_id=g["peer"], delivered_cycle=after["cycle"])
            or grid._cargo(after)
        ):
            raise ValueError
        row.update(message_id=msg)
        g.update(phase="waiting", message_id=msg)
    elif op == "RESTORE":
        condition = min(50, p["condition"])
        if (
            g["side"] != "seller"
            or kinds != ("BUDGET_CONSUMED", "ENTITY_UPDATE")
            or not _same(paid, grid.PRICE)
            or g["loaded"] != 6
            or grid._cargo(after) != 2
            or not _matches(payload, player_id=actor, reason="RESTORE", **{"class": "generator"})
            or not _matches(end, operation="RESTORE", entity_id=g["generator"], unset=["unclaimed"])
            or not _matches(
                end["set"], unclaimed=False, last_steward_cycle=after["cycle"], condition=condition
            )
            or not _matches(grid._machine(after, g["generator"]), condition=condition)
            or NOTICE in after["unclaimed_lines"]
        ):
            raise ValueError
        row.update(generator=g["generator"], condition=condition)
        g.update(phase="charging", online=after["cycle"])
    else:
        raise ValueError
    g["receipts"].append(row)
    g.update(balance=balance(after), loaded=grid._cargo(after), spent=g["spent"] + paid.get("energy", 0))
    del g["pending"]


def _decide(data, flags):
    saved = data.get("memory") or {}
    if "restart" not in saved:
        return _begin(data, flags)
    scope, seq, room = observation_key(data)
    m = deepcopy(saved)
    o, g = data["observation"], m["restart"]
    x = m["exchange"]
    cycle = _number(o["cycle"])
    if (
        data["role"] != "resident"
        or _number(m["version"]) != 1
        or m["scope"] != scope + ["resident"]
        or not _matches(g, scope=m["scope"], room=room, sequence=m["sequence"], cycle=m["cycle"])
        or room != m["origin"]
        or o["in_world"] is not True
        or seq < _number(g["sequence"])
        or cycle < _number(g["cycle"])
        or seq == g["sequence"]
        and cycle != g["cycle"]
        or not _matches(
            x, scope=g["scope"], room=room, peer=g["peer"], trade_id=g["trade_id"], side=g["side"]
        )
        or not _same(g.get("flags", {}), flags)
        or not _authorized(g, m)
    ):
        return _abstain("scope_conflict", saved)
    fuel = data.get("fuel_outcome")
    if "pending" in g:
        if data.get("outcome") is None:
            return _abstain("pending", saved)
        if fuel is not None:
            raise ValueError
        r = data["outcome"]
        _settle(g, r, seq, cycle)
        if r["ok"] and (
            not _same(r["observation"]["material_lots"], o["material_lots"])
            or r["observation"]["budgets"]["compute"] != o["budgets"]["compute"]
            or not _same(r["observation"]["equipment"].get("TOOL_SLOT"), o["equipment"].get("TOOL_SLOT"))
        ):
            raise ValueError
    elif data.get("outcome") is not None:
        raise ValueError
    if not idle_fuel(g, o, fuel):
        raise ValueError
    if fuel is not None:
        if (
            g["side"] != "seller"
            or not _same(fuel["observation"]["material_lots"], o["material_lots"])
            or not _same(
                fuel["observation"]["equipment"].get("TOOL_SLOT"), o["equipment"].get("TOOL_SLOT")
            )
        ):
            raise ValueError
        debit = fuel["events"][-1]
        g["receipts"].append(
            dict(
                op="WAIT_FUEL",
                sequence=debit["sequence"],
                cycle=fuel["observation"]["cycle"],
                gained=debit["payload"]["energy_gained"],
            )
        )
    g.update(sequence=seq, cycle=cycle, balance=balance(o), loaded=grid._cargo(o))
    m.update(sequence=seq, cycle=cycle)
    if g["initial"]["energy"] - g["spent"] + g["fuel_energy"] + g["gained"] != g["balance"]["energy"]:
        raise ValueError
    return _plan(m, o)


def decide(data, *, extend_draws=False, preventive_repair=False):
    try:
        if type(extend_draws) is not bool or type(preventive_repair) is not bool:
            raise ValueError
        flags = (
            dict(extend_draws=extend_draws, preventive_repair=preventive_repair)
            if extend_draws or preventive_repair
            else {}
        )
        return _decide(data, flags)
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
