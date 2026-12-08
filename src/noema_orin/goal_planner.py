"""GoalPlanner (T-7, #400; v1 SPEC R6).

At a goal boundary, the model may propose the next goal:

    {goal_id, target, steps, cites, reason_code}

The validator here is the authority, not the model. It rejects a proposal when:

- the goal is not in the catalog, or the role may not complete it;
- a goal that needs a target has none, or names one that nothing cited grounds;
- a step is not one of the role's playbook states;
- a cite is unknown, or names a fact too old to stand on;
- the reason code is not in the closed T-4 enum;
- the same goal is already pending, in the agenda or as an unsettled one-shot in the journal.

A rejected, abstained or failed proposal changes nothing: the deterministic AgendaManager refresh runs as before.

**Catalog.** The catalog is derived, not authored. It holds the goal kinds each role's refresh() already creates
(`agenda.ROLE_GOAL_KINDS`), kept only where the role allowlist holds a completion verb, and annotates each goal with
the charter objectives it serves. An explicit catalog would be a versioned charter change (`charter_migration`, dry
run by default); this module never writes one.

**Completion.** Completion stays with `AgendaManager.mark_progress` and the D-117 rules. A planned goal completes
exactly as a refreshed one does.

**Flag and privacy.** Behind `NOEMA_GOAL_PLANNER=1`, default off. Proposals are logged privately under `mind/`:
mode 0600, size-bounded, no prompt. Only counts leave the mind.
"""
from __future__ import annotations

import json
import os
import re
import time
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .agenda import GOAL_COMPLETION_VERBS, ROLE_GOAL_KINDS, STEP_TTL_SEQS, AgendaStep
from .reason_codes import MEANINGS, REASON_CODES

FLAG = "NOEMA_GOAL_PLANNER"
CATALOG_VERSION = 1
GOAL_TOKENS = 400  # the R3 `goal` class cap
MAX_FACTS = 12
FACT_MAX_AGE_SEQS = 160  # four step TTLs: older facts no longer ground a new goal
MAX_STEPS = 6  # the charter objective default (`ObjectiveDescriptor.max_steps`)
MAX_CITES = 4
COOLDOWN_TURNS = 10  # AGENDA_REFRESH_TURNS: an empty agenda asks at most once per refresh period
PLANNED_PRIORITY = 1.0
LOG_NAME = "goal_proposals.jsonl"
LOG_MAX_BYTES = 256 * 1024
RULES = ("shape", "unknown_goal", "role_not_allowed", "missing_target", "unknown_target", "unknown_step",
         "bad_cite", "stale_cite", "reason_code", "duplicate_pending")

# The goals refresh() binds to a target, and what kind. The rest take a fixed or derived room, or none.
GOAL_TARGETS = {"REPAIR_INFRA": "entity", "INSPECT_SCAR": "room"}
FIXED_ROOMS = {"CRAFT_FOR_FLEET": "room.civic-exchange", "POST_CONTRACT": "room.civic-exchange",
               "HERALD_DIGEST": "room.civic-exchange"}

