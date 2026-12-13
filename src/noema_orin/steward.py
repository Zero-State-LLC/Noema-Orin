"""Bounded service evidence. Only the private departure preference can change."""
from __future__ import annotations

from .construction_policy import HARVEST_COST, _id, _number

VERSION = 2
MAX_AGE = 24  # two abandonment intervals
TRAINED = 30
REPAIR = {"energy": 3, "compute": 2}


def _cost(value, expected):
    return value == expected and all(type(n) is int for n in value.values())


def _recent(m, record):
    try:
        return (0 < _number(record["sequence"]) <= m["sequence"]
                and 0 <= m["cycle"] - _number(record["cycle"]) <= MAX_AGE)
    except (KeyError, TypeError, ValueError):
        return False


def observe(m, packet, baseline):
    """Called only after normal action and idle fuel receipt validation."""
    context = [*m["scope"], m["origin"], m["annex"], m["node"]]
    prior = m.get("proficiency")
    skill = dict(version=VERSION, scope=context, level=0, threshold=baseline, reason="unproven")
    m["proficiency"] = skill
    if (isinstance(prior, dict) and prior.get("scope") == context
            and type(prior.get("version")) is int and prior["version"] == VERSION):
        for key in ("batch", "fuel"):
            if isinstance(prior.get(key), dict):
                skill[key] = dict(prior[key])
        past = prior.get("last_extension")
        keys = {"cycle", "sequence", "repair", "restoration", "burn", "energy"}
        if (isinstance(past, dict) and set(past) == keys
                and all(type(n) is int and 0 <= n < 2**53 for n in past.values())
                and _recent(m, past) and "fuel" in skill and _recent(m, skill["fuel"])):
            skill["last_extension"] = dict(past)

    result = packet.get("outcome")
    if result and result["ok"] is False:
        skill.clear()
        skill.update(version=VERSION, scope=context, level=0, threshold=baseline, reason="refused")
        return
    if result:
        pending = packet["memory"]["pending"]
        if pending["action"] == "HARVEST" and m["phase"] == "refuel":
            # A new attempt supersedes prior fuel evidence, including on failure.
            skill.pop("fuel", None)
            skill.pop("last_extension", None)
            if (m.get("charging") and pending["room"] == m["origin"] and pending["args"]["amount"] == 5
                    and m["balance"]["cargo"] == m["loaded"] == 5
                    and _cost(pending["cost"], HARVEST_COST)):
                skill["batch"] = dict(start=result["events"][-1]["sequence"], paid=pending["cost"],
                                      source=pending["args"]["entity_id"], burns=[], gain=0)
    batch = skill.get("batch")
    wait = packet.get("fuel_outcome")
    if batch and wait:
        sequence = wait["events"][-1]["sequence"]
        burns = [*batch["burns"], sequence]
        if (m["phase"] != "refuel" or m["balance"]["room"] != m["origin"]
                or len(burns) != 5 - m["loaded"] or not 1 <= len(burns) <= 5
                or wait["events"][-1]["payload"]["energy_gained"] != 2):
            del skill["batch"]
            return
        batch.update(burns=burns, gain=2*len(burns))
        if len(burns) == 5:
            # Reconciliation can occur after another resident advances world time.
            skill["fuel"] = dict(skill.pop("batch"), sequence=sequence, cycle=wait["observation"]["cycle"])


def _eligible(m, skill, repair, down, quote):
    fuel = skill.get("fuel")
    if not fuel:
        return "needs_refill"
    burns = fuel["burns"]
    if (not _recent(m, fuel) or not _cost(fuel["paid"], HARVEST_COST) or not _id(fuel["source"])
            or len(burns) != 5 or _number(fuel["gain"]) != 10 or burns[-1] != fuel["sequence"]
            or _number(fuel["start"]) >= burns[0] or [_number(n) for n in burns] != sorted(set(burns))):
        return "invalid_refill"
    if not m.get("history") or not m.get("restorations"):
        return "needs_service"
    fixed = m["history"][-1]
    restored = m["restorations"][-1]
    if (not _recent(m, fixed) or not _recent(m, restored)
            or fixed["site"] != m["annex"] or fixed["target"] != m["node"]
            or not _number(fixed["before"]) < _number(fixed["after"]) <= 100
            or not _cost(fixed["paid"], REPAIR) or not _cost(restored["paid"], quote)
            or restored["sequence"] != m["restoration"]["sequence"]
            or not fuel["sequence"] < restored["abandonment"]["sequence"]
            < restored["shortage"]["sequence"] < restored["sequence"]
            or not quote["storage"] <= _number(restored["shortage"]["stock"]) <= 8):
        return "needs_service"
    if (not down or not repair or repair[3] is not True or not _cost(repair[2], REPAIR)
            or m["balance"]["free"] < 5 or m["loaded"]):
        return "route_or_price"
    skill.update(repair=fixed["sequence"], restoration=restored["sequence"])
    return "verified"


def threshold(m, repair, down, quote, stabilizing):
    skill = m["proficiency"]
    try:
        skill["reason"] = _eligible(m, skill, repair, down, quote)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        skill["reason"] = "invalid_evidence"
    if skill["reason"] == "verified":
        energy = m["balance"]["energy"]
        if not stabilizing and TRAINED < energy <= skill["threshold"]:
            skill["last_extension"] = dict(cycle=m["cycle"], sequence=m["sequence"], energy=energy,
                                           repair=skill["repair"], restoration=skill["restoration"],
                                           burn=skill["fuel"]["sequence"])
        skill.update(level=1, threshold=TRAINED)
    else:
        skill.pop("last_extension", None)
    return skill["threshold"]
