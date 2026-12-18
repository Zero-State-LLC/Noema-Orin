"""T-9 goal-boundary replay (#402; v1 SPEC R9 "GoalProposal validity"; D-138).

Each resident writes the GoalPlanner's input at every goal boundary to `mind/goal_boundaries.jsonl`
(`goal_planner.boundary_case`). This module replays those cases against a policy and scores the answers with the
planner's own validator (`validate_case`), so a candidate model's GoalProposal validity can be measured offline,
before any flag is on.

- **Split.** Only held-out sessions are scored: the D-078 split (`replay_eval.split_of`), keyed by the transition
  log's session. A case with no session, or from an older catalog version, is skipped and counted.
- **Answers.** A reply that is not a JSON object, or a policy that fails, is no answer, as `no_reply` and `error`
  are for the live planner: it is counted apart and never lowers the rate.
- **Where.** A candidate runs on a non-resident `cand-*` slot (R10). The resident slot (`:8081`, D-090) is refused.
- **What leaves.** Counts, rates and latencies only. No fact text, ID, target or prompt is in the report.
"""
from __future__ import annotations

import ipaddress
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

from .goal_planner import (
    BOUNDARY_LOG, CASE_VERSION, CATALOG_VERSION, GOAL_TOKENS, PROMPT_VERSION, ROLE_STEPS, RULES, catalog,
    planner_prompt, target_failure, validate_case,
)
from .reason_codes import REASON_CODES
from .replay_eval import DEFAULT_HELDOUT_PCT, DEFAULT_SPLIT_SALT, _rate, split_descriptor, split_of

# (system, user, response_format, case) -> the reply as a dict, or None for no answer.
GoalPolicy = Callable[[str, str, dict, Mapping[str, Any]], Any]
RESIDENT_PORT = 8081  # D-090: the residents' llama-server
MAX_CASE_BYTES = 64 * 1024


def load_cases(minds_root: Path, *, roles: Mapping[str, str]) -> dict[str, list[dict]]:
    """{member: [case, ...]} from `<minds_root>/<member>/mind/goal_boundaries.jsonl`; torn or foreign lines are dropped."""
    out: dict[str, list[dict]] = {}
    for member in roles:
        try:
            lines = (Path(minds_root) / member / "mind" / BOUNDARY_LOG).read_text(
                encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        cases = []
        for line in lines:
            if len(line) > MAX_CASE_BYTES:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("v") == CASE_VERSION and isinstance(row.get("role"), str):
                cases.append(row)
        out[member] = cases
    return out


def first_untargeted(system: str, user: str, fmt: dict, case: Mapping[str, Any]) -> dict | None:
    """A model-free floor: the role's first goal that needs no target, its first playbook step, citing the
    observation. A candidate has to beat validity this cheap before its rate means much."""
    role = case.get("role")
    goal = next((g for g, spec in catalog(role).items() if spec.target is None), None)
    steps = ROLE_STEPS.get(role, ())
    cite = (case.get("observation") or {}).get("id") or next((f["id"] for f in case.get("facts") or []), None)
    if goal is None or not steps or cite is None:
        return None
    return {"goal_id": goal, "target": {}, "steps": [steps[0]], "cites": [cite], "reason_code": REASON_CODES[0]}


def _is_resident(base_url: str) -> bool:
    parts = urlsplit(base_url if "//" in base_url else "http://" + base_url)
    host = (parts.hostname or "").lower()
    try:
        local = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = False
    return local and (parts.port or 80) == RESIDENT_PORT


def endpoint_policy(base_url: str, model: str, *, timeout: float = 15.0) -> GoalPolicy:
    """Ask a candidate's OpenAI route exactly as the live planner asks the local runtime. Refuses the resident slot."""
    if _is_resident(base_url):
        raise ValueError("resident_slot: run candidates on a cand-* slot, never the residents' :8081 (R10)")
    from .llm_client import call_llama_server

    def ask(system: str, user: str, fmt: dict, _case: Mapping[str, Any]) -> dict | None:
        return call_llama_server(base_url=base_url, model=model, system=system, user=user, response_format=fmt,
                                 max_tokens=max(GOAL_TOKENS, 60), timeout=timeout)

    return ask


def _tally() -> dict[str, Any]:
    return {"valid": 0, "answers": 0, "rejected": Counter(), "no_answer": 0, "target_detail": Counter()}


def _rate_of(t: Mapping[str, Any]) -> dict[str, Any]:
    out = {**_rate(t["valid"], t["answers"]), "rejected": dict(sorted(t["rejected"].items())),
           "no_answer": t["no_answer"], "target_detail": dict(sorted(t["target_detail"].items()))}
    if t["answers"] == 0:
        out["reason"] = "no_model_answers"
    return out


def _quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 4)


