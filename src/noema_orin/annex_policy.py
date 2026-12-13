"""Private project memory for the isolated annex/1 expansion experiment."""
from __future__ import annotations

import hashlib
import json
import math

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from . import steward
from .keeper import balance, fresh_need, idle_fuel
from .maintenance_policy import _damaged, _reconcile as _maintenance_receipt
from . import navigation
from .construction_policy import COST, HARVEST_COST, _abstain, _id, _number, harvest_proposal, observation_key, run_stdio

SURVEY = {"energy": 1, "compute": 1}
EXTEND = {"energy": 6, "compute": 3, "storage": 5}
NODE = {"energy": 7, "compute": 3, "storage": 3, "influence": 0}
ROLES = {"architect": 5, "builder": 1, "operator": 3, "mechanic": 3, "caretaker": 3, "keeper": 3, "steward": 3}
KEEPERS = ("keeper", "steward")
RECLAIMERS = ("caretaker", *KEEPERS)
MAINTAINERS = ("mechanic", *RECLAIMERS)
SERVICE_THRESHOLD = 75
# Reserve two worst-case moves, one harvest and two repairs (4 + 2 + 6).
CARETAKER_RESERVE = 12
KEEPER_LOW = 45
KEEPER_TARGET = 67
FINISHED = {"extended", "commissioned", "returned", "rejected"}


def _same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _matches(row, **fields):
    return all(_same(row.get(k), v) for k, v in fields.items())


def _one(rows, **fields):
    hits = [r for r in rows if _matches(r, **fields)]
    return hits[0] if len(hits) == 1 else None


def _builds(obs, op):
    return [a for a in obs["affordances"] if _matches(a, action="BUILD", verb="BUILD", operation=op)
            and "acting_for" not in a and "office_id" not in a]


def _link(obs, direction):
    location = obs["location"]
    if navigation.tagged(location):
        if direction not in ("up", "down"):
            return None
        route = navigation.resolve(location, "workshop" if direction == "up" else "entry", direction=direction)
        return route.target if route else None
    edge = _one(obs["location"]["exits"], direction=direction)
    if edge and edge.get("two_way") is True and _id(edge["to_room_id"]) != obs["location"]["room_id"]:
        if direction == "down" or edge.get("to_room_name") == "Workshop Annex":
            return edge["to_room_id"]
    return None


def _whole_stock(obs):
    # A regenerated source can report fractional stock. Only count complete units.
    entities = []
    for entity in obs["location"]["entities"]:
        if entity.get("stock_resource") == "materials" and entity.get("harvestable") is True:
            amount = entity["stock_amount"]
            if type(amount) not in (float, int) or not 0 <= amount < 2**53:
                raise ValueError
            entity = dict(entity, stock_amount=math.floor(amount))
        entities.append(entity)
    return dict(obs, location=dict(obs["location"], entities=entities))


def _harvest(obs, units, reserve):
    return harvest_proposal(_whole_stock(obs), units, reserve)


def _quote(cost):
    return _same(cost, NODE) or _same(cost, dict(NODE, storage=4))


def _local_stock(obs):
    view = _whole_stock(obs)
    stock = sum(e["stock_amount"] for e in view["location"]["entities"]
                if e.get("stock_resource") == "materials" and e.get("harvestable") is True)
    return view, stock


def _keeper_parent(m, obs, room, energy, compute, loaded):
    if room != m["origin"] or _link(obs, "up") != m["annex"]:
        return None
    view, stock = _local_stock(obs)
    # Finish an inspected return before reconsidering a new fuel batch.
    if m["phase"] == "demand":
        return _demand(m, obs, room, energy, compute, loaded)
    actual = m["balance"]["energy"]
    # A personal service receipt rules out abandonment for twelve cycles.
    last = max(m["built_cycle"], m.get("restoration", {}).get("cycle", 0),
               m["history"][-1]["cycle"] if m["history"] else 0)
    if stock >= 10 and m["cycle"] - last >= 12:
        m["inspection_armed"] = True
    if not loaded and actual <= KEEPER_LOW:
        m["charging"] = True
    if not loaded and actual >= KEEPER_TARGET:
        m["charging"] = False
    if m.get("charging"):
        if loaded:
            return None
        if stock >= 16:
            harvest = harvest_proposal(view, 5, {"energy": 0, "compute": 0})
            if harvest and harvest.arguments["amount"] == 5:
                return harvest, HARVEST_COST
        if actual < 40 or stock > 8:
            return None
        m["charging"] = False
    if (not loaded and stock <= 8 and m.get("inspection_armed") and energy >= 16 and compute >= 4):
        move = _move(obs, "up", energy)
        if move:
            m["inspection_armed"] = False
            return move
    return None


