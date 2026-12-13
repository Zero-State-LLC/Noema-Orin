"""One local power reserve objective after verified equipped work in the foundry lab."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from . import foundry_policy as foundry
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance, idle_fuel
from .maintenance_policy import _reconcile

RESERVE = 76
MAX_DRAWS = 5
WINDOW = 24
REPAIR = dict(energy=3, compute=2, storage=1)
PRICE = dict(energy=8, compute=3, storage=4, influence=0)


@dataclass(frozen=True)
class Limits:
    profile: str = "grid/1"
    draws: int = MAX_DRAWS
    cycles: int = WINDOW
    second_service: Callable[[dict, dict], bool] | None = None
    fuel_plan: Callable[[dict, dict, bool], tuple | None] | None = None


def _open(m):
    job = m["job"]
    if (
        job["scope"] != m["scope"]
        or job["room"] != m["origin"]
        or job["origin"] != m["origin"]
        or job["annex"] != m["annex"]
        or job["index"] != len(foundry.PLAN) - 1
        or job["yield"] != 9
        or [r["step"] for r in job["receipts"]] != list(foundry.PLAN[:-1])
        or "pending" in job
    ):
        raise ValueError
    selected = next((r for r in m["history"] if r["status"] == "selected"), None)
    builder = bool(
        selected
        and selected["evidence"].get("selected") == m["scope"][2]
        and _id(selected["evidence"]["site"])
        and any(
            r["status"] == "extended" and selected["sequence"] < r["sequence"] < job["sequence"]
            for r in m["history"]
        )
    )
    m.update(
        phase="grid",
        goal="restore local energy reserve",
        grid=dict(
            scope=m["scope"],
            room=m["origin"],
            sequence=job["sequence"],
            cycle=job["cycle"],
            started=m["cycle"],
            builder=builder,
            phase="seeking",
            tool=_id(job["tool"]),
            condition=_number(job["condition"]),
            balance=job["balance"],
            loaded=job["loaded"],
            draws=0,
            harvests=0,
            gained=0,
            spent=0,
            fuel_energy=0,
            receipts=[],
        ),
    )


def _cargo(obs):
    for lot in obs["material_lots"]:
        if not _matches(
            lot, material=foundry.SALVAGE, grade="REFINED", origin_room_id=obs["location"]["room_id"]
        ) or not _number(lot["amount"]):
            raise ValueError
    return balance(obs)["cargo"]


def _machine(obs, target):
    entity = _one(obs["location"]["entities"], entity_id=target)
    if (
        not entity
        or not _matches(entity, entity_type="INFRASTRUCTURE", label="generator")
        or entity.get("scar")
        or entity.get("unclaimed")
    ):
        raise ValueError
    return entity


def _verify(g, r, seq, cycle):
    p = g["pending"]
    actor = g["scope"][2]
    if r["request_id"] != p["id"] or r["provenance"]["player_id"] != actor:
        raise ValueError
    if r["ok"] is False and r["settled"] is False and not r["events"]:
        del g["pending"]
        g.update(phase="deferred", stop="refused")
        return
    after, events = r["observation"], r["events"]
    if (
        r["ok"] is not True
        or r["settled"] is not True
        or after["player_id"] != actor
        or any(after.get(k, v) != v for k, v in zip(("world_id", "genesis_id"), g["scope"]))
        or after["location"]["room_id"] != g["room"]
        or after["in_world"] is not True
        or not p["cycle"] <= _number(after["cycle"]) <= cycle
        or not events
        or not p["sequence"] < _number(events[0]["sequence"])
        or not events[-1]["sequence"] == _number(after["sequence"]) <= seq
        or any(_number(e["sequence"]) != events[0]["sequence"] + i for i, e in enumerate(events))
    ):
        raise ValueError
    op = p["op"]
    kinds = [e["event_type"] for e in events]
    payload = events[-1]["payload"]
    before = p["before"]
    energy, compute, free = before["energy"], before["compute"], before["storage"]
    row = dict(op=op, cycle=after["cycle"], sequence=events[-1]["sequence"])
    if op == "HARVEST":
        # Reuse all equipped transfer, wear, budget and provenance checks.
        scratch = dict(
            pending=p,
            tool=g["tool"],
            condition=g["condition"],
            room=g["room"],
            index=foundry.PLAN.index("apply"),
            receipts=[],
            cargo={foundry.SALVAGE: g["loaded"]} if g["loaded"] else {},
        )
        foundry.verify(scratch, r, actor, seq, cycle)
        g.update(condition=scratch["condition"], harvests=g["harvests"] + 1)
        row.update(cost=p["cost"], received=3)
        if p.get("purpose") == "fuel_top_up":
            row.update(purpose=p["purpose"], deficit=p["deficit"])
    elif op == "CONSTRUCT":
        debit = events[0]["payload"]
        target = _id(payload["entity_id"])
        if (
            kinds != ["BUDGET_CONSUMED", "ENTITY_CREATE"]
            or not _matches(debit, player_id=actor, cost_paid=PRICE, reason=op, **{"class": "generator"})
            or "acting_for" in debit
            or "office_id" in debit
            or not _matches(
                payload,
                entity_type="INFRASTRUCTURE",
                owner_id=actor,
                room_id=g["room"],
                label="generator",
            )
            or not _matches(
                payload["properties"], infra_type="generator", creator_id=actor, in_progress=True
            )
            or not _matches(payload["state"], condition=100, steward_id=actor)
            or not _matches(_machine(after, target), condition=100)
            or _cargo(after) != g["loaded"] - PRICE["storage"]
            or not _matches(after["budgets"], energy=energy - 8, compute=compute - 3, storage=free + 4)
        ):
            raise ValueError
        g.update(generator=target, phase="awaiting")
        row.update(cost=PRICE, quote=p["cost"], generator=target)
    elif op == "REPAIR":
        target = p["args"]["entity_id"]
        check = dict(
            p,
            action=op,
            target=target,
            room=g["room"],
            dest=g["room"],
            free=free,
            energy=energy,
            compute=compute,
            before=p["condition"],
        )
        _reconcile(dict(g, pending=check, history=[]), r, seq)
        if (
            _cargo(after) != g["loaded"] - 1
            or not _matches(
                after["equipment"]["TOOL_SLOT"],
                item_id=g["tool"],
                archetype_id=foundry.RECIPE,
                condition=g["condition"],
            )
            or not _matches(_machine(after, target), condition=payload["to"])
        ):
            raise ValueError
        row.update(cost=REPAIR, generator=target, before=p["condition"], condition=payload["to"])
    elif op == "RECHARGE":
        target = p["args"]["entity_id"]
        condition = p["condition"]
        if (
            kinds != ["ENTITY_UPDATE"]
            or not _matches(
                payload,
                entity_id=target,
                actor_id=actor,
                operation=op,
                field="condition",
                energy_delta=4,
                to=condition - 2,
                **{"from": condition},
            )
            or not _matches(_machine(after, target), condition=condition - 2)
            or not _matches(after["budgets"], energy=energy + 4, compute=compute, storage=free)
            or _cargo(after) != g["loaded"]
        ):
            raise ValueError
        g.update(phase="charging", last_draw=row["cycle"], draws=g["draws"] + 1, gained=g["gained"] + 4)
        row.update(generator=target, gained=4, condition=condition - 2)
    else:
        raise ValueError
    g["spent"] += p["cost"].get("energy", 0)
    g["receipts"].append(row)
    del g["pending"]
    g.update(balance=balance(after), loaded=_cargo(after))


def _service(g, obs, machine, personal, limits):
    target = machine["entity_id"]
    if (
        not g["builder"]
        or g["draws"] < 3
        or machine.get("repairable") is not True
        or not _one(g["receipts"], op="CONSTRUCT", generator=target, cost=PRICE)
        or len([r for r in g["receipts"] if _matches(r, op="RECHARGE", generator=target, gained=4)]) < 3
    ):
        return
    repairs = sum(row["op"] == "REPAIR" for row in g["receipts"])
    if repairs:
        if repairs != 1 or limits.second_service is None or not limits.second_service(g, machine):
            return
    elif machine["condition"] > 92:
        return
    offer = _one(
        personal,
        action="REPAIR",
        verb="COMMIT",
        operation="REPAIR",
        target_id=target,
        target_label="generator",
    )
    if not offer or not _same(offer["requires"], REPAIR):
        return
    funds = obs["budgets"]
    if _number(funds["compute"]) < 2 or funds["energy"] < 15:
        return
    if offer["available"] is True and g["loaded"]:
        return "REPAIR", dict(entity_id=target), REPAIR, dict(condition=machine["condition"])
    if (
        offer["available"] is False
        and offer.get("reason") == "You do not have materials in hold."
        and not g["loaded"]
        and funds["energy"] >= 16
        and funds["compute"] >= 3
        and funds["storage"] >= 3
        and g["condition"] > 3
        and g["harvests"] < 2
    ):
        return foundry.harvest(g, obs, "apply")


def _select(g, obs, limits):
    machines = [e for e in obs["location"]["entities"] if e.get("label") == "generator"]
    personal = [
        a
        for a in obs["affordances"]
        if not {"acting_for", "office_id", "extent", "item_id"}.intersection(a)
    ]
    if machines:
        if len(machines) != 1:
            return
        target = _id(machines[0]["entity_id"])
        machine = _machine(obs, target)
        condition = _number(machine["condition"])
        if (
            target != g.setdefault("generator", target)
            or machine.get("in_progress")
            or not 25 <= condition <= 100
        ):
            return
        offer = _one(
            personal,
            action="RECHARGE",
            verb="COMMIT",
            operation="RECHARGE",
            target_id=target,
            target_label="generator",
        )
        if not offer or type(offer["available"]) is not bool or "requires" in offer:
            return
        ready = offer["available"] and obs["cycle"] - g.get("last_draw", -3) >= 3
        if limits.fuel_plan:
            fuel = limits.fuel_plan(g, obs, ready)
            if fuel:
                return fuel
        maintenance = _service(g, obs, machine, personal, limits)
        if maintenance:
            return maintenance
        if ready:
            return "RECHARGE", dict(entity_id=target), {}, dict(condition=condition)
        return
    if not g["builder"] or "generator" in g:
        return
    quote = _one(personal, action="BUILD", verb="BUILD", operation="CONSTRUCT", **{"class": "generator"})
    if not quote or not any(_same(quote["requires"], dict(PRICE, storage=k)) for k in (4, 5)):
        return
    cost = quote["requires"]
    funds = obs["budgets"]
    needed = max(0, cost["storage"] - g["loaded"])
    trips = (needed + 2) // 3
    if (
        funds["energy"] < 12 + 8 + trips
        or _number(funds["compute"]) < 3 + trips
        or funds["storage"] < 3 * trips
        or g["harvests"] + trips > 2
    ):
        return
    if quote["available"] is True and not needed:
        return "CONSTRUCT", {"class": "generator"}, cost, {}
    if (
        quote["available"] is False
        and needed
        and g["condition"] > 3 * trips
        and quote.get("reason") == "You do not have materials in hold."
    ):
        return foundry.harvest(g, obs, "apply")


def _decide(data, limits):
    saved = data.get("memory") or {}
    if saved.get("phase") != "grid":
        choice = foundry.decide(data)
        if choice["reason"] != "supplied":
            return choice
        m = choice["memory"]
        _open(m)
        if limits.profile != "grid/1":
            m["grid"]["profile"] = limits.profile
        data = dict(data, outcome=None)
    else:
        m = deepcopy(saved)
    scope, seq, room = observation_key(data)
    obs, g = data["observation"], m["grid"]
    cycle = _number(obs["cycle"])
    if (
        data["role"] != "resident"
        or obs["in_world"] is not True
        or m["version"] != 1
        or m["scope"] != scope + ["resident"]
        or g["scope"] != m["scope"]
        or g["room"] != m["origin"]
        or room != m["origin"]
        or _number(m["sequence"]) > seq
        or _number(m["cycle"]) > cycle
        or (seq == m["sequence"] and cycle != m["cycle"])
        or g.get("profile", "grid/1") != limits.profile
        or _number(g["draws"]) > limits.draws
        or _number(g["harvests"]) > 2
        or g["phase"] not in ("seeking", "awaiting", "charging", "fuel_reserved", "deferred", "complete")
        or len(g["receipts"]) > limits.draws + 4 + int(limits.second_service is not None)
    ):
        return _abstain("scope_conflict", saved)
    if "pending" in g:
        if data.get("outcome") is None:
            return _abstain("pending", saved)
        if data.get("fuel_outcome") is not None:
            raise ValueError
        _verify(g, data["outcome"], seq, cycle)
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", saved)
    if not idle_fuel(g, obs, data.get("fuel_outcome")):
        raise ValueError
    g.update(sequence=seq, cycle=cycle, balance=balance(obs), loaded=_cargo(obs))
    m.update(sequence=seq, cycle=cycle)
    if (
        obs["location"]["name"] != "Civic Exchange"
        or obs["trades"]
        or not _matches(
            obs["equipment"]["TOOL_SLOT"],
            item_id=g["tool"],
            archetype_id=foundry.RECIPE,
            condition=g["condition"],
        )
    ):
        g.update(phase="deferred", stop="terms_changed")
    if g["phase"] not in ("deferred", "complete"):
        if g["balance"]["energy"] >= RESERVE:
            g.update(phase="complete", stop="reserve_observed")
        elif g["draws"] >= limits.draws:
            g.update(phase="deferred", stop="draw_limit")
        elif cycle - _number(g["started"]) >= limits.cycles:
            g.update(phase="deferred", stop="window_closed")
        elif g["balance"]["energy"] + g["loaded"] * 2 >= RESERVE:
            g["phase"] = "fuel_reserved"
            return _abstain("grid_wait", m)
    if g["phase"] in ("deferred", "complete"):
        return _abstain("grid_" + g["phase"], m)
    selected = _select(g, obs, limits)
    if not selected:
        # A missing offer alone does not prove abandonment. Observe briefly,
        # then retire this objective without claiming any lost ownership.
        if g.get("generator") and g["draws"] and cycle - g["last_draw"] >= 6:
            g.update(phase="deferred", stop="no_service_after_cooldown")
            return _abstain("grid_deferred", m)
        return _abstain("grid_wait", m)
    op, args, cost, extra = selected
    proposal = ActionProposal(action=op, arguments=args, target_id=args.get("entity_id"))
    checked = validate_proposal(proposal, to_observation(obs), ClientPolicy(allowed_actions=[op]))
    command = {"CONSTRUCT": "BUILD", "RECHARGE": "RECHARGE", "HARVEST": "COMMIT", "REPAIR": "COMMIT"}[op]
    wire = dict(command=command, arguments=args if op == "RECHARGE" else dict(args, operation=op))
    if checked.command != command or not _same(checked.arguments, wire["arguments"]):
        return _abstain("sdk_mismatch", saved)
    key = json.dumps([scope, seq, wire], sort_keys=True).encode()
    rid = "grid." + hashlib.sha256(key).hexdigest()[:32]
    before = {k: _number(obs["budgets"][k]) for k in ("energy", "compute", "storage")}
    g["pending"] = dict(
        id=rid, op=op, args=args, cost=cost, before=before, sequence=seq, cycle=cycle, **extra
    )
    return dict(memory=m, request_id=rid, proposal=wire, reason="grid_" + op.lower())


def decide(data, *, limits=Limits()):
    try:
        return _decide(data, limits)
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
