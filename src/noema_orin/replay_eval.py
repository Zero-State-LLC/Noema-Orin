"""Offline replay and evaluation over D-078 transitions (T-6, #399; v1 SPEC R9, work order §4.3).

Everything here is offline: it reads Controller-local transition logs and outcome journals that are
already on disk and never contacts the world, the Gateway or a model server. A *policy* is any
callable that maps a turn context to raw model-style text; the harness scores that text.

- **Split.** Sessions, not turns, are split, so no session leaks across train and held-out. The
  split is a salted SHA-256 of the session id; the salt and share are recorded with every report.
- **Metrics on held-out sessions.** JSON-schema validity of the policy's raw output, and agreement
  with the logged action on turns the world *accepted*. A refused or unknown turn is never a target.
- **Descriptive counts on all logged turns, per role.** Accepted, refused (a verdict on the action),
  world-refused (outage, stale head and other codes that say nothing about the action) and unknown;
  and the model-decided share. Blocked and expired are not in the log and stay NOT_COMPUTABLE.
- **Reports are aggregates only.** No observation, message, target, room or other Player's
  identity is copied into a report (D-079 leaves third-party content under Noema-Specs consent).

Source rows are TELEMETRY (D-078); the replay metrics are INFERRED estimates, not canonical outcomes.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .goal_planner import proposal_validity
from .grounded_speech import citation_survival
from .outcome_memory import compute_useful_outcomes
from .transitions import about_action, iter_session_turns

NOT_COMPUTABLE = "NOT_COMPUTABLE"
OBSERVED = "OBSERVED"
DEFAULT_SPLIT_SALT = "d078-heldout-v1"
DEFAULT_HELDOUT_PCT = 20
DEFAULT_ROLES = {"m01": "founder", "m02": "quartermaster", "m03": "custodian",
                 "m04": "archivist", "m05": "speaker", "m06": "surveyor"}
# Decision sources that are the model's choice (the dashboard's "Local AI" and "Cloud AI").
MODEL_SOURCES = frozenset({"model", "local_s1", "workers_ai"})

# The action shape a turn policy must emit: what `orin_adapter` sends as a proposal.
ACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["action"],
    "additionalProperties": False,
    "properties": {
        "action": {"type": "string", "minLength": 1, "maxLength": 40},
        "target_id": {"type": ["string", "null"], "maxLength": 200},
        "arguments": {"type": "object"},
    },
}

# ---------------------------------------------------------------------------- split


def split_of(session: str, *, salt: str, heldout_pct: int) -> str:
    """'heldout' or 'train' for one session id: sha256(salt:session)[:8] mod 100 < heldout_pct."""
    if not isinstance(heldout_pct, int) or isinstance(heldout_pct, bool) or not 0 <= heldout_pct <= 100:
        raise ValueError("heldout_pct must be an integer from 0 to 100")
    digest = hashlib.sha256(f"{salt}:{session}".encode("utf-8")).digest()
    return "heldout" if int.from_bytes(digest[:8], "big") % 100 < heldout_pct else "train"


def split_descriptor(*, salt: str, heldout_pct: int) -> dict[str, Any]:
    return {"unit": "session", "method": "sha256(salt:session)[:8] mod 100 < heldout_pct",
            "salt": salt, "heldout_pct": heldout_pct}


# --------------------------------------------------------------------------- schema

_SUPPORTED_KEYWORDS = frozenset({
    "type", "enum", "required", "properties", "additionalProperties", "minLength", "maxLength",
    "minimum", "maximum", "items", "maxItems", "minItems", "description", "title",
})
_TYPES: dict[str, Callable[[Any], bool]] = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def schema_errors(value: Any, schema: Mapping[str, Any], path: str = "$") -> list[str]:
    """Validate against the JSON Schema subset the Controller's own schemas use.

    Supported: type (one or a list), enum, required, properties, additionalProperties (bool),
    min/maxLength, minimum/maximum, items, min/maxItems. Any other keyword raises ValueError, so a
    schema this cannot check is never reported as valid.
    """
    unknown = set(schema) - _SUPPORTED_KEYWORDS
    if unknown:
        raise ValueError(f"unsupported JSON Schema keywords: {sorted(unknown)}")
    errors: list[str] = []
    types = schema.get("type")
    if types is not None:
        names = [types] if isinstance(types, str) else list(types)
        if not any(_TYPES[name](value) for name in names):
            return [f"{path}: expected {'/'.join(names)}"]
    if "enum" in schema and not any(value == e and type(value) is type(e) for e in schema["enum"]):
        errors.append(f"{path}: not in enum")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']}")
    if _TYPES["number"](value):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above {schema['maximum']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
        if isinstance(schema.get("items"), Mapping):
            for i, item in enumerate(value):
                errors.extend(schema_errors(item, schema["items"], f"{path}[{i}]"))
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for name in schema.get("required") or []:
            if name not in value:
                errors.append(f"{path}: missing {name}")
        if schema.get("additionalProperties") is False:
            for name in value:
                if name not in props:
                    errors.append(f"{path}: unexpected {name}")
        for name, sub in props.items():
            if name in value:
                errors.extend(schema_errors(value[name], sub, f"{path}.{name}"))
    return errors


def check_schema(schema: Mapping[str, Any]) -> None:
    """Raise ValueError if the schema, at any depth, uses a keyword `schema_errors` cannot check."""
    unknown = set(schema) - _SUPPORTED_KEYWORDS
    if unknown:
        raise ValueError(f"unsupported JSON Schema keywords: {sorted(unknown)}")
    for sub in (schema.get("properties") or {}).values():
        check_schema(sub)
    if isinstance(schema.get("items"), Mapping):
        check_schema(schema["items"])


def parse_strict(raw: Any) -> Any:
    """The whole text must be one JSON value: no prose around it, no trailing data."""
    if not isinstance(raw, str):
        raise ValueError("policy output is not text")
    return json.loads(raw)


# ------------------------------------------------------------------------- policies

Policy = Callable[[Mapping[str, Any]], str]


def _wait(_ctx: Mapping[str, Any]) -> str:
    return json.dumps({"action": "WAIT", "target_id": None, "arguments": {}})


def _repeat_previous(ctx: Mapping[str, Any]) -> str:
    prev = ctx.get("previous_action")
    if not isinstance(prev, Mapping) or not prev.get("action"):
        return _wait(ctx)
    return json.dumps({"action": prev.get("action"), "target_id": prev.get("target_id"),
                       "arguments": prev.get("arguments") or {}})


# Model-free floors: a candidate policy has to beat these before its agreement means anything.
POLICIES: dict[str, Policy] = {"wait": _wait, "repeat-previous": _repeat_previous}


# --------------------------------------------------------------------------- loading


def load_fleet(minds_root: Path, *, roles: Mapping[str, str], stream: bool = False) -> dict[str, dict[str, Any]]:
    """Load roles and turns from each member's mind. Missing minds yield no turns.

    By default, turns are reusable lists. With `stream`, each member's turns are read once on demand.
    """
    fleet: dict[str, dict[str, Any]] = {}
    for member, role in roles.items():
        mind = Path(minds_root) / member / "mind"
        turns = iter_session_turns(mind) if mind.is_dir() else iter(())
        fleet[member] = {"role": role, "turns": turns if stream else list(turns)}
    return fleet


# ------------------------------------------------------------------------ evaluation


def _rate(numerator: int, denominator: int) -> dict[str, Any]:
    if denominator <= 0:
        return {"status": NOT_COMPUTABLE, "value": None, "numerator": numerator, "denominator": denominator}
    return {"status": OBSERVED, "value": round(numerator / denominator, 4),
            "numerator": numerator, "denominator": denominator}


def _key(action: Mapping[str, Any] | None) -> tuple[str, Any]:
    action = action or {}
    return str(action.get("action") or "").upper(), action.get("target_id")


def _outcome_class(outcome: Mapping[str, Any] | None) -> str:
    if outcome is None:
        return "unknown"
    if outcome.get("ok") is True:
        return "accepted"
    return "refused" if about_action(outcome) else "world_refused"


def evaluate_replay(
    fleet: Mapping[str, Mapping[str, Any]],
    policy: Policy,
    *,
    policy_name: str,
    salt: str = DEFAULT_SPLIT_SALT,
    heldout_pct: int = DEFAULT_HELDOUT_PCT,
    schema: Mapping[str, Any] = ACTION_SCHEMA,
    cognition: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Score `policy` on held-out sessions and count outcomes per role. Aggregates only.

    `cognition` is `cognition_metrics()`'s result. Without it the T-7 and T-8 rates say the logs were not read.
    """
    check_schema(schema)  # a schema we cannot fully check must fail the run, not every output
    sessions: set[tuple[str, Any]] = set()
    heldout_sessions: set[tuple[str, Any]] = set()
    heldout_turns = valid = agree = accepted_targets = 0
    by_role: dict[str, dict[str, Any]] = {}

    for member, data in fleet.items():
        role = str(data.get("role") or member)
        stats = by_role.setdefault(role, {"sessions": set(), "turns": 0, "model": 0,
                                          "outcomes": {"accepted": 0, "refused": 0, "world_refused": 0, "unknown": 0}})
        previous: dict[Any, Mapping[str, Any]] = {}
        for t in data.get("turns") or []:
            session = t.get("session")
            sessions.add((member, session))
            stats["sessions"].add(session)
            stats["turns"] += 1
            stats["model"] += t.get("source") in MODEL_SOURCES
            stats["outcomes"][_outcome_class(t.get("outcome"))] += 1

            prior = previous.get(session) if previous.get(session, {}).get("_turn") == (t.get("turn") or 0) - 1 else None
            previous[session] = {**(t.get("action") or {}), "_turn": t.get("turn") or 0}
            if split_of(str(session), salt=salt, heldout_pct=heldout_pct) != "heldout":
                continue
            heldout_sessions.add((member, session))
            heldout_turns += 1
            ctx = {"member": member, "role": role, "obs": t.get("obs"),
                   "previous_action": {k: v for k, v in (prior or {}).items() if k != "_turn"} or None}
            try:
                proposed = parse_strict(policy(ctx))
                ok = not schema_errors(proposed, schema)
            except (ValueError, TypeError):
                proposed, ok = None, False
            valid += ok
            if (t.get("outcome") or {}).get("ok") is True:
                accepted_targets += 1
                agree += ok and _key(proposed) == _key(t.get("action"))

    roles_out = {}
    for role, stats in by_role.items():
        roles_out[role] = {
            "window": "all logged turns",
            "sessions": len(stats["sessions"]),
            "turns": stats["turns"],
            "outcomes": stats["outcomes"],
            "model_decided_share": _rate(stats["model"], stats["turns"]),
            "blocked": {"status": NOT_COMPUTABLE, "reason": "blocked turns are not in the D-078 log"},
            "expired": {"status": NOT_COMPUTABLE, "reason": "expiry is not in the D-078 log"},
        }
    return {
        "schema_version": 1,
        "kind": "offline_replay",
        "source_label": "TELEMETRY",
        "claim_label": "INFERRED",
        "policy": policy_name,
        "split": {**split_descriptor(salt=salt, heldout_pct=heldout_pct),
                  "sessions_total": len(sessions), "sessions_heldout": len(heldout_sessions),
                  "turns_heldout": heldout_turns},
        "metrics": {
            "json_schema_validity": _rate(valid, heldout_turns),
            "agreement_with_accepted": _rate(agree, accepted_targets),
            **{key: dict((cognition or {}).get(key) or _NOT_READ) for key in COGNITION_METRICS},
        },
        "by_role": roles_out,
    }


