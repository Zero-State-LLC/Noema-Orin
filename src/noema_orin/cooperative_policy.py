"""A single commissioned annex service for the isolated coop/1 Worker."""
from __future__ import annotations

import hashlib
import json

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from .annex_policy import _advance, _matches, _one, _same
from .construction_policy import COST, HARVEST_COST, _abstain, _id, _number, observation_key, run_stdio
from .relief_policy import _player_id, _visible

NAME = "Annex Cooperative"
CHARTER = "Provide one unit of cargo to commission the workshop annex."
PROFILE = "OPERATE_RESOURCE_ACCOUNT"
ROLES = ("founder", "steward", "receiver")
SAY = {"founder": "Please serve Works for ", "steward": "I accept Works for ",
       "receiver": "I request one material for "}
PRICE = {"ORG_CREATE": {"influence": 5, "compute": 2},
         "ORG_MEMBER_ADD": {"influence": 1, "compute": 2},
         "ORG_OFFICE_CREATE": {"influence": 1, "compute": 2},
         "ORG_OFFICE_ASSIGN": {"compute": 1}, "HARVEST": HARVEST_COST,
         "SUPPLY": {"compute": 1}, "MESSAGE": {"compute": 1}, "BUILD_CONTRIBUTE": COST}
END = {"assigned", "supplied", "commissioned", "rejected", "stood_down"}


def _issue(m, obs, op, args, **fields):
    command = {"MESSAGE": "MESSAGE", "BUILD_CONTRIBUTE": "BUILD"}.get(op, "COMMIT")
    action = {"ORG_MEMBER_ADD": "ORG_INVITE", "BUILD_CONTRIBUTE": "BUILD"}.get(op, op)
    if op != "MESSAGE":
        args = dict(operation=op, **args)
        fields["operation"] = op
    offer = _one(obs["affordances"], action=action, verb=command, **fields)
    cost = PRICE[op]
    if (not offer or not _matches(offer, requires=cost, available=True)
            or any(offer.get(k) != args.get(k) for k in ("acting_for", "office_id"))):
        return None
    before = {k: _number(obs["budgets"][k]) for k in ("compute", "energy", "storage", "influence")}
    if any(before[k] < v for k, v in cost.items() if k != "storage"):
        return None
    checked = validate_proposal(ActionProposal(action=op, arguments=args), to_observation(obs),
                                ClientPolicy(allowed_actions=[op]))
    if checked.command != command or not _same(checked.arguments, args):
        return _abstain("sdk_mismatch", m)
    wire = {"command": command, "arguments": args}
    key = json.dumps([m["scope"], m["origin"], m["sequence"], wire], sort_keys=True).encode()
    rid = "coop." + hashlib.sha256(key).hexdigest()[:32]
    m["pending"] = {"id": rid, "action": op, "args": args, "room": m["origin"],
                    "before": before, "cost": cost}
    return {"proposal": wire, "request_id": rid, "memory": m, "reason": op.lower()}


def _organization(obs, m, *, name=NAME, charter=CHARTER):
    org = _one(obs["organizations"], name=name)
    if not org or not _matches(org, status="ACTIVE", charter=charter):
        return None
    oid = _id(org["org_id"])
    if oid != m.get("org", oid) or not oid.startswith("org."):
        return None
    return org


def _member(org, peers, role):
    members = org["members"]
    return (org["creator_id"] == peers["founder"] and org["my_role"] == role
            and _one(members, agent_id=peers["founder"], role="founder")
            and _one(members, agent_id=peers["steward"], role="member"))


def _heard(obs, org, peers, role):
    msg = _one(obs["messages"], sender_id=peers[role], text=SAY[role] + org["org_id"])
    return (msg and _id(msg["message_id"]) and
            _number(org["created_cycle"]) <= _number(msg["delivered_cycle"]) <= obs["cycle"])


def _say(m, obs, role, recipient):
    return _issue(m, obs, "MESSAGE", dict(recipient_id=recipient, text=SAY[role] + m["org"]),
                  target_id=recipient)


def _works(org, m, status):
    office = _one(org["offices"], display_name="Works")
    if office and _matches(office, status=status, authority_profile=PROFILE):
        oid = _id(office["office_id"])
        if oid == m.get("office", oid):
            return office
    return None