# Playbook state IDs, the steps a proposal may name. A test keeps these equal to the playbook sources.
COMMON_STEPS = (
    "CONSTRUCT_ROLE_SPACE", "EQUIPMENT_UPKEEP", "GATHER_SUPPLY", "RECHARGE_DEPLETED", "RECHARGE_TOPUP",
    "ROUTE_EMPTY_HOLD", "ROUTE_GENERATOR", "ROUTE_ROLE_VERB", "SCAR_ATTEST", "SPEND_CARGO", "WAIT_BUDGET_STARVED",
    "WAIT_BUILD_ENERGY", "WAIT_LOCKOUT_REST", "WAIT_MOVE_ENERGY", "WAIT_SPEND_READY",
)
_ROLE_ONLY_STEPS = {
    "archivist": ("ARCHIVIST_CONTRACT_FULFILL", "ARCHIVIST_RECONSTRUCT_PUBLISH", "ARCHIVIST_REPAIR",
                  "ARCHIVIST_SEEK_CIVIC_WORK", "COMMEMORATE_FOSSIL", "EVIDENCE_INSPECT", "SEEK_UNPUBLISHED_SUBJECT",
                  "SUPERSEDE_EVIDENCE_GAIN", "WAIT_ATTENTION", "WARDEN_FORENSICS"),
    "founder": ("CIVIC_CONTRACT", "COMMEMORATE", "FOUNDER_AGREEMENT", "FOUNDER_CONTRACT_FULFILL", "FOUNDER_REPAIR",
                "FOUNDER_SEEK_CIVIC_WORK", "RETURN_EXCHANGE", "WELCOME_NEWCOMER"),
    "quartermaster": ("COLLECT_BUILD_FUEL", "CONSTRUCT_BARTER_STALL", "CONTRACT_BARTER_STALL", "FALLOW_ROTATION",
                      "QUARTERMASTER_CONTRACT_FULFILL", "QUARTERMASTER_CRAFT", "QUARTERMASTER_SEEK_WORK",
                      "QUARTERMASTER_TRADE_FULFILL", "REPAIR_BARTER_STALL", "RETURN_STOREFRONT", "SEEK_CUSTODIAN",
                      "SEEK_DAMAGED_STALL", "STOREFRONT", "SUPPLY_PEER", "TREASURY_BUILD", "TREASURY_HARVEST",
                      "WAIT_TREASURY_BUILD_FUEL"),
    "speaker": ("HERALD_REFRESH_EXCHANGE", "PUBLISH_NOTICE", "SPEAKER_AGREEMENT", "SPEAKER_CONTRACT_FULFILL",
                "SPEAKER_CONTRACT_POST", "SPEAKER_SEEK_CIVIC_WORK"),
    "surveyor": ("SURVEYOR_CONTRACT_FULFILL", "SURVEYOR_RECONSTRUCT_PUBLISH", "SURVEYOR_RECONSTRUCT_SUPERSEDE",
                 "SURVEYOR_RECOVER_ATTENTION", "SURVEYOR_RECOVER_RECHARGE", "SURVEYOR_REPAIR",
                 "SURVEYOR_SEEK_USEFUL_WORK", "WARDEN_DEFENSE"),
}
ROLE_STEPS = {role: COMMON_STEPS + _ROLE_ONLY_STEPS.get(role, ()) for role in ROLE_GOAL_KINDS}

_WORLD_ID = re.compile(r"[a-z][a-z0-9_]*\.[A-Za-z0-9][A-Za-z0-9._:-]{0,126}")
_UNFINISHED = ("pending", "active", "suspended", "resumable")
_TERMINAL = ("done", "blocked")
_KEYS = frozenset(("goal_id", "target", "steps", "cites", "reason_code"))


@dataclass(frozen=True)
class GoalSpec:
    goal_id: str
    target: str | None  # "entity", "room" or None
    verbs: tuple[str, ...]  # completion verbs this role may use
    objectives: tuple[str, ...]  # charter objectives the goal serves
    needs: tuple[str, ...]


@dataclass(frozen=True)
class GoalProposal:
    goal_id: str
    target_room: str | None
    target_id: str | None
    steps: tuple[str, ...]
    cites: tuple[str, ...]
    reason_code: str


def catalog(role: str) -> dict[str, GoalSpec]:
    """The goals this role may be given (catalog version `CATALOG_VERSION`), derived from refresh() and the charter."""
    from .charters import get_charter
    from .roles import role_for
    from .strategy import _OBJECTIVE_NEEDS, GOAL_NEEDS

    try:
        allow = set(role_for(role)["allow"])
    except ValueError:
        return {}
    try:
        charter = get_charter(role)
    except ValueError:
        charter = None
    objectives = [o.key for o in (charter.objectives if charter is not None else ())]
    out = {}
    for goal in ROLE_GOAL_KINDS.get(role, ()):
        verbs = tuple(sorted(GOAL_COMPLETION_VERBS.get(goal, set()) & allow))
        if not verbs:
            continue
        needs = tuple(GOAL_NEEDS.get(goal, ()))
        served = tuple(k for k in objectives if set(_OBJECTIVE_NEEDS.get(k, ())) & set(needs))
        out[goal] = GoalSpec(goal, GOAL_TARGETS.get(goal), verbs, served, needs)
    return out


