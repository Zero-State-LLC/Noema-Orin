"""Bounded infrastructure patrol, supply retrieval, and settled repair accounting."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from .construction_policy import HARVEST_COST, _abstain, _id, _number, observation_key, run_stdio


def _equal(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _offers(obs, action, verb):
    return [a for a in obs["affordances"] if a.get("action") == action and a.get("verb") == verb
            and (action == "MOVE" or a.get("operation") == action)
            and not any(key in a for key in ("acting_for", "office_id", "extent", "item_id"))]


def _routes(obs):
    exits = obs["location"]["exits"]
    counts = Counter(_id(e["direction"]) for e in exits)
    moves = _offers(obs, "MOVE", "MOVE")
    for edge in sorted(exits, key=lambda e: _id(e["to_room_id"])):
        direction = edge["direction"]
        matches = [a for a in moves if a["target_id"] == direction]
        if edge.get("two_way") is not True or counts[direction] != 1 or len(matches) != 1:
            continue
        move = matches[0]
        if (move.get("available") is True and
                any(_equal(move["requires"], {"energy": n}) for n in (1, 2))):
            yield edge["to_room_id"], direction, move["requires"]


def _source(obs):
    entities = obs["location"]["entities"]
    ids = Counter(_id(e["entity_id"]) for e in entities)
    offers = _offers(obs, "HARVEST", "COMMIT")
    candidates = []
    for entity in entities:
        target = entity["entity_id"]
        if (ids[target] != 1 or entity.get("harvestable") is not True
                or entity.get("stock_resource") != "materials"):
            continue
        stock = entity["stock_amount"]
        # Regeneration can create fractional stock. Request one whole unit only.
        if type(stock) not in (int, float) or not math.isfinite(stock) or stock < 1:
            continue
        rows = [a for a in offers if a["target_id"] == target]
        if len(rows) == 1 and rows[0]["available"] is True and _equal(rows[0]["requires"], HARVEST_COST):
            candidates.append((-stock, target))
    return min(candidates)[1] if candidates else None


def _damaged(obs):
    entities = obs["location"]["entities"]
    ids = Counter(_id(e["entity_id"]) for e in entities)
    offers = _offers(obs, "REPAIR", "COMMIT")
    for entity in entities:
        target = entity["entity_id"]
        if (ids[target] != 1 or entity.get("entity_type") != "INFRASTRUCTURE"
                or entity.get("scar") or entity.get("repairable") is not True
                or _number(entity["condition"]) >= 100):
            continue
        matches = [a for a in offers if a["target_id"] == target]
        if len(matches) != 1:
            continue
        cost = matches[0]["requires"]
        if _equal(cost, {"energy": 3, "compute": 2, "storage": 1}) or _equal(cost, {"energy": 3, "compute": 2}):
            yield entity["condition"], target, cost, matches[0]["available"]


def _reconcile(m, outcome, seq):
    p = m["pending"]
    actor = m["scope"][2]
    if outcome.get("request_id") != p["id"]:
        raise ValueError
    if outcome.get("ok") is False and not outcome.get("events") and not outcome.get("settled"):
        return {"status": "rejected"}
    if outcome["ok"] is not True or outcome["settled"] is not True or outcome["provenance"]["player_id"] != actor:
        raise ValueError
    after = outcome["observation"]
    if after["player_id"] != actor or after["location"]["room_id"] != p["dest"]:
        raise ValueError
    events = outcome["events"]
    indices = [_number(e["sequence"]) for e in events]
    if (not indices or indices != sorted(set(indices)) or not m["sequence"] < indices[0]
            or not indices[-1] <= _number(after["sequence"]) <= seq):
        raise ValueError
    kinds = [e["event_type"] for e in events]
    payload = [e["payload"] for e in events]
    op = p["action"]
    if not _equal(payload[0]["cost_paid"], p["cost"]) or payload[0]["player_id"] != actor:
        raise ValueError
    for resource in ("energy", "compute"):
        if _number(after["budgets"][resource]) != p[resource] - p["cost"].get(resource, 0):
            raise ValueError
    if op == "MOVE":
        if (kinds == ["MOVE"] and payload[0]["from"] == p["room"]
                and payload[0]["direction"] == p["direction"] and payload[0]["to"] == p["dest"]):
            return {"location": p["dest"]}
        raise ValueError
    if payload[0]["reason"] != op or payload[0].get("acting_for") or payload[0].get("office_id"):
        raise ValueError
    if op == "HARVEST" and kinds == ["BUDGET_CONSUMED", "RESOURCE_TRANSFER", "ENTITY_UPDATE"]:
        transfer = payload[1]
        if (transfer["kind"] == "harvest" and transfer["resource"] == "materials"
                and transfer["from_id"] == p["target"] and transfer["to_id"] == actor
                and _number(transfer["amount"]) == 1 and payload[2]["entity_id"] == p["target"]
                and payload[2]["operation"] == "HARVEST" and payload[2]["field"] == "stock_amount"
                and _number(after["budgets"]["storage"]) == p["free"] - 1):
            return {"collected": True}
    if op == "REPAIR" and kinds == ["BUDGET_CONSUMED", "ENTITY_UPDATE"]:
        change = payload[1]
        condition = _number(change["to"])
        entities = [e for e in after["location"]["entities"] if e["entity_id"] == p["target"]]
        if (change["entity_id"] == p["target"] and change["actor_id"] == actor
                and not change.get("acting_for") and not change.get("office_id")
                and change["field"] == "condition" and change["operation"] == "REPAIR"
                and _number(change["from"]) == p["before"] and p["before"] < condition <= 100
                and len(entities) == 1 and _number(entities[0]["condition"]) == condition
                and _number(after["budgets"]["storage"]) == p["free"] + p["cost"].get("storage", 0)):
            record = {"target": p["target"], "site": p["room"], "sequence": indices[-1],
                      "before": p["before"], "after": condition, "paid": p["cost"],
                      "cycle": _number(after["cycle"])}
            return {"status": "restored" if condition == 100 else "improved",
                    "history": [*m["history"], record][-16:]}
    raise ValueError


def _decide(data):
    obs = data["observation"]
    scope, seq, room = observation_key(data)
    if data["role"] != "custodian" or obs.get("in_world") is not True:
        return _abstain("ineligible", data.get("memory"))
    m = data.get("memory")
    if m is None:
        m = {"version": 1, "scope": scope, "sequence": seq, "origin": room, "location": room,
             "status": "survey", "visited": [], "history": [], "collected": False}
    if m["scope"] != scope or m["version"] != 1 or _number(m["sequence"]) > seq:
        return _abstain("scope_conflict", m)
    m = dict(m)
    if "pending" in m:
        if data.get("outcome") is None:
            return _abstain("pending", m)
        m.update(_reconcile(m, data["outcome"], seq))
        m.pop("pending")
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", m)
    m["sequence"] = seq
    if m["location"] != room:
        return _abstain("scope_conflict", m)
    if m["status"] in ("restored", "improved"):
        previous = m["history"][-1]
        # A past repair describes condition at that sequence. An unclaimed
        # notice describes a separate loss of stewardship, even at full health.
        if "unclaimed_lines" in obs or "service_check" in m:
            target = previous["target"]
            entities = obs["location"]["entities"]
            matches = [e for e in entities if e["entity_id"] == target]
            notices = obs.get("unclaimed_lines")
            reason = None
            if (len(matches) != 1 or matches[0].get("entity_type") != "INFRASTRUCTURE"
                    or not isinstance(notices, list) or any(type(n) is not str for n in notices)):
                reason = "ambiguous_service"
            else:
                label = matches[0]["label"].replace("-", " ")
                notice = f"The {label} is unclaimed."
                if notice in notices:
                    unique = sum(e["label"].replace("-", " ") == label for e in entities) == 1
                    reason = "unclaimed" if unique and notices.count(notice) == 1 else "ambiguous_service"
            if reason:
                m["service_check"] = dict(target=target, sequence=seq, cycle=_number(obs["cycle"]), reason=reason)
                return _abstain(reason, m)
            m.pop("service_check", None)
        # Only actual, newly observed damage can reactivate a completed patrol.
        # After a partial repair severe residual damage may also warrant another pass.
        if (seq > previous["sequence"] and _number(obs["cycle"]) >= previous["cycle"] + 4
                and any(t == previous["target"] for _, t, _, _ in _damaged(obs))):
            m.update(status="survey", collected=False)
    if m["status"] != "survey":
        return _abstain(m["status"], m)
    energy = _number(obs["budgets"]["energy"])
    compute = _number(obs["budgets"]["compute"])
    free = _number(obs["budgets"]["storage"])

    def propose(action, cost, dest=room, target=None, before=None, **args):
        proposal = ActionProposal(action=action, arguments=args, target_id=target)
        checked = validate_proposal(proposal, to_observation(obs), ClientPolicy(allowed_actions=[action]))
        wire = {"command": checked.command, "arguments": checked.arguments}
        key = json.dumps([scope, seq, room, wire], sort_keys=True).encode()
        rid = "upkeep." + hashlib.sha256(key).hexdigest()[:32]
        m["pending"] = {"id": rid, "room": room, "dest": dest, "direction": args.get("direction"),
                        "target": target, "before": before, "action": action, "cost": cost,
                        "energy": energy, "compute": compute, "free": free}
        return {"proposal": wire, "memory": m, "reason": action.lower(), "request_id": rid}

    def move_to(destination):
        for dest, direction, cost in _routes(obs):
            if dest == destination and energy >= cost["energy"]:
                return propose("MOVE", cost, dest=dest, direction=direction)
        return _abstain("route_unavailable", m)

    if obs["trades"]:
        return _abstain("open_trade", m)
    if "site" not in m or room == m["site"]:
        damaged = sorted(d for d in _damaged(obs) if "target" not in m or d[1] == m["target"])
        if damaged:
            before, target, cost, available = damaged[0]
            m.update(site=room, target=target)
            if available is True and energy >= cost["energy"] and compute >= cost["compute"]:
                return propose("REPAIR", cost, target=target, before=before)
            if available is not False or not cost.get("storage") or obs["material_lots"] or m["collected"]:
                return _abstain("repair_unavailable", m)
        elif "target" in m:
            m["status"] = "no_longer_observed"
            return _abstain(m["status"], m)
    if "target" in m:
        if room != m["site"] and m["collected"]:
            return move_to(m["site"])
        source = _source(obs)
        if not m["collected"] and source and free >= 1 and energy >= (5 if room == m["site"] else 7) and compute >= 3:
            return propose("HARVEST", HARVEST_COST, target=source, amount=1)
        if room != m["origin"] and not m["collected"] and energy >= 9 and compute >= 3:
            return move_to(m["origin"])
        return _abstain("supply_unavailable", m)

    # Survey at most four neighboring sites and take no cargo until a need is observed.
    if room != m["origin"]:
        return move_to(m["origin"])
    if len(m["visited"]) < 4 and energy >= 11 and compute >= 3:
        for dest, _, _ in _routes(obs):
            if dest != room and dest not in m["visited"]:
                m["visited"] = [*m["visited"], dest]
                return move_to(dest)
    m["status"] = "patrol_complete"
    return _abstain(m["status"], m)


def decide(data):
    try:
        return _decide(data)
    except (NoemaError, KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
