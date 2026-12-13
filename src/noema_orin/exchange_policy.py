"""One personally offered fuel exchange after verified local service or reserve work."""

from copy import deepcopy
import hashlib
import json

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from . import foundry_policy as foundry, grid_policy as grid, reserve_policy as reserve
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .initiative_policy import _members
from .keeper import balance, idle_fuel

ENERGY = {"energy": 1}
CARGO = {"storage": 3}
FEE = {"compute": 1}
STAGES = {
    "buyer": {"offering", "open", "fuel", "bought", "cancelled", "deferred"},
    "seller": {"gathering", "loaded", "sold", "deferred"},
}


def _personal(obs, action, target):
    a = _one(obs["affordances"], action=action, verb="TRADE", target_id=target)
    if (
        not a
        or a.get("available") is not True
        or {"acting_for", "office_id", "phase", "swap_id"}.intersection(a)
    ):
        return False
    return "requires" not in a if action == "TRADE_CANCEL" else _same(a["requires"], FEE)


def _exact(obs, peer, sell):
    actor = obs["player_id"]
    if len(obs["trades"]) != 1:
        return None
    row = obs["trades"][0]
    trade = _id(row["trade_id"])
    expected = dict(
        trade_id=trade,
        status="OPEN",
        role="counterparty" if sell else "proposer",
        proposer_id=peer if sell else actor,
        counterparty_id=actor if sell else peer,
        offered=ENERGY,
        requested=CARGO,
    )
    return trade if trade.startswith("trade.") and _same(row, expected) else None


def _lot(obs, units):
    expected = (
        [
            dict(
                material=foundry.SALVAGE,
                grade="REFINED",
                origin_room_id=obs["location"]["room_id"],
                amount=units,
            )
        ]
        if units
        else []
    )
    return _same(obs["material_lots"], expected)


def _equipment(obs, x):
    return _matches(
        obs["equipment"]["TOOL_SLOT"],
        item_id=x["tool"],
        archetype_id=foundry.RECIPE,
        condition=x["condition"],
    )


def _issue(m, obs, op, args, cost, extra=None):
    x = m["exchange"]
    harvest = op == "HARVEST"
    action = "HARVEST" if harvest else "TRADE"
    proposal = ActionProposal(action=action, arguments=args, target_id=args.get("entity_id"))
    checked = validate_proposal(proposal, to_observation(obs), ClientPolicy(allowed_actions=[action]))
    wire = dict(
        command="COMMIT" if harvest else "TRADE", arguments=dict(args, operation=op) if harvest else args
    )
    if checked.command != wire["command"] or not _same(checked.arguments, wire["arguments"]):
        raise ValueError
    before = {k: _number(obs["budgets"][k]) for k in ("energy", "compute", "storage")}
    key = json.dumps([x["scope"], x["sequence"], wire], sort_keys=True).encode()
    rid = "exchange." + hashlib.sha256(key).hexdigest()[:32]
    x["pending"] = dict(
        id=rid,
        sequence=x["sequence"],
        cycle=x["cycle"],
        op=op,
        args=args,
        before=before,
        cost=cost,
        **(extra or {}),
    )
    return dict(memory=m, request_id=rid, reason="exchange_" + op.lower(), proposal=wire)


def _begin(m, obs):
    if (
        obs["location"]["room_id"] != m["origin"]
        or obs["location"]["name"] != "Civic Exchange"
        or not _lot(obs, 0)
        or obs["in_world"] is not True
    ):
        return
    peers = [p for p in _members(obs) if p != obs["player_id"]]
    if not peers:
        return
    funds = balance(obs)
    compute = _number(obs["budgets"]["compute"])
    x = dict(
        scope=m["scope"],
        sequence=m["sequence"],
        cycle=m["cycle"],
        started=m["cycle"],
        room=m["origin"],
        initial=funds,
        balance=funds,
        loaded=0,
        receipts=[],
        fuel_energy=0,
    )
    if m["phase"] == "steward":
        active = m["active"]
        if (
            active["phase"] != "demand"
            or "pending" in active
            or not active.get("abandonment")
            or not _number(active["repairs"])
            or active["balance"] != funds
            or obs["trades"]
            or not 13 <= funds["energy"] <= 55
            or funds["free"] < 3
            or compute < 1
            or not isinstance(obs["unclaimed_lines"], list)
            or obs["unclaimed_lines"].count("The generator is unclaimed.") != 1
            or not _one(obs["location"]["entities"], label="generator", entity_type="INFRASTRUCTURE")
            or any(a["action"] == "RECHARGE" for a in obs["affordances"])
            or not _personal(obs, "TRADE", peers[0])
        ):
            return
        x.update(side="buyer", phase="offering", peer=peers[0], expires=m["cycle"] + 3)
        m["exchange"] = x
        return _issue(
            m,
            obs,
            "propose",
            dict(
                phase="propose",
                counterparty_id=x["peer"],
                offered=ENERGY,
                requested=CARGO,
                expires_cycle=x["expires"],
            ),
            FEE,
        )
    if m["phase"] != "grid" or len(obs["trades"]) != 1:
        return
    g = m["grid"]
    peer = obs["trades"][0]["proposer_id"]
    trade = _exact(obs, peer, True)
    if (
        peer not in peers
        or not trade
        or g["scope"] != x["scope"]
        or "pending" in g
        or g.get("profile") != "reserve/1"
        or g["phase"] != "complete"
        or g.get("stop") != "reserve_observed"
        or funds != g["balance"]
        or not 76 <= funds["energy"] <= 80
        or funds["free"] < 3
        or compute < 2
        or not _equipment(obs, g)
        or _number(g["condition"]) <= 3
        or not _personal(obs, "TRADE_ACCEPT", trade)
    ):
        return
    selection = foundry.harvest(g, obs, "apply")
    if not selection:
        return
    x.update(
        side="seller",
        phase="gathering",
        peer=peer,
        trade_id=trade,
        tool=g["tool"],
        condition=g["condition"],
        spent=0,
        harvests=0,
    )
    m["exchange"] = x
    return _issue(m, obs, *selection)


