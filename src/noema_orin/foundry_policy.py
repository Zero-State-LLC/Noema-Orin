"""Local workshop project after autonomous site selection. No world or roster access."""

import hashlib
import json
from copy import deepcopy

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from .annex_policy import _matches, _one, _same, _whole_stock
from . import navigation
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance, idle_fuel

RECIPE = "plasma_cutter"
SALVAGE, ORE = "SALVAGE_COMPOSITE", "FERROUS_ORE"
LOTS = {SALVAGE: 2, ORE: 2}
COST = {"energy": 5, "compute": 2}
# The recipe and regional specialties are known. Resolve each edge locally.
PLAN = (
    "inspect",
    "return",
    "salvage",
    "outbound",
    "prospect",
    "ore",
    "haul",
    "deliver",
    "workshop",
    "craft",
    "return_equipped",
    "apply",
    "apply",
    "apply",
    "complete",
)
ROUTES = {
    "inspect": "annex",
    "return": "origin",
    "outbound": "junction",
    "prospect": "mine",
    "haul": "junction",
    "deliver": "origin",
    "workshop": "annex",
    "return_equipped": "origin",
}
KINDS: dict[str, navigation.Kind] = {
    "junction": "transit",
    "mine": "foundry",
    "annex": "workshop",
    "origin": "entry",
}
NAMES = {
    "junction": "Transit Ring",
    "mine": "Foundry Corridor",
    "annex": "Workshop Annex",
}


def amounts(lots):
    totals = {}
    for lot in lots:
        name = _id(lot["material"])
        if name not in LOTS or not _number(lot["amount"]):
            raise ValueError
        totals[name] = totals.get(name, 0) + lot["amount"]
    return totals


def recipe(obs):
    a = _one(
        obs["affordances"],
        action="CRAFT",
        verb="COMMIT",
        operation="CRAFT",
        recipe_id=RECIPE,
    )
    if (
        a
        and _matches(a, craft_lots=LOTS, requires=COST)
        and type(a["available"]) is bool
        and "acting_for" not in a
        and "office_id" not in a
    ):
        return a


def _legacy_route(job, obs, key):
    edges = obs["location"]["exits"]
    dest = job.get(key)
    edge = _one(
        edges, **({"to_room_id": dest} if dest else {"to_room_name": NAMES[key]})
    )
    if not edge or edge.get("two_way") is not True:
        return
    target, direction = _id(edge["to_room_id"]), _id(edge["direction"])
    if (
        target == obs["location"]["room_id"]
        or not _one(edges, direction=direction)
        or key in NAMES
        and edge.get("to_room_name") != NAMES[key]
        or direction not in {"up", "down", "north", "south", "east", "west"}
    ):
        return
    return navigation.Exit(direction, target)


def route(job, obs, key):
    location = obs["location"]
    if navigation.tagged(location):
        if key not in KINDS or (key in job or key in ("origin", "annex")) and not job.get(key):
            return
        expected = None
        if key == "annex":
            expected = "up"
        elif key == "origin" and location["room_id"] == job.get("annex"):
            expected = "down"
        edge = navigation.resolve(location, KINDS[key], direction=expected, destination=job.get(key))
        if not edge or edge.direction not in {"up", "down", "north", "south", "east", "west"}:
            return
    else:
        edge = _legacy_route(job, obs, key)
        if not edge:
            return
    direction, target = edge
    a = _one(obs["affordances"], action="MOVE", verb="MOVE", target_id=direction)
    if (
        a
        and a.get("available") is True
        and "acting_for" not in a
        and "office_id" not in a
        and any(_same(a["requires"], {"energy": n}) for n in (1, 2))
    ):
        return (
            "MOVE",
            {"direction": direction},
            a["requires"],
            {"dest": target, "key": key},
        )