def useful_outcomes_by_role(minds_root: Path, *, roles: Mapping[str, str]) -> dict[str, Any]:
    """`compute_useful_outcomes` per role from each member's outcome journal.

    Canonical receipts carry no session id, so a per-closed-session count is NOT_COMPUTABLE until
    the journal records one.
    """
    out: dict[str, Any] = {}
    for member, role in roles.items():
        path = Path(minds_root) / member / "mind" / "outcome-journal.json"
        try:
            journal = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            journal = None
        out[role] = {
            "journal": compute_useful_outcomes(journal if isinstance(journal, dict) else None),
            "per_closed_session": {"status": NOT_COMPUTABLE,
                                   "reason": "canonical receipts carry no session id"},
        }
    return out


COGNITION_METRICS = ("goal_proposal_validity", "speech_citation_survival")
_NOT_READ = {"status": NOT_COMPUTABLE, "label": "TELEMETRY", "value": None, "reason": "mind_logs_not_read"}


def cognition_metrics(minds_root: Path, *, roles: Mapping[str, str]) -> dict[str, Any]:
    """T-7's GoalProposal validity and T-8's citation survival, summed over each member's private log.

    Counts only: no goal target, cited id or drafted text leaves the logs. The window is what each bounded
    log still holds, and a member with no log adds nothing.
    """
    goal = {"answers": 0, "valid": 0, "accepted": 0, "no_answer": 0, "members": 0}
    rejected: dict[str, int] = {}
    speech = {"sentences": 0, "kept": 0, "drafts": 0, "drafts_used": 0, "members": 0}
    drops: dict[str, int] = {}
    for member in roles:
        mind = Path(minds_root) / member / "mind"
        g = proposal_validity(mind)
        goal["no_answer"] += int(g.get("no_answer") or 0)
        if g.get("status") == OBSERVED:
            goal["members"] += 1
            for key in ("answers", "valid", "accepted"):
                goal[key] += int(g.get(key) or 0)
            for rule, n in (g.get("rejected") or {}).items():
                rejected[rule] = rejected.get(rule, 0) + int(n)
        c = citation_survival(mind)
        speech["drafts"] += int(c.get("drafts") or 0)
        if c.get("status") == OBSERVED:
            speech["members"] += 1
            for key in ("sentences", "kept", "drafts_used"):
                speech[key] += int(c.get(key) or 0)
            for reason, n in (c.get("drops") or {}).items():
                drops[reason] = drops.get(reason, 0) + int(n)
    window = "rows each bounded private log still holds"
    goal_out = {**_rate(goal["valid"], goal["answers"]), "label": "TELEMETRY", "window": window,
                "accepted": goal["accepted"], "rejected": rejected, "no_answer": goal["no_answer"],
                "members": goal["members"]}
    if goal["answers"] == 0:
        goal_out["reason"] = "no_model_answers"
    speech_out = {**_rate(speech["kept"], speech["sentences"]), "label": "TELEMETRY", "window": window,
                  "drafts": speech["drafts"], "drafts_used": speech["drafts_used"], "drops": drops,
                  "members": speech["members"]}
    if speech["sentences"] == 0:
        speech_out["reason"] = "no_drafted_sentences"
    return {"goal_proposal_validity": goal_out, "speech_citation_survival": speech_out}


