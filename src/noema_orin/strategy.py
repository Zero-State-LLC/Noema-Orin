"""Deterministic, bounded strategic telemetry, never world authority or a second store.

Callers may persist this JSON summary in agenda.extra. No model, clock, filesystem,
completion inference, or sequence-dependent churn is involved in evaluation.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any


def _rows(value: Any) -> list[dict]:
    return [v for v in value[:128] if isinstance(v, dict)] if isinstance(value, list) else []


def _number(value: Any) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def observed_needs(canonical: dict) -> dict[str, list[str]]:
    """Extract bounded needs only from explicit canonical state, not absence."""
    needs: dict[str, list[str]] = {}
    resources = canonical.get("resources") or {}
    if isinstance(resources, dict):
        low = [k for k in ("energy", "compute")
               if _number(resources.get(k)) is not None and resources[k] < 2]
        # Engine storage is free hold capacity (STORAGE_CAPACITY, 16, means empty), not cargo (engine_rules).
        storage = _number(resources.get("storage"))
        if storage is not None and storage >= 14:
            low.append("storage")
        if storage is not None and storage <= 1:
            needs["capacity_relief"] = ["storage"]
        if low:
            needs["resource_recovery"] = low
    loc = canonical.get("location") or {}
    entities = _rows(loc.get("entities") if isinstance(loc, dict) else None) or _rows(canonical.get("entities"))
    damaged = sorted({str(e["entity_id"])[:128] for e in entities
                      if e.get("entity_id") and not e.get("in_progress")
                      and (e.get("entity_type") == "INFRASTRUCTURE" or e.get("infra_type"))
                      and _number(e.get("condition")) is not None and e["condition"] < 80})
    if damaged:
        needs["infrastructure_repair"] = damaged[:6]
    vacant = sorted({str(o["office_id"])[:128]
                     for org in _rows(canonical.get("organizations"))
                     if org.get("my_role") in ("founder", "member", "officer")
                     for o in _rows(org.get("offices"))
                     if o.get("office_id") and str(o.get("status") or "").upper() == "VACANT"})
    if vacant:
        needs["office_continuity"] = vacant[:6]
    if _rows(canonical.get("scars")):
        needs["evidence_review"] = ["observed_scars"]
    return needs


_OBJECTIVE_NEEDS = {
    "civic_commitment": ("infrastructure_repair", "resource_recovery"),
    "civic_continuity": ("office_continuity",),
    "bounded_provision": ("resource_recovery", "capacity_relief"), "stock_review": ("resource_recovery", "capacity_relief"),
    "serviceability": ("infrastructure_repair",), "maintenance_review": (),
    "grounded_record": ("evidence_review",), "record_revision": (),
    "grounded_notice": ("infrastructure_repair", "office_continuity"), "corroborate_report": (),
    "route_survey": ("route_observation",), "map_revision": (),
}

# The observed needs each agenda goal kind serves. apply_strategy and the T-7 goal catalog both read it.
GOAL_NEEDS = {"REPAIR_INFRA": ("infrastructure_repair",),
              "CRAFT_FOR_FLEET": ("capacity_relief",),
              "RESTOCK_STALL": ("capacity_relief", "resource_recovery"),
              "SUPPLY_PEER": ("capacity_relief",),
              "POST_CONTRACT": ("infrastructure_repair", "evidence_review"),
              "INSPECT_SCAR": ("evidence_review",),
              "HERALD_DIGEST": ("office_continuity", "evidence_review", "infrastructure_repair"),
              "SURVEY_FRONTIER": ("route_observation",)}


def evaluate_strategy(canonical: dict, charter: Any, traits: dict | None = None) -> dict:
    """Evaluate enduring objectives conservatively, without proposing new verbs.

    OBSERVED means a candidate need, never achieved mission or accepted action.
    Objectives requiring prior records remain NOT_COMPUTABLE without that evidence.
    Trait influence is limited to ten priority points and cannot create a need.
    """
    canonical = canonical if isinstance(canonical, dict) else {}
    needs = observed_needs(canonical)
    loc = canonical.get("location")
    if isinstance(loc, dict) and loc.get("room_id") and isinstance(loc.get("exits"), list):
        needs["route_observation"] = ["current_room_and_exits"]
    objectives = []
    for objective in getattr(charter, "objectives", ())[:6]:
        key = str(objective.key)[:64]
        observed = any(n in needs for n in _OBJECTIVE_NEEDS.get(key, ()))
        objectives.append({"key": key, "status": "OBSERVED" if observed else "NOT_COMPUTABLE",
                           "blocked_reason": None if observed else "INSUFFICIENT_CANONICAL_EVIDENCE"})
    role = str(getattr(charter, "role", "unknown"))[:32]
    role_focus = {"founder": {"office_continuity": 85, "infrastructure_repair": 80},
                  "quartermaster": {"resource_recovery": 90, "capacity_relief": 85},
                  "custodian": {"infrastructure_repair": 90},
                  "archivist": {"evidence_review": 90},
                  "speaker": {"office_continuity": 80, "evidence_review": 75},
                  "surveyor": {"route_observation": 90}}.get(role, {})
    trait_for = {"resource_recovery": "thrift", "capacity_relief": "thrift",
                 "infrastructure_repair": "caution", "office_continuity": "sociability",
                 "evidence_review": "curiosity", "route_observation": "curiosity"}
    traits = traits if isinstance(traits, dict) else {}
    priorities = []
    for need in needs:
        value = _number(traits.get(trait_for.get(need, "caution")))
        adjustment = round(10 * min(1.0, max(0.0, value))) if value is not None else 5
        base = role_focus.get(need, 85 if need == "resource_recovery" else 40)
        priorities.append({"need": need, "priority": min(100, base + adjustment)})
    priorities.sort(key=lambda p: (-p["priority"], p["need"]))
    actionable = [p for p in priorities if p["need"] != "route_observation" or role == "surveyor"]
    summary = {"role": role,
               "active_objectives": objectives, "current_play": actionable[0]["need"].upper() if actionable else "OBSERVE",
               "blocked_reason": None if actionable else "NO_ACTIONABLE_OBSERVED_NEED",
               "needs": needs, "priorities": priorities,
               "evidence_status": "OBSERVED" if any(o["status"] == "OBSERVED" for o in objectives) else "NOT_COMPUTABLE"}
    summary["event_fingerprint"] = hashlib.sha256(json.dumps(summary, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:24]
    return summary


def apply_strategy(manager: Any, summary: dict, canonical: dict) -> list:
    """Apply bounded priorities to existing agenda objects, never reset goals.

    No second store or invented world verb is introduced. Generic founder
    commissioning is removed when current evidence cannot justify it. Terminal
    history, IDs, original TTLs, attempts and completion evidence are preserved.
    Repeated application is idempotent, including after an agenda reload.
    """
    observed = observed_needs(canonical)
    priorities = {p["need"]: p["priority"] / 100 for p in summary.get("priorities", [])
                  if isinstance(p, dict) and p.get("need") in observed
                  and _number(p.get("priority")) is not None and 0 <= p["priority"] <= 100}
    goal_needs = GOAL_NEEDS
    steps = []
    for step in manager.steps:
        if step.status not in ("pending", "active"):
            steps.append(step)
            continue
        if step.goal_kind == "POST_CONTRACT" and not any(n in observed for n in goal_needs["POST_CONTRACT"]):
            continue
        related = goal_needs.get(step.goal_kind, ())
        # Route observations are evaluated directly from location and exits.
        if step.goal_kind == "SURVEY_FRONTIER" and "route_observation" in summary.get("needs", {}):
            step.priority = next((p["priority"] / 100 for p in summary["priorities"]
                                  if p["need"] == "route_observation"), .3)
        elif related:
            step.priority = max((priorities[n] for n in related if n in priorities), default=.2)
        steps.append(step)
    # Stable sort leaves equal-priority goals and terminal history deterministic.
    manager.steps = sorted(steps, key=lambda step: (step.status not in ("pending", "active"), -step.priority))
    return list(manager.steps)


class StrategyEvaluator:
    """Compatibility facade. Agenda persistence stays exclusively with its owner."""

    def evaluate(self, role: str, canonical: dict, agenda: Any, traits: dict | None = None,
                 charter: Any = None) -> dict:
        if charter is None:
            from .charters import get_charter
            charter = get_charter(role)
        return evaluate_strategy(canonical, charter, traits)


def institutional_projection(canonical: dict, role: str, traits: dict | None = None,
                             *, options: list | None = None) -> dict:
    """Opt-in Phase II pure projection. Persistence/activation belongs to caller.

    Unlike legacy strategic telemetry this includes sequence provenance. The
    options argument must already be filtered by current role authorization.
    Project identity is stable across refresh, but feasibility must be rechecked.
    """
    from .institutional import assess_institution, propose_projects
    return {"assessment": assess_institution(canonical),
            "projects": propose_projects(canonical, role, traits, options=options)}
