"""Bounded local project installation and pure current-menu proposal admission.

This module neither constructs nor executes actions. Projections are intentions,
not completion evidence, and cannot replace existing goals or receipt archives.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .agenda import AgendaManager, AgendaStep, GOAL_COMPLETION_VERBS, MAX_AGENDA_STEPS
from .engine_rules import STORAGE_CAPACITY
from .institutional import ordinary_material_free_repair
from .strategy import _number

PROJECT_KINDS = frozenset({"REPAIR_INFRA", "POST_CONTRACT", "RESTOCK_STALL",
                           "INSPECT_SCAR", "HERALD_DIGEST", "SURVEY_FRONTIER"})
_PREFIX = "manual:projection:"


def _key(step: AgendaStep) -> tuple:
    return step.goal_kind, step.target_room, step.target_id


def install_projects(manager: AgendaManager, projects: list, current_seq: int) -> None:
    """Merge at most six projections into free slots, enriching equivalent goals.

    Existing IDs, original TTLs, attempts, dependency edges, progress and history
    win over regenerated projection fields. Fresh feasibility may suspend/resume
    projection-owned work, but never resurrect terminal failure or completion.
    No unfinished goal or dependency-history record is evicted for a project.
    """
    if type(current_seq) is not int or not isinstance(projects, list):
        return
    if manager._binding_required and not manager._binding_verified:
        return
    observed: set[str] = set()
    for project in projects[:6]:
        if not isinstance(project, dict) or not isinstance(project.get("project_id"), str):
            continue
        project_id = project["project_id"]
        goals = project.get("goals")
        if not project_id or len(project_id) > 128 or not isinstance(goals, list):
            continue
        for raw in goals[:MAX_AGENDA_STEPS]:
            if not isinstance(raw, dict) or raw.get("goal_kind") not in PROJECT_KINDS:
                continue  # Office review deliberately has no executable mapping.
            candidate = AgendaStep.from_dict(raw)
            if candidate is None or candidate.project.get("project_id") != project_id:
                continue
            if not candidate.target_id or not candidate.step_id or candidate.created_seq > current_seq:
                continue
            if candidate.blocked_reason == "invalid_plan":
                continue
            existing = next((s for s in manager.steps if s.step_id == candidate.step_id), None)
            if existing is not None and _key(existing) != _key(candidate):
                continue  # Stable IDs cannot be rebound to another target.
            if existing is None:
                existing = next((s for s in manager.steps if _key(s) == _key(candidate)
                                 and (not s.project or s.project.get("project_id") == project_id)), None)
            if existing is None:
                # Never revive an archived original under the same project identity.
                if any(s.step_id == candidate.step_id or s.project.get("project_id") == project_id
                       for s in manager.receipt_steps):
                    continue
                if len(manager.steps) >= MAX_AGENDA_STEPS or candidate.expires_seq <= current_seq:
                    continue
                existing = candidate
                # Projection infeasibility is reversible, unlike receipt/TTL failure.
                existing.status, existing.blocked_reason = "pending", None
                manager.steps.append(existing)
            elif existing.project and existing.project.get("project_id") != project_id:
                continue
            observed.add(existing.step_id)
            if existing.status in ("done", "blocked"):
                continue
            existing.project = dict(candidate.project)
            dependencies = list(dict.fromkeys(existing.depends_on + candidate.depends_on))
            resources = {**existing.resource_requirements, **candidate.resource_requirements}
            milestones = {**candidate.milestones, **existing.milestones}
            if len(dependencies) > 4 or len(resources) > 8 or len(milestones) > 8:
                existing.status, existing.blocked_reason = "suspended", _PREFIX + "plan_capacity"
                continue
            existing.depends_on = dependencies
            existing.milestones = milestones
            # New current observed costs may change, but don't erase any stronger
            # original requirement or dependency edge during reprojection.
            existing.resource_requirements = {
                key: max(existing.resource_requirements.get(key, 0), value)
                for key, value in resources.items()
            }
            reason = project.get("blocked_reason") or raw.get("blocked_reason")
            manual = existing.blocked_reason or ""
            if manual.startswith("manual:") and not manual.startswith(_PREFIX):
                continue  # Operator suspension is not projection-owned.
            if reason:
                existing.status, existing.blocked_reason = "suspended", _PREFIX + str(reason)[:120]
            elif manual.startswith(_PREFIX):
                existing.status, existing.blocked_reason = "resumable", None
    for step in manager.steps:
        if step.project and step.step_id not in observed and step.status not in ("done", "blocked"):
            reason = step.blocked_reason or ""
            if not reason.startswith("manual:") or reason.startswith(_PREFIX):
                step.status, step.blocked_reason = "suspended", _PREFIX + "not_currently_observed"


def project_goal(manager: AgendaManager, current_seq: int,
                 observed_budgets: dict | None) -> AgendaStep | None:
    """Return the agenda's one eligible goal, including retained legacy work.

    Do not bypass higher-ranked legacy work or run a second parallel scheduler.
    Caller must revalidate its concrete proposal against the current authorized
    menu, then submit through the existing action and receipt boundary.
    """
    return manager.active_step(current_seq, observed_budgets=observed_budgets)


def _value(obj: Any, name: str) -> Any:
    return obj.get(name) if isinstance(obj, Mapping) else getattr(obj, name, None)


def proposal_matches_goal(step: AgendaStep, proposal: Any, options: list, *,
                          observed_budgets: Mapping | None = None) -> bool:
    """Check action family and exact target against an already-authorized menu.

    A targetless offer is never a wildcard for a target-bound goal. This guard
    does not validate arbitrary action arguments or confer authority on a menu.
    The caller remains responsible for current room and full action validation.
    Phase II dispatch supplies observed_budgets for its material-free repair check.
    Omitting it preserves the action-family matcher used by older callers.
    """
    if not isinstance(step, AgendaStep) or step.goal_kind not in GOAL_COMPLETION_VERBS:
        return False
    if step.status not in ("pending", "active", "resumable"):
        return False
    action, target = _value(proposal, "action"), _value(proposal, "target_id")
    if not isinstance(action, str) or action not in GOAL_COMPLETION_VERBS.get(step.goal_kind, ()) or target != step.target_id:
        return False
    if not isinstance(options, list):
        return False
    if step.goal_kind == "REPAIR_INFRA" and observed_budgets is not None:
        free_storage = _number(observed_budgets.get("storage"))
        if free_storage is None:
            return False
        if free_storage >= STORAGE_CAPACITY:
            energy = _number(observed_budgets.get("energy"))
            compute = _number(observed_budgets.get("compute"))
            args = _value(proposal, "arguments")
            # The client can carry the public primary-affordance label in args.
            ordinary_args = args in ({"operation": "REPAIR"}, {"operation": "REPAIR", "kind": "primary"})
            return (action == "REPAIR" and ordinary_args
                    and energy is not None and energy >= 3 and compute is not None and compute >= 2
                    and ordinary_material_free_repair(options, target))
    return any(isinstance(option, dict) and option.get("action") == action
               and option.get("target_id") == target and option.get("available") is not False
               and (not isinstance(option.get("raw"), dict) or option["raw"].get("available") is not False)
               for option in options)