def _demand(m, obs, room, energy, compute, loaded):
    quote = m["restore_quote"]
    if (room != m["origin"] or _link(obs, "up") != m["annex"] or not _quote(quote)
            or (m["scope"][-1] == "caretaker" and m.get("restores")) or loaded > quote["storage"]):
        return None
    up = _move(obs, "up", energy)
    if not up:
        return None
    reserve = dict(energy=up[1]["energy"] + quote["energy"], compute=quote["compute"])
    if energy < reserve["energy"] or compute < reserve["compute"]:
        return None
    if loaded == quote["storage"]:
        return up
    view, stock = _local_stock(obs)
    # Count all visible whole stock, including stock without a personal offer.
    # Split harvests must still cover the remaining cost at each step.
    if not quote["storage"] - loaded <= stock <= 8:
        return None
    harvest = harvest_proposal(view, quote["storage"] - loaded, reserve)
    if harvest:
        if not loaded:
            m["shortage"] = dict(cycle=m["cycle"], sequence=m["sequence"], stock=stock)
        return harvest, HARVEST_COST
    return None


def _recall(m, obs, entity, energy, compute, loaded):
    offer = _one(_builds(obs, "RESTORE"), target_id=m["node"])
    keeper = m["scope"][-1] in KEEPERS
    if (not offer or not _quote(offer["requires"]) or (not keeper and m.get("restores"))
            or entity.get("entity_type") != "INFRASTRUCTURE" or entity.get("scar")
            or _number(entity["condition"]) > 100):
        return None
    price = offer["requires"]
    if energy < price["energy"] or compute < price["compute"]:
        return None
    if m["phase"] == "restoring":
        if keeper and not fresh_need(m):
            return None
        if (offer["available"] is True and _same(price, m["restore_quote"]) and loaded == price["storage"]):
            return ActionProposal(action="RESTORE", target_id=m["node"]), price
        return None
    down = _move(obs, "down", energy)
    if (down and not loaded and _number(obs["budgets"]["storage"]) >= price["storage"]
            and _matches(offer, available=False, reason="You do not have materials in hold.")
            and energy >= down[1]["energy"] + 2 + HARVEST_COST["energy"] + price["energy"]
            and compute >= HARVEST_COST["compute"] + price["compute"]):
        if keeper:
            if m["cycle"] <= m.get("restoration", {}).get("cycle", -1):
                return None
            m["abandonment"] = dict(sequence=m["sequence"], cycle=m["cycle"])
            m.pop("shortage", None)
        m["restore_quote"] = dict(price)
        return down
    return None