def _share(rows_by_member: Mapping[str, list[Any]], limit: int) -> dict[str, list[Any]]:
    """At most `limit` rows, dealt one per member per round, then evenly spaced within each member's log.

    Taking the first `limit` scored m01's role alone. The choice depends only on the cases, so every candidate
    run over the same logs answers the same ones.
    """
    quota = dict.fromkeys(sorted(rows_by_member), 0)
    left = max(0, limit)
    while left and any(quota[m] < len(rows_by_member[m]) for m in quota):
        for m in quota:
            if left and quota[m] < len(rows_by_member[m]):
                quota[m] += 1
                left -= 1
    return {m: [rows_by_member[m][i * len(rows_by_member[m]) // n] for i in range(n)] for m, n in quota.items()}


def evaluate_goal_replay(
    cases_by_member: Mapping[str, list[Mapping[str, Any]]],
    policy: GoalPolicy,
    *,
    policy_name: str,
    salt: str = DEFAULT_SPLIT_SALT,
    heldout_pct: int = DEFAULT_HELDOUT_PCT,
    max_cases: int | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Score `policy` on the held-out boundary cases. Counts only (`INFERRED`: a replay, not a live effect)."""
    total, by_role, skipped = _tally(), {}, Counter()
    loaded = 0
    eligible: dict[str, list[Any]] = {}
    latencies: list[float] = []
    for member in sorted(cases_by_member):
        rows = eligible.setdefault(member, [])
        for case in cases_by_member[member]:
            loaded += 1
            session = case.get("session")
            if case.get("catalog_version") != CATALOG_VERSION:
                skipped["catalog_version"] += 1
                continue
            if not isinstance(session, str) or not session:
                skipped["no_session"] += 1
                continue
            if split_of(session, salt=salt, heldout_pct=heldout_pct) != "heldout":
                skipped["train"] += 1
                continue
            try:
                rows.append((case, planner_prompt(case)))
            except (KeyError, TypeError, ValueError):
                skipped["malformed"] += 1
    if max_cases is not None:
        found = sum(map(len, eligible.values()))
        eligible = _share(eligible, max_cases)
        if over := found - sum(map(len, eligible.values())):
            skipped["max_cases"] = over
    scored = sum(map(len, eligible.values()))
    # Cases captured before D-177 record no offered targets: they keep the old rule and get version 2's request.
    with_targets = sum(isinstance((case.get("observation") or {}).get("goal_targets"), dict)
                       for rows in eligible.values() for case, _prompt in rows)
    for case, (system, user, fmt) in (row for rows in eligible.values() for row in rows):
        role = by_role.setdefault(case["role"], _tally())
        started = clock()
        try:
            raw = policy(system, user, fmt, case)
        except Exception:
            raw = None
        latencies.append(clock() - started)
        if not isinstance(raw, dict) or not raw:
            for t in (total, role):
                t["no_answer"] += 1
            continue
        _proposal, rule = validate_case(raw, case)
        for t in (total, role):
            t["answers"] += 1
            if rule is None:
                t["valid"] += 1
            else:
                t["rejected"][rule if rule in RULES else "unknown"] += 1
        if rule in ("missing_target", "unknown_target"):
            why = target_failure(raw, case)
            for t in (total, role):
                t["target_detail"][why or "other"] += 1
    limit = {} if max_cases is None else {
        "limit": {"max_cases": max_cases, "method": "equal share per member, evenly spaced"}}
    return {
        "schema_version": 1,
        "mode": "goal-replay",
        "evidence_scope": "OFFLINE_GOAL_REPLAY",
        "claim_label": "INFERRED",
        "policy": policy_name,
        "catalog_version": CATALOG_VERSION,
        "prompt_version": PROMPT_VERSION,
        "split": split_descriptor(salt=salt, heldout_pct=heldout_pct),
        "cases": {"loaded": loaded, "scored": scored, "scored_with_goal_targets": with_targets,
                  "skipped": dict(sorted(skipped.items())), **limit},
        "goal_proposal_validity": _rate_of(total),
        "by_role": {r: _rate_of(t) for r, t in sorted(by_role.items())},
        "latency_s": {"n": len(latencies), "p50": _quantile(latencies, 0.5), "p95": _quantile(latencies, 0.95)},
    }