def _found(m, obs, peers, org):
    phase, steward = m["phase"], peers["steward"]
    if phase == "observe":
        if not any(o["name"] == NAME for o in obs["organizations"]):
            if _number(obs["budgets"]["influence"]) >= 7 and _number(obs["budgets"]["compute"]) >= 8:
                return _issue(m, obs, "ORG_CREATE", dict(name=NAME, charter=CHARTER))
        return None
    if not org or not _matches(org, creator_id=peers["founder"], my_role="founder"):
        return None
    oid = m["org"]
    if phase == "created":
        return _say(m, obs, "founder", steward)
    if phase == "invited" and _heard(obs, org, peers, "steward"):
        fields = dict(org_id=oid, agent_id=steward, role="member")
        if not any(r["agent_id"] == steward for r in org["members"]):
            return _issue(m, obs, "ORG_MEMBER_ADD", fields, target_id=oid, **fields)
    if not _member(org, peers, "founder"):
        return None
    if phase == "joined" and not org["offices"]:
        return _issue(m, obs, "ORG_OFFICE_CREATE", dict(org_id=oid, display_name="Works", authority_profile=PROFILE),
                      org_id=oid, target_id=oid, display_name="Works", profile=PROFILE)
    if phase == "vacant" and _works(org, m, "VACANT"):
        fields = dict(office_id=m["office"], agent_id=steward)
        return _issue(m, obs, "ORG_OFFICE_ASSIGN", fields, target_id=m["office"], **fields)
    return None


def _serve(m, obs, peers, org):
    if m["phase"] == "observe":
        if org["my_role"] is None and not org["offices"] and _heard(obs, org, peers, "founder"):
            m["org"] = org["org_id"]
            return _say(m, obs, "steward", peers["founder"])
        return None
    office = _works(org, m, "OCCUPIED")
    if (not office or office.get("holder_player_id") != peers["steward"]
            or not _member(org, peers, "member") or not _heard(obs, org, peers, "receiver")):
        return None
    m["office"] = office["office_id"]
    grant = dict(acting_for=m["org"], office_id=m["office"])
    vault = _number(org["treasury"]["storage"])
    if m["phase"] == "accepted" and vault == 0 and _number(obs["budgets"]["compute"]) >= 2:
        for node in sorted(obs["location"]["entities"], key=lambda e: e["entity_id"]):
            if not _matches(node, stock_resource="materials", harvestable=True):
                continue
            stock = node["stock_amount"]
            source = _id(node["entity_id"])
            if (type(stock) in (int, float) and 1 <= stock < 2**53
                    and _one(obs["location"]["entities"], entity_id=source)):
                choice = _issue(m, obs, "HARVEST", dict(entity_id=source, amount=1, **grant),
                                target_id=source, **grant)
                if choice:
                    return choice
    if m["phase"] == "stocked" and vault == 1:
        fields = dict(player_id=peers["receiver"], resource="storage", **grant)
        return _issue(m, obs, "SUPPLY", dict(amount=1, **fields), target_id=peers["receiver"], **fields)
    return None


def _receive(m, obs, peers, org):
    office = _works(org, m, "OCCUPIED")
    steward = _one(obs["players_here"], player_id=peers["steward"])
    if (not office or not steward or not steward.get("handle") or office.get("holder_handle") != steward["handle"]
            or not _one(obs["players_here"], handle=steward["handle"])):
        return None
    free = _number(obs["budgets"]["storage"])
    lots = obs["material_lots"]
    if m["phase"] == "observe" and free >= 1 and not lots and _number(obs["budgets"]["compute"]) >= 2:
        m.update(org=org["org_id"], office=office["office_id"], free=free)
        return _say(m, obs, "receiver", peers["steward"])
    if (m["phase"] == "requested" and free == m["free"] - 1 and len(lots) == 1
            and _matches(lots[0], amount=1, material="SALVAGE_COMPOSITE", origin_room_id=m["origin"])):
        return _issue(m, obs, "BUILD_CONTRIBUTE", dict(entity_id=m["project"]),
                      target_id=m["project"], target_label="annex gantry", direction="up")
    return None


def _require(condition):
    if not condition:
        raise ValueError