# -------------------------------------------------------------------------- hardware


def _stall_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"status": NOT_COMPUTABLE, "reason": "no values"}
    ordered = sorted(values)
    pick = lambda q: round(ordered[max(0, math.ceil(q * len(ordered)) - 1)], 4)  # nearest rank
    return {"p50": pick(0.5), "p95": pick(0.95), "max": round(ordered[-1], 4)}


def _stall_summary(stall_samples: Iterable[Mapping[str, Any]] | None) -> dict[str, Any]:
    """D-144: p50, p95 and max of the named stall measures over the computable `stall_measures sample` lines."""
    rows = [s for s in (stall_samples or ()) if isinstance(s, Mapping) and s.get("status") != NOT_COMPUTABLE]
    rows = [s for s in rows if "label" in s or "interval_s" in s]
    if not rows:
        return {"status": NOT_COMPUTABLE, "reason": "no stall samples"}
    out: dict[str, Any] = {"samples": len(rows)}
    for name in ("runq_wait_share", "allocstall_per_s", "pgscan_direct_per_s"):
        out[name] = _stall_stats([float(v) for v in (_num(s.get(name)) for s in rows) if v is not None])
    busy = []
    for s in rows:
        shares = [_num(d.get("busy_share")) for d in (s.get("disks") or {}).values() if isinstance(d, Mapping)]
        shares = [b for b in shares if b is not None]
        if shares:
            busy.append(max(shares))
    out["max_disk_busy_share"] = _stall_stats(busy)
    return out


