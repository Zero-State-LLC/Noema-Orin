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
        low = [k for k in ("energy", "storage", "compute")
               if _number(resources.get(k)) is not None and resources[k] < 2]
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
    "bounded_provision": ("resource_recovery",), "stock_review": ("resource_recovery",),
    "serviceability": ("infrastructure_repair",), "maintenance_review": (),
    "grounded_record": ("evidence_review",), "record_revision": (),
    "grounded_notice": ("infrastructure_repair", "office_continuity"), "corroborate_report": (),
    "route_survey": ("route_observation",), "map_revision": (),
}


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
    care = _number(traits.get("care")) if isinstance(traits, dict) else None
    adjustment = round(10 * min(1.0, max(0.0, care))) if care is not None else 5
    priorities = [{"need": need, "priority": min(100, base + adjustment)}
                  for need, base in (("resource_recovery", 85), ("infrastructure_repair", 75),
                                     ("office_continuity", 65), ("evidence_review", 45),
                                     ("route_observation", 30)) if need in needs]
    actionable = [p for p in priorities if p["need"] != "route_observation"]
    summary = {"role": str(getattr(charter, "role", "unknown"))[:32],
               "active_objectives": objectives, "current_play": actionable[0]["need"].upper() if actionable else "OBSERVE",
               "blocked_reason": None if actionable else "NO_ACTIONABLE_OBSERVED_NEED",
               "needs": needs, "priorities": priorities,
               "evidence_status": "OBSERVED" if any(o["status"] == "OBSERVED" for o in objectives) else "NOT_COMPUTABLE"}
    summary["event_fingerprint"] = hashlib.sha256(json.dumps(summary, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:24]
    return summary


class StrategyEvaluator:
    """Compatibility facade. Agenda persistence stays exclusively with its owner."""

    def evaluate(self, role: str, canonical: dict, agenda: Any, traits: dict | None = None,
                 charter: Any = None) -> dict:
        if charter is None:
            from .charters import get_charter
            charter = get_charter(role)
        return evaluate_strategy(canonical, charter, traits)