def _service(m, obs, room, energy, compute):
    loaded = sum(_number(lot["amount"]) for lot in obs["material_lots"])
    if obs["trades"] or loaded != m["loaded"]:
        return None
    keeper = m["scope"][-1] in KEEPERS
    if keeper and m["phase"] in ("refuel", "demand"):
        return _keeper_parent(m, obs, room, energy, compute, loaded)
    caretaker = m["scope"][-1] in RECLAIMERS
    if caretaker and m["phase"] == "demand":
        return _demand(m, obs, room, energy, compute, loaded)
    if loaded > 1 and m["phase"] != "restoring":
        return None
    if m["phase"] == "resupply":
        if room != m["origin"] or _link(obs, "up") != m["annex"]:
            return None
        up = _move(obs, "up", energy)
        if not up or energy < up[1]["energy"] + 3 or compute < 2:
            return None
        if loaded:
            return up
        harvest = _harvest(obs, 1, {"energy": up[1]["energy"] + 3, "compute": 2})
        return (harvest, HARVEST_COST) if harvest else None

    if room != m["annex"] or _link(obs, "down") != m["origin"]:
        return None
    node = m["node"]
    entity = _one(obs["location"]["entities"], entity_id=node)
    # Multi-cycle nodes promote on a cycle boundary. An outstanding contribution
    # offer still identifies an unfinished build, even when unavailable.
    if (not entity or entity.get("in_progress") or m["cycle"] <= m["built_cycle"]
            or any(_matches(a, operation="BUILD_CONTRIBUTE", target_id=node) for a in obs["affordances"])
            or (m["history"] and m["cycle"] <= m["history"][-1]["cycle"])):
        return None
    if caretaker and (m["phase"] == "restoring" or any(
            _matches(a, operation="RESTORE", target_id=node) for a in obs["affordances"])):
        return _recall(m, obs, entity, energy, compute, loaded)
    # Protect useful service after an urgent restoration. Leave enough
    # above contingency for descent and a paid fuel harvest.
    stabilizing = (keeper and m.get("restores") and _number(entity["condition"]) < 60
                   and energy >= 6 and compute >= 3)
    departure = KEEPER_LOW
    if m["scope"][-1] == "steward":
        damage = next((item for item in _damaged(obs) if item[1] == node), None)
        departure = steward.threshold(m, damage, _move(obs, "down", energy), NODE, stabilizing)
    if keeper and not stabilizing and not loaded and m["balance"]["energy"] <= departure:
        down = _move(obs, "down", energy)
        if down and energy >= down[1]["energy"] + HARVEST_COST["energy"]:
            m["charging"] = True
            return down
        return None
    if m["scope"][-1] != "steward":
        damage = next((item for item in _damaged(obs) if item[1] == node), None)
    if not damage:
        return None
    condition, _, cost, available = damage
    if condition > SERVICE_THRESHOLD or energy < cost["energy"] or compute < cost["compute"]:
        return None
    cargo = cost.get("storage", 0)
    if available is True and cargo <= loaded:
        return ActionProposal(action="REPAIR", target_id=node), cost
    # A workshop normally waives cargo. Depart only for an explicit shortage.
    if (available is False and cargo and not loaded and _number(obs["budgets"]["storage"]) >= 1
            and _one(obs["affordances"], operation="REPAIR", target_id=node,
                     available=False, reason="You do not have materials in hold.")):
        down = _move(obs, "down", energy)
        # Reserve up to two energy for the unseen return leg.
        if down and energy >= down[1]["energy"] + 2 + HARVEST_COST["energy"] + cost["energy"] and compute >= 3:
            return down
    return None