def observation_cite(canonical: Mapping | None) -> str | None:
    """The cite ID of the current observation: `o<sequence>`."""
    seq = (canonical or {}).get("sequence")
    return f"o{seq}" if type(seq) is int and seq >= 0 else None


def observed_ids(canonical: Mapping | None) -> set[str]:
    """World IDs the current observation names: the room, its exits, entities and affordance targets."""
    canonical = canonical or {}
    loc = canonical.get("location") or {}
    ids = {loc.get("room_id")}
    ids.update(e.get("to_room_id") for e in loc.get("exits") or [] if isinstance(e, dict))
    ids.update(e.get("entity_id") for e in loc.get("entities") or [] if isinstance(e, dict))
    ids.update(a.get("target_id") for a in canonical.get("affordances") or [] if isinstance(a, dict))
    return {i for i in ids if isinstance(i, str) and i}


def goal_schema(goal_ids: Iterable[str], step_ids: Iterable[str], cite_ids: Iterable[str]) -> dict:
    """The response_format. Goals, steps, cites and reason codes are pinned enums, so local decoding can't invent one."""
    ident = {"type": "string", "maxLength": 128}
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["goal_id", "target", "steps", "cites", "reason_code"],
        "properties": {
            "goal_id": {"type": "string", "enum": list(goal_ids)},
            "target": {"type": "object", "additionalProperties": False, "properties": {"id": ident, "room": ident}},
            "steps": {"type": "array", "minItems": 1, "maxItems": MAX_STEPS,
                      "items": {"type": "string", "enum": list(step_ids)}},
            "cites": {"type": "array", "minItems": 1, "maxItems": MAX_CITES,
                      "items": {"type": "string", "enum": list(cite_ids)}},
            "reason_code": {"type": "string", "enum": list(REASON_CODES)},
        },
    }
    # llama-server takes response_format type text, json_object or json_schema; a bare schema is refused.
    return {"type": "json_schema", "json_schema": {"name": "noema_goal_proposal", "strict": True, "schema": schema}}


def _strs(value: object, limit: int) -> bool:
    return (isinstance(value, list) and 0 < len(value) <= limit
            and all(isinstance(v, str) and 0 < len(v) <= 128 for v in value))


def validate(
    raw: object,
    *,
    role: str,
    facts: Iterable[Any],
    current_seq: int,
    canonical: Mapping | None,
    agenda_steps: Iterable[AgendaStep] = (),
    is_pending: Callable[[str, str | None], bool] | None = None,
    default_rooms: Mapping[str, str] | None = None,
) -> tuple[GoalProposal | None, str | None]:
    """Return (proposal, None) or (None, the first rule it breaks). Rules are checked in `RULES`-like order."""
    # Extra keys are ignored and never kept, as for T-4 turn choices (cloud_first replies are free text).
    if (not isinstance(raw, dict) or not raw or not isinstance(raw.get("goal_id"), str)
            or not _strs(raw.get("steps"), MAX_STEPS) or not _strs(raw.get("cites"), MAX_CITES)
            or not isinstance(raw.get("target", {}), dict)):
        return None, "shape"
    goal = raw["goal_id"]
    if goal not in GOAL_COMPLETION_VERBS:
        return None, "unknown_goal"
    spec = catalog(role).get(goal)
    if spec is None:
        return None, "role_not_allowed"
    known_steps = set(ROLE_STEPS.get(role, ()))
    if any(step not in known_steps for step in raw["steps"]):
        return None, "unknown_step"

    obs = observation_cite(canonical)
    by_id = {f.id: f for f in facts}
    seq = int(current_seq or 0)
    cited_text = []
    for cite in raw["cites"]:
        if cite == obs:
            continue
        fact = by_id.get(cite)
        if fact is None:
            return None, "bad_cite"
        if not isinstance(fact.seq, int) or seq - fact.seq > FACT_MAX_AGE_SEQS:
            return None, "stale_cite"
        cited_text.append(fact.text)
    here = observed_ids(canonical) if obs in raw["cites"] else set()

    def grounded(value: str) -> bool:
        if not _WORLD_ID.fullmatch(value):
            return False
        return value in here or any(
            re.search(r"(?<![A-Za-z0-9._:-])" + re.escape(value) + r"(?![A-Za-z0-9_:-]|\.[A-Za-z0-9])", text)
            for text in cited_text)

    target = raw.get("target") or {}
    want_id, want_room = target.get("id"), target.get("room")
    target_id = target_room = None
    if spec.target == "entity":
        if not isinstance(want_id, str) or not want_id:
            return None, "missing_target"
        if not grounded(want_id) or (want_room is not None and (not isinstance(want_room, str) or not grounded(want_room))):
            return None, "unknown_target"
        room_now = ((canonical or {}).get("location") or {}).get("room_id")
        target_id = want_id
        target_room = want_room or (room_now if want_id in here else None)
        if target_room is None:
            return None, "missing_target"  # an entity seen only in a fact needs the fact's room too
    elif spec.target == "room":
        if not isinstance(want_room, str) or not want_room:
            return None, "missing_target"
        if not grounded(want_room):
            return None, "unknown_target"
        target_room = want_room
    else:
        rooms = {**FIXED_ROOMS, **(default_rooms or {})}
        if goal == "RESTOCK_STALL" and goal not in rooms:
            from .shop_planner import storefront_room

            rooms[goal] = storefront_room(None)
        target_room = rooms.get(goal)

    if raw.get("reason_code") not in REASON_CODES:
        return None, "reason_code"
    key = (goal, target_room, target_id)
    if any(s.status in _UNFINISHED and (s.goal_kind, s.target_room, s.target_id) == key for s in agenda_steps):
        return None, "duplicate_pending"
    if is_pending is not None and is_pending(goal, target_id):
        return None, "duplicate_pending"
    return GoalProposal(goal, target_room, target_id, tuple(dict.fromkeys(raw["steps"])), tuple(dict.fromkeys(raw["cites"])),
                        raw["reason_code"]), None