def _verify(x, r, seq, cycle):
    p = x["pending"]
    actor = x["scope"][2]
    if r["request_id"] != p["id"] or r["provenance"]["player_id"] != actor:
        raise ValueError
    if r["ok"] is False and r["settled"] is False and r["events"] == []:
        del x["pending"]
        x.update(phase="deferred", stop="refused")
        return
    if p["op"] == "HARVEST":
        grid._verify(x, r, seq, cycle)
        x["phase"] = "loaded"
        return
    after, events = r["observation"], r["events"]
    if (
        r["ok"] is not True
        or r["settled"] is not True
        or after["player_id"] != actor
        or any(after.get(k, v) != v for k, v in zip(("world_id", "genesis_id"), x["scope"]))
        or after["location"]["room_id"] != x["room"]
        or after["in_world"] is not True
        or not p["cycle"] <= _number(after["cycle"]) <= cycle
        or not events
        or not p["sequence"] < _number(events[0]["sequence"])
        or not events[-1]["sequence"] == _number(after["sequence"]) <= seq
        or any(_number(e["sequence"]) != events[0]["sequence"] + i for i, e in enumerate(events))
    ):
        raise ValueError
    kinds = [e["event_type"] for e in events]
    payload = events[0]["payload"]
    before = p["before"]
    energy, compute, free = before["energy"], before["compute"], before["storage"]
    peer = x["peer"]
    trade = _id(payload["trade_id"])
    if p["op"] == "propose":
        if (
            kinds != ["TRADE_PROPOSED"]
            or trade != _exact(after, peer, False)
            or not _matches(
                payload,
                proposer_id=actor,
                counterparty_id=peer,
                offered=ENERGY,
                requested=CARGO,
                cost_paid=FEE,
                acting_for=None,
                office_id=None,
            )
        ):
            raise ValueError
        energy -= 1
        compute -= 1
        x.update(phase="open", trade_id=trade)
        if "trade_deliveries" in after:
            x["require_delivery"] = True
    elif p["op"] == "accept":
        if (
            trade != x["trade_id"]
            or kinds != ["TRADE_ACCEPTED", "RESOURCE_TRANSFER", "RESOURCE_TRANSFER"]
            or not _matches(payload, accepted_by=actor, acting_for=None)
            or not _matches(
                events[1]["payload"],
                trade_id=trade,
                leg="requested",
                from_id=actor,
                to_id=peer,
                resources=CARGO,
            )
            or not _matches(
                events[2]["payload"],
                trade_id=trade,
                leg="offered",
                from_id=peer,
                to_id=actor,
                resources=ENERGY,
            )
            or after["trades"]
            or not _equipment(after, x)
        ):
            raise ValueError
        energy += 1
        free += 3
        compute -= 1
        x["phase"] = "sold"
    elif p["op"] == "cancel":
        if (
            trade != x["trade_id"]
            or kinds != ["TRADE_CANCELLED"]
            or after["trades"]
            or not _matches(payload, by=actor, reason="CANCELLED")
        ):
            raise ValueError
        energy += 1
        x["phase"] = "cancelled"
    else:
        raise ValueError
    if not _lot(after, 0) or not _matches(after["budgets"], energy=energy, compute=compute, storage=free):
        raise ValueError
    x["receipts"].append(
        dict(
            op=p["op"],
            trade_id=trade,
            sequence=after["sequence"],
            cycle=after["cycle"],
            energy=energy,
            free=free,
            compute=compute,
        )
    )
    x.update(balance=balance(after), loaded=0)
    del x["pending"]


def _paid_delivery(x, obs):
    records = obs.get("trade_deliveries")
    if type(records) is not list or not 1 <= len(records) <= 8 or not all(type(r) is dict for r in records):
        return None
    row = _one(records, trade_id=x["trade_id"])
    if not row:
        return None
    seq, cycle = row.get("sequence"), row.get("cycle")
    proposal = x["receipts"][0]
    if (type(seq) is not int or type(cycle) is not int
            or not proposal["sequence"] + 3 <= seq <= obs["sequence"]
            or not proposal["cycle"] <= cycle <= obs["cycle"] or cycle >= x["expires"]
            or not _same(row, dict(trade_id=x["trade_id"], proposer_id=obs["player_id"],
                                   counterparty_id=x["peer"], offered=ENERGY,
                                   requested=CARGO, sequence=seq, cycle=cycle))):
        return None
    return deepcopy(row)