def harvest(job, obs, phase):
    tool = phase == "apply"
    units = 3 if tool else 2
    cost = {"energy": 1 if tool else 2, "compute": 1}
    sources = _whole_stock(obs)["location"]["entities"]
    for src in sorted(sources, key=lambda e: e["entity_id"]):
        target = _id(src["entity_id"])
        if (
            not _matches(src, harvestable=True, stock_resource="materials")
            or src["stock_amount"] < units
            or not _one(sources, entity_id=target)
            or src.get("scar")
        ):
            continue
        a = _one(
            [
                x
                for x in obs["affordances"]
                if "acting_for" not in x and "office_id" not in x
            ],
            verb="COMMIT",
            action="HARVEST",
            operation="HARVEST",
            target_id=target,
        )
        if not a or not _matches(a, available=True, requires=cost):
            continue
        return (
            "HARVEST",
            {"entity_id": target, "amount": 1 if tool else 2},
            cost,
            {"units": units, "material": ORE if phase == "ore" else SALVAGE},
        )


def propose(job, obs):
    phase = PLAN[job["index"]]
    if phase in ROUTES:
        if phase == "return" and not recipe(obs):
            job["blocked"] = "no_recipe"
        return route(job, obs, ROUTES[phase])
    if phase == "ore":
        ore = harvest(job, obs, phase)
        if ore:
            return ore
        # Do not strand a resident in the mine or invent missing ore.
        job.update(blocked="ore_unavailable", index=PLAN.index("haul"))
        return route(job, obs, "junction")
    if phase == "craft":
        offer = recipe(obs)
        if not offer or not offer["available"]:
            job.update(blocked="terms_changed", index=PLAN.index("return_equipped"))
            return route(job, obs, "origin")
        if amounts(obs["material_lots"]) == LOTS:
            return "CRAFT", {"recipe_id": RECIPE}, COST, {}
    else:
        return harvest(job, obs, phase)