def hardware_summary(samples: Iterable[Mapping[str, Any]], *, mem_total_mib: float, useful_outcomes: int,
                     load: Mapping[str, Any] | None,
                     stall_samples: Iterable[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Peak RAM and joules per useful outcome from `{t, mem_available_mib, watts}` samples.

    `load` records what was running while sampling (for v1: six residents plus the kiosk). Energy is
    the trapezoid integral of INA3221 watts over time and needs two or more samples with watts.
    `stall_samples` are lines from `python -m noema_orin.stall_measures sample` (D-144); they add `stall` and
    leave `label` as it was.
    """
    rows = sorted((s for s in samples if isinstance(s.get("t"), (int, float))), key=lambda s: s["t"])
    mems = [float(s["mem_available_mib"]) for s in rows if isinstance(s.get("mem_available_mib"), (int, float))]
    if mems:
        peak = {"status": OBSERVED, "min_available_mib": round(min(mems), 1),
                "peak_used_mib": round(float(mem_total_mib) - min(mems), 1), "samples": len(mems)}
    else:
        peak = {"status": NOT_COMPUTABLE, "reason": "no memory samples"}
    powered = [s for s in rows if isinstance(s.get("watts"), (int, float))]
    if len(powered) >= 2:
        joules = sum((a["watts"] + b["watts"]) / 2.0 * (b["t"] - a["t"]) for a, b in zip(powered, powered[1:]))
        per = round(joules / useful_outcomes, 2) if useful_outcomes > 0 else NOT_COMPUTABLE
        energy = {"status": OBSERVED, "joules": round(joules, 2), "joules_per_useful_outcome": per,
                  "seconds": round(powered[-1]["t"] - powered[0]["t"], 1)}
    else:
        energy = {"status": NOT_COMPUTABLE, "reason": "fewer than two INA3221 power samples"}
    computed = peak["status"] == OBSERVED or energy["status"] == OBSERVED
    return {"label": OBSERVED if computed else NOT_COMPUTABLE, "load": dict(load) if load else None,
            "peak_ram": peak, "energy": energy, "stall": _stall_summary(stall_samples)}


# ---------------------------------------------------------------------------- rubric

# §4.3 additions, scored beside the unchanged M3 rubric so the 2026-12-03 receipt stays comparable.
# Fitness, action counts and tokens are never dimensions.
V1_ADDITION_WEIGHTS = {
    "offline_replay_agreement": 0.4,
    "json_schema_validity": 0.2,
    "goal_proposal_validity": 0.2,
    "peak_ram_headroom": 0.2,
}
# Headroom scores 0 at T-3's RED floor and 1 at its AMBER floor (admission_signals defaults).
_HEADROOM_RED_MIB = 768.0
_HEADROOM_AMBER_MIB = 1536.0


def _num(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


def _clamp01(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 4)


def score_v1_additions(metrics: Mapping[str, Any]) -> dict[str, Any]:
    scores: dict[str, Any] = {}
    for key in ("offline_replay_agreement", "json_schema_validity", "goal_proposal_validity"):
        v = _num(metrics.get(key))
        scores[key] = _clamp01(v) if v is not None else NOT_COMPUTABLE
    mem = _num(metrics.get("min_available_mib"))
    scores["peak_ram_headroom"] = (
        _clamp01((mem - _HEADROOM_RED_MIB) / (_HEADROOM_AMBER_MIB - _HEADROOM_RED_MIB)) if mem is not None
        else NOT_COMPUTABLE)
    observed = sum(V1_ADDITION_WEIGHTS[k] for k, v in scores.items() if v != NOT_COMPUTABLE)
    weighted = sum(V1_ADDITION_WEIGHTS[k] * v for k, v in scores.items() if v != NOT_COMPUTABLE)
    return {
        "weights": dict(V1_ADDITION_WEIGHTS),
        "dimension_scores": scores,
        "observed_weight_fraction": round(observed, 4),
        "weighted_score_full": round(weighted, 4) if abs(observed - 1.0) < 1e-9 else NOT_COMPUTABLE,
        "weighted_score_observed_subset": round(weighted / observed, 4) if observed > 0 else NOT_COMPUTABLE,
    }
