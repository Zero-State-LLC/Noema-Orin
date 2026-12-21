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

**Boundary capture (T-9, D-138).** At every boundary, asked or not, the planner's input is written to
`mind/goal_boundaries.jsonl` (0600, bounded), so a candidate model's GoalProposal validity can be scored offline
(`goal_replay`). On by default, `NOEMA_GOAL_BOUNDARY_LOG=0` turns it off. Capturing never asks a model and never
changes the agenda: with the planner off, the capture-only planner's one extra `active_step` poll runs just before
the `needs_refresh` poll at the same sequence, and polling is pure. A case holds what the live planner reads: the
fresh facts with their text, the observation's IDs and budgets, the agenda, and the journal's pending one-shots.
It is private cognition (R8): never synced, never in telemetry, never read into model context off the box.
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
PROMPT_VERSION = 4  # 2: target slots pinned to grounded world IDs, slot and observation-cite guidance (D-175)
# 3: an entity slot holds only targets its goal's verbs are offered for, and an entity goal with no target leaves
#    the goal menu (D-177). A case captured before D-177 records no offered targets and keeps version 2's target slots.
# 4: show the observation cite and pin it for room-only menus with no other grounding source (D-186).
GOAL_TOKENS = 400  # the R3 `goal` class cap
MAX_FACTS = 12
FACT_MAX_AGE_SEQS = 160  # four step TTLs: older facts no longer ground a new goal
MAX_STEPS = 6  # the charter objective default (`ObjectiveDescriptor.max_steps`)
MAX_CITES = 4
COOLDOWN_TURNS = 10  # AGENDA_REFRESH_TURNS: an empty agenda asks at most once per refresh period
PLANNED_PRIORITY = 1.0
LOG_NAME = "goal_proposals.jsonl"
LOG_MAX_BYTES = 256 * 1024
BOUNDARY_FLAG = "NOEMA_GOAL_BOUNDARY_LOG"
BOUNDARY_LOG = "goal_boundaries.jsonl"
BOUNDARY_LOG_MAX_BYTES = 1024 * 1024
CASE_VERSION = 1
TARGET_FAILURES = (
    "no_target", "room_goal_target_in_id", "entity_goal_target_in_room", "entity_room_missing",
    "id_not_a_world_id", "id_observed_not_cited", "id_in_uncited_fact", "id_not_offered", "id_no_goal_affordance",
    "room_not_a_world_id", "room_observed_not_cited", "room_in_uncited_fact", "room_not_offered", "other",
)
RULES = ("shape", "unknown_goal", "role_not_allowed", "missing_target", "unknown_target", "unknown_step",
         "bad_cite", "stale_cite", "reason_code", "duplicate_pending")

# The goals refresh() binds to a target, and what kind. The rest take a fixed or derived room, or none.
GOAL_TARGETS = {"REPAIR_INFRA": "entity", "INSPECT_SCAR": "room"}
FIXED_ROOMS = {"CRAFT_FOR_FLEET": "room.civic-exchange", "POST_CONTRACT": "room.civic-exchange",
               "HERALD_DIGEST": "room.civic-exchange"}
# D-177: an entity goal's observed target must be one an affordance with one of these verbs is offered for. They are
# the verbs refresh() (via shared_work) and propose_projects bind the goal through: never a contract, a player or a room.
TARGET_VERBS = {"REPAIR_INFRA": frozenset({"REPAIR", "RESTORE", "REMEDIATE"})}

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


def offered_targets(canonical: Mapping | None, goals: Iterable[str]) -> dict[str, list[str]] | None:
    """For each entity goal, the IDs the observation offers one of its `TARGET_VERBS` for, available or not (D-177).

    None when the observation carries no affordances, so it cannot say. The engine offers REPAIR on exactly the
    entities it would repair.
    """
    affordances = (canonical or {}).get("affordances")
    if not isinstance(affordances, list):
        return None
    out = {}
    for goal in goals:
        verbs = TARGET_VERBS.get(goal, frozenset())
        out[goal] = sorted({a["target_id"] for a in affordances
                            if isinstance(a, dict) and str(a.get("action") or "").upper() in verbs
                            and isinstance(a.get("target_id"), str) and a["target_id"]})
    return out