def verify(job, r, actor, seq, cycle, *, step=None):
    p = job["pending"]
    if r["request_id"] != p["id"] or r["provenance"]["player_id"] != actor:
        raise ValueError
    if r["ok"] is False and r.get("settled") is False and r["events"] == []:
        job["blocked"] = "refused"
        del job["pending"]
        return
    after = r["observation"]
    events = r["events"]
    if (
        r["ok"] is not True
        or r["settled"] is not True
        or after["player_id"] != actor
        or not p["cycle"] <= _number(after["cycle"]) <= cycle
        or not events
        or not p["sequence"] < _number(events[0]["sequence"])
        or not events[-1]["sequence"] <= _number(after["sequence"]) <= seq
        or any(
            _number(e["sequence"]) != events[0]["sequence"] + i
            for i, e in enumerate(events)
        )
    ):
        raise ValueError
    op, args = p["op"], p["args"]
    if op not in ("MOVE", "HARVEST", "CRAFT"):
        raise ValueError
    kinds = [e["event_type"] for e in events]
    payloads = [e["payload"] for e in events]
    free = p["before"]["storage"]
    expected = dict(job["cargo"])
    if op == "MOVE":
        if kinds != ["MOVE"] or not _matches(
            payloads[0],
            player_id=actor,
            direction=args["direction"],
            to=p["dest"],
            cost_paid=p["cost"],
            **{"from": job["room"]},
        ):
            raise ValueError
        job[p["key"]] = job["room"] = p["dest"]
    else:
        debit = payloads[-3 if op == "HARVEST" else -2]
        if (
            not _matches(debit, player_id=actor, reason=op, cost_paid=p["cost"])
            or debit.get("acting_for")
            or debit.get("office_id")
        ):
            raise ValueError
        if op == "CRAFT":
            item = payloads[-1]
            equipped = after["equipment"]["TOOL_SLOT"]
            if (
                kinds != ["BUDGET_CONSUMED", "ENTITY_CREATE"]
                or expected != LOTS
                or amounts(debit["consumed_lots"]) != LOTS
                or not _same(debit["consumed_lots"], job["inputs"])
                or not _matches(item, entity_type="OBJECT", owner_id=actor)
                or args.get("recipe_id") != RECIPE
                or not _matches(
                    item["properties"],
                    archetype=RECIPE,
                    creator_id=actor,
                    origin_room_id=job["annex"],
                    equipped_bulk=1,
                )
                or not _matches(item["state"], equipped_slot="TOOL_SLOT")
                or not _matches(
                    equipped,
                    item_id=item["entity_id"],
                    archetype_id=RECIPE,
                    condition=item["state"]["condition"],
                )
            ):
                raise ValueError
            if _number(equipped["condition"]) < 9:
                raise ValueError
            job.update(tool=_id(item["entity_id"]), condition=equipped["condition"])
            expected, free = {}, free + 3
        elif op == "HARVEST":
            tool = "tool" in job
            if (
                kinds
                != (["ENTITY_UPDATE"] if tool else [])
                + ["BUDGET_CONSUMED", "RESOURCE_TRANSFER", "ENTITY_UPDATE"]
                or not _matches(
                    payloads[-2],
                    kind="harvest",
                    resource="materials",
                    amount=p["units"],
                    to_id=actor,
                    from_id=args["entity_id"],
                )
                or not _matches(
                    payloads[-1],
                    entity_id=args["entity_id"],
                    field="stock_amount",
                    operation=op,
                )
            ):
                raise ValueError
            if tool:
                job["condition"] -= 3
                if (
                    payloads[0]["entity_id"] != job["tool"]
                    or not _matches(
                        payloads[0]["set"],
                        condition=job["condition"],
                        equipped_slot="TOOL_SLOT",
                    )
                    or not _matches(
                        after["equipment"]["TOOL_SLOT"],
                        item_id=job["tool"],
                        archetype_id=RECIPE,
                        condition=job["condition"],
                    )
                ):
                    raise ValueError
            free -= p["units"]
            expected[p["material"]] = expected.get(p["material"], 0) + p["units"]
            if not any(
                _matches(
                    lot,
                    material=p["material"],
                    origin_room_id=job["room"],
                    grade=payloads[-2]["grade"],
                )
                for lot in after["material_lots"]
            ):
                raise ValueError
            if tool:
                job["yield"] = job.get("yield", 0) + p["units"]
            else:
                job["inputs"] = after["material_lots"]
        else:
            raise ValueError
    if (
        after["location"]["room_id"] != job["room"]
        or amounts(after["material_lots"]) != expected
        or _number(after["budgets"]["storage"]) != free
        or any(
            _number(after["budgets"][k]) != p["before"][k] - p["cost"].get(k, 0)
            for k in ("energy", "compute")
        )
    ):
        raise ValueError
    job["receipts"].append(
        {
            "step": PLAN[job["index"]] if step is None else step,
            "sequence": events[-1]["sequence"],
            "cycle": after["cycle"],
        }
    )
    job["cargo"] = expected
    job["index"] += 1
    del job["pending"]


