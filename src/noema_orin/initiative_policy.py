"""Elect one locally observed annex project without assigning jobs in the host."""
from __future__ import annotations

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
    link = annex._link(obs, "up")
    if (not link or obs["location"]["room_id"] != m["origin"] or link != m.get("annex", link)):
        _phase(m, "observing")
        return _abstain("waiting_access", m)
    if "annex" not in m:
        _remember(m, "access_observed", m["sequence"], annex=link)
    m["annex"] = link
    _phase(m, "workshop_ready")
    return _abstain("workshop_ready", m)


def _opportunity(m, obs, people):
    actor = obs["player_id"]
    entities = obs["location"]["entities"]
    if len({_id(e["entity_id"]) for e in entities}) != len(entities):
        return None
    offers = annex._builds(obs, "SURVEY_SITE")
    projects = [e for e in entities if annex._matches(e, entity_type="PROJECT", label="annex gantry")]
    target = _visible(obs)
    if target and len(projects) == 1 and not offers:
        winner = min(p for p in people if p != target["owner"])
        m["evidence"] = dict(sequence=m["sequence"], present=len(people), project=target["project"],
                             owner=target["owner"], selected=winner)
        if actor == winner:
            return "builder"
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
        elif decision["proposal"]:
            # Recheck after the harvest receipt. Never dispatch a second
            # contribution if a lower-ranked candidate is present again.
            target = _visible(obs)
            if (not target or target["owner"] != m["evidence"]["owner"]
                    or target["project"] != m["evidence"]["project"]
                    or min(p for p in people if p != target["owner"]) != obs["player_id"]):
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
