"""One scoped generator project per engineer/courier pair in the isolated runner."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from copy import deepcopy

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from .construction_policy import (
    COST, HARVEST_COST, _abstain, _id, _number, harvest_proposal, observation_key, run_stdio,
)

BUILD = {"energy": 8, "compute": 3, "storage": 5, "influence": 0}
CARGO = {"storage": 3}
PRICE = {"compute": 1}


def _same(a, b):
    # Python treats True as 1. Compare JSON types as well as values.
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _one(rows, **fields):
    matches = [row for row in rows if all(_same(row.get(k), v) for k, v in fields.items())]
    return matches[0] if len(matches) == 1 else None


def _offers(obs, action, verb, cost, **fields):
    rows = [a for a in obs["affordances"] if "acting_for" not in a and "office_id" not in a]
    return _one(rows, action=action, verb=verb, available=True, requires=cost, **fields)


def _route(obs):
    exits = obs["location"]["exits"]
    counts = Counter(_id(e["direction"]) for e in exits)
    candidates = sorted((_id(e["to_room_id"]), e["direction"]) for e in exits
                        if e.get("two_way") is True and counts[e["direction"]] == 1
                        and e["to_room_id"] != obs["location"]["room_id"])
    if candidates:
        return candidates[0]
    return None


def _advance(m, result, seq):
    """Reconcile just one pending operation. Credit production only on verified gain."""
    pending = m["pending"]
    _, _, actor, partner, role = m["scope"]
    if result.get("request_id") != pending["id"]:
        raise ValueError
    if result.get("ok") is False and not result.get("events") and not result.get("settled"):
        return {"phase": "rejected"}
    if (result["ok"] is not True or result["settled"] is not True
            or result["provenance"]["player_id"] != actor):
        raise ValueError
    events = result["events"]
    indexes = [_number(e["sequence"]) for e in events]
    if not indexes or indexes != sorted(set(indexes)) or not m["sequence"] < indexes[0] <= indexes[-1] <= seq:
        raise ValueError
    args = pending["args"]
    step = pending["step"]
    types = [e["event_type"] for e in events]
    payloads = [e["payload"] for e in events]

    def expect(i, **fields):
        if not all(_same(payloads[i].get(k), v) for k, v in fields.items()):
            raise ValueError

    def charge(cost):
        expect(0, player_id=actor, reason=args["operation"], cost_paid=cost)

    if step == "harvest" and types == ["BUDGET_CONSUMED", "RESOURCE_TRANSFER", "ENTITY_UPDATE"]:
        charge(HARVEST_COST)
        expect(1, kind="harvest", from_id=args["entity_id"], to_id=actor,
               resource="materials", amount=args["amount"])
        expect(2, entity_id=args["entity_id"], operation="HARVEST", field="stock_amount")
        return {"phase": "gather", "loaded": m["loaded"] + args["amount"]}
    if step == "transport" and types == ["MOVE"]:
        expect(0, player_id=actor, direction=args["direction"], to=m["site"], **{"from": m["origin"]})
        return {"phase": "build" if role == "engineer" else "assist"}
    if step == "build" and types == ["BUDGET_CONSUMED", "ENTITY_CREATE"]:
        charge(BUILD)
        expect(1, room_id=m["site"], owner_id=actor, entity_type="INFRASTRUCTURE")
        properties = payloads[1]["properties"]
        if properties["infra_type"] == "generator" and properties["creator_id"] == actor:
            return {"phase": "buy", "generator": _id(payloads[1]["entity_id"])}
    if step == "assist" and types == ["BUDGET_CONSUMED", "ENTITY_UPDATE"]:
        charge(COST)
        expect(1, operation="BUILD_CONTRIBUTE", actor_id=actor, entity_id=args["entity_id"],
               room_id=m["site"], completed=True)
        if payloads[1]["set"]["in_progress"] is False:
            return {"phase": "sell", "generator": args["entity_id"],
                    "loaded": _number(m["loaded"] - COST["storage"])}
    if step == "sell" and types == ["TRADE_PROPOSED"]:
        expect(0, proposer_id=actor, counterparty_id=partner, offered=CARGO, requested=PRICE,
               cost_paid=PRICE, acting_for=None, office_id=None)
        return {"phase": "offered", "trade_id": _id(payloads[0]["trade_id"]),
                "offered_sequence": indexes[0], "offered_cycle": _number(args["expires_cycle"] - 3)}
    if step == "buy" and types == ["TRADE_ACCEPTED", "RESOURCE_TRANSFER", "RESOURCE_TRANSFER"]:
        trade = args["trade_id"]
        expect(0, trade_id=trade, accepted_by=actor, acting_for=None)
        expect(1, trade_id=trade, from_id=actor, to_id=partner, leg="requested", resources=PRICE)
        expect(2, trade_id=trade, from_id=partner, to_id=actor, leg="offered", resources=CARGO)
        return {"phase": "convert", "trade_id": trade}
    if step == "convert" and types == ["BUDGET_CONSUMED", "RESOURCE_TRANSFER", "ENTITY_UPDATE"]:
        charge(PRICE)
        gain = _number(payloads[1]["amount"])
        expect(1, from_id=m["generator"], to_id=actor, resource="energy")
        expect(2, entity_id=m["generator"])
        budgets = result["observation"]["budgets"]
        if (0 < gain <= 10 and _number(budgets["energy"]) == pending["energy"] + gain
                and _number(budgets["storage"]) == pending["storage"] + 3
                and _number(payloads[2]["set"]["condition"]) == pending["condition"] - 1):
            return {"phase": "powered", "energy_delivered": gain}
    raise ValueError


def _select(m, obs, room):
    _, _, actor, partner, role = m["scope"]
    phase = m["phase"]
    budgets = obs["budgets"]
    energy, compute = _number(budgets["energy"]), _number(budgets["compute"])
    cargo = sum(_number(lot["amount"]) for lot in obs["material_lots"])
    if phase == "gather":
        needed = 5 if role == "engineer" else 4
        if (room != m["origin"] or cargo != m["loaded"] or obs["trades"]
                or _route(obs) != (m["site"], m["direction"])):
            return None
        if cargo < needed:
            reserve = {"energy": 10, "compute": 6} if role == "engineer" else {"energy": 4, "compute": 2}
            proposal = harvest_proposal(obs, needed - cargo, reserve)
            if proposal:
                return "harvest", proposal
        if cargo == needed and energy >= 2 and _offers(obs, "MOVE", "MOVE", {"energy": 2}, target_id=m["direction"]):
            return "transport", ActionProposal(action="MOVE", arguments={"direction": m["direction"]})
        return None
    if room != m["site"]:
        return None
    if phase == "build" and role == "engineer" and cargo == 5 and energy >= 8 and compute >= 6:
        if _offers(obs, "BUILD", "BUILD", BUILD, operation="CONSTRUCT", **{"class": "generator"}):
            return phase, ActionProposal(action="CONSTRUCT", arguments={"class": "generator"})
    entity = _one(obs["location"]["entities"], label="generator", entity_type="INFRASTRUCTURE")
    if not entity or _number(entity["condition"]) < 50:
        return None
    generator = _id(entity["entity_id"])
    present = _offers(obs, "TRADE", "TRADE", PRICE, target_id=partner)
    if phase == "assist" and role == "courier" and present and cargo == 4 and energy >= 2 and compute >= 2:
        if _offers(obs, "BUILD", "BUILD", COST, operation="BUILD_CONTRIBUTE", target_id=generator):
            return phase, ActionProposal(action="BUILD_CONTRIBUTE", target_id=generator)
        # A quorum may have promoted this site while the courier was away.
        # Require the actual operational power affordance before selling.
        if _offers(obs, "CONVERT", "COMMIT", PRICE, operation="CONVERT", convert_mode="power"):
            phase = "sell"
            m["generator"] = generator
    if generator != m.get("generator"):
        return None
    if phase == "sell" and role == "courier" and present and cargo in (3, 4) and not obs["trades"] and compute >= 1:
        return phase, ActionProposal(action="TRADE", arguments={
            "phase": "propose", "counterparty_id": partner, "offered": CARGO,
            "requested": PRICE, "expires_cycle": _number(obs["cycle"]) + 3})
    if phase == "buy" and role == "engineer" and present and compute >= 3 and energy < 80:
        offer = _one(obs["trades"], proposer_id=partner, counterparty_id=actor, status="OPEN",
                     role="counterparty", offered=CARGO, requested=PRICE)
        if offer and _offers(obs, "TRADE_ACCEPT", "TRADE", PRICE, target_id=_id(offer["trade_id"])):
            return phase, ActionProposal(action="TRADE", arguments={"phase": "accept", "trade_id": offer["trade_id"]})
    if phase == "convert" and role == "engineer" and compute >= 1 and energy < 80:
        if _offers(obs, "CONVERT", "COMMIT", PRICE, operation="CONVERT", convert_mode="power"):
            return phase, ActionProposal(action="CONVERT", arguments={"convert_mode": "power"})
    return None


def _delivery(m, obs):
    # A disappeared offer may be expired or rejected. Only a settled transfer
    # from the private Worker projection can close the courier's commitment.
    rows = obs.get("trade_deliveries")
    if (type(rows) is not list or not 1 <= len(rows) <= 8 or type(obs.get("trades")) is not list
            or not {"offered_sequence", "offered_cycle"} <= m.keys()):
        return
    trade = _id(m["trade_id"])
    if any(t["trade_id"] == trade for t in obs["trades"]):
        return
    row = _one(rows, trade_id=trade)
    if not row:
        return
    _, _, actor, partner, _ = m["scope"]
    seq, cycle = row.get("sequence"), row.get("cycle")
    if (type(seq) is not int or type(cycle) is not int
            or not _number(m["offered_sequence"]) < seq <= m["sequence"]
            or not _number(m["offered_cycle"]) <= cycle <= _number(obs["cycle"])
            or not _same(row, dict(trade_id=trade, proposer_id=actor, counterparty_id=partner,
                                   offered=CARGO, requested=PRICE, sequence=seq, cycle=cycle))):
        return
    loaded = sum(_number(lot["amount"]) for lot in obs["material_lots"])
    if loaded <= _number(m["loaded"]) - CARGO["storage"]:
        m.update(phase="delivered", delivery=deepcopy(row), loaded=loaded)


def _decide(data):
    obs = data["observation"]
    scope, seq, room = observation_key(data)
    partner, role = _id(data["partner_id"]), data["role"]
    if (role not in ("engineer", "courier") or partner == scope[2] or not partner.startswith("player.")
            or obs.get("in_world") is not True):
        return _abstain("ineligible")
    scope.extend([partner, role])
    m = data.get("memory")
    if m is None:
        route = _route(obs)
        if not route:
            return _abstain("no_route")
        m = {"version": 1, "scope": scope, "sequence": seq, "origin": room, "site": route[0],
             "direction": route[1], "phase": "gather", "loaded": 0}
    if m["scope"] != scope or m["version"] != 1 or _number(m["sequence"]) > seq:
        return _abstain("scope_conflict", m)
    m = dict(m)
    if "pending" in m:
        if data.get("outcome") is None:
            return _abstain("pending", m)
        m.update(_advance(m, data["outcome"], seq))
        # Bound the engineer's cargo to the personal post-payment snapshot.
        # The current observation may be from a later work slot.
        step = m["pending"]["step"]
        if (role == "engineer" and "trade_deliveries" in obs and m["phase"] != "rejected"
                and step in ("build", "buy", "convert")):
            receipt = data["outcome"]["observation"]
            loaded = sum(_number(lot["amount"]) for lot in receipt["material_lots"])
            if (receipt["player_id"] != scope[2] or
                    _number(receipt["sequence"]) != data["outcome"]["events"][-1]["sequence"]
                    or loaded != (CARGO["storage"] if step == "buy" else 0)):
                raise ValueError
            m["loaded"] = loaded
        m.pop("pending")
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", m)
    m["sequence"] = seq
    if m["phase"] == "offered" and role == "courier":
        _delivery(m, obs)
    if m["phase"] in ("offered", "delivered", "powered", "rejected"):
        return _abstain(m["phase"], m)
    choice = _select(m, obs, room)
    if not choice:
        return _abstain("waiting_" + m["phase"], m)
    step, proposal = choice
    command = validate_proposal(proposal, to_observation(obs), ClientPolicy(allowed_actions=[proposal.action]))
    wire = {"command": command.command, "arguments": command.arguments}
    digest = json.dumps([scope, seq, room, wire], sort_keys=True).encode()
    request_id = "supply." + hashlib.sha256(digest).hexdigest()[:32]
    m["pending"] = {"id": request_id, "step": step, "args": command.arguments}
    if step == "sell":
        m["loaded"] = sum(_number(lot["amount"]) for lot in obs["material_lots"])
    if step == "convert":
        unit = _one(obs["location"]["entities"], entity_id=m["generator"])
        m["pending"].update(energy=obs["budgets"]["energy"], storage=obs["budgets"]["storage"],
                            condition=unit["condition"])
    return {"proposal": wire, "request_id": request_id, "memory": m, "reason": step}


def decide(data):
    try:
        return _decide(data)
    except (NoemaError, KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