class GoalPlanner:
    """Asks the model for the next goal at a goal boundary, and adopts it only if the validator accepts it."""

    def __init__(self, mind_dir: str | os.PathLike) -> None:
        self.mind_dir = Path(mind_dir)
        self.counts: dict[str, int] = {}
        self._seen_terminal: set[str] | None = None
        self._last_turn: int | None = None

    def _bump(self, key: str) -> None:
        self.counts[key] = self.counts.get(key, 0) + 1

    def maybe_plan(self, adapter: Any, canonical: Mapping, manager: Any, *, role: str, seq: int,
                   turn: int) -> AgendaStep | None:
        """Plan at a boundary: no active goal (at most once per cooldown), or a goal newly completed or blocked."""
        if getattr(manager, "_binding_required", False) and not getattr(manager, "_binding_verified", False):
            return None  # an unverified world binding never gets new goals
        active = manager.active_step(int(seq), observed_budgets=(canonical or {}).get("resources"))
        terminal = {s.step_id for s in manager.steps if s.status in _TERMINAL}
        ended = terminal - self._seen_terminal if self._seen_terminal is not None else set()
        self._seen_terminal = terminal
        turn = int(turn)
        if self._last_turn is not None and turn < self._last_turn:
            self._last_turn = turn  # turn counters are session-local
        cooling = self._last_turn is not None and turn - self._last_turn < COOLDOWN_TURNS
        if not ended and (active is not None or cooling):
            return None
        self._last_turn = turn
        try:
            return self.propose(adapter, canonical, manager, role=role, seq=int(seq))
        except Exception as exc:
            self._bump("error")
            self._log({"ts": round(time.time(), 3), "role": role, "seq": int(seq), "decision": "error",
                       "error": type(exc).__name__})
            return None

    def propose(self, adapter: Any, canonical: Mapping, manager: Any, *, role: str, seq: int) -> AgendaStep | None:
        """One model call. Returns the adopted step, or None when nothing changed."""
        from .grounded_speech import eligible_facts
        from .shop_planner import storefront_room

        cat = catalog(role)
        if not cat:
            return None
        facts = [f for f in eligible_facts(getattr(adapter, "memory", None), limit=MAX_FACTS)
                 if isinstance(f.seq, int) and seq - f.seq <= FACT_MAX_AGE_SEQS]
        obs = observation_cite(canonical)
        cite_ids = [f.id for f in facts] + ([obs] if obs else [])
        steps = ROLE_STEPS.get(role, ())
        default_rooms = {**FIXED_ROOMS, "RESTOCK_STALL": storefront_room(getattr(adapter, "world_map", None))}
        system = (
            "You choose the next goal for a NOEMA resident. Pick ONE goal from the catalog. Ground it: every target "
            "must be named in the current observation or in a fact you cite, and you must cite each source by id. "
            "List the playbook steps you expect, in order. Give a reason code: "
            + "; ".join(f"{c} = {MEANINGS[c]}" for c in REASON_CODES)
            + ". Reply ONLY with JSON {\"goal_id\", \"target\": {\"id\", \"room\"}, \"steps\", \"cites\", "
              "\"reason_code\"}."
        )
        loc = (canonical or {}).get("location") or {}
        user = json.dumps({
            "role": role,
            "catalog_version": CATALOG_VERSION,
            "catalog": [{"goal_id": s.goal_id, "target": s.target, "default_room": default_rooms.get(s.goal_id),
                         "objectives": list(s.objectives), "needs": list(s.needs)} for s in cat.values()],
            "agenda": [{"goal_id": s.goal_kind, "room": s.target_room, "target": s.target_id, "status": s.status}
                       for s in manager.steps if s.status in _UNFINISHED],
            "outcomes": [{"goal_id": s.goal_kind, "status": s.status, "reason": s.blocked_reason}
                         for s in manager.steps if s.status in _TERMINAL],
            "facts": [{"id": f.id, "text": f.text, "age": seq - f.seq} for f in facts],
            "observation": {"id": obs, "room": loc.get("room_id"), "ids": sorted(observed_ids(canonical)),
                            "resources": (canonical or {}).get("resources") or {}},
            "steps": list(steps),
        }, sort_keys=True, default=str)
        raw, error = self._ask(adapter, system, user, goal_schema(list(cat), steps, cite_ids))
        row: dict[str, Any] = {"ts": round(time.time(), 3), "role": role, "seq": seq,
                               "catalog_version": CATALOG_VERSION}
        if error is None and not raw:
            error = "no_reply"  # every backend failed and _chat returned {}: not the model breaking a rule
        if error is not None:
            decision = {"abstain": "abstained", "no_reply": "no_reply"}.get(error, "error")
            self._bump(decision)
            self._log({**row, "decision": decision, **({"error": error} if decision == "error" else {})})
            return None
        journal = getattr(adapter, "outcome_journal", None)
        proposal, rule = validate(raw, role=role, facts=facts, current_seq=seq, canonical=canonical,
                                  agenda_steps=manager.steps, is_pending=_journal_check(journal, canonical, cat),
                                  default_rooms=default_rooms)
        proposal_log = {k: raw[k] for k in sorted(_KEYS) if k in raw} if isinstance(raw, dict) else None
        if proposal is None:
            self._bump(f"rejected:{rule}")
            self._log({**row, "decision": "rejected", "rule": rule, "proposal": proposal_log})
            return None
        step = AgendaStep(
            goal_kind=proposal.goal_id, target_room=proposal.target_room, target_id=proposal.target_id,
            created_seq=seq, expires_seq=seq + STEP_TTL_SEQS, priority=PLANNED_PRIORITY,
            milestones={name: "pending" for name in proposal.steps},
            evidence={"label": "INFERRED", "reason": "goal_planner:" + proposal.reason_code,
                      "basis": ",".join(proposal.cites), "sequence": seq},
        )
        if not manager.adopt(step, current_seq=seq, observed_budgets=(canonical or {}).get("resources")):
            self._bump("not_adopted")
            self._log({**row, "decision": "not_adopted", "goal_id": proposal.goal_id, "proposal": proposal_log})
            return None
        self._bump("accepted")
        self._log({**row, "decision": "accepted", "goal_id": proposal.goal_id, "target_room": proposal.target_room,
                   "target_id": proposal.target_id, "steps": list(proposal.steps), "cites": list(proposal.cites),
                   "reason_code": proposal.reason_code, "step_id": step.step_id})
        if getattr(adapter, "mind_dir", None) is not None and hasattr(manager, "save"):
            manager.save(adapter.mind_dir, held_tracks=getattr(adapter, "held_tracks", []),
                         build_room=getattr(adapter, "build_room", None), updated_seq=seq)
        return step

    @staticmethod
    def _ask(adapter: Any, system: str, user: str, fmt: dict) -> tuple[Any, str | None]:
        from .inference_scheduler import SchedulerAbstain
        from .orin_adapter import inference_class_scope

        # The proposal is not the turn's decision: put the turn's model flags back so health and stats stay honest.
        saved = {k: getattr(adapter, k, False) for k in ("_last_local", "_last_local_s1", "_last_remote")}
        try:
            with inference_class_scope(adapter, "goal"):
                return adapter._chat(system, user, num_predict=GOAL_TOKENS, response_format=fmt), None
        except SchedulerAbstain:
            return None, "abstain"
        except Exception as exc:
            return None, type(exc).__name__
        finally:
            for k, v in saved.items():
                try:
                    setattr(adapter, k, v)
                except Exception:
                    pass

    def _log(self, row: dict) -> None:
        """Append one private row (0600). Past `LOG_MAX_BYTES`, keep only the newest half first."""
        line = json.dumps(row, sort_keys=True, default=str) + "\n"
        path = self.mind_dir / LOG_NAME
        try:
            self.mind_dir.mkdir(parents=True, exist_ok=True)
            try:
                size = path.stat().st_size
            except FileNotFoundError:
                size = 0
            if size + len(line.encode()) > LOG_MAX_BYTES:
                kept, total = [], 0
                for old in reversed(path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)):
                    total += len(old.encode())
                    if total > LOG_MAX_BYTES // 2:
                        break
                    kept.append(old)
                tmp = path.with_name(path.name + ".tmp")
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.writelines(reversed(kept))
                os.replace(tmp, path)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(line)
        except OSError:
            pass  # the log never blocks a turn