def _continue(m, data, seq, cycle):
    obs, x = data["observation"], m["exchange"]
    if (
        x["phase"] not in STAGES[x["side"]]
        or m["phase"] != ("grid" if x["side"] == "seller" else "steward")
        or x["peer"] == obs["player_id"]
        or not _id(x["peer"]).startswith("player.")
        or x["scope"] != m["scope"]
        or x["room"] != m["origin"]
        or x["sequence"] != m["sequence"]
        or x["cycle"] != m["cycle"]
        or len(x["receipts"]) > 5
    ):
        raise ValueError
    if "pending" in x:
        if data.get("outcome") is None:
            return _abstain("pending", m)
        if data.get("fuel_outcome") is not None:
            raise ValueError
        _verify(x, data["outcome"], seq, cycle)
    elif data.get("outcome") is not None:
        raise ValueError
    now = balance(obs)
    if x["phase"] == "open" and not obs["trades"]:
        # A delivery record complements the physical evidence. Once the
        # Worker advertised the channel, a missing field cannot downgrade it.
        required = x.get("require_delivery") or "trade_deliveries" in obs
        delivery = _paid_delivery(x, obs) if required else None
        expected = dict(x["balance"], free=x["balance"]["free"] - 3, cargo=3)
        if (
            (not required or delivery is not None)
            and seq >= x["receipts"][0]["sequence"] + 3
            and now == expected
            and _lot(obs, 3)
            and cycle <= x["expires"]
            and data.get("fuel_outcome") is None
        ):
            x.update(phase="fuel", balance=now, loaded=3, observed_delivery=seq)
            if delivery:
                x["delivery"] = delivery
        else:
            x.update(phase="deferred", stop="unverified_closure")
    # A seller who stood down still owns the paid lot. Reconcile every
    # subsequent fuel debit, including a final clipped energy grant.
    if x.get("stop") != "unverified_closure":
        if not idle_fuel(x, obs, data.get("fuel_outcome")) or not _lot(obs, now["cargo"]):
            raise ValueError
        if data.get("fuel_outcome") is not None:
            debit = data["fuel_outcome"]["events"][-1]
            x["receipts"].append(
                dict(op="WAIT_FUEL", sequence=debit["sequence"], gained=debit["payload"]["energy_gained"])
            )
        x.update(balance=now, loaded=now["cargo"])
    m.update(sequence=seq, cycle=cycle)
    x.update(sequence=seq, cycle=cycle)
    if x["phase"] == "open":
        if _exact(obs, x["peer"], False) != x["trade_id"]:
            return _abstain("exchange_terms_changed", m)
        if cycle >= x["expires"] - 1 and _personal(obs, "TRADE_CANCEL", x["trade_id"]):
            return _issue(m, obs, "cancel", dict(phase="cancel", trade_id=x["trade_id"]), {})
    elif x["phase"] == "loaded":
        if (
            cycle == x["started"]
            and now["cargo"] == 3
            and _equipment(obs, x)
            and _number(obs["budgets"]["compute"]) >= 1
            and x["peer"] in _members(obs)
            and _exact(obs, x["peer"], True) == x["trade_id"]
            and _personal(obs, "TRADE_ACCEPT", x["trade_id"])
        ):
            return _issue(m, obs, "accept", dict(phase="accept", trade_id=x["trade_id"]), FEE)
        x.update(phase="deferred", stop="offer_changed")
    elif x["phase"] == "fuel" and x["loaded"] == 0 and x["fuel_energy"] == 6:
        x["phase"] = "bought"
    return _abstain("exchange_" + x["phase"], m)


def _decide(data):
    obs = data["observation"]
    saved = data.get("memory") or {}
    if "exchange" not in saved and not (
        saved.get("phase") == "grid"
        and saved["grid"]["phase"] == "complete"
        and obs.get("trades")
        and not data.get("outcome")
        and not data.get("fuel_outcome")
    ):
        base = reserve.decide(data)
        if base["proposal"] or base["reason"] != "waiting_demand":
            return base
        return _begin(deepcopy(base["memory"]), obs) or base
    scope, seq, room = observation_key(data)
    cycle = _number(obs["cycle"])
    if (
        saved["scope"] != scope + ["resident"]
        or saved["version"] != 1
        or data["role"] != "resident"
        or obs["in_world"] is not True
        or room != saved["origin"]
        or obs["location"]["name"] != "Civic Exchange"
        or seq < _number(saved["sequence"])
        or cycle < _number(saved["cycle"])
        or seq == saved["sequence"]
        and cycle != saved["cycle"]
    ):
        return _abstain("scope_conflict", saved)
    m = deepcopy(saved)
    if "exchange" in m:
        return _continue(m, data, seq, cycle)
    m.update(sequence=seq, cycle=cycle)
    return _begin(m, obs) or _abstain("exchange_unavailable", m)


def decide(data):
    try:
        return _decide(data)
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
