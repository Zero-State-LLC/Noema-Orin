"""Medium-loop agenda planner (T9/#163): 3-5 typed sub-goals surviving 30-min session restarts.

Synthesizes concrete sub-goals from controller-local `shared/map.db` (shared_work,
observed_listings, observed_equipment, scarred_rooms, cohort_claims) weighted by
`persona_traits`. Never enters wire payloads (`Noema-Specs ADR-0002`).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Callable

from .rsi import load_agenda, save_agenda
from .outcome_memory import MAX_PENDING, observation_identity_conflicts

AGENDA_REFRESH_TURNS = 10
MAX_AGENDA_STEPS = 5
# One bounded journal session can reference at most this many distinct goals.
MAX_RECEIPT_STEPS = MAX_PENDING
STEP_TTL_SEQS = 40

GOAL_COMPLETION_VERBS: dict[str, set[str]] = {
    "REPAIR_INFRA": {"REPAIR", "RESTORE", "REMEDIATE", "CONTRACT_FULFILL"},
    "CRAFT_FOR_FLEET": {"CRAFT", "CONTRACT_FULFILL"},
    "RESTOCK_STALL": {"TRADE", "CONSTRUCT"},
    "SUPPLY_PEER": {"SUPPLY"},
    "POST_CONTRACT": {"CONTRACT_POST"},
    "INSPECT_SCAR": {"RECONSTRUCT", "RECONSTRUCT_PUBLISH", "RECONSTRUCT_SUPERSEDE", "ATTEST", "COMMEMORATE"},
    "HERALD_DIGEST": {"ORG_OFFICE_ACT", "BOARD", "SHOUT"},
    "SURVEY_FRONTIER": {"INSPECT"},
}
# T-7: the goal kinds refresh() can create for each role. The GoalPlanner's catalog is derived from these and the
# charter objectives; a test keeps this table equal to what refresh() emits.
ROLE_GOAL_KINDS: dict[str, tuple[str, ...]] = {
    "custodian": ("REPAIR_INFRA", "CRAFT_FOR_FLEET"),
    "quartermaster": ("RESTOCK_STALL", "SUPPLY_PEER"),
    "founder": ("POST_CONTRACT",),
    "archivist": ("INSPECT_SCAR",),
    "speaker": ("HERALD_DIGEST",),
    "surveyor": ("SURVEY_FRONTIER",),
}


def _number(value: object) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def _mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(canonical: dict, key: str, identity: str) -> dict[str, dict] | None:
    rows = canonical.get(key)
    if not isinstance(rows, list):
        return None  # An absent collection in a stub observation is not an empty baseline.
    if any(not isinstance(row, dict) or not row.get(identity) for row in rows):
        return None
    indexed = {str(row[identity]): row for row in rows}
    return indexed if len(indexed) == len(rows) else None


def _entities(canonical: dict) -> dict[str, dict] | None:
    location = _mapping(canonical.get("location"))
    return _rows(location if "entities" in location else canonical, "entities", "entity_id")


def _evidence(raw: object) -> dict[str, Any]:
    """Persist only a bounded controller-local summary, never arbitrary result payloads."""
    raw = _mapping(raw)
    return {key: (value[:160] if isinstance(value, str) else value)
            for key in ("label", "reason", "basis", "action", "target_id", "sequence", "evidence_id")
            if isinstance((value := raw.get(key)), (str, int, float, bool)) and
            (not isinstance(value, (int, float)) or _number(value) is not None)}


def _binding(raw: object) -> dict[str, str]:
    raw = _mapping(raw)
    keys = ("world_id", "genesis_id")
    if all(type(raw.get(key)) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", raw[key]) for key in keys):
        return {key: raw[key] for key in keys}
    return {}


def _strategy(raw: object) -> dict[str, Any]:
    """Keep only the bounded deterministic evaluator schema in the existing store."""
    if not isinstance(raw, dict) or not raw:
        return {}
    result: dict[str, Any] = {}
    for key, limit in (("role", 32), ("current_play", 64), ("event_fingerprint", 64),
                       ("blocked_reason", 160), ("evidence_status", 32)):
        value = raw.get(key)
        if isinstance(value, str):
            result[key] = value[:limit]
        elif key == "blocked_reason" and value is None:
            result[key] = None
    rows = raw.get("active_objectives")
    if isinstance(rows, list):
        result["active_objectives"] = []
        for row in rows[:6]:
            if not isinstance(row, dict) or not isinstance(row.get("key"), str):
                continue
            result["active_objectives"].append({
                "key": row["key"][:64],
                "status": row.get("status") if row.get("status") in ("OBSERVED", "NOT_COMPUTABLE") else "NOT_COMPUTABLE",
                "blocked_reason": row["blocked_reason"][:160] if isinstance(row.get("blocked_reason"), str) else None,
            })
    needs = _mapping(raw.get("needs"))
    result["needs"] = {key: [value[:128] for value in needs[key][:6] if isinstance(value, str)]
                       for key in ("resource_recovery", "infrastructure_repair", "office_continuity",
                                   "evidence_review", "route_observation") if isinstance(needs.get(key), list)}
    rows = raw.get("priorities")
    if isinstance(rows, list):
        result["priorities"] = []
        for row in rows[:6]:
            if not isinstance(row, dict) or not isinstance(row.get("need"), str):
                continue
            priority = _number(row.get("priority"))
            if priority is not None:
                result["priorities"].append({"need": row["need"][:64], "priority": max(0, min(100, priority))})
    return result


def _recovery_history(raw: object, depends_on: list[str]) -> dict:
    history = {}
    for parent in depends_on:
        entry = _mapping(_mapping(raw).get(parent))
        ids = entry.get("attempts")
        state = entry.get("state")
        since = entry.get("since")
        if (not isinstance(ids, list) or not 0 < len(ids) <= MAX_RECEIPT_STEPS
                or any(type(i) is not str or not re.fullmatch(r"[a-f0-9]{64}", i) for i in ids)
                or state not in ("waiting", "recovered", "rejected", "unavailable", "expired", "disputed")
                or type(since) is not int or since < 0):
            continue
        history[parent] = {"attempts": list(dict.fromkeys(ids)), "state": state, "since": since}
        for key in ("resolved", "outcome_seq"):
            if type(entry.get(key)) is int and entry[key] >= 0:
                history[parent][key] = entry[key]
    return history


@dataclass
class AgendaStep:
    goal_kind: str
    target_room: str | None = None
    target_id: str | None = None
    status: str = "pending"  # pending | active | suspended | resumable | done | blocked
    created_seq: int = 0
    expires_seq: int = 0
    priority: float = 0.5
    step_id: str = ""
    last_attempt_seq: int | None = None
    completed_seq: int | None = None
    blocked_reason: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    resource_requirements: dict[str, float] = field(default_factory=dict)
    project: dict[str, str] = field(default_factory=dict)
    milestones: dict[str, str] = field(default_factory=dict)
    progress: dict[str, Any] = field(default_factory=dict)
    alternative_group: str | None = None
    dependency_recovery: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.step_id:
            identity = json.dumps([self.goal_kind, self.target_room, self.target_id,
                                   self.created_seq, self.expires_seq], separators=(",", ":"))
            self.step_id = hashlib.sha256(identity.encode()).hexdigest()[:24]
        self.evidence = _evidence(self.evidence)
        valid_dependencies = (isinstance(self.depends_on, list) and len(self.depends_on) <= 4
                              and all(isinstance(v, str) and 0 < len(v) <= 160 for v in self.depends_on))
        valid_resources = (isinstance(self.resource_requirements, dict) and len(self.resource_requirements) <= 8
                           and all(isinstance(k, str) and 0 < len(k) <= 64 and _number(v) is not None and v >= 0
                                   for k, v in self.resource_requirements.items()))
        if not valid_dependencies or not valid_resources:
            self.status, self.blocked_reason = "blocked", "invalid_plan"
        self.depends_on = list(dict.fromkeys(self.depends_on)) if valid_dependencies else []
        self.dependency_recovery = _recovery_history(self.dependency_recovery, self.depends_on)
        self.resource_requirements = dict(self.resource_requirements) if valid_resources else {}
        self.project = {k: v[:128] for k, v in _mapping(self.project).items()
                        if k in ("project_id", "role", "need", "completion_criterion") and isinstance(v, str)}
        self.milestones = {k[:64]: v for k, v in list(_mapping(self.milestones).items())[:8]
                           if isinstance(k, str) and v in ("pending", "observed", "blocked")}
        self.progress = _evidence(self.progress)
        self.alternative_group = self.alternative_group[:64] if isinstance(self.alternative_group, str) else None

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        if not self.dependency_recovery:
            out.pop("dependency_recovery")
        return out

    @classmethod
    def from_dict(cls, raw: object) -> "AgendaStep | None":
        if not isinstance(raw, dict) or not raw.get("goal_kind"):
            return None
        try:
            priority = float(raw.get("priority", 0.5))
            if not math.isfinite(priority):
                return None
            return cls(
                goal_kind=str(raw["goal_kind"]),
                target_room=str(raw["target_room"]) if raw.get("target_room") else None,
                target_id=str(raw["target_id"]) if raw.get("target_id") else None,
                status=str(raw.get("status") or "pending"),
                created_seq=int(raw.get("created_seq") or 0),
                expires_seq=int(raw.get("expires_seq") or 0),
                priority=priority,
                step_id=str(raw.get("step_id") or "")[:160],
                last_attempt_seq=int(raw["last_attempt_seq"]) if raw.get("last_attempt_seq") is not None else None,
                completed_seq=int(raw["completed_seq"]) if raw.get("completed_seq") is not None else None,
                blocked_reason=str(raw["blocked_reason"])[:160] if raw.get("blocked_reason") else None,
                evidence=_evidence(raw.get("evidence")),
                depends_on=raw.get("depends_on", []),
                resource_requirements=raw.get("resource_requirements", {}),
                project=raw.get("project", {}),
                milestones=raw.get("milestones", {}),
                progress=raw.get("progress", {}),
                alternative_group=raw.get("alternative_group"),
                dependency_recovery=raw.get("dependency_recovery", {}),
            )
        except (TypeError, ValueError, OverflowError):
            return None


class AgendaManager:
    """Stateful medium-loop agenda backed by `mind/agenda.json`."""

    def __init__(
        self,
        *,
        epoch: int = 0,
        steps: list[AgendaStep] | None = None,
        last_refresh_turn: int = -AGENDA_REFRESH_TURNS,
        updated_seq: int = 0,
        binding: dict[str, str] | None = None,
        strategy: dict[str, Any] | None = None,
        receipt_steps: list[AgendaStep] | None = None,
    ) -> None:
        self.epoch = int(epoch)
        self.steps: list[AgendaStep] = list(steps or [])[:MAX_AGENDA_STEPS]
        current = {step.step_id: step for step in self.steps}
        retained = {step.step_id: current.get(step.step_id, step) for step in (receipt_steps or [])}
        # Shared object identity prevents a restored active/receipt pair diverging.
        self.receipt_steps = list(retained.values())[-MAX_RECEIPT_STEPS:]
        self.last_refresh_turn = int(last_refresh_turn)
        self.updated_seq = int(updated_seq)
        self.binding = _binding(binding)
        self.strategy = _strategy(strategy)
        self._binding_required = binding is not None
        # Disk identity is not independent evidence of the current world.
        self._binding_verified = False
        self._dependency_receipts = None

    def attach_dependency_receipts(self, lookup) -> None:
        """Use the receipt authority for this agenda's current scoped session."""
        self._dependency_receipts = lookup

    @classmethod
    def from_disk(cls, mind: Path) -> "AgendaManager":
        data = load_agenda(mind)
        parsed: list[AgendaStep] = []
        for raw in data.get("steps") or []:
            step = AgendaStep.from_dict(raw)
            if step is not None:
                parsed.append(step)
        receipt_steps = []
        raw_receipts = data.get("receipt_steps")
        for raw in (raw_receipts[-MAX_RECEIPT_STEPS:] if isinstance(raw_receipts, list) else []):
            step = AgendaStep.from_dict(raw)
            if step is not None:
                receipt_steps.append(step)
        return cls(
            epoch=int(data.get("epoch") or 0),
            steps=parsed,
            receipt_steps=receipt_steps,
            updated_seq=int(data.get("updated_seq") or 0),
            last_refresh_turn=int(data.get("last_refresh_turn", -AGENDA_REFRESH_TURNS)),
            binding=data.get("binding"),
            strategy=data.get("strategy"),
        )

    def save(
        self,
        mind: Path,
        *,
        held_tracks: list[str] | None = None,
        build_room: str | None = None,
        updated_seq: int | None = None,
    ) -> None:
        seq = self.updated_seq if updated_seq is None else int(updated_seq)
        save_agenda(
            mind,
            {
                "held_tracks": list(held_tracks or []),
                "build_room": build_room,
                "epoch": self.epoch,
                "steps": [s.to_dict() for s in self.steps[:MAX_AGENDA_STEPS]],
                "receipt_steps": [s.to_dict() for s in self.receipt_steps[-MAX_RECEIPT_STEPS:]],
                "updated_seq": seq,
                "last_refresh_turn": self.last_refresh_turn,
                "binding": self.binding if self._binding_required else None,
                "strategy": self.strategy,
            },
        )

    def retain_for_receipt(self, step_id: str) -> bool:
        """Keep the original journal-bound goal without making it runnable again.

        The five runnable slots may expire or refresh before the client returns
        its cumulative session report. Retain at most one journal session's worth
        of distinct goals in the same agenda store, ordered by last submission.
        This is not settlement evidence and never renews a goal's original TTL.
        """
        step = next((s for s in self.steps + self.receipt_steps if s.step_id == step_id), None)
        if step is None:
            return False
        if self.receipt_steps and self.receipt_steps[-1] is step:
            return False
        self.receipt_steps = [s for s in self.receipt_steps if s.step_id != step_id]
        self.receipt_steps.append(step)
        self.receipt_steps = self.receipt_steps[-MAX_RECEIPT_STEPS:]
        return True

    def bind(self, canonical: dict[str, Any]) -> bool:
        """Require observed world/genesis identity before using persistent goals.

        Legacy callers that never opt in remain compatible. Once enabled, missing
        identity cannot authorize either restored goals or fresh agenda generation.
        Identity changes invalidate prior work rather than reinterpreting it.
        """
        self._binding_required = True
        observed = _binding(canonical)
        self._binding_verified = bool(observed)
        if not observed:
            self._invalidate_scope("identity_unverified", unfinished_only=True)
            self.strategy = {}
            return False
        if observed != self.binding:
            self._invalidate_scope("world_changed" if self.binding else "identity_unverified")
            self.binding = observed
            self.strategy = {}
        return True

    def _invalidate_scope(self, reason: str, *, unfinished_only: bool = False) -> None:
        for step in self.steps + self.receipt_steps:
            if unfinished_only and step.status in ("done", "blocked"):
                continue
            step.status = "blocked"
            step.blocked_reason = reason
            step.evidence = {"label": "NOT_COMPUTABLE", "reason": reason}

    def set_strategy(self, summary: dict[str, Any]) -> None:
        self.strategy = _strategy(summary) if not self._binding_required or self._binding_verified else {}

    def suspend(self, step_id: str, reason: str = "operator") -> bool:
        """Keep meaningful alternatives in their original slots and TTLs."""
        step = next((s for s in self.steps if s.step_id == step_id), None)
        if step is None or step.status in ("done", "blocked"):
            return False
        step.status, step.blocked_reason = "suspended", "manual:" + str(reason)[:120]
        return True

    def resume(self, step_id: str) -> bool:
        step = next((s for s in self.steps if s.step_id == step_id), None)
        if step is None or step.status != "suspended":
            return False
        step.status, step.blocked_reason = "resumable", None
        return True

    def reconcile_dependency_waits(self) -> None:
        """Retain verified edge dispositions before the journal session rotates."""
        parents = {s.step_id: s for s in self.receipt_steps + self.steps}
        for step in self.steps:
            if (step.dependency_recovery and step.status not in ("done", "blocked")
                    and (step.expires_seq <= 0 or self.updated_seq < step.expires_seq)):
                # A hold freezes eligibility, not contradictory evidence. Retain
                # disputes before the receipt session can be discarded.
                held = (step.blocked_reason or "").startswith("manual:")
                self._update_dependency_recovery(step, parents, self.updated_seq,
                                                 start_wait=False, disputes_only=held)

    def _update_dependency_recovery(self, step: AgendaStep, parents: dict, seq: int, *,
                                    start_wait=True, disputes_only=False) -> None:
        lookup = self._dependency_receipts
        if lookup is None:
            return
        for parent_id in step.depends_on:
            parent = parents.get(parent_id)
            entry = step.dependency_recovery.get(parent_id)
            expired = parent is not None and parent.status == "blocked" and parent.blocked_reason == "expired"
            if entry is None and not (start_wait and expired):
                continue
            states = lookup(parent) if parent is not None else {}
            if entry is None:
                attempts = [eid for eid, state in states.items() if state == "unknown"]
                if attempts:
                    step.dependency_recovery[parent_id] = {"attempts": attempts, "state": "waiting", "since": seq}
                continue
            if seq < entry["since"] or entry["state"] not in ("waiting", "recovered"):
                continue  # An older receipt's sequence cannot advance local scheduling history.
            receipt = parent.evidence.get("evidence_id") if parent is not None else None
            if receipt in entry["attempts"] and states.get(receipt) == "disputed":
                entry.update(state="disputed", resolved=seq)
            elif disputes_only or entry["state"] == "recovered":
                continue  # A manual hold cannot gain recovery; retention expiry cannot dispute it.
            elif (parent is not None and parent.status == "done" and parent.evidence.get("label") == "OBSERVED"
                  and type(parent.completed_seq) is int and parent.completed_seq < parent.expires_seq
                  and receipt in entry["attempts"] and states.get(receipt) == "verified"):
                entry.update(state="recovered", resolved=seq, outcome_seq=parent.completed_seq)
            else:
                candidates = [states.get(eid) for eid in entry["attempts"]]
                if any(state == "unknown" for state in candidates):
                    continue
                entry.update(state="rejected" if all(s == "rejected" for s in candidates) else "unavailable",
                             resolved=seq)

    def active_step(self, current_seq: int, *, observed_budgets: dict | None = None) -> AgendaStep | None:
        """Select one eligible intention, never execute a sequence or reserve resources.

        Budgets are caller-supplied current observations, never cached across turns.
        Age since last attempt adds bounded fairness to priority. Stable list order
        resolves equal scores, preserving legacy unattempted equal-priority goals.
        """
        if self._binding_required and not self._binding_verified:
            return None
        seq = int(current_seq or 0)
        if self._dependency_receipts is not None:
            self.updated_seq = max(self.updated_seq, seq)
        all_steps = {s.step_id: s for s in self.receipt_steps + self.steps}
        for step in all_steps.values():
            if step.status not in ("done", "blocked") and step.expires_seq > 0 and seq >= step.expires_seq:
                step.status, step.blocked_reason = "blocked", "expired"
                step.evidence = {"label": "NOT_COMPUTABLE", "reason": "expired", "sequence": seq}
                for entry in step.dependency_recovery.values():
                    if entry["state"] == "waiting":
                        entry.update(state="expired", resolved=seq)
        for step in self.steps:
            if step.status not in ("done", "blocked") and not (step.blocked_reason or "").startswith("manual:"):
                self._update_dependency_recovery(step, all_steps, seq)

        dependency_cache: dict[str, str | None] = {}

        def dependency_error(step: AgendaStep, path: frozenset[str]) -> str | None:
            if step.step_id in path:
                return "dependency_cycle"
            if step.step_id in dependency_cache:
                return dependency_cache[step.step_id]
            for identity in step.depends_on:
                parent = all_steps.get(identity)
                if parent is None:
                    dependency_cache[step.step_id] = "dependency_missing"
                    return "dependency_missing"
                error = dependency_error(parent, path | {step.step_id})
                if error:
                    dependency_cache[step.step_id] = error
                    return error
                recovery = step.dependency_recovery.get(identity, {}).get("state")
                if recovery == "waiting" and self._dependency_receipts is not None:
                    continue
                if parent.status == "blocked" or recovery not in (None, "recovered"):
                    dependency_cache[step.step_id] = "dependency_failed"
                    return "dependency_failed"
            dependency_cache[step.step_id] = None
            return None

        eligible = []
        for index, step in enumerate(self.steps):
            if step.status in ("done", "blocked"):
                continue
            error = dependency_error(step, frozenset())
            if step.blocked_reason and step.blocked_reason.startswith("manual:"):
                continue
            if error:
                step.status, step.blocked_reason = "blocked", error
                continue
            reason = None
            if any(all_steps[p].status != "done" or all_steps[p].evidence.get("label") != "OBSERVED"
                   or step.dependency_recovery.get(p, {}).get("state") == "waiting" for p in step.depends_on):
                reason = "dependency_pending"
            budgets = _mapping(observed_budgets)
            for resource, required in step.resource_requirements.items():
                available = _number(budgets.get(resource))
                if available is None:
                    reason = reason or "resource_unknown"
                elif available < required:
                    reason = reason or "resource_shortage"
            if reason:
                step.status, step.blocked_reason = "suspended", reason
                continue
            if step.status == "suspended":
                step.status = "resumable"
            step.blocked_reason = None
            # Age is measured from attempts, not selections, so polling is pure.
            age = max(0, seq - (step.last_attempt_seq if step.last_attempt_seq is not None else step.created_seq))
            priority = _number(step.priority)
            if priority is None:
                step.status, step.blocked_reason = "blocked", "invalid_plan"
                continue
            eligible.append((-(max(0, min(1, priority)) + 2 * min(age, STEP_TTL_SEQS) / STEP_TTL_SEQS), index, step))
        if not eligible:
            return None
        chosen = min(eligible, key=lambda row: row[:2])[2]
        for step in self.steps:
            if step is not chosen and step.status == "active":
                step.status = "pending"
        chosen.status = "active"
        return chosen

    def needs_refresh(self, turn_count: int, current_seq: int, *, observed_budgets: dict | None = None) -> bool:
        if self.active_step(current_seq, observed_budgets=observed_budgets) is None:
            return True
        turns = int(turn_count)
        if turns < self.last_refresh_turn:
            # Turn counters are session-local. Preserve goals across restarts but
            # start their periodic-refresh cadence from the new session counter.
            self.last_refresh_turn = turns
        return (turns - self.last_refresh_turn) >= AGENDA_REFRESH_TURNS

    def mark_progress(
        self,
        *,
        canonical: dict[str, Any],
        action: str,
        target_id: str | None,
        current_seq: int,
        outcome: dict[str, Any] | None = None,
        before: dict[str, Any] | None = None,
        evidence_id: str | None = None,
        step_id: str | None = None,
    ) -> bool | None:
        """Reconcile a settled action; return True only for a newly completed goal.

        Legacy proposal-time callers remain safe: without an exact accepted outcome
        and attributable canonical delta no goal completes. Missing restart evidence
        stays NOT_COMPUTABLE. Result prose and model claims are never evidence.
        """
        # A receipt's historical observation is not a fresh scheduling turn.
        explicit_scoped = step_id is not None and self._dependency_receipts is not None
        active = None if explicit_scoped else self.active_step(
            current_seq, observed_budgets=_mapping(_mapping(canonical).get("resources")))
        if self._binding_required and not self._binding_verified:
            return
        # A session report can arrive after later planner turns expired this
        # original goal. Only explicit original IDs may reconcile a pre-expiry
        # action, never an actually expired action or identity-invalidated goal.
        step = active if step_id is None else next(
            (step for step in self.steps + self.receipt_steps if step.step_id == step_id and (
                step.status in ("pending", "active", "suspended", "resumable") or
                (step.status == "blocked" and step.blocked_reason == "expired" and
                 int(current_seq) < step.expires_seq))), None)
        if step is None or (explicit_scoped and step.expires_seq > 0 and int(current_seq) >= step.expires_seq):
            return
        act = str(action or "").upper()
        seq = int(current_seq)
        receipt = str(evidence_id)[:160] if evidence_id is not None else None
        if receipt and any(s.status == "done" and s.evidence.get("evidence_id") == receipt
                           for s in self.steps + self.receipt_steps):
            return
        step.last_attempt_seq = seq
        self.updated_seq = max(self.updated_seq, seq)
        summary = {"label": "NOT_COMPUTABLE", "action": act, "target_id": target_id,
                   "sequence": seq, "evidence_id": receipt}

        def unknown(reason: str) -> None:
            step.evidence = _evidence({**summary, "reason": reason})

        if step.depends_on:
            parents = {s.step_id: s for s in self.receipt_steps + self.steps}
            if any(p not in parents or parents[p].status != "done" or
                   parents[p].evidence.get("label") != "OBSERVED" or
                   parents[p].completed_seq is None or parents[p].completed_seq > seq
                   or step.dependency_recovery.get(p, {}).get("state") not in (None, "recovered")
                   for p in step.depends_on):
                unknown("dependency_not_completed")
                return
        if not isinstance(outcome, dict) or outcome.get("ok") is not True:
            unknown("outcome_not_accepted")
            return
        if act not in GOAL_COMPLETION_VERBS.get(step.goal_kind, set()):
            unknown("action_mismatch")
            return
        if ("action" in outcome and outcome["action"] != act) or (
                "target_id" in outcome and outcome["target_id"] != target_id):
            unknown("outcome_identity_mismatch")
            return
        if step.target_id is not None and (target_id is None or str(target_id) != step.target_id):
            unknown("target_mismatch")
            return
        if not isinstance(canonical, dict) or not isinstance(before, dict):
            unknown("missing_observation")
            return
        if self._binding_required and (_binding(before) != self.binding or _binding(canonical) != self.binding):
            unknown("world_mismatch")
            return
        before_seq, after_seq = before.get("sequence"), canonical.get("sequence")
        if (type(before_seq) is not int or type(after_seq) is not int or
                not step.created_seq <= before_seq < after_seq == seq):
            unknown("noncausal_observation")
            return
        if observation_identity_conflicts(before, canonical):
            unknown("world_mismatch")
            return
        room = _mapping(canonical.get("location")).get("room_id")
        if step.target_room is not None and room != step.target_room:
            unknown("room_mismatch")
            return
        basis = self._consequence(step, act, target_id, before, canonical)
        if basis is None:
            unknown("insufficient_goal_evidence")
            return
        step.status = "done"
        step.completed_seq = seq
        step.blocked_reason = None
        step.evidence = _evidence({**summary, "label": "OBSERVED", "basis": basis})
        step.progress = dict(step.evidence)
        step.milestones = {name: "observed" for name in step.milestones}
        return True

    @staticmethod
    def _consequence(step: AgendaStep, action: str, target_id: str | None,
                     before: dict, after: dict) -> str | None:
        """Recognize only existing canonical shapes. Unsupported receipts fail closed."""
        target = str(target_id) if target_id is not None else None
        if step.goal_kind == "REPAIR_INFRA" and action in {"REPAIR", "RESTORE", "REMEDIATE"}:
            old, new = _entities(before), _entities(after)
            if target and old is not None and new is not None and target in old and target in new:
                a, b = _number(old[target].get("condition")), _number(new[target].get("condition"))
                if a is not None and b is not None and b > a:
                    return "target_condition_increased"
        elif step.goal_kind == "CRAFT_FOR_FLEET" and action == "CRAFT":
            old, new = _rows(before, "inventory", "item_id"), _rows(after, "inventory", "item_id")
            if old is not None and new is not None and new.keys() - old.keys():
                return "new_inventory_item"
        elif step.goal_kind == "POST_CONTRACT" and action == "CONTRACT_POST":
            old, new = _rows(before, "open_contracts", "contract_id"), _rows(after, "open_contracts", "contract_id")
            if old is not None and new is not None:
                for identity in sorted(new.keys() - old.keys()):
                    row = new[identity]
                    if target is not None and row.get("org_id") != target:
                        continue
                    if row.get("room_id") is not None and row["room_id"] != _mapping(after.get("location")).get("room_id"):
                        continue
                    if after.get("self") and row.get("poster_id") != after["self"]:
                        continue
                    return "new_posted_contract"
        elif step.goal_kind == "RESTOCK_STALL" and action == "TRADE":
            old, new = _rows(before, "shop_listings", "listing_id"), _rows(after, "shop_listings", "listing_id")
            if old is not None and new is not None and target:
                for identity in sorted(new.keys() - old.keys()):
                    row = new[identity]
                    fills = _number(row.get("fills_remaining"))
                    if row.get("stall_id") == target and fills is not None and fills > 0:
                        return "new_stocked_listing"
        elif step.goal_kind == "INSPECT_SCAR" and action in {"RECONSTRUCT", "RECONSTRUCT_PUBLISH", "RECONSTRUCT_SUPERSEDE"}:
            old, new = _rows(before, "scars", "scar_id"), _rows(after, "scars", "scar_id")
            if target and old is not None and new is not None and target in old and target in new:
                a = _number(old[target].get("reconstruction_confidence"))
                b = _number(new[target].get("reconstruction_confidence"))
                if a is not None and b is not None and b > a:
                    return "scar_reconstruction_confidence_increased"
        elif step.goal_kind == "SURVEY_FRONTIER" and action == "INSPECT":
            old_loc, new_loc = _mapping(before.get("location")), _mapping(after.get("location"))
            room = new_loc.get("room_id")
            if target and room == target and old_loc.get("room_id") and old_loc["room_id"] != room:
                return "inspected_new_target_room"
            old, new = _rows(old_loc, "exits", "to_room_id"), _rows(new_loc, "exits", "to_room_id")
            if target == room and room == old_loc.get("room_id") and old is not None and new is not None and new.keys() - old.keys():
                return "inspection_revealed_exits"
        # SUPPLY_PEER and HERALD_DIGEST have no supported canonical receipt shape yet.
        return None

    def refresh(
        self,
        *,
        role: str,
        canonical: dict[str, Any],
        world_map,
        traits: dict[str, float] | None,
        current_seq: int,
        turn_count: int = 0,
        me: str | None = None,
        llm_refiner: Callable[[list[AgendaStep]], int | None] | None = None,
    ) -> list[AgendaStep]:
        """Build 3-5 prioritized concrete sub-goals from shared/map.db and persona traits."""
        if self._binding_required:
            self.bind(canonical)
            if not self._binding_verified:
                return list(self.steps)
        seq = int(current_seq or 0)
        exp = seq + STEP_TTL_SEQS
        t = traits or {}
        curiosity = float(t.get("curiosity", 0.5))
        thrift = float(t.get("thrift", 0.5))
        sociability = float(t.get("sociability", 0.5))
        here = (canonical.get("location") or {}).get("room_id")
        from .memory import claim_scope

        scope = claim_scope(canonical)
        claimed = (
            set(world_map.active_claims(seq, exclude_member=me, **({"scope": scope} if scope else {})))
            if world_map is not None and hasattr(world_map, "active_claims")
            else set()
        )
        candidates: list[AgendaStep] = []

        if role == "custodian" and world_map is not None:
            if hasattr(world_map, "shared_work"):
                for row in world_map.shared_work({"REPAIR", "REMEDIATE"}, exclude_targets=claimed)[:3]:
                    sev = 1.0 - (int(row.get("condition") if row.get("condition") is not None else 50) / 100.0)
                    candidates.append(
                        AgendaStep(
                            goal_kind="REPAIR_INFRA",
                            target_room=row["room_id"],
                            target_id=row["target_id"],
                            created_seq=seq,
                            expires_seq=exp,
                            priority=round(0.7 + sev * 0.3, 3),
                        )
                    )
            candidates.append(
                AgendaStep(
                    goal_kind="CRAFT_FOR_FLEET",
                    target_room="room.civic-exchange",
                    created_seq=seq,
                    expires_seq=exp,
                    priority=round(0.5 + thrift * 0.2, 3),
                )
            )
        elif role == "quartermaster":
            from .shop_planner import storefront_room

            candidates.append(
                AgendaStep(
                    goal_kind="RESTOCK_STALL",
                    target_room=storefront_room(world_map),  # D-092: the stall's room, not a fixed one
                    created_seq=seq,
                    expires_seq=exp,
                    priority=round(0.75 + thrift * 0.2, 3),
                )
            )
            candidates.append(
                AgendaStep(
                    goal_kind="SUPPLY_PEER",
                    target_room=None,
                    created_seq=seq,
                    expires_seq=exp,
                    priority=round(0.6 + sociability * 0.2, 3),
                )
            )
        elif role == "founder":
            candidates.append(
                AgendaStep(
                    goal_kind="POST_CONTRACT",
                    target_room="room.civic-exchange",
                    created_seq=seq,
                    expires_seq=exp,
                    priority=round(0.75 + sociability * 0.15, 3),
                )
            )
        elif role == "archivist" and world_map is not None:
            if hasattr(world_map, "scarred_rooms"):
                for r in world_map.scarred_rooms(near=here)[:3]:
                    candidates.append(
                        AgendaStep(
                            goal_kind="INSPECT_SCAR",
                            target_room=r,
                            created_seq=seq,
                            expires_seq=exp,
                            priority=round(0.7 + curiosity * 0.25, 3),
                        )
                    )
        elif role == "speaker":
            candidates.append(
                AgendaStep(
                    goal_kind="HERALD_DIGEST",
                    target_room="room.civic-exchange",
                    created_seq=seq,
                    expires_seq=exp,
                    priority=round(0.7 + sociability * 0.25, 3),
                )
            )
        elif role == "surveyor":
            candidates.append(
                AgendaStep(
                    goal_kind="SURVEY_FRONTIER",
                    target_room=None,
                    created_seq=seq,
                    expires_seq=exp,
                    priority=round(0.7 + curiosity * 0.25, 3),
                )
            )

        candidates.sort(key=lambda s: (-s.priority, s.goal_kind, str(s.target_room or ""), str(s.target_id or "")))
        candidates = candidates[:MAX_AGENDA_STEPS]
        if llm_refiner is not None and len(candidates) > 1:
            try:
                pick = llm_refiner(candidates)
                if type(pick) is int and 0 <= pick < len(candidates):
                    chosen = candidates.pop(pick)
                    candidates.insert(0, chosen)
            except Exception:
                pass
        # Preserve the actual unfinished objects, including IDs, attempts and original
        # TTL. Replanning must not erase useful work or renew it indefinitely.
        self.active_step(seq, observed_budgets=_mapping(_mapping(canonical).get("resources")))
        for step in self.steps:
            if step.status in ("pending", "active") and step.target_id in claimed:
                step.status = "blocked"
                step.blocked_reason = "claimed_by_peer"
                step.evidence = {"label": "OBSERVED", "reason": "claimed_by_peer", "sequence": seq}
        unfinished = [s for s in self.steps if s.status in ("pending", "active", "suspended", "resumable")]
        terminal = sorted((s for s in self.steps if s.status in ("done", "blocked")),
                          key=lambda s: (max(s.created_seq, s.completed_seq or 0, s.last_attempt_seq or 0),
                                         s.created_seq, s.step_id))
        def key(step: AgendaStep) -> tuple[str, str | None, str | None]:
            return step.goal_kind, step.target_room, step.target_id

        existing = {key(s) for s in unfinished}
        # Do not recreate a just-completed goal every refresh before its original TTL.
        existing.update(key(s) for s in terminal if s.status == "done" and s.expires_seq > seq)
        additions = []
        for candidate in candidates:
            if key(candidate) not in existing:
                if self.binding:
                    identity = json.dumps([candidate.step_id, self.binding], sort_keys=True, separators=(",", ":"))
                    candidate.step_id = hashlib.sha256(identity.encode()).hexdigest()[:24]
                additions.append(candidate)
                existing.add(key(candidate))
        # Retain at least the newest terminal record when capacity allows, without
        # ever evicting an unfinished goal for history.
        referenced = {identity for s in unfinished for identity in s.depends_on}
        # Preserve the transitive prerequisite closure within the same five slots.
        for _ in range(MAX_AGENDA_STEPS):
            referenced.update(identity for s in terminal if s.step_id in referenced for identity in s.depends_on)
        required_history = [s for s in terminal if s.step_id in referenced]
        # Dependencies occupy existing slots, never the independent receipt-only pool.
        slots = MAX_AGENDA_STEPS - len(unfinished) - len(required_history)
        optional_history = [s for s in terminal if s.step_id not in referenced]
        history_limit = min(2, max(0, slots - int(bool(additions))))
        history = required_history + (optional_history[-history_limit:] if history_limit else [])
        self.steps = (unfinished + additions[:max(0, slots - history_limit)] + history)[:MAX_AGENDA_STEPS]
        self.active_step(seq, observed_budgets=_mapping(_mapping(canonical).get("resources")))
        self.epoch += 1
        self.last_refresh_turn = int(turn_count)
        self.updated_seq = seq
        return list(self.steps)

    def adopt(self, step: AgendaStep, *, current_seq: int, observed_budgets: dict | None = None) -> bool:
        """T-7: put one validated planned goal first. False, and nothing changes, for a duplicate or a full agenda.

        Like refresh(), it never evicts unfinished work or a prerequisite record of it; only the oldest optional
        history makes room. Selection stays with active_step(): the planned goal is preferred only by its priority
        and position, never by bypassing fairness or dependencies.
        """
        if self._binding_required and not self._binding_verified:
            return False
        seq = int(current_seq or 0)
        self.active_step(seq, observed_budgets=observed_budgets)
        unfinished = [s for s in self.steps if s.status in ("pending", "active", "suspended", "resumable")]
        key = (step.goal_kind, step.target_room, step.target_id)
        if any((s.goal_kind, s.target_room, s.target_id) == key for s in unfinished):
            return False
        terminal = sorted((s for s in self.steps if s.status in ("done", "blocked")),
                          key=lambda s: (max(s.created_seq, s.completed_seq or 0, s.last_attempt_seq or 0),
                                         s.created_seq, s.step_id))
        referenced = {identity for s in unfinished for identity in s.depends_on}
        for _ in range(MAX_AGENDA_STEPS):
            referenced.update(identity for s in terminal if s.step_id in referenced for identity in s.depends_on)
        required_history = [s for s in terminal if s.step_id in referenced]
        room = MAX_AGENDA_STEPS - 1 - len(unfinished) - len(required_history)
        if room < 0:
            return False
        optional_history = [s for s in terminal if s.step_id not in referenced]
        if self.binding:
            identity = json.dumps([step.step_id, self.binding], sort_keys=True, separators=(",", ":"))
            step.step_id = hashlib.sha256(identity.encode()).hexdigest()[:24]
        self.steps = [step] + unfinished + required_history + (optional_history[-room:] if room else [])
        self.active_step(seq, observed_budgets=observed_budgets)
        self.epoch += 1
        self.updated_seq = max(self.updated_seq, seq)
        return True
