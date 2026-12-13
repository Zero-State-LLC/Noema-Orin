"""Evidence for the keeper's idle fuel burns and repeated abandonment windows."""
from .construction_policy import _id, _number


def balance(obs):
    return dict(energy=_number(obs["budgets"]["energy"]), free=_number(obs["budgets"]["storage"]),
                cargo=sum(_number(lot["amount"]) for lot in obs["material_lots"]),
                room=_id(obs["location"]["room_id"]))


def idle_fuel(m, obs, receipt):
    """The scheduler owns WAIT. Only reconcile a settled debit, never inferred timing."""
    now = balance(obs)
    before = m.get("balance")
    if receipt is None:
        return now["cargo"] == m["loaded"] and (before is None or before == now)
    if not before or not before["cargo"] or before["cargo"] != m["loaded"]:
        return False
    actor = m["scope"][2]
    after = receipt["observation"]
    if (receipt["ok"] is not True or receipt["settled"] is not True
            or _id(receipt["request_id"]) == m.get("last_fuel_id")
            or receipt["provenance"]["player_id"] != actor or after["player_id"] != actor
            or not m["cycle"] <= _number(after["cycle"]) <= obs["cycle"]):
        return False
    events = receipt["events"]
    if len(events) < 2 or events[0]["event_type"] != "WAIT" or events[-1]["event_type"] != "BUDGET_CONSUMED":
        return False
    wait, debit = events[0], events[-1]
    if len(events) > 2:
        if (wait["payload"].get("cycle_committed") is not True
                or _number(wait["payload"]["world_cycle"]) != after["cycle"]):
            return False
        for event in events[1:-1]:
            payload = event["payload"]
            # Quorum may produce stock, wear or another player's spoilage. Any
            # second personal change would make the observed debit ambiguous.
            if (event["event_type"] == "WAIT" or payload.get("reason") == "WAIT_FUEL"
                    or any(payload.get(k) == actor for k in ("player_id", "actor_id", "from_id", "to_id"))
                    or (event["event_type"] == "BUDGET_CONSUMED" and not payload.get("player_id"))):
                return False
    if any(_number(e["sequence"]) != wait["sequence"] + i for i, e in enumerate(events)):
        return False
    change = debit["payload"]
    gained = min(2, 80 - before["energy"])
    expected = dict(before, cargo=before["cargo"]-1, free=before["free"]+1,
                    energy=before["energy"]+gained)
    if (not m["sequence"] <= _number(wait["sequence"]) < _number(debit["sequence"])
            <= _number(after["sequence"]) <= obs["sequence"]
            or wait["payload"]["player_id"] != actor or _number(wait["payload"]["cycles"]) != 1
            or change["player_id"] != actor or change["reason"] != "WAIT_FUEL"
            or change.get("acting_for") or change.get("office_id")
            or set(change["cost_paid"]) != {"storage"} or _number(change["cost_paid"]["storage"]) != 1
            or gained <= 0 or _number(change["energy_gained"]) != gained
            or balance(after) != expected or now != expected):
        return False
    m.update(loaded=now["cargo"], last_fuel_id=receipt["request_id"],
             fuel_units=_number(m.get("fuel_units", 0))+1, fuel_energy=_number(m.get("fuel_energy", 0))+gained)
    return True


def fresh_need(m):
    offer, need = m.get("abandonment"), m.get("shortage")
    if not offer or not need:
        return False
    return (_number(m.get("restoration", {}).get("sequence", 0)) < _number(offer["sequence"])
            < _number(need["sequence"]) < m["sequence"]
            and _number(offer["cycle"]) <= _number(need["cycle"]) <= m["cycle"]
            and m["restore_quote"]["storage"] <= _number(need["stock"]) <= 8)
