"""Offline post-Yard replenishment. A stock drop is a signal, not proof of its cause."""
import hashlib
import json
from copy import deepcopy

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from . import annex_policy as annex, foundry_policy as foundry, grid_policy as grid, yard_policy as yard
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance, idle_fuel
from .maintenance_policy import _reconcile
from .restart_policy import _personal

CACHE = "entity.salvage-cache"
SOURCE = "entity.production-node-ewm"
RESTORE = dict(energy=7, compute=3, storage=2, influence=0)
REPAIR = dict(energy=3, compute=2)
LIMIT = 3
DEPARTURE_ENERGY = 30


def _start(data, stock_signal=None):
    prior = yard.decide(data)
    if prior["reason"] != "yard_complete" or prior["memory"]["yard"]["role"] != "builder":
        return prior
    return _start_watch(data, prior["memory"], stock_signal=stock_signal)


def _start_watch(data, saved, *, observer=False, stock_signal=None):
    m = deepcopy(saved)
    y, active = m["handover" if observer else "yard"], m["active"]
    if not _matches(active, scope=m["scope"][:3] + ["steward"], origin=m["origin"], annex=m["annex"]):
        return _abstain("replenish_unassigned", m)
    m["replenish"] = dict(
        scope=m["scope"], sequence=m["sequence"], cycle=m["cycle"], phase="watch",
        home=m["origin"], annex=m["annex"], room=m["origin"], node=_id(active["node"]),
        initial=y["balance"]["energy"], balance=y["balance"], loaded=0, spent=0, fuel_energy=0,
        tool=y["tool"], condition=y["condition"], harvests=0, receipts=[], signals=[],
    )
    return _decide(dict(data, memory=m, outcome=None, fuel_outcome=None), observer=observer, stock_signal=stock_signal)


def _stock(o, target):
    e = _one(o["location"]["entities"], entity_id=target)
    if e and _matches(e, stock_resource="materials", harvestable=True) and not e.get("scar"):
        n = e["stock_amount"]
        if type(n) in (int, float) and 0 <= n < 2**53:
            return n


def _plant(j, o):
    e = _one(o["location"]["entities"], entity_id=j["node"])
    if (e and _matches(e, entity_type="INFRASTRUCTURE", label="production-node")
            and not e.get("scar") and _number(e["condition"]) <= 100):
        return e


def _issue(m, o, op, args, cost, **extra):
    j = m["replenish"]
    before = {k: _number(o["budgets"][k]) for k in ("energy", "compute", "storage")}
    if before["energy"] - cost["energy"] < 12 or before["compute"] < cost.get("compute", 0):
        raise ValueError
    cmd = "MOVE" if op == "MOVE" else "BUILD" if op == "RESTORE" else "COMMIT"
    validated = validate_proposal(
        ActionProposal(action=op, arguments={} if op == "RESTORE" else args, target_id=args.get("entity_id")),
        to_observation(o), ClientPolicy(allowed_actions=[op]),
    )
    wire = dict(command=cmd, arguments=args if cmd == op else dict(args, operation=op))
    if validated.command != cmd or not _same(validated.arguments, wire["arguments"]):
        raise ValueError
    key = json.dumps([j["scope"], j["sequence"], wire], sort_keys=True).encode()
    rid = "replenish." + hashlib.sha256(key).hexdigest()[:32]
    j["pending"] = dict(op=op, id=rid, sequence=j["sequence"], cycle=j["cycle"],
                        args=args, before=before, cost=cost, **extra)
    return dict(proposal=wire, request_id=rid, memory=m, reason="replenish_" + op.lower())


def _checked_row(j, r, seq, cycle):
    """Check personal scope, time, location and exact budget before operation-specific effects."""
    p = j["pending"]
    op, actor = p["op"], j["scope"][2]
    after, events = r["observation"], r["events"]
    cost, before = p["cost"], p["before"]
    dest = p.get("dest", j["room"])
    if (
        not _matches(r, ok=True, settled=True, request_id=p["id"])
        or r["provenance"]["player_id"] != actor
        or not _matches(after, player_id=actor, in_world=True)
        or any(after.get(k, v) != v for k, v in zip(("world_id", "genesis_id"), j["scope"]))
        or not p["cycle"] <= _number(after["cycle"]) <= cycle
        or not events or not p["sequence"] < _number(events[0]["sequence"])
        or not events[-1]["sequence"] == _number(after["sequence"]) <= seq
        or any(_number(e["sequence"]) != events[0]["sequence"] + i for i, e in enumerate(events))
        or after["location"]["room_id"] != dest
        or not _matches(after["budgets"], energy=before["energy"]-cost["energy"],
                        compute=before["compute"]-cost.get("compute", 0),
                        storage=before["storage"]+cost.get("storage", 0))
        or balance(after)["cargo"] != j["loaded"]-cost.get("storage", 0)
        or any(e["payload"].get("acting_for") or e["payload"].get("office_id") for e in events)
    ):
        raise ValueError
    return dict(op=op, cycle=after["cycle"], sequence=after["sequence"], cost=cost, room=dest)