def _select(m, obs, room):
    _, _, actor, role = m["scope"]
    energy, compute = (_number(obs["budgets"][k]) for k in ("energy", "compute"))
    phase = m["phase"]
    service = (role in MAINTAINERS and phase in ("monitoring", "resupply")
               or role in RECLAIMERS and phase in ("demand", "restoring")
               or role in KEEPERS and phase == "refuel")
    if role in KEEPERS or (role == "caretaker" and service):
        if energy <= CARETAKER_RESERVE:
            return None
        energy -= CARETAKER_RESERVE
        # Harvest planning also checks the budget inside the observation.
        obs = dict(obs, budgets=dict(obs["budgets"], energy=energy))
    if service:
        return _service(m, obs, room, energy, compute)
    if room != (m.get("annex") if phase in ("inside", "return") else m["origin"]) or obs["trades"]:
        return None
    if phase in ("inside", "return"):
        if role not in ("operator", *MAINTAINERS) or m.get("origin_quote") != 4 or _link(obs, "down") != m["origin"]:
            return None
        if phase == "inside":
            workshop = _one(obs["location"]["entities"], entity_type="INFRASTRUCTURE", label="workshop")
            offer = _one(_builds(obs, "CONSTRUCT"), **{"class": "production_node"})
            if (workshop and not workshop.get("scar") and offer and energy >= 8 and compute >= 3
                    and _matches(offer, available=True, requires=NODE)):
                return ActionProposal(action="CONSTRUCT", arguments={"class": "production_node"}), NODE
            return None
        return _move(obs, "down", energy)

    loaded = sum(_number(lot["amount"]) for lot in obs["material_lots"])
    if loaded != m["loaded"] or loaded > ROLES[role]:
        return None
    if role == "architect":
        if phase == "observe":
            # Upper bound on one-unit savings, not demand or an earned benefit.
            potential = {_id(a["class"]) for a in _builds(obs, "CONSTRUCT")
                         if a.get("class") != "workshop" and _number(a["requires"].get("storage", 0)) > 0}
            survey = _one(_builds(obs, "SURVEY_SITE"), target_label="Workshop Annex", direction="up")
            if (len(potential) < EXTEND["storage"] + COST["storage"] or not survey
                    or not _matches(survey, requires=SURVEY, available=True)
                    or not _harvest(obs, 5, {"energy": 7, "compute": 4})):
                return None
            m["potential_units"] = len(potential)
            return ActionProposal(action="SURVEY_SITE", target_id=_id(survey["target_id"])), SURVEY
        offer = _one(_builds(obs, "EXTEND"), target_label="Workshop Annex", direction="up",
                     target_id=m["site"])
        if not offer or type(offer["available"]) is not bool or not _same(offer["requires"], EXTEND):
            return None
        reserve = EXTEND
        final = ActionProposal(action="EXTEND", target_id=m["site"])
    elif role == "builder":
        offer = _one(_builds(obs, "BUILD_CONTRIBUTE"), target_label="annex gantry", direction="up")
        if not offer or type(offer["available"]) is not bool or not _same(offer["requires"], COST):
            return None
        target = _id(offer["target_id"])
        entity = _one(obs["location"]["entities"], entity_id=target)
        if not entity or not _matches(entity, label="annex gantry", entity_type="PROJECT"):
            return None
        creators = {src[k] for src in (entity, offer) for k in ("creator_id", "owner_id", "player_id") if k in src}
        if len(creators) != 1 or actor in creators or not _id(next(iter(creators))).startswith("player."):
            return None
        if target != m.setdefault("project", target):
            return None
        reserve = COST
        final = ActionProposal(action="BUILD_CONTRIBUTE", target_id=target)
    else:
        origin = _one(_builds(obs, "CONSTRUCT"), **{"class": "production_node"})
        if not origin or not _same(origin["requires"], dict(NODE, storage=4)):
            return None
        m["origin_quote"] = origin["requires"]["storage"]
        annex = _link(obs, "up")
        move = _move(obs, "up", energy)
        if not annex or not move or annex != m.setdefault("annex", annex):
            return None
        if loaded == 3:
            return move if energy >= 10 and compute >= 3 else None
        reserve = {"energy": 10, "compute": 3}

    if loaded < ROLES[role]:
        harvest = _harvest(obs, ROLES[role] - loaded, reserve)
        return (harvest, HARVEST_COST) if harvest else None
    if offer["available"] is True and energy >= reserve["energy"] and compute >= reserve["compute"]:
        return final, reserve
    return None


def _move(obs, direction, energy):
    offer = _one(obs["affordances"], action="MOVE", verb="MOVE", target_id=direction)
    if offer and offer.get("available") is True and any(
            _same(offer["requires"], {"energy": n}) and energy >= n for n in (1, 2)):
        return ActionProposal(action="MOVE", arguments={"direction": direction}), offer["requires"]
    return None


