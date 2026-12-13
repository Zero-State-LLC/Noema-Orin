"""Elect one locally observed annex project without assigning jobs in the host."""
from __future__ import annotations

import hashlib
import json

from . import annex_policy as annex
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .relief_policy import _player_id, _visible

PLANS = {
    "observing": ("find useful work", ["inspect stock", "check visible projects"]),
    "architect": ("open an annex project", ["survey", "gather five units", "extend", "await commissioning"]),
    "builder": ("commission the workshop", ["gather one unit", "contribute", "verify access"]),
    "steward": ("operate the commissioned annex", ["supply workshop", "build producer", "maintain service"]),
    "workshop_ready": ("evaluate workshop work", ["check available recipes"]),
    "rejected": ("stop rejected attempt", []),
}
BLOCKED = {"invalid_input", "scope_conflict", "invalid_receipt", "unmatched_result", "pending", "sdk_mismatch"}
HISTORY = 16
RELAY_DELAY = 2


def _members(obs):
    if type(obs["players_here"]) is not list:
        raise ValueError
    ids = [_player_id(obs["player_id"]), *(_player_id(row["player_id"]) for row in obs["players_here"])]
    if len(set(ids)) != len(ids):
        raise ValueError
    return sorted(ids)


def _phase(m, phase, active=None):
    goal, plan = PLANS[phase]
    m.update(phase=phase, active=active, goal=goal, plan=list(plan))


def _remember(m, status, sequence, **details):
    entry = dict(status=status, sequence=sequence, goal=m["goal"], **details)
    m["history"] = [*m["history"], entry][-HISTORY:]


def _workshop(m, obs):
    m.pop("relay", None)
    link = annex._link(obs, "up")
    if (not link or obs["location"]["room_id"] != m["origin"] or link != m.get("annex", link)):
        _phase(m, "observing")
        return _abstain("waiting_access", m)
    if "annex" not in m:
        _remember(m, "access_observed", m["sequence"], annex=link)
    m["annex"] = link
    _phase(m, "workshop_ready")
    return _abstain("workshop_ready", m)