def _settle(j, r, seq, cycle):
    p = j["pending"]
    op, actor = p["op"], j["scope"][2]
    if r["ok"] is False or op == "HARVEST":
        grid._verify(j, r, seq, cycle)
        if r["ok"]:
            j["phase"] = "travel"
        elif j["room"] != j["home"]:
            j["phase"] = "stranded" if op == "MOVE" else "return"
        return
    row = _checked_row(j, r, seq, cycle)
    after, events = r["observation"], r["events"]
    cost, before, dest = row["cost"], p["before"], row["room"]
    if op == "RESTORE":
        debit, update = [e["payload"] for e in events]
        health = min(50, p["condition"])
        if (
            [e["event_type"] for e in events] != ["BUDGET_CONSUMED", "ENTITY_UPDATE"]
            or not _matches(debit, player_id=actor, reason=op, cost_paid=RESTORE, **{"class": "production_node"})
            or not _matches(update, entity_id=j["node"], operation=op, unset=["unclaimed"])
            or not _matches(update["set"], condition=health, unclaimed=False, last_steward_cycle=after["cycle"])
            or _plant(j, after)["condition"] != health
            or any(a.get("target_id") == j["node"] for a in annex._builds(after, "RESTORE"))
        ):
            raise ValueError
        row.update(condition=health)
        j["phase"] = "service"
    elif op in ("MOVE", "REPAIR"):
        check = dict(p, action=op, room=j["room"], dest=dest, direction=p["args"].get("direction"),
                     energy=before["energy"], compute=before["compute"], free=before["storage"],
                     before=p.get("condition"), target=j["node"])
        outcome = _reconcile(dict(j, pending=check, history=[]), r, seq)
        if op == "MOVE":
            j.update(room=dest, phase="restore" if dest == j["annex"] else "recover")
        else:
            j["repairs"] += 1
            row.update(condition=outcome["history"][-1]["after"])
    else:
        raise ValueError
    j.update(balance=balance(after), loaded=balance(after)["cargo"], spent=j["spent"]+cost["energy"])
    j["receipts"].append(row)
    del j["pending"]


def _route(j, o, direction, dest):
    a = _one(o["affordances"], action="MOVE", verb="MOVE", target_id=direction)
    if (_personal(a) and annex._link(o, direction) == dest and _one(o["location"]["exits"], to_room_id=dest)
            and annex._move(o, direction, j["balance"]["energy"])):
        return a["requires"]


def _fixed_signal(j, stock, source):
    previous = j.pop("full", None)
    full = stock == 26 and source == 9 and not j["loaded"]
    if full:
        j["full"] = dict(cycle=j["cycle"], sequence=j["sequence"])
    return full, (previous and previous["cycle"]+1 == j["cycle"]
                  and previous["sequence"] < j["sequence"] and source == 9 and stock is not None
                  and 22 <= stock < 23 and not j["loaded"])


