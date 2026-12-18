"""Pure Controller-local institutional assessment and project proposals.

This module never constructs an ActionProposal, writes a store, predicts completion,
or grants permission. The caller supplies a fresh scoped canonical observation and
an already role-authorized menu. Every runnable step still needs adapter validation.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .engine_rules import STORAGE_CAPACITY
from .strategy import _number, _rows, observed_needs
from .scope import _observed

ROLES = ("founder", "quartermaster", "custodian", "archivist", "speaker", "surveyor")
MAX_PROJECTS = 6
MAX_ROWS = 128


def _id(value: Any) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= 128 and all(
        c.isalnum() or c in "._:-" for c in value) else None


def _collection(value: Any, identity: str) -> bool:
    return (isinstance(value, list) and len(value) <= MAX_ROWS
            and all(isinstance(row, dict) and _id(row.get(identity)) for row in value)
            and len({row[identity] for row in value}) == len(value))


def _hosted_open_contracts(c: dict, contracts: Any) -> bool:
    # Identity markers select semantics; they do not authenticate a mapping.
    # Only the caller's authenticated canonical observation supplies evidence.
    if (c.get("identity_schema") != "noema.observation-identity/1"
            or c.get("profile") != "hosted" or c.get("protocol") != "agent-protocol/v1"
            or c.get("open_contracts_observed") is not True
            or any(type(c.get(k)) is not int or c[k] < 0 for k in ("cycle", "sequence"))
            or not _collection(contracts, "contract_id")):
        return False
    try:
        _observed(c, "world_id", "world")
        _observed(c, "player_id", "self", "self_id")
        _observed(c, "genesis_id")
        _observed(c, "controller_id")
    except ValueError:
        return False
    loc = c.get("location")
    room = _id(loc.get("room_id")) if isinstance(loc, dict) else None
    if room is None:
        return False
    strings = {"contract_id", "room_id", "org_id", "kind", "reward_resource"}
    optional_strings = {"target_entity_id", "target_material", "target_item_archetype"}
    optional_numbers = {"target_condition", "target_count"}
    allowed = strings | optional_strings | optional_numbers | {"reward_amount", "expires_cycle"}
    return all(row.get("room_id") == room and row.keys() <= allowed
               and all(isinstance(row.get(k), str) for k in strings)
               and all(isinstance(row[k], str) for k in row.keys() & optional_strings)
               and all(_number(row.get(k)) is not None for k in {"reward_amount"} | (row.keys() & optional_numbers))
               and type(row.get("expires_cycle")) is int and row["expires_cycle"] >= 0
               for row in contracts)


def assess_institution(canonical: dict) -> dict:
    """Describe explicit offices/contracts/needs, not general institutional health.

    Missing, malformed, truncated and unrecognized status evidence stays UNKNOWN.
    Empty observed collections mean no observed need, not healthy institutions.
    """
    c = canonical if isinstance(canonical, dict) else {}
    organizations = c.get("organizations")
    offices_known = _collection(organizations, "org_id")
    offices = []
    for org in _rows(organizations):
        rows = org.get("offices")
        offices_known = offices_known and _collection(rows, "office_id")
        offices.extend(_rows(rows))
    offices_known = offices_known and all(o.get("status") in ("VACANT", "OCCUPIED", "RETIRED") for o in offices)
    contracts = c.get("open_contracts")
    if "identity_schema" in c:
        commitments_known = _hosted_open_contracts(c, contracts)
        open_ids = [row["contract_id"] for row in contracts] if commitments_known else []
    else:
        commitments_known = _collection(contracts, "contract_id") and all(
            row.get("status") == "OPEN" for row in contracts)
        open_ids = [_id(row.get("contract_id")) for row in _rows(contracts)
                    if _id(row.get("contract_id")) and row.get("status") == "OPEN"]
    needs = {key: [value for value in values if _id(value)]
             for key, values in observed_needs(c).items()}
    needs = {key: values for key, values in needs.items() if values}
    loc = c.get("location") if isinstance(c.get("location"), dict) else {}
    entities = loc.get("entities") if "entities" in loc else c.get("entities")
    resources = c.get("resources") if isinstance(c.get("resources"), dict) else {}
    needs_known = (_collection(entities, "entity_id") and isinstance(c.get("scars"), list)
                   and len(c["scars"]) <= MAX_ROWS and all(isinstance(s, dict) and _id(s.get("scar_id")) for s in c["scars"])
                   and all(_number(resources.get(k)) is not None and resources[k] >= 0
                           for k in ("energy", "compute", "storage"))
                   and all(not (e.get("entity_type") == "INFRASTRUCTURE" or e.get("infra_type"))
                           or _number(e.get("condition")) is not None for e in _rows(entities)))
    sequence = c.get("sequence") if type(c.get("sequence")) is int and c["sequence"] >= 0 else None
    complete = bool(offices_known and commitments_known and needs_known and sequence is not None)
    return {"offices": {"status": "OBSERVED" if offices_known else "UNKNOWN",
                        "vacant": sorted({_id(o.get("office_id")) for o in offices
                                          if _id(o.get("office_id")) and o.get("status") == "VACANT"})[:6]},
            "commitments": {"status": "OBSERVED" if commitments_known else "UNKNOWN",
                            "open": sorted(set(open_ids))[:6]},
            "needs": needs, "needs_status": "OBSERVED" if needs_known else "UNKNOWN",
            "mode": "OBSERVED_NEEDS" if needs else ("QUIET_MONITORING" if complete else "UNKNOWN"),
            "sequence": sequence,
            "evidence_status": "OBSERVED" if complete else "NOT_COMPUTABLE"}


def _stable_id(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()[:24]


def _project_identity(c: dict) -> tuple[tuple, bool]:
    """Normalize supplied scope strings, without authenticating observation evidence.

    Missing observed identity is retained only for blocked diagnostic projections.
    Present malformed or contradictory aliases are rejected, never preferred.
    Optional local namespace fields distinguish projections when supplied, but the
    runtime remains responsible for binding its explicit PersistenceScope inputs.
    """
    fields = (("self", "player_id"), ("world_id", "world"),
              ("genesis_id", "genesis_hash"), ("profile",),
              ("protocol", "protocol_version"), ("controller_id",))
    values = tuple(_observed(c, *keys) if any(key in c for key in keys) else None
                   for keys in fields)
    return values, all(value is not None for value in values[:3])


def _feasibility(c: dict, options: Any, verbs: tuple[str, ...], target: str) -> tuple[str | None, dict]:
    offers = [o for o in _rows(options) if o.get("action") in verbs and o.get("target_id") == target
              and isinstance(o.get("raw", {}), dict) and o.get("raw", {}).get("available") is not False]
    if not offers:
        return "NO_AUTHORIZED_OFFER", {}
    reasons = []
    for offer in offers:
        raw = offer.get("raw", {})
        costs = raw.get("requires")
        if not isinstance(costs, dict) or not costs or len(costs) > 8 or any(
                k not in ("energy", "compute", "attention", "storage") or _number(v) is None or v < 0
                for k, v in costs.items()):
            reasons.append("UNKNOWN_RESOURCE_REQUIREMENTS")
            continue
        resources = c.get("resources") if isinstance(c.get("resources"), dict) else {}
        # Free storage is NOT carried material and cannot be spent as cargo.
        if "storage" in costs or any(_number(resources.get(k)) is None for k in costs):
            reasons.append("UNKNOWN_RESOURCE_EVIDENCE")
            continue
        if any(resources[k] < v for k, v in costs.items()):
            reasons.append("INSUFFICIENT_RESOURCES")
            continue
        return None, dict(costs)
    return sorted(reasons)[0], {}


def ordinary_material_free_repair(options: Any, target: str) -> bool:
    """Recognize the current Worker quote for ordinary personal repair without cargo."""
    if not isinstance(options, list) or len(options) > MAX_ROWS:
        return False
    offers = [o for o in _rows(options) if o.get("target_id") == target
              and o.get("action") in ("REPAIR", "RESTORE", "REMEDIATE")]
    if len(offers) != 1 or offers[0].get("action") != "REPAIR" or offers[0].get("available") is False:
        return False
    raw = offers[0].get("raw")
    if not isinstance(raw, dict) or raw.get("available") is not True or any(
        raw.get(k) != value for k, value in (("action", "REPAIR"), ("verb", "COMMIT"),
                                            ("operation", "REPAIR"), ("target_id", target))
    ):
        return False
    if any(key in raw for key in ("acting_for", "office_id", "extent", "item_id", "emergency_scope_id")):
        return False
    costs = raw.get("requires")
    return (isinstance(costs, dict) and costs.keys() == {"energy", "compute"}
            and _number(costs["energy"]) == 3 and _number(costs["compute"]) == 2)


def propose_projects(canonical: dict, role: str, traits: dict | None = None, *, options: list | None = None) -> list[dict]:
    """Return up to six stable local intentions with existing goal-kind metadata.

    Options must be the caller's already-authorized current menu, not raw global
    affordances. Unknown budget requirements block feasibility. Project IDs omit observation
    sequence, costs and traits so refresh does not manufacture new projects.
    Office review has no agenda goal mapping, so remains an explicit blocked
    assessment-only project rather than pretending appointment authority exists.
    Missing world/genesis/Player identity allows blocked diagnostic projections
    only. Contradictory or malformed supplied identity returns no projects. Identity
    shape validation does not authenticate evidence or authorize persistence.
    """
    if role not in ROLES:
        return []
    c = canonical if isinstance(canonical, dict) else {}
    try:
        identity, identity_complete = _project_identity(c)
    except ValueError:
        return []
    assessment = assess_institution(c)
    needs = assessment["needs"]
    loc = c.get("location") if isinstance(c.get("location"), dict) else {}
    room = _id(loc.get("room_id"))
    candidates = []
    if role == "founder":
        orgs = sorted({o["org_id"] for o in _rows(c.get("organizations")) if _id(o.get("org_id"))
                       and o.get("my_role") in ("founder", "member", "officer")})
        if orgs:
            for target in needs.get("infrastructure_repair", []):
                # Existing matching open work prevents duplicate commissioning.
                duplicate = any(r.get("kind") == "REPAIR_TARGET" and r.get("org_id") == orgs[0]
                                and (r.get("target_entity_id") == target or not r.get("target_entity_id"))
                                for r in _rows(c.get("open_contracts")))
                if not duplicate:
                    candidates.append(("infrastructure_repair", target, "POST_CONTRACT", orgs[0], ("CONTRACT_POST",), "caution"))
        for office in needs.get("office_continuity", []):
            candidates.append(("office_continuity", office, None, office, (), "sociability"))
    elif role == "custodian":
        candidates.extend(("infrastructure_repair", t, "REPAIR_INFRA", t, ("REPAIR", "RESTORE", "REMEDIATE"), "caution")
                          for t in needs.get("infrastructure_repair", []))
    elif role == "quartermaster" and "capacity_relief" in needs:
        # A real current stall plus observed surplus stock, not a fabricated peer.
        from .shop_planner import ROLE_LOADOUTS
        inventory = _rows(c.get("inventory"))
        stock = [i for i in inventory if _id(i.get("item_id")) and not i.get("equipped_slot")
                 and _number(i.get("condition")) is not None and i["condition"] >= 50]
        spare_cells = [i for i in stock if i.get("archetype") == "power_cell"]
        spare_tools = [i for i in stock if _id(i.get("archetype"))
                       and i["archetype"] not in ("power_cell", "depleted_cell", *ROLE_LOADOUTS[role])]
        if len(spare_cells) > 1 or spare_tools:
            candidates.extend(("capacity_relief", e["entity_id"], "RESTOCK_STALL", e["entity_id"], ("TRADE",), "thrift")
                              for e in _rows(loc.get("entities")) if _id(e.get("entity_id"))
                              and e.get("infra_type") == "barter_stall" and _number(e.get("condition")) is not None
                              and e["condition"] >= 25)
    elif role == "archivist":
        candidates.extend(("evidence_review", s["scar_id"], "INSPECT_SCAR", s["scar_id"],
                           ("ATTEST", "RECONSTRUCT", "RECONSTRUCT_PUBLISH", "RECONSTRUCT_SUPERSEDE", "COMMEMORATE"), "curiosity")
                          for s in _rows(c.get("scars")) if _id(s.get("scar_id")))
    elif role == "speaker" and room:
        if any(n in needs for n in ("office_continuity", "infrastructure_repair", "evidence_review")):
            candidates.append(("grounded_notice", room, "HERALD_DIGEST", room, ("BOARD", "ORG_OFFICE_ACT", "SHOUT"), "sociability"))
    elif role == "surveyor" and room and isinstance(loc.get("exits"), list):
        candidates.append(("route_observation", room, "SURVEY_FRONTIER", room, ("INSPECT",), "curiosity"))
    traits = traits if isinstance(traits, dict) else {}
    projects = []
    for need, evidence_target, kind, target, verbs, trait in candidates:
        if not _id(evidence_target):
            continue
        project_id = _stable_id("institution-v1", role, need, evidence_target, target, *identity)
        blocked, requirements = _feasibility(c, options, verbs, target) if kind else ("NO_EXISTING_GOAL_MAPPING", {})
        if kind == "REPAIR_INFRA" and not blocked:
            resources = c.get("resources") if isinstance(c.get("resources"), dict) else {}
            free_storage = _number(resources.get("storage"))
            if (free_storage is None or
                    (free_storage >= STORAGE_CAPACITY and not ordinary_material_free_repair(options, target))):
                blocked = "INSUFFICIENT_MATERIAL_EVIDENCE"
        seq = assessment["sequence"]
        if seq is None:
            blocked = "MISSING_OBSERVATION_SEQUENCE"
        if not identity_complete and not blocked:
            blocked = "MISSING_PROJECT_IDENTITY"
        tie = _number(traits.get(trait))
        tie = min(1., max(0., tie)) if tie is not None else .5
        criterion = "accepted receipt plus subsequent canonical benefit on original target"
        metadata = {"project_id": project_id, "role": role, "need": need, "completion_criterion": criterion}
        milestones = {"assess": "observed", "work": "pending", "verify": "pending"}
        priority = round(.5 + .01 * tie, 4)
        goal = {"goal_kind": kind, "target_room": room, "target_id": target,
                "step_id": _stable_id(project_id, "work"), "created_seq": seq or 0, "expires_seq": (seq or 0) + 40,
                "status": "blocked" if blocked else "pending", "blocked_reason": blocked,
                "priority": priority, "depends_on": [], "resource_requirements": requirements,
                "project": metadata, "milestones": dict(milestones),
                "evidence": {"status": "OBSERVED", "source_sequence": seq}}
        projects.append({**metadata, "need_target_id": evidence_target, "stage": "work", "eligible_roles": [role],
                         "depends_on": [], "milestones": milestones, "priority": priority,
                         "blocked_reason": blocked, "feasibility": "BLOCKED" if blocked else "REVALIDATE_BEFORE_ACTION",
                         "goals": [goal] if kind else []})
    return sorted(projects, key=lambda p: (-p["priority"], p["project_id"]))[:MAX_PROJECTS]
