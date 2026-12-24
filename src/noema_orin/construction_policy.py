"""Isolated Controller adapter. The caller owns durable state and Worker transport."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import re
import sys

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

OP = "BUILD_CONTRIBUTE"
HARVEST_COST = {"energy": 2, "compute": 1}
COST = {"energy": 2, "compute": 1, "storage": 1}
MAX_HISTORY = 32
MAX_BYTES = 1024 * 1024


def _id(value):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:_-]{0,255}", value):
        raise ValueError
    return value


def _number(value):
    if type(value) is not int or not 0 <= value < 2**53:
        raise ValueError
    return value


def _abstain(reason, memory=None):
    return {"proposal": None, "memory": memory, "reason": reason}


def harvest_proposal(obs, needed, cost):
    budgets = obs["budgets"]
    entities = obs["location"]["entities"]
    ids = Counter(_id(e["entity_id"]) for e in entities)
    sources = {e["entity_id"]: _number(e["stock_amount"]) for e in entities
               if e.get("stock_resource") == "materials" and e.get("harvestable") is True
               and ids[e["entity_id"]] == 1}
    if not 0 < needed <= _number(budgets["storage"]):
        return None
    choices = {}
    for a in obs["affordances"]:
        if (a.get("action") != "HARVEST" or a.get("verb") != "COMMIT" or a.get("operation") != "HARVEST"
                or a.get("available") is not True or "acting_for" in a or "office_id" in a):
            continue
        if a["requires"] != HARVEST_COST or not all(type(v) is int for v in a["requires"].values()):
            continue
        target = _id(a["target_id"])
        if target in sources and sources[target] > 0:
            choices[target] = sources[target]
    # Count the fewest trips that would cover the deficit under current offers.
    ranked = sorted(choices, key=lambda t: (-choices[t], t))
    total = 0
    for trips, target in enumerate(ranked, 1):
        total += choices[target]
        if total >= needed:
            if any(_number(budgets[k]) < cost[k] + trips * v for k, v in HARVEST_COST.items()):
                return None
            return ActionProposal(action="HARVEST", target_id=ranked[0],
                                  arguments={"amount": min(needed, choices[ranked[0]])})
    return None


def _targets(obs, *, ready=True):
    ids = Counter(_id(e["entity_id"]) for e in obs["location"]["entities"])
    offers = [a for a in obs["affordances"] if a.get("operation") == OP]
    counts = Counter(_id(a["target_id"]) for a in offers)
    budgets = obs["budgets"]
    if any(_number(budgets[key]) < COST[key] for key in ("compute", "energy")):
        return []
    # storage reports free space. The Worker accounts for bulk and reserved cargo.
    _number(budgets["storage"])
    return sorted(a["target_id"] for a in offers
                  if a.get("available") is ready and a.get("action") == a.get("verb") == "BUILD"
                  and (ready or a.get("reason") == "You do not have materials in hold.")
                  and counts[a["target_id"]] == ids[a["target_id"]] == 1
                  and a.get("requires") == COST and all(type(v) is int for v in a["requires"].values())
                  and "acting_for" not in a and "office_id" not in a)


def _request_id(scope, seq, room, target, source=None):
    action = ["HARVEST", target, source] if source else [OP, target]
    key = json.dumps([scope, seq, room, *action]).encode()
    return "build." + hashlib.sha256(key).hexdigest()[:32]


def _restore(data, scope, seq):
    if "memory" not in data:
        return {"version": 1, "scope": scope, "sequence": seq, "history": []}
    saved = data["memory"]
    last = _number(saved["sequence"])
    if _number(saved["version"]) != 1 or saved["scope"] != scope or last > seq:
        raise ValueError
    history = saved["history"]
    if type(history) is not list or len(history) > MAX_HISTORY:
        raise ValueError
    memory = {"version": 1, "scope": scope, "sequence": last, "history": []}
    for row in history:
        if row["status"] not in ("completed", "helped", "missing", "insufficient", "gathered") or _number(row["sequence"]) > last:
            raise ValueError
        memory["history"].append({"target": _id(row["target"]), "status": row["status"],
                                  "sequence": row["sequence"]})
    if "pending" in saved:
        p = saved["pending"]
        room, target = _id(p["room"]), _id(p["target"])
        source = _id(p["source"]) if "source" in p else None
        if _number(p["sequence"]) != last or p["request_id"] != _request_id(scope, last, room, target, source):
            raise ValueError
        memory["pending"] = {"request_id": p["request_id"], "target": target, "room": room, "sequence": last}
        if source:
            memory["pending"]["source"] = source
    return memory


def _receipt(result, pending, player, seq):
    if not result or result.get("request_id") != pending["request_id"]:
        return None
    if result.get("ok") is False and not result.get("events") and not result.get("settled"):
        return {"BUDGET_EXCEEDED": "insufficient", "NOT_FOUND": "missing"}.get(result["error"]["code"], "stop")
    if result.get("ok") is not True or result.get("settled") is not True:
        return None
    if result.get("provenance", {}).get("player_id") != player:
        return None
    source = pending.get("source")
    costs = HARVEST_COST if source else COST
    charges = [e for e in result.get("events", []) if e.get("event_type") == "BUDGET_CONSUMED"]
    if len(charges) != 1:
        return None
    paid = charges[0]["payload"]
    if (paid.get("player_id") != player or paid.get("reason") != ("HARVEST" if source else OP)
            or paid.get("cost_paid") != costs or any(type(v) is not int for v in paid["cost_paid"].values())):
        return None
    debit_seq = _number(charges[0]["sequence"])
    if not pending["sequence"] < debit_seq < seq:
        return None
    if source:
        transfers = [e for e in result["events"] if e.get("event_type") == "RESOURCE_TRANSFER"]
        if len(transfers) != 1 or not debit_seq < _number(transfers[0]["sequence"]) <= seq:
            return None
        transfer = transfers[0]["payload"]
        if (transfer.get("kind") == "harvest" and transfer.get("from_id") == source
                and transfer.get("to_id") == player and transfer.get("resource") == "materials"
                and _number(transfer["amount"]) == 1):
            return "gathered"
        return None
    updates = [event for event in result.get("events", [])
               if event.get("event_type") == "ENTITY_UPDATE" and event["payload"].get("operation") == OP]
    if len(updates) != 1:
        return None
    event = updates[0]
    if not debit_seq < _number(event["sequence"]) <= seq:
        return None
    payload = event["payload"]
    if (payload.get("entity_id") != pending["target"] or payload.get("actor_id") != player
            or payload.get("room_id") != pending["room"]):
        return None
    delta = payload["set"]
    if payload.get("completed") is True and delta.get("in_progress") is False:
        return "completed"
    if payload.get("completed") is False and _number(delta["ready_cycle"]) >= 0:
        return "helped"
    return None


def _blocked(target, history, seq):
    failures = 0
    for row in reversed(history):
        if row["target"] != target:
            continue
        if row["status"] in ("completed", "missing"):
            return True
        if row["status"] == "gathered":
            continue
        if row["status"] == "helped":
            break
        failures += 1
        if failures == 1:
            latest = row["sequence"]
    return failures >= 3 or (failures > 0 and seq - latest < 2 ** failures)


def observation_key(data):
    obs = data["observation"]
    scope = [_id(data.get(key, obs.get(key))) for key in ("world_id", "genesis_id")]
    if any(obs.get(key, value) != value for key, value in zip(("world_id", "genesis_id"), scope)):
        raise ValueError
    scope.append(_id(obs["player_id"]))
    seq = _number(obs["sequence"])
    room = _id(obs["location"]["room_id"])
    return scope, seq, room


def _decide(data):
    obs = data["observation"]
    if data.get("role") not in ("custodian", "quartermaster") or obs.get("in_world") is not True:
        return _abstain("ineligible")
    scope, seq, room = observation_key(data)
    memory = _restore(data, scope, seq)
    pending = memory.get("pending")
    if pending:
        try:
            status = _receipt(data.get("outcome"), pending, scope[2], seq)
        except (KeyError, AttributeError, ValueError, TypeError):
            return _abstain("invalid_receipt", memory)
        if status == "stop":
            return _abstain("stop", memory)
        if status is None:
            return _abstain("pending", memory)
        del memory["pending"]
        memory["history"].append({"target": pending["target"], "sequence": seq, "status": status})
        memory["history"] = memory["history"][-MAX_HISTORY:]
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", memory)
    memory["sequence"] = seq
    ready = _targets(obs)
    for target in ready:
        if _blocked(target, memory["history"], seq):
            continue
        action = validate_proposal(ActionProposal(action=OP, target_id=target),
                                   to_observation(obs), ClientPolicy(allowed_actions=[OP]))
        if action.command != "BUILD" or action.arguments != {"operation": OP, "entity_id": target}:
            return _abstain("sdk_mismatch")
        request_id = _request_id(scope, seq, room, target)
        memory["pending"] = {"request_id": request_id, "target": target, "room": room, "sequence": seq}
        return {"proposal": {"command": action.command, "arguments": action.arguments},
                "request_id": request_id, "memory": memory, "reason": "assist"}
    if not ready and obs.get("material_lots") == []:
        for target in _targets(obs, ready=False):
            if _blocked(target, memory["history"], seq):
                continue
            previous = next((row for row in reversed(memory["history"]) if row["target"] == target), None)
            if previous and previous["status"] == "gathered":
                continue  # No second harvest when the new cargo is still unavailable.
            proposal = harvest_proposal(obs, 1, COST)
            if proposal is None:
                break
            action = validate_proposal(proposal, to_observation(obs), ClientPolicy(allowed_actions=["HARVEST"]))
            source = proposal.target_id
            expected = {"operation": "HARVEST", "entity_id": source, "amount": 1}
            if action.command != "COMMIT" or action.arguments != expected:
                return _abstain("sdk_mismatch", memory)
            request_id = _request_id(scope, seq, room, target, source)
            memory["pending"] = {"request_id": request_id, "target": target, "room": room,
                                 "sequence": seq, "source": source}
            return {"proposal": {"command": action.command, "arguments": expected},
                    "request_id": request_id, "memory": memory, "reason": "gather_materials"}
    return _abstain("no_eligible_site", memory)


def decide(data):
    """Turn a scoped Worker observation into at most one SDK-validated proposal."""
    try:
        return _decide(data)
    except (NoemaError, KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return _abstain("invalid_input")


def run_stdio(policy):
    payload = sys.stdin.buffer.read(MAX_BYTES + 1)
    try:
        result = policy(json.loads(payload)) if len(payload) <= MAX_BYTES else _abstain("oversize")
    except (ValueError, RecursionError):
        result = _abstain("invalid_input")
    print(json.dumps(result))


if __name__ == "__main__":
    run_stdio(decide)
