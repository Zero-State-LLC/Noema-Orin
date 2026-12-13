"""Resume an unfinished annex after two cycles of observed local builder absence."""
from __future__ import annotations

from . import annex_policy as annex
from .construction_policy import COST, _abstain, _id, _number, observation_key, run_stdio


def _player_id(value):
    if not _id(value).startswith("player.") or value == "player.":
        raise ValueError
    return value


def _locally_absent(obs, partner):
    rows = obs.get("players_here")
    if not isinstance(rows, list):
        return False
    try:
        present = {_player_id(row["player_id"]) for row in rows}
    except (KeyError, TypeError, ValueError):
        return False
    return len(present) == len(rows) and obs["player_id"] not in present and partner not in present


def _visible(obs):
    offer = annex._one(annex._builds(obs, "BUILD_CONTRIBUTE"), target_label="annex gantry", direction="up")
    if not offer or type(offer["available"]) is not bool or not annex._same(offer["requires"], COST):
        return None
    if not offer["available"] and offer.get("reason") != "You do not have materials in hold.":
        return None
    if offer["available"] and not obs["material_lots"]:
        return None
    project, owner = _id(offer["target_id"]), _id(offer["player_id"])
    entity = annex._one(obs["location"]["entities"], entity_id=project)
    if (not entity or not annex._matches(entity, entity_type="PROJECT", label="annex gantry")
            or entity.get("in_progress", True) is not True or not owner.startswith("player.")
            or owner == obs["player_id"] or any(row.get(k, owner) != owner
                for row in (entity, offer) for k in ("owner_id", "creator_id", "player_id"))):
        return None
    return {"project": project, "owner": owner, "condition": _number(entity["condition"]) if "condition" in entity else None}


def _respond(m, data):
    # Reuse the builder's private recipe, SDK checks and budget reservations.
    # Scope, request namespace and receipt ownership remain with this reserve actor.
    recipe = dict(m, version=1, scope=m["scope"][:3] + ["builder"], phase="observe")
    choice = annex.decide(dict(data, role="builder", memory=recipe, outcome=None))
    if choice["proposal"] is None:
        return _abstain(choice["reason"], m)
    pending = choice["memory"]["pending"]
    if pending["action"] not in ("HARVEST", "BUILD_CONTRIBUTE"):
        raise ValueError
    rid = "relief." + choice["request_id"].split(".", 1)[1]
    m["pending"] = dict(pending, id=rid)
    return dict(choice, request_id=rid, memory=m)


def _decide(data):
    scope, seq, room = observation_key(data)
    obs = data["observation"]
    if data["role"] != "relief" or obs.get("in_world") is not True:
        return _abstain("ineligible", data.get("memory"))
    cycle = _number(obs["cycle"])
    partner = _player_id(data["partner_id"])
    if partner == scope[2]:
        raise ValueError
    scope.extend([partner, "relief"])
    fresh = {"scope": scope, "version": 2, "sequence": seq, "cycle": cycle,
             "origin": room, "phase": "watching", "loaded": 0}
    m = dict(fresh if data.get("memory") is None else data["memory"])
    if (m["scope"] != scope or _number(m["version"]) != 2 or _number(m["sequence"]) > seq
            or _number(m["cycle"]) > cycle or (m["sequence"] == seq and m["cycle"] != cycle)):
        return _abstain("scope_conflict", m)
    if "pending" in m:
        if data.get("outcome") is None:
            return _abstain("pending", m)
        m.update(annex._advance(m, data["outcome"], seq))
        del m["pending"]
        if m["phase"] == "commissioned":
            m["loaded"] = 0
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", m)
    m.update(sequence=seq, cycle=cycle)
    if m["phase"] in ("commissioned", "rejected", "stood_down"):
        return _abstain(m["phase"], m)
    if m["phase"] not in ("watching", "responding"):
        raise ValueError
    if room != m["origin"] or any(edge["direction"] == "up" for edge in obs["location"]["exits"]):
        return _abstain("stood_down", dict(m, phase="stood_down"))
    target = _visible(obs) if _locally_absent(obs, partner) else None
    if not target or not annex._matches(m, **target):
        if m["phase"] == "responding":
            return _abstain("stood_down", dict(m, phase="stood_down"))
        if target:
            fresh.update(target, first_seen=cycle)
        return _abstain("watching", fresh)
    if cycle - _number(m["first_seen"]) < 2:
        return _abstain("watching", m)
    m["phase"] = "responding"
    m.setdefault("resumed_cycle", cycle)
    return _respond(m, data)


def decide(data):
    try:
        return _decide(data)
    except (KeyError, IndexError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