def goal_schema(goal_ids: Iterable[str], step_ids: Iterable[str], cite_ids: Iterable[str], *,
                target_ids: Iterable[str] | None = None, target_rooms: Iterable[str] | None = None,
                max_cites: int = MAX_CITES) -> dict:
    """The response_format. Goals, steps, cites and reason codes are pinned enums, so local decoding can't invent one.

    Given `target_ids` or `target_rooms`, that target slot is pinned too, and left out when there is nothing to pin.
    """
    ident = {"type": "string", "maxLength": 128}
    target = {"id": ident, "room": ident}
    for key, values in (("id", target_ids), ("room", target_rooms)):
        if values is not None:
            values = list(values)
            if values:
                target[key] = {"type": "string", "enum": values}
            else:
                del target[key]
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["goal_id", "target", "steps", "cites", "reason_code"],
        "properties": {
            "goal_id": {"type": "string", "enum": list(goal_ids)},
            "target": {"type": "object", "additionalProperties": False, "properties": target},
            "steps": {"type": "array", "minItems": 1, "maxItems": MAX_STEPS,
                      "items": {"type": "string", "enum": list(step_ids)}},
            "cites": {"type": "array", "minItems": 1, "maxItems": max_cites,
                      "items": {"type": "string", "enum": list(cite_ids)}},
            "reason_code": {"type": "string", "enum": list(REASON_CODES)},
        },
    }
    # llama-server takes response_format type text, json_object or json_schema; a bare schema is refused.
    return {"type": "json_schema", "json_schema": {"name": "noema_goal_proposal", "strict": True, "schema": schema}}


def _strs(value: object, limit: int) -> bool:
    return (isinstance(value, list) and 0 < len(value) <= limit
            and all(isinstance(v, str) and 0 < len(v) <= 128 for v in value))


def _named_in(value: str, text: str) -> bool:
    """Whether fact `text` names world ID `value` as a whole ID."""
    return re.search(r"(?<![A-Za-z0-9._:-])" + re.escape(value) + r"(?![A-Za-z0-9_:-]|\.[A-Za-z0-9])", text) is not None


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
    goal_targets: Mapping[str, Iterable[str]] | None = None,
) -> tuple[GoalProposal | None, str | None]:
    """Return (proposal, None) or (None, the first rule it breaks). Rules are checked in `RULES`-like order.

    `goal_targets` is what `offered_targets` read from the observation; when None, it is read from `canonical`.
    """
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
        return value in here or any(_named_in(value, text) for text in cited_text)

    target = raw.get("target") or {}
    want_id, want_room = target.get("id"), target.get("room")
    target_id = target_room = None
    if spec.target == "entity":
        if not isinstance(want_id, str) or not want_id:
            return None, "missing_target"
        if not grounded(want_id) or (want_room is not None and (not isinstance(want_room, str) or not grounded(want_room))):
            return None, "unknown_target"
        offered = goal_targets if goal_targets is not None else offered_targets(canonical, [goal])
        if offered is not None and want_id in observed_ids(canonical) and want_id not in set(offered.get(goal) or ()):
            return None, "unknown_target"  # observed, but nothing that completes this goal is offered for it (D-177)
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


SYSTEM = (
    "You choose the next goal for a NOEMA resident. Pick ONE goal from the catalog. Ground it: every target "
    "must be named in the current observation or in a fact you cite, and you must cite each source by id. "
    "The observation is a source: its id is observation.id, so a target taken from observation.ids needs "
    "observation.id in cites. A goal whose catalog target is \"room\" puts the room in target.room. One whose "
    "target is \"entity\" puts the entity in target.id, and its room in target.room when it is not in the "
    "current room. A goal with no target takes an empty target. "
    "List the playbook steps you expect, in order. Give a reason code: "
    + "; ".join(f"{c} = {MEANINGS[c]}" for c in REASON_CODES)
    + ". Reply ONLY with JSON {\"goal_id\", \"target\": {\"id\", \"room\"}, \"steps\", \"cites\", "
      "\"reason_code\"}."
)
_ID_RUN = re.compile(r"(?<![A-Za-z0-9._:-])[A-Za-z0-9._:-]+")
_ASCII_ALNUM = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")


def grounding_candidates(text: str) -> set[str]:
    """Every value `validate` could ground in `text`: a run of ID characters, or the run cut before a `.` that no
    letter or digit follows. The validator's own pattern still decides; this only has to miss nothing."""
    out = set()
    for match in _ID_RUN.finditer(text or ""):
        run = match.group(0)
        ends = [len(run)] + [i for i, ch in enumerate(run)
                             if ch == "." and (i + 1 == len(run) or run[i + 1] not in _ASCII_ALNUM)]
        out.update(run[:i] for i in ends if _WORLD_ID.fullmatch(run[:i]))
    return out


def _plain(value: Any) -> Any:
    """`value` as it reads back from a JSON log, so a replayed prompt dumps to the same text."""
    return json.loads(json.dumps(value, sort_keys=True, default=str))