def _plan(m, o, stock_signal=None, *, limit=LIMIT):
    j = m["replenish"]
    phase = j["phase"]
    if phase in ("complete", "deferred", "stranded"):
        return _abstain("replenish_" + phase, m)
    if phase == "watch" and len(j["signals"]) >= limit:
        return _abstain("replenish_complete", m)
    if phase in ("watch", "recover"):
        stock, source = _stock(o, CACHE), _stock(o, SOURCE)
        full, signal = (stock_signal or _fixed_signal)(j, stock, source)
        if phase == "recover" and full:
            j["signals"][-1]["recovered"] = j["cycle"]
            j["phase"] = "complete" if len(j["signals"]) >= limit else "watch"
        if phase != "watch" or not signal:
            return _abstain("replenish_" + j["phase"], m)
        pull = foundry.harvest(j, o, "apply")
        if (j["balance"]["energy"] < DEPARTURE_ENERGY or j["balance"]["free"] < 3 or j["condition"] <= 3
                or _number(o["budgets"]["compute"]) < 8 or not pull or pull[1]["entity_id"] != SOURCE
                or not _route(j, o, "up", j["annex"])):
            return _abstain("replenish_withheld", m)
        j["signals"].append(dict(cycle=j["cycle"], sequence=j["sequence"], stock=stock))
        j["repairs"] = 0
        return _issue(m, o, *pull[:3], **pull[3])
    if phase == "travel":
        cost = _route(j, o, "up", j["annex"])
        if cost and j["loaded"] == 3 and j["cycle"] == j["signals"][-1]["cycle"]:
            return _issue(m, o, "MOVE", dict(direction="up"), cost, dest=j["annex"])
        j["phase"] = "deferred"
        return _abstain("replenish_deferred", m)
    down = _route(j, o, "down", j["home"])
    if not down:
        j["phase"] = "stranded"
        return _abstain("replenish_stranded", m)
    node = _plant(j, o)
    if node and j["cycle"] == j["signals"][-1]["cycle"]:
        if phase == "restore" and j["loaded"] == 3:
            a = _one(annex._builds(o, "RESTORE"), target_id=j["node"])
            if _personal(a) and _matches(a, available=True, requires=RESTORE):
                return _issue(m, o, "RESTORE", dict(entity_id=j["node"]), RESTORE, condition=node["condition"])
        if phase == "service" and node["condition"] < 45 and j["repairs"] < 2 and node.get("repairable") is True:
            a = _one(o["affordances"], action="REPAIR", verb="COMMIT", operation="REPAIR", target_id=j["node"])
            if _personal(a) and _matches(a, available=True, requires=REPAIR):
                return _issue(m, o, "REPAIR", dict(entity_id=j["node"]), REPAIR, condition=node["condition"])
    return _issue(m, o, "MOVE", dict(direction="down"), down, dest=j["home"])


def _decide(data, *, observer=False, stock_signal=None):
    if "replenish" not in (data.get("memory") or {}):
        return _start(data, stock_signal)
    m = deepcopy(data["memory"])
    j, y, o = m["replenish"], m["handover" if observer else "yard"], data["observation"]
    required = dict(phase="observed") if observer else dict(phase="complete", role="builder")
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    if (data["role"] != "resident" or o["in_world"] is not True or o["trades"]
            or m["scope"] != scope + ["resident"] or j["scope"] != m["scope"]
            or not _matches(y, scope=j["scope"], project=yard.PROJECT, **required)
            or not _matches(j, home=m["origin"], annex=m["annex"], node=m["active"]["node"],
                            sequence=m["sequence"], cycle=m["cycle"], tool=y["tool"])
            or seq < _number(j["sequence"]) or cycle < _number(j["cycle"])
            or len(j["signals"]) > LIMIT or len(j["receipts"]) > 6*LIMIT):
        return _abstain("scope_conflict", data["memory"])
    held = _reconcile_turn(m, j, data, seq, room, cycle)
    return held or _plan(m, o, stock_signal)


def _reconcile_turn(m, j, data, seq, room, cycle):
    o = data["observation"]
    fuel = data.get("fuel_outcome")
    if "pending" in j:
        if data.get("outcome") is None:
            return _abstain("pending", m)
        if fuel is not None:
            raise ValueError
        _settle(j, data["outcome"], seq, cycle)
    elif data.get("outcome") is not None:
        raise ValueError
    if (room != j["room"] or not idle_fuel(j, o, fuel)
            or not _matches(o["equipment"]["TOOL_SLOT"], item_id=j["tool"],
                            archetype_id=foundry.RECIPE, condition=j["condition"])
            or not _same(o["material_lots"], [] if not j["loaded"] else [
                dict(material=foundry.SALVAGE, grade="REFINED", origin_room_id=j["home"], amount=j["loaded"])])
            or j["initial"] - j["spent"] + j["fuel_energy"] != o["budgets"]["energy"]):
        raise ValueError
    j.update(sequence=seq, cycle=cycle, balance=balance(o))
    m.update(sequence=seq, cycle=cycle)


def decide(data):
    try:
        return _decide(data)
    except (KeyError, ValueError, TypeError, IndexError, NoemaError, AttributeError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
