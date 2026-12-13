"""One isolated generator dispatch learned from a custodian's paid repair receipts."""
from __future__ import annotations

import hashlib
import json
import re

from . import maintenance_policy as patrol
from .construction_policy import HARVEST_COST, _abstain, _id, _number, observation_key, run_stdio

VERSION = "personal-patrol/1"
REPAIR = {"energy": 3, "compute": 2, "storage": 1}
LOADED = {"energy": 2}


def _require(condition):
    if not condition:
        raise ValueError


def _learn(training, scope, room, seq):
    """Replay the one-unit transport and repair against the original paid outcomes."""
    prior = training["memory"]
    _require(_number(prior["version"]) == 1 and prior["scope"] == scope and "pending" not in prior
             and prior["status"] == "restored" and prior["origin"] == room and 1 <= len(prior["history"]) <= 16)
    site, target = _id(prior["site"]), _id(prior["target"])
    _require(site != room and prior["location"] == site and _number(prior["history"][-1]["before"]) == 99)
    receipts = training["receipts"]
    harvest, move, repair = receipts
    source = _id(harvest["events"][1]["payload"]["from_id"])
    direction = _id(move["events"][0]["payload"]["direction"])
    requests = [_id(r["request_id"]) for r in receipts]
    _require(len(set(requests)) == 3 and _number(harvest["events"][0]["sequence"]) > 0)
    previous = harvest["events"][0]["sequence"] - 1
    starting = harvest["observation"]["budgets"]
    energy, compute = _number(starting["energy"]) + 2, _number(starting["compute"]) + 1
    free = _number(starting["storage"]) + 1
    steps = [("HARVEST", room, room, source, HARVEST_COST),
             ("MOVE", room, site, None, LOADED), ("REPAIR", site, site, target, REPAIR)]
    for receipt, (op, origin, dest, item, cost) in zip(receipts, steps):
        after = receipt["observation"]
        end = _number(after["sequence"])
        _require(all(after.get(k, v) == v for k, v in zip(("world_id", "genesis_id"), scope))
                 and after["player_id"] == scope[2] and after["in_world"] is True
                 and receipt["events"][-1]["sequence"] == end and end <= seq)
        pending = {"id": receipt["request_id"], "action": op, "room": origin, "dest": dest,
                   "target": item, "before": 99, "direction": direction, "cost": cost,
                   "energy": energy, "compute": compute, "free": free}
        delta = patrol._reconcile({"pending": pending, "scope": scope, "sequence": previous,
                                   "history": []}, receipt, end)
        _require(delta.get("status") != "rejected")
        energy -= cost["energy"]
        compute -= cost.get("compute", 0)
        free += {"HARVEST": -1, "MOVE": 0, "REPAIR": 1}[op]
        _require(_number(after["budgets"]["storage"]) == free)
        previous = end
    _require(delta["status"] == "restored" and previous <= _number(prior["sequence"]) <= seq
             and patrol._equal(delta["history"][0], prior["history"][-1]))
    evidence = hashlib.sha256(json.dumps([scope, requests, previous], sort_keys=True).encode()).hexdigest()
    return {"version": VERSION, "source": source, "direction": direction, "target": target, "site": site,
            "origin": room, "sequence": previous, "evidence": evidence, "scope": scope,
            "cost": {"energy": 7, "compute": 3, "materials": 1}}


def _need(notice, scope, seq):
    _require([notice["world_id"], notice["genesis_id"]] == scope[:2] and notice["settled"] is True)
    events = notice["events"]
    _require([e["event_type"] for e in events] == ["BUDGET_CONSUMED", "RESOURCE_TRANSFER", "ENTITY_UPDATE"])
    _require([_number(e["sequence"]) for e in events] == [seq - 2, seq - 1, seq])
    debit, output, wear = [e["payload"] for e in events]
    target = _id(wear["entity_id"])
    _require(debit["reason"] == "CONVERT" and patrol._equal(debit["cost_paid"], {"compute": 1})
             and output["from_id"] == target and output["to_id"] == _id(debit["player_id"])
             and output["resource"] == "energy" and 0 < _number(output["amount"]) <= 10
             and _number(wear["set"]["condition"]) == 99)
    return _id(notice["site"]), target


def _validate_skill(skill, scope):
    _require(skill["version"] == VERSION and skill["scope"] == scope)
    _require(re.fullmatch("[a-f0-9]{64}", skill["evidence"]) is not None)
    _require(patrol._equal(skill["cost"], {"energy": 7, "compute": 3, "materials": 1}))
    _require(_number(skill["sequence"]) > 0)
    for key in ("target", "source", "origin", "direction", "site"):
        _id(skill[key])