def boundary_case(adapter: Any, canonical: Mapping, manager: Any, *, role: str, seq: int,
                  pending: bool = True) -> dict | None:
    """Everything the planner reads at one boundary, as plain data. None when the role has no catalog.

    `planner_prompt(case)` rebuilds the live prompt and `validate_case(raw, case)` the live verdict. With `pending`,
    the journal's unsettled one-shots are resolved now for each entity goal and each ID a proposal could ground,
    since the journal itself is not kept.
    """
    from .grounded_speech import eligible_facts
    from .shop_planner import storefront_room

    cat = catalog(role)
    if not cat:
        return None
    seq = int(seq)
    facts = [f for f in eligible_facts(getattr(adapter, "memory", None), limit=MAX_FACTS)
             if isinstance(f.seq, int) and seq - f.seq <= FACT_MAX_AGE_SEQS]
    loc = (canonical or {}).get("location") or {}
    ids = sorted(observed_ids(canonical))
    offered = offered_targets(canonical, [goal for goal, spec in sorted(cat.items()) if spec.target == "entity"])
    held: list[list[str]] = []
    check = _journal_check(getattr(adapter, "outcome_journal", None), canonical, cat) if pending else None
    if check is not None:
        candidates = sorted(set(ids).union(*(grounding_candidates(f.text) for f in facts)))
        held = [[goal, target] for goal, spec in sorted(cat.items()) if spec.target == "entity"
                for target in candidates if check(goal, target)]
    log = getattr(adapter, "transition_log", None)
    session = getattr(log, "session", None) if log is not None else None
    return {
        "v": CASE_VERSION,
        "role": role,
        "seq": seq,
        "catalog_version": CATALOG_VERSION,
        "session": session if isinstance(session, str) else None,
        "facts": [{"id": f.id, "seq": f.seq, "text": f.text} for f in facts],
        "observation": {"id": observation_cite(canonical), "room": loc.get("room_id"), "ids": ids,
                        "resources": _plain((canonical or {}).get("resources") or {}),
                        **({} if offered is None else {"goal_targets": offered})},
        "agenda": [{"goal_id": s.goal_kind, "room": s.target_room, "target": s.target_id, "status": s.status}
                   for s in manager.steps if s.status in _UNFINISHED],
        "outcomes": [{"goal_id": s.goal_kind, "status": s.status, "reason": s.blocked_reason}
                     for s in manager.steps if s.status in _TERMINAL],
        "default_rooms": {**FIXED_ROOMS, "RESTOCK_STALL": storefront_room(getattr(adapter, "world_map", None))},
        "pending": held,
    }


def planner_prompt(case: Mapping[str, Any]) -> tuple[str, str, dict]:
    """(system, user, response_format): what the planner sends the model for this case."""
    role, seq = case["role"], int(case["seq"])
    cat = catalog(role)
    steps = ROLE_STEPS.get(role, ())
    default_rooms = case.get("default_rooms") or {}
    obs = case.get("observation") or {}
    facts = case.get("facts") or []
    cite_ids = [f["id"] for f in facts] + ([obs["id"]] if obs.get("id") else [])
    user = json.dumps({
        "role": role,
        "catalog_version": CATALOG_VERSION,
        "catalog": [{"goal_id": s.goal_id, "target": s.target, "default_room": default_rooms.get(s.goal_id),
                     "objectives": list(s.objectives), "needs": list(s.needs)} for s in cat.values()],
        "agenda": list(case.get("agenda") or []),
        "outcomes": list(case.get("outcomes") or []),
        "facts": [{"id": f["id"], "text": f["text"], "age": seq - f["seq"]} for f in facts],
        "observation": {"id": obs.get("id"), "room": obs.get("room"), "ids": list(obs.get("ids") or []),
                        "resources": obs.get("resources") or {}},
        "steps": list(steps),
    }, sort_keys=True, default=str)
    pin, goals, rooms = {}, list(cat), []
    if any(spec.target for spec in cat.values()):
        ids, rooms = target_candidates(case)
        pin = {"target_ids": ids, "target_rooms": rooms}
        if not ids:  # no entity goal can validate without a target (D-177)
            goals = [goal for goal in goals if cat[goal].target != "entity"] or goals
    system = SYSTEM
    kinds = {cat[goal].target for goal in goals}
    obs_id = obs.get("id")
    if kinds & {"room", "entity"} and isinstance(obs_id, str) and re.fullmatch(r"o[0-9]+", obs_id):
        system += (f' For a target from observation.room or observation.ids, use "cites": ["{obs_id}"].'
                   ' Add the fact id too if a fact supplies another target field.')
        # Only require the observation when every goal needs a room and no fact can name one.
        # A mixed menu may also offer a targetless goal grounded entirely in facts.
        if kinds == {"room"} and rooms and not any(
                _named_in(room, str(fact.get("text") or "")) for fact in facts for room in rooms):
            cite_ids = [obs_id]
            pin["max_cites"] = 1
    return system, user, goal_schema(goals, steps, cite_ids, **pin)