def _advance(m, result, seq):
    pending = m["pending"]
    actor = m["scope"][2]
    if result["request_id"] != pending["id"]:
        raise ValueError
    if result["ok"] is False and not result.get("events") and not result.get("settled"):
        return {"phase": "rejected"}
    if pending["action"] == "REPAIR" and m["scope"][-1] in MAINTAINERS:
        before = pending["before"]
        repair = dict(pending, dest=m["annex"], target=m["node"], before=pending["condition"],
                      energy=before["energy"], compute=before["compute"], free=before["storage"])
        settled = _maintenance_receipt(dict(m, pending=repair), result, seq)
        return {"repairs": _number(m["repairs"]) + 1, "history": settled["history"],
                "loaded": _number(m["loaded"] - pending["cost"].get("storage", 0))}
    if result["ok"] is not True or result["settled"] is not True or result["provenance"]["player_id"] != actor:
        raise ValueError
    after = result["observation"]
    events = result["events"]
    indices = [_number(e["sequence"]) for e in events]
    if (after["player_id"] != actor or not indices or indices != sorted(set(indices))
            or not m["sequence"] < indices[0] <= indices[-1] <= _number(after["sequence"]) <= seq):
        raise ValueError
    cost, args, op = pending["cost"], pending["args"], pending["action"]
    location = after["location"]["room_id"]
    for resource in ("energy", "compute", "storage"):
        diff = _number(cost.get(resource, 0))
        if resource == "storage":
            diff = _number(args["amount"]) if op == "HARVEST" else -diff
        if _number(after["budgets"][resource]) != _number(pending["before"][resource]) - diff:
            raise ValueError
    kinds = [e["event_type"] for e in events]
    payloads = [e["payload"] for e in events]

    def expect(i, **fields):
        if not _matches(payloads[i], **fields):
            raise ValueError

    if op == "MOVE" and kinds == ["MOVE"]:
        direction = args["direction"]
        dest = m["annex"] if direction == "up" else m["origin"]
        expect(0, direction=direction, player_id=actor, cost_paid=cost, to=dest, **{"from": pending["room"]})
        if location != dest or (direction == "up" and _link(after, "down") != m["origin"]):
            raise ValueError
        if m["scope"][-1] in MAINTAINERS and "node" in m:
            if direction == "down" and _link(after, "up") != m["annex"]:
                raise ValueError
            if m["scope"][-1] in KEEPERS and m.get("charging"):
                return {"phase": "refuel", "inspection_armed": False}
            if m["scope"][-1] in RECLAIMERS and m.get("restore_quote") and (
                    m["scope"][-1] in KEEPERS or not m.get("restores")):
                return {"phase": "restoring" if direction == "up" else "demand"}
            return {"phase": "monitoring" if direction == "up" else "resupply"}
        return {"phase": "inside" if direction == "up" else "returned"}
    if not kinds or kinds[0] != "BUDGET_CONSUMED" or location != pending["room"]:
        raise ValueError
    expect(0, player_id=actor, cost_paid=cost, reason=op)
    if payloads[0].get("acting_for") or payloads[0].get("office_id"):
        raise ValueError
    if op == "HARVEST" and kinds[1:] == ["RESOURCE_TRANSFER", "ENTITY_UPDATE"]:
        expect(1, kind="harvest", resource="materials", from_id=args["entity_id"], to_id=actor, amount=args["amount"])
        expect(2, entity_id=args["entity_id"], field="stock_amount", operation=op)
        return {"loaded": m["loaded"] + args["amount"]}
    if op == "RESTORE" and kinds[1:] == ["ENTITY_UPDATE"] and m["scope"][-1] in RECLAIMERS:
        expect(0, **{"class": "production_node"})
        expect(1, operation=op, entity_id=m["node"], unset=["unclaimed"])
        cycle = _number(after["cycle"])
        condition = min(50, _number(pending["condition"]))
        node = _one(after["location"]["entities"], entity_id=m["node"])
        if (location != m["annex"] or not node or after["material_lots"]
                or (not fresh_need(m) if m["scope"][-1] in KEEPERS else m.get("restores"))
                or args["entity_id"] != m["node"] or not _same(cost, m["restore_quote"])
                or not _matches(node, entity_type="INFRASTRUCTURE", condition=condition)
                or not _matches(payloads[1]["set"], unclaimed=False, condition=condition, last_steward_cycle=cycle)
                or any(a.get("target_id") == m["node"] for a in _builds(after, "RESTORE"))):
            raise ValueError
        record = dict(cycle=cycle, sequence=indices[-1], condition=condition, paid=cost)
        update = dict(phase="monitoring", loaded=0, restores=m.get("restores", 0)+1, restoration=record)
        if m["scope"][-1] in KEEPERS:
            update.update(restore_quote=None, restorations=[*m.get("restorations", []),
                          dict(record, abandonment=m["abandonment"], shortage=m["shortage"])][-8:])
        return update
    if op == "SURVEY_SITE" and kinds[1:] == ["SITE_SURVEYED"]:
        expect(1, site_id=args["entity_id"], room_id=location, direction="up", actor_id=actor)
        return {"phase": "surveyed", "site": args["entity_id"]}
    if op == "EXTEND" and kinds[1:] == ["ENTITY_CREATE"]:
        expect(1, site_id=m["site"], room_id=location, label="annex gantry", owner_id=actor)
        return {"phase": "extended", "project": _id(payloads[1]["entity_id"])}
    if op == "BUILD_CONTRIBUTE" and kinds[1:] == ["ENTITY_UPDATE", "ROOM_COMMISSIONED"]:
        expect(1, operation=op, entity_id=m["project"], room_id=location, actor_id=actor, completed=True)
        annex = _id(payloads[2]["room_id"])
        expect(2, project_id=m["project"], parent_room_id=location, direction="up", actor_id=actor)
        if payloads[1]["set"]["in_progress"] is False and _link(after, "up") == annex:
            return {"phase": "commissioned", "annex": annex}
    if op == "CONSTRUCT" and kinds[1:] == ["ENTITY_CREATE"]:
        expect(0, **{"class": "production_node"})
        expect(1, owner_id=actor, room_id=m["annex"], entity_type="INFRASTRUCTURE")
        if _matches(payloads[1]["properties"], infra_type="production_node", creator_id=actor, in_progress=True):
            node = _id(payloads[1]["entity_id"])
            if m["scope"][-1] in MAINTAINERS:
                return dict(phase="monitoring", node=node, paid=cost, loaded=0,
                            built_cycle=_number(after["cycle"]), repairs=0, history=[])
            return {"phase": "return", "node": node, "paid": cost}
    raise ValueError