def _settle(m, result, seq, peers, *, name=NAME, charter=CHARTER, amount=1):
    p = m["pending"]
    op, args, actor = p["action"], p["args"], m["scope"][2]
    _require(result["request_id"] == p["id"])
    if result["ok"] is False and not result.get("events") and not result.get("settled"):
        return {"phase": "rejected"}
    if op == "BUILD_CONTRIBUTE":
        _require(result["observation"]["material_lots"] == [])
        return _advance(m, result, seq)
    after = result["observation"]
    _require(result["ok"] is True and result["settled"] is True and result["provenance"]["player_id"] == actor)
    _require(after["player_id"] == actor and after["location"]["room_id"] == m["origin"])
    events = result["events"]
    indices = [_number(e["sequence"]) for e in events]
    _require(indices and indices == sorted(set(indices)) and
             m["sequence"] < indices[0] <= indices[-1] <= _number(after["sequence"]) <= seq)
    for resource, before in p["before"].items():
        _require(_number(after["budgets"][resource]) == before - p["cost"].get(resource, 0))
    kinds = [e["event_type"] for e in events]
    payload = [e["payload"] for e in events]
    if op == "MESSAGE":
        _require(kinds == ["MESSAGE", "MESSAGE_DELIVERED"])
        _require(_matches(payload[0], sender_id=actor, cost_paid=p["cost"], **args))
        _require(_matches(payload[1], message_id=_id(payload[0]["message_id"]), recipient_id=args["recipient_id"]))
        return {"phase": {"founder": "invited", "steward": "accepted", "receiver": "requested"}[m["scope"][-1]]}
    _require(kinds[0] == "BUDGET_CONSUMED" and len(kinds) >= 2)
    _require(_matches(payload[0], player_id=actor, cost_paid=p["cost"], reason=op))
    org = _organization(after, m, name=name, charter=charter)
    _require(org)
    oid, steward, event = org["org_id"], peers["steward"], payload[1]
    if op == "ORG_CREATE":
        _require(kinds[1:] == [op] and _matches(event, org_id=oid, name=name, charter=charter, creator_id=actor))
        _require(_matches(org, creator_id=actor, my_role="founder") and
                 org["members"] == event["members"] == [dict(agent_id=actor, role="founder")])
        return dict(phase="created", org=oid)
    if op == "ORG_MEMBER_ADD":
        _require(kinds[1:] == [op] and _matches(event, org_id=oid, agent_id=steward, role="member", by=actor))
        _require(_member(org, peers, "founder"))
        return dict(phase="joined")
    if op == "ORG_OFFICE_CREATE":
        office = _works(org, m, "VACANT")
        _require(office and kinds[1:] == ["ENTITY_CREATE"] and
                 _matches(event, entity_id=office["office_id"], owner_id=oid))
        _require(_matches(event["properties"], office_kind="INSTITUTION_OFFICE", display_name="Works",
                          authority_profile=PROFILE, office_status="VACANT", institution_id=oid))
        return dict(phase="vacant", office=office["office_id"])
    office = _works(org, m, "OCCUPIED")
    _require(office and office["holder_player_id"] == steward)
    if op == "ORG_OFFICE_ASSIGN":
        _require(kinds[1:] == ["ENTITY_UPDATE"] and event["entity_id"] == m["office"])
        _require(_matches(event["set"], holder_player_id=steward, institution_id=oid, office_status="OCCUPIED"))
        return dict(phase="assigned")
    vault = _number(org["treasury"]["storage"])
    if op == "HARVEST":
        _require(kinds[1:] == ["RESOURCE_TRANSFER", "ENTITY_UPDATE"] and vault == amount)
        _require(_matches(event, kind="harvest", from_id=args["entity_id"], to_id=oid, resource="storage", amount=amount))
        _require(_matches(payload[2], entity_id=args["entity_id"], field="stock_amount", operation=op))
        return dict(phase="stocked")
    if op == "SUPPLY":
        _require(kinds[1:] == ["RESOURCE_TRANSFER"] and vault == 0)
        _require(_matches(event, transfer_id="supply." + p["id"], from_id=oid,
                          to_id=peers["receiver"], resource="storage", amount=amount))
        return dict(phase="supplied", transfer=event["transfer_id"])
    raise ValueError


def _decide(data):
    scope, seq, room = observation_key(data)
    obs, role, peers = data["observation"], data["role"], data["peers"]
    cycle = _number(obs["cycle"])
    ids = [_player_id(peers[k]) for k in ROLES]
    _require(role in ROLES and len(set(ids)) == len(ROLES) and scope[2] == peers[role])
    scope.extend([*ids, role])
    m = data.get("memory")
    if m is None:
        m = dict(version=1, scope=scope, sequence=seq, cycle=cycle, origin=room, phase="observe")
    if (m["scope"] != scope or _number(m["version"]) != 1 or _number(m["sequence"]) > seq
            or _number(m["cycle"]) > cycle or (seq == m["sequence"] and cycle != m["cycle"])):
        return _abstain("scope_conflict", m)
    m = dict(m)
    if "pending" in m:
        if data.get("outcome") is None:
            return _abstain("pending", m)
        m.update(_settle(m, data["outcome"], seq, peers))
        del m["pending"]
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", m)
    m.update(sequence=seq, cycle=cycle)
    if m["phase"] in END:
        return _abstain(m["phase"], m)
    if obs["in_world"] is not True or room != m["origin"] or any(
            e["direction"] == "up" for e in obs["location"]["exits"]):
        return _abstain("stood_down", dict(m, phase="stood_down"))
    project = _visible(obs)
    if (not project or project["owner"] in ids or obs["trades"] or
            project["project"] != m.setdefault("project", project["project"]) or
            project["owner"] != m.setdefault("owner", project["owner"]) or
            not all(_one(obs["players_here"], player_id=p) for p in ids if p != obs["player_id"])):
        return _abstain("waiting_project", m)
    org = _organization(obs, m)
    choice = None
    if role == "founder":
        choice = _found(m, obs, peers, org)
    elif org:
        choice = (_serve if role == "steward" else _receive)(m, obs, peers, org)
    return choice or _abstain("waiting_" + m["phase"], m)


def decide(data):
    try:
        return _decide(data)
    except (NoemaError, KeyError, ValueError, TypeError, IndexError, AttributeError, OverflowError, RecursionError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