def _journal_check(journal: Any, canonical: Mapping, cat: Mapping[str, GoalSpec]):
    """A goal is pending in the journal when any of its completion verbs on that target is an unsettled one-shot."""
    if journal is None or not hasattr(journal, "is_pending"):
        return None

    def check(goal: str, target_id: str | None) -> bool:
        spec = cat.get(goal)
        if spec is None or target_id is None:
            return False
        return any(journal.is_pending(dict(canonical or {}),
                                      types.SimpleNamespace(action=verb, target_id=target_id, arguments={}), None)
                   for verb in spec.verbs)

    return check


def proposal_validity(mind_dir: str | os.PathLike) -> dict:
    """The R9 rubric's GoalProposal validity rate (TELEMETRY), from the private proposal log.

    Only model answers count: accepted, not_adopted (valid, but the agenda had no room) and rejected. An abstain,
    an empty reply or an error is no answer, so it is reported apart and never lowers the rate.
    """
    valid = accepted = no_answer = 0
    rejected: dict[str, int] = {}
    try:
        lines = (Path(mind_dir) / LOG_NAME).read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        decision = row.get("decision") if isinstance(row, dict) else None
        if decision in ("accepted", "not_adopted"):
            valid += 1
            accepted += decision == "accepted"
        elif decision == "rejected":
            rule = row.get("rule") if row.get("rule") in RULES else "unknown"
            rejected[rule] = rejected.get(rule, 0) + 1
        elif decision in ("abstained", "no_reply", "error"):
            no_answer += 1
    answers = valid + sum(rejected.values())
    if answers == 0:
        return {"status": "NOT_COMPUTABLE", "label": "TELEMETRY", "value": None, "reason": "no_model_answers",
                "no_answer": no_answer}
    return {"status": "OBSERVED", "label": "TELEMETRY", "value": round(valid / answers, 4), "answers": answers,
            "valid": valid, "accepted": accepted, "rejected": rejected, "no_answer": no_answer,
            "catalog_version": CATALOG_VERSION}


def from_env(env: Mapping[str, str], mind_dir: str | os.PathLike) -> GoalPlanner | None:
    """The planner for this resident, or None unless `NOEMA_GOAL_PLANNER=1`."""
    if env.get(FLAG, "0").strip() != "1":
        return None
    return GoalPlanner(mind_dir)