def _returned(saved, receipt, seq):
    """Allow external routing home only with a subsequent settled personal move."""
    prev = saved["history"][-1]
    _require(saved["location"] == saved["skill"]["site"] == prev["site"])
    _require(prev["target"] == saved["skill"]["target"] and prev["after"] == 100)
    after = receipt["observation"]
    payload = receipt["events"][0]["payload"]
    _require(patrol._equal(payload["cost_paid"], {"energy": 1}) and not after["material_lots"])
    pending = {"id": _id(receipt["request_id"]), "action": "MOVE", "room": saved["location"],
               "dest": saved["origin"], "direction": _id(payload["direction"]), "cost": {"energy": 1},
               "energy": _number(after["budgets"]["energy"]) + 1, "compute": _number(after["budgets"]["compute"])}
    delta = patrol._reconcile(dict(saved, pending=pending), receipt, seq)
    _require(delta.get("location") == saved["origin"] and prev["sequence"] < after["sequence"])
    return _number(after["sequence"])


def _decide(data):
    obs = data["observation"]
    scope, seq, room = observation_key(data)
    _require(scope[0].startswith("test.") and data["role"] == "custodian" and obs["in_world"] is True)
    saved = data.get("memory")
    if saved is not None:
        _require(saved["scope"] == scope and _number(saved["sequence"]) <= seq and "training" not in data)
        if "skill" in saved:
            _require(saved["skill"]["version"] == VERSION and saved["skill"]["scope"] == scope)
        if "skill" in saved:
            _validate_skill(saved["skill"], scope)
        if saved.get("status") == "restored" and "return_receipt" in data:
            _require("pending" not in saved and "skill" in saved and saved["origin"] == room)
            back = _returned(saved, data["return_receipt"], seq)
            _require(back < seq - 2 and _number(obs["cycle"]) >= saved["history"][-1]["cycle"] + 4)
        elif saved.get("status") != "trained":
            return patrol.decide(data)
        skill = saved["skill"]
    else:
        skill = _learn(data["training"], scope, room, seq) if "training" in data else None
    _require(data.get("outcome") is None)
    m = {"version": 1, "scope": scope, "sequence": seq, "origin": room, "location": room,
         "status": "trained", "visited": [], "history": [], "collected": False}
    if saved:
        m["history"] = list(saved["history"][-16:])
    if skill:
        _require(skill["version"] == VERSION and skill["scope"] == scope and skill["origin"] == room)
        m["skill"] = skill
    if not data.get("notice"):
        return _abstain("awaiting_notice", m if skill else None)
    site, target = _need(data["notice"], scope, seq)
    routes = [(dest, direction) for dest, direction, _ in patrol._routes(obs) if dest == site]
    _require(room != site and len(routes) == 1)
    if obs["trades"] or obs["material_lots"]:
        return _abstain("occupied", m if skill else None)
    m["status"] = "survey"
    if skill:
        _require(skill["site"] == site and skill["target"] == target and skill["direction"] == routes[0][1]
                 and _number(skill["sequence"]) < seq - 2)
        # Reuse only the demonstrated supply. Never add a source or fabricate an offer.
        entities = [e for e in obs["location"]["entities"] if e["entity_id"] == skill["source"]]
        obs = dict(obs, location=dict(obs["location"], entities=entities))
        _require(patrol._source(obs) == skill["source"])
        m.update(site=site, target=target)
    else:
        # Give the control the same destination. It must inspect before it knows the repair cost.
        exits = [e for e in obs["location"]["exits"] if e["to_room_id"] == site]
        obs = dict(obs, location=dict(obs["location"], exits=exits))
    choice = patrol.decide(dict(data, observation=obs, memory=m))
    if choice["proposal"] is None:
        return _abstain(choice["reason"], saved)
    if not skill:
        _require(choice["proposal"] == {"command": "MOVE", "arguments": {"direction": routes[0][1]}})
        choice["memory"].update(site=site, target=target)
    else:
        _require(choice["proposal"] == {"command": "COMMIT", "arguments": {
            "operation": "HARVEST", "entity_id": skill["source"], "amount": 1}})
    return choice


def decide(data):
    try:
        return _decide(data)
    except (KeyError, IndexError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return _abstain("invalid_evidence", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