def _elect(m, obs, people, target, previous):
    candidates = [p for p in people if p != target["owner"]]
    winner = candidates[0]
    if len(candidates) >= 2:
        primary, backup = candidates[:2]
        cycle = m["cycle"]
        # Bind the entire sorted local roster without retaining a growing list
        # of bystanders. Legacy pair-only evidence cannot attest later ranks.
        roster = hashlib.sha256(json.dumps(people, separators=(",", ":")).encode()).hexdigest()
        group = dict(target=target, primary=primary, backup=backup, roster=roster)
        first = earliest = cycle
        if previous is not None and annex._matches(previous, **group):
            start, last = _number(previous["first_seen"]), _number(previous["last_seen"])
            earliest = _number(previous.get("earliest", start))
            if not earliest <= start <= last <= cycle:
                raise ValueError
            if cycle <= last + 1:
                first = start
        m["relay"] = dict(group, earliest=earliest, first_seen=first, last_seen=cycle)
        # Repeated observations in one cycle cannot exhaust a window. A gap
        # resets continuous evidence, but cannot re-entitle an earlier worker
        # while a continuously observing peer may be taking over.
        rank = min((cycle-first)//RELAY_DELAY, len(candidates)-1)
        possible = min((cycle-earliest)//RELAY_DELAY, len(candidates)-1)
        winner = candidates[rank] if rank == possible else None
    return dict(sequence=m["sequence"], present=len(people), selected=winner, **target)


def _opportunity(m, obs, people, *, builder_only=False):
    actor = obs["player_id"]
    previous = m.pop("relay", None)
    if (obs["location"]["room_id"] != m["origin"]
            or any(edge["direction"] == "up" for edge in obs["location"]["exits"])):
        return None
    entities = obs["location"]["entities"]
    if len({_id(e["entity_id"]) for e in entities}) != len(entities):
        return None
    offers = annex._builds(obs, "SURVEY_SITE")
    projects = [e for e in entities if annex._matches(e, entity_type="PROJECT", label="annex gantry")]
    target = _visible(obs)
    if target and len(projects) == 1 and not offers:
        evidence = _elect(m, obs, people, target, previous)
        if builder_only:
            # Legacy v1 selections recorded only owner and project. Bind the
            # first observed condition without inventing past observations.
            prior = dict(m["evidence"])
            prior.setdefault("condition", target["condition"])
            if not annex._matches(prior, **target):
                return None
        m["evidence"] = evidence
        return "builder" if actor == evidence["selected"] else None
    if builder_only:
        return None
    if projects or len(offers) != 1:
        return None
    site = annex._one(offers, direction="up", target_label="Workshop Annex", available=True)
    _, stock = annex._local_stock(obs)
    demand = 5 * len(people)
    m["evidence"] = dict(sequence=m["sequence"], present=len(people), stock=stock, demand=demand)
    # Five for the frame, one to commission and three for a functional node.
    if site and len(people) >= 3 and 9 <= stock < demand:
        m["evidence"].update(selected=people[0], site=_id(site["target_id"]))
        if actor == people[0]:
            return "architect"
    return None


def _run(data, m):
    return annex.decide(dict(data, role=m["phase"], memory=m["active"]))


def _decide(data):
    scope, seq, room = observation_key(data)
    obs = data["observation"]
    if data["role"] != "resident" or obs["in_world"] is not True:
        return _abstain("ineligible", data.get("memory"))
    scope.append("resident")
    cycle = _number(obs["cycle"])
    old = data.get("memory")
    if old is None:
        old = dict(version=1, scope=scope, sequence=seq, cycle=cycle, origin=room, evidence={}, history=[])
        _phase(old, "observing")
    if (old["scope"] != scope or _number(old["version"]) != 1 or _number(old["sequence"]) > seq
            or _number(old["cycle"]) > cycle or (seq == old["sequence"] and cycle != old["cycle"])
            or old["phase"] not in PLANS or type(old["history"]) is not list or len(old["history"]) > HISTORY):
        return _abstain("scope_conflict", old)
    m = dict(old, sequence=seq, cycle=cycle)
    people = _members(obs)
    role = m["phase"]
    current = m["active"]
    if current is None:
        if data.get("outcome") is not None or data.get("fuel_outcome") is not None:
            return _abstain("unmatched_result", old)
        if role == "rejected":
            return _abstain("rejected", m)
        if role not in ("observing", "workshop_ready"):
            raise ValueError
        if ("annex" in m or room != m["origin"] or
                any(edge["direction"] == "up" for edge in obs["location"]["exits"])):
            return _workshop(m, obs)
        role = _opportunity(m, obs, people)
        if not role:
            return _abstain("observing", m)
        _phase(m, role)
    elif (role not in ("architect", "builder", "steward") or current["origin"] != m["origin"]
          or current["scope"] != scope[:3] + [role]):
        return _abstain("scope_conflict", old)
    elif role == "steward" and (not m["history"] or m["history"][-1]["status"] != "commissioned"
                                or m["history"][-1]["annex"] != m["annex"]
                                or current["annex"] != m["annex"]):
        return _abstain("scope_conflict", old)

    decision = _run(data, m)
    if decision["reason"] in BLOCKED:
        return _abstain(decision["reason"], old)
    active = decision["memory"]
    if current is None:
        if not decision["proposal"]:
            _phase(m, "observing")
            return _abstain("observing", m)
        _remember(m, "selected", seq, evidence=m["evidence"])
    m["active"] = active
    if active["phase"] == "rejected":
        _remember(m, "rejected", seq, action=current["pending"]["action"])
        _phase(m, "rejected")
        return _abstain("rejected", m)
    if role == "architect" and active["phase"] == "extended":
        if current["phase"] != "extended":
            _remember(m, "extended", data["outcome"]["events"][-1]["sequence"], project=active["project"])
        if annex._link(obs, "up") and room == m["origin"]:
            return _workshop(m, obs)
    if role == "builder":
        if active["phase"] == "commissioned":
            m.pop("relay", None)
            destination = active["annex"]
            _remember(m, "commissioned", data["outcome"]["events"][-1]["sequence"],
                      project=active["project"], annex=destination)
            m["annex"] = destination
            # Keep the actor and site binding. The consumed builder lot and
            # paid contribution receipt never feed the new plan as inventory.
            _phase(m, "steward", dict(version=1, scope=scope[:3] + ["steward"], origin=m["origin"],
                                      annex=destination, sequence=seq, cycle=cycle, phase="observe", loaded=0))
            decision = _run(dict(data, outcome=None), m)
            if decision["reason"] in BLOCKED:
                return _abstain(decision["reason"], old)
            m["active"] = decision["memory"]
        elif current is not None:
            # The harvest receipt proves cargo only. Keep it even when this
            # actor is no longer eligible to spend it on the original gantry.
            eligible = _opportunity(m, obs, people, builder_only=True)
            if decision["proposal"] and not eligible:
                del active["pending"]
                return _abstain("waiting_project", m)
    return dict(decision, memory=m)


def decide(data):
    try:
        return _decide(data)
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