def _decide(data):
    saved = data.get("memory") or {}
    if saved.get("phase") not in (
        "workshop_ready",
        "fabricating",
        "supplied",
        "deferred",
    ):
        from .initiative_policy import decide as choose_work

        choice = choose_work(data)
        if choice["reason"] != "workshop_ready":
            return choice
        saved = choice["memory"]
        data = dict(data, memory=saved, outcome=None)
    scope, seq, room = observation_key(data)
    obs = data["observation"]
    cycle = _number(obs["cycle"])
    if (
        data["role"] != "resident"
        or (_number(saved["sequence"]) == seq and _number(saved["cycle"]) != cycle)
        or saved["scope"] != scope + ["resident"]
        or saved["version"] != 1
        or saved["sequence"] > seq
        or saved["cycle"] > cycle
        or obs["in_world"] is not True
    ):
        return _abstain("scope_conflict", saved)
    m = deepcopy(saved)
    m.update(sequence=seq, cycle=cycle)
    if data.get("outcome") is not None and data.get("fuel_outcome") is not None:
        raise ValueError
    if m["phase"] in ("supplied", "deferred"):
        if data.get("outcome") is not None:
            return _abstain("unmatched_result", saved)
        return _abstain(m["phase"], m)
    if m["phase"] == "workshop_ready":
        if (
            room != m["origin"]
            or obs["trades"]
            or obs["material_lots"]
            or obs["equipment"].get("TOOL_SLOT")
        ):
            return _abstain("occupied", m)
        m.update(
            phase="fabricating",
            goal="make_and_test_tool",
            job={
                "index": 0,
                "origin": room,
                "room": room,
                "annex": _id(m["annex"]),
                "cargo": {},
                "receipts": [],
            },
        )
    job = m["job"]
    if (
        job["origin"] != m["origin"]
        or job["annex"] != m["annex"]
        or job.get("scope", m["scope"]) != m["scope"]
        or _number(job["index"]) >= len(PLAN)
        or len(job["receipts"]) > len(PLAN)
    ):
        return _abstain("scope_conflict", saved)
    if "pending" in job:
        if data.get("outcome") is None:
            return _abstain("pending", saved)
        verify(job, data["outcome"], scope[2], seq, cycle)
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", saved)
    if data.get("fuel_outcome") is not None:
        if not idle_fuel(job, obs, data["fuel_outcome"]):
            raise ValueError
        job["cargo"] = amounts(obs["material_lots"])
    job.update(
        scope=m["scope"],
        sequence=seq,
        cycle=cycle,
        balance=balance(obs),
        loaded=sum(job["cargo"].values()),
    )
    if PLAN[job["index"]] == "complete":
        if job.get("yield") != 9 or not job.get("tool"):
            raise ValueError
        m["phase"] = "supplied"
        return _abstain("supplied", m)
    if job.get("blocked") and (
        job["room"] == job["origin"] or job["blocked"] == "refused"
    ):
        m["phase"] = "deferred"
        return _abstain("deferred", m)
    if (
        room != job["room"]
        or obs["trades"]
        or amounts(obs["material_lots"]) != job["cargo"]
        or obs["equipment"].get("TOOL_SLOT", {}).get("item_id") != job.get("tool")
    ):
        m["phase"] = "deferred"
        return _abstain("deferred", m)
    selected = propose(job, obs)
    if not selected:
        job.setdefault("waiting_since", cycle)
        if cycle - job["waiting_since"] >= 12:
            m["phase"] = "deferred"
        return _abstain(m["phase"], m)
    job.pop("waiting_since", None)
    op, args, cost, details = selected
    before = {k: _number(obs["budgets"][k]) for k in ("energy", "compute", "storage")}
    if (
        before["energy"] < 12 + cost["energy"]
        or before["compute"] < cost.get("compute", 0)
        or not job["index"]
        and (before["energy"] < 40 or before["compute"] < 7 or before["storage"] < 4)
    ):
        m["phase"] = "deferred"
        return _abstain("deferred", m)
    proposal = ActionProposal(
        action=op, arguments=args, target_id=args.get("entity_id")
    )
    actual = validate_proposal(
        proposal, to_observation(obs), ClientPolicy(allowed_actions=[op])
    )
    wire = {
        "command": "MOVE" if op == "MOVE" else "COMMIT",
        "arguments": args if op == "MOVE" else dict(args, operation=op),
    }
    if actual.command != wire["command"] or not _same(
        actual.arguments, wire["arguments"]
    ):
        return _abstain("sdk_mismatch", saved)
    key = json.dumps([scope, seq, job["index"], wire], sort_keys=True).encode()
    rid = "foundry." + hashlib.sha256(key).hexdigest()[:32]
    job["pending"] = dict(
        id=rid,
        sequence=seq,
        cycle=cycle,
        op=op,
        args=args,
        cost=cost,
        before=before,
        **details,
    )
    return {
        "memory": m,
        "request_id": rid,
        "proposal": wire,
        "reason": PLAN[job["index"]],
    }


def decide(data):
    try:
        return _decide(data)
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
        return _abstain(
            "invalid_receipt"
            if isinstance(data, dict) and data.get("outcome")
            else "invalid_input",
            data.get("memory") if isinstance(data, dict) else None,
        )


if __name__ == "__main__":
    run_stdio(decide)