def target_candidates(case: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """(entity IDs, room IDs) a target could be grounded in: world IDs the observation or an offered fact names.

    Pinning the target slots to these only stops a model inventing an ID. The validator still decides, and an
    observed target still needs the observation's cite. When the case records what each entity goal is offered
    (D-177), an observed entity ID is a candidate only if one of them is offered it.
    """
    obs = case.get("observation") or {}
    observed = {v for v in obs.get("ids") or [] if isinstance(v, str)}
    found = set(observed)
    if isinstance(obs.get("room"), str):
        found.add(obs["room"])
    for fact in case.get("facts") or []:
        found |= grounding_candidates(str(fact.get("text") or ""))
    world = sorted(v for v in found if _WORLD_ID.fullmatch(v) and not v.endswith("."))  # no sentence full stop
    ids, rooms = [v for v in world if not v.startswith("room.")], [v for v in world if v.startswith("room.")]
    offered = obs.get("goal_targets")
    if isinstance(offered, dict):
        goals = [goal for goal, spec in catalog(str(case.get("role"))).items() if spec.target == "entity"]
        work = {t for goal in goals for t in offered.get(goal) or () if isinstance(t, str)}
        ids = [v for v in ids if v in work or v not in observed]
    return ids, rooms


def validate_case(raw: object, case: Mapping[str, Any]) -> tuple[GoalProposal | None, str | None]:
    """`validate` on a captured case: the same verdict the live planner gave or would have given."""
    obs = case.get("observation") or {}
    cite = re.fullmatch(r"o(\d+)", str(obs.get("id") or ""))
    canonical = {"sequence": int(cite.group(1)) if cite else None,
                 "location": {"room_id": obs.get("room"),
                              "entities": [{"entity_id": i} for i in obs.get("ids") or []]}}
    facts = [types.SimpleNamespace(id=f.get("id"), seq=f.get("seq"), text=str(f.get("text") or ""))
             for f in case.get("facts") or []]
    agenda = [types.SimpleNamespace(status=s.get("status"), goal_kind=s.get("goal_id"), target_room=s.get("room"),
                                    target_id=s.get("target")) for s in case.get("agenda") or []]
    held = {(g, t) for g, t in case.get("pending") or []}
    offered = obs.get("goal_targets")
    return validate(raw, role=case["role"], facts=facts, current_seq=int(case["seq"]), canonical=canonical,
                    agenda_steps=agenda, is_pending=lambda goal, target: (goal, target) in held,
                    default_rooms=case.get("default_rooms") or {},
                    goal_targets=offered if isinstance(offered, dict) else None)


def target_failure(raw: object, case: Mapping[str, Any]) -> str | None:
    """Why `validate_case` rejected this proposal's target, as one of `TARGET_FAILURES`; None if it did not.

    For counts only (D-175): it names a cause, never a value.
    """
    _proposal, rule = validate_case(raw, case)
    if rule not in ("missing_target", "unknown_target") or not isinstance(raw, dict):
        return None
    spec = catalog(case["role"]).get(raw.get("goal_id"))
    if spec is None:
        return "other"
    target = raw.get("target") or {}
    obs = case.get("observation") or {}
    cites = set(raw.get("cites") or [])
    observed = set(obs.get("ids") or []) | ({obs["room"]} if isinstance(obs.get("room"), str) else set())
    texts = {f.get("id"): str(f.get("text") or "") for f in case.get("facts") or []}

    def where(value: object) -> str | None:
        if value is None or value == "":
            return None
        if not isinstance(value, str) or not _WORLD_ID.fullmatch(value):
            return "not_a_world_id"
        if (value in observed and obs.get("id") in cites) or any(
                _named_in(value, text) for fid, text in texts.items() if fid in cites):
            return "ok"
        if value in observed:
            return "observed_not_cited"
        if any(_named_in(value, text) for text in texts.values()):
            return "in_uncited_fact"
        return "not_offered"

    id_at, room_at = where(target.get("id")), where(target.get("room"))
    if spec.target == "room":
        if room_at is None:
            return "room_goal_target_in_id" if id_at is not None else "no_target"
        return "other" if room_at == "ok" else f"room_{room_at}"
    if id_at is None:
        return "entity_goal_target_in_room" if room_at is not None else "no_target"
    if id_at != "ok":
        return f"id_{id_at}"
    if room_at not in (None, "ok"):
        return f"room_{room_at}"
    offered = obs.get("goal_targets")
    if (isinstance(offered, dict) and target.get("id") in set(obs.get("ids") or [])
            and target.get("id") not in set(offered.get(raw.get("goal_id")) or ())):
        return "id_no_goal_affordance"
    return "entity_room_missing" if room_at is None else "other"


def _append_bounded(path: Path, row: dict, max_bytes: int) -> None:
    """Append one private row (0600). Past `max_bytes`, keep only the newest half first. Never raises OSError."""
    line = json.dumps(row, sort_keys=True, default=str) + "\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            size = 0
        if size + len(line.encode()) > max_bytes:
            kept, total = [], 0
            for old in reversed(path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)):
                total += len(old.encode())
                if total > max_bytes // 2:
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
        pass  # a private log never blocks a turn