def _decide(data):
    scope, seq, room = observation_key(data)
    obs, role = data["observation"], data["role"]
    if role not in ROLES or obs.get("in_world") is not True:
        return _abstain("ineligible", data.get("memory"))
    scope.append(role)
    m = data.get("memory")
    if m is None:
        m = {"scope": scope, "version": 1, "sequence": seq, "origin": room, "phase": "observe", "loaded": 0}
    if m["scope"] != scope or _number(m["version"]) != 1 or _number(m["sequence"]) > seq:
        return _abstain("scope_conflict", m)
    m = dict(m)
    if role in MAINTAINERS:
        cycle = _number(obs["cycle"])
        previous = _number(m.get("cycle", cycle))
        if previous > cycle or (m["sequence"] == seq and previous != cycle):
            return _abstain("scope_conflict", m)
        if data.get("outcome", None) and data["outcome"].get("ok") is True:
            if not previous <= _number(data["outcome"]["observation"]["cycle"]) <= cycle:
                return _abstain("invalid_receipt", m)
    if data.get("fuel_outcome") is not None and (role not in KEEPERS or "pending" in m or data.get("outcome")):
        return _abstain("invalid_receipt", m)
    if "pending" in m:
        if data.get("outcome") is None:
            return _abstain("pending", m)
        m.update(_advance(m, data["outcome"], seq))
        del m["pending"]
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", m)
    elif role in KEEPERS and not idle_fuel(m, obs, data.get("fuel_outcome")):
        return _abstain("invalid_receipt", m)
    if role in KEEPERS:
        m["balance"] = balance(obs)
    m["sequence"] = seq
    if role in MAINTAINERS:
        m["cycle"] = cycle
    if role == "steward" and "node" in m:
        steward.observe(m, data, KEEPER_LOW)
    if m["phase"] in FINISHED:
        return _abstain(m["phase"], m)
    selected = _select(m, obs, room)
    if not selected:
        return _abstain("waiting_" + m["phase"], m)
    proposal, cost = selected
    op = proposal.action
    checked = validate_proposal(proposal, to_observation(obs), ClientPolicy(allowed_actions=[op]))
    args = dict(proposal.arguments or {})
    if op != "MOVE":
        args["operation"] = op
    if proposal.target_id:
        args["entity_id"] = proposal.target_id
    expected = {"HARVEST": "COMMIT", "REPAIR": "COMMIT", "MOVE": "MOVE"}.get(op, "BUILD")
    if checked.command != expected or not _same(checked.arguments, args):
        return _abstain("sdk_mismatch", m)
    wire = {"command": checked.command, "arguments": checked.arguments}
    key = json.dumps([scope, room, seq, wire], sort_keys=True).encode()
    rid = "annex." + hashlib.sha256(key).hexdigest()[:32]
    m["pending"] = {"id": rid, "action": op, "args": args, "room": room, "cost": cost,
                    "before": {k: _number(obs["budgets"][k]) for k in ("energy", "compute", "storage")}}
    if op in ("REPAIR", "RESTORE"):
        node = _one(obs["location"]["entities"], entity_id=m["node"])
        m["pending"]["condition"] = _number(node["condition"])
    return {"proposal": wire, "request_id": rid, "memory": m, "reason": op.lower()}


def decide(data):
    try:
        return _decide(data)
    except (NoemaError, KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