class GoalPlanner:
    """Asks the model for the next goal at a goal boundary, and adopts it only if the validator accepts it.

    `ask=False` only captures boundaries (T-9, D-138): it never calls a model and never touches the agenda.
    """

    def __init__(self, mind_dir: str | os.PathLike, *, ask: bool = True, capture: bool = False) -> None:
        self.mind_dir = Path(mind_dir)
        self.ask = bool(ask)
        self.capture = bool(capture)
        self.counts: dict[str, int] = {}
        self._seen_terminal: set[str] | None = None
        self._last_turn: int | None = None

    def _bump(self, key: str) -> None:
        self.counts[key] = self.counts.get(key, 0) + 1

    def maybe_plan(self, adapter: Any, canonical: Mapping, manager: Any, *, role: str, seq: int,
                   turn: int) -> AgendaStep | None:
        """Plan at a boundary: no active goal (at most once per cooldown), or a goal newly completed or blocked."""
        if not self.ask:
            try:
                self._boundary(adapter, canonical, manager, role=role, seq=seq, turn=turn)
            except Exception:
                pass  # capture only: nothing it does may count against, or change, the turn
            return None
        return self._boundary(adapter, canonical, manager, role=role, seq=seq, turn=turn)

    def _boundary(self, adapter: Any, canonical: Mapping, manager: Any, *, role: str, seq: int,
                  turn: int) -> AgendaStep | None:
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
        case = None
        if self.capture:
            try:
                case = boundary_case(adapter, canonical, manager, role=role, seq=int(seq))
                if case is not None:
                    _append_bounded(self.mind_dir / BOUNDARY_LOG, {"ts": round(time.time(), 3), **case},
                                    BOUNDARY_LOG_MAX_BYTES)
            except Exception:
                case = None  # a failed capture never changes the turn
        if not self.ask:
            return None
        try:
            return self.propose(adapter, canonical, manager, role=role, seq=int(seq), case=case)
        except Exception as exc:
            self._bump("error")
            self._log({"ts": round(time.time(), 3), "role": role, "seq": int(seq), "decision": "error",
                       "error": type(exc).__name__})
            return None

    def propose(self, adapter: Any, canonical: Mapping, manager: Any, *, role: str, seq: int,
                case: Mapping[str, Any] | None = None) -> AgendaStep | None:
        """One model call. Returns the adopted step, or None when nothing changed."""
        from .grounded_speech import Fact

        cat = catalog(role)
        if not cat:
            return None
        if case is None:
            case = boundary_case(adapter, canonical, manager, role=role, seq=seq, pending=False)
        facts = [Fact(f["id"], f["text"], f["seq"]) for f in case["facts"]]
        default_rooms = case["default_rooms"]
        system, user, fmt = planner_prompt(case)
        raw, error = self._ask(adapter, system, user, fmt)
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
        _append_bounded(self.mind_dir / LOG_NAME, row, LOG_MAX_BYTES)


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
    """The planner for this resident. It asks a model only with `NOEMA_GOAL_PLANNER=1`; it captures boundaries
    unless `NOEMA_GOAL_BOUNDARY_LOG=0` (D-138). None when it would do neither."""
    ask = env.get(FLAG, "0").strip() == "1"
    capture = env.get(BOUNDARY_FLAG, "1").strip() != "0"
    if not ask and not capture:
        return None
    return GoalPlanner(mind_dir, ask=ask, capture=capture)
