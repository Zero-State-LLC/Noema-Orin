"""Offline, exact-identity accounting for settled outcomes bound to planned goals.

This is an observational evaluator. It never decides whether a goal caused an outcome or
improved on deterministic refresh. It consumes copied local mind records only.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping

from .agenda import GOAL_COMPLETION_VERBS
from .outcome_memory import USEFUL_OUTCOME_KINDS

MAX_PROPOSAL_BYTES = 256 * 1024
MAX_JOURNAL_BYTES = 700 * 1024
MAX_AGENDA_BYTES = 128 * 1024
MAX_ROWS = 20_000
_STEP_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_RECEIPT_ID = re.compile(r"^[0-9a-f]{64}$")
_GOAL_KIND = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
_ROLES = frozenset(("founder", "quartermaster", "custodian", "archivist", "speaker", "surveyor", "maintenance"))


def _new_group() -> dict[str, Any]:
    return {
        "accepted_proposals": 0,
        "goals_with_settled_receipt": 0,
        "goals_with_useful_receipt": 0,
        "unmatched_goals": 0,
        "no_settled_receipt": 0,
        "useful_receipts": 0,
        "non_useful_receipts": 0,
        "refused_actions": 0,
        "unknown_actions": 0,
        "unsettled_actions": 0,
        "missing_canonical_receipts": 0,
        "malformed_records": 0,
        "identity_conflicts": 0,
    }


def _rate(numerator: int, denominator: int) -> dict[str, Any]:
    if denominator <= 0:
        return {"status": "NOT_COMPUTABLE", "numerator": 0, "denominator": 0, "value": None}
    return {"status": "OBSERVED", "numerator": numerator, "denominator": denominator,
            "value": round(numerator / denominator, 6)}


def _valid_step(value: Any) -> bool:
    return isinstance(value, str) and _STEP_ID.fullmatch(value) is not None


def _valid_receipt(value: Any) -> bool:
    return isinstance(value, str) and _RECEIPT_ID.fullmatch(value) is not None


def _valid_goal(value: Any) -> bool:
    return isinstance(value, str) and _GOAL_KIND.fullmatch(value) is not None and value in GOAL_COMPLETION_VERBS


def _count_map(values: Any, field: str, *, goal_bound_only: bool = False) -> tuple[dict[str, list[dict]], int]:
    """Index records by identity, dropping malformed rows and marking every duplicate identity unsafe."""
    if values is None:
        return {}, 0
    if not isinstance(values, list):
        return {}, 1
    rows: dict[str, list[dict]] = defaultdict(list)
    malformed = 0
    for row in values[:MAX_ROWS]:
        if isinstance(row, dict) and goal_bound_only and row.get("goal_bound") is not True:
            continue
        if not isinstance(row, dict) or not _valid_step(row.get(field)):
            malformed += 1
            continue
        rows[row[field]].append(row)
    malformed += max(0, len(values) - MAX_ROWS)
    return rows, malformed


def evaluate_records(
    proposals: list[Mapping[str, Any]],
    journal: Mapping[str, Any],
    agenda: Mapping[str, Any],
    *,
    role: str,
) -> dict[str, Any]:
    """Evaluate one resident's already-read records; expose aggregate counters only."""
    if not isinstance(role, str) or role not in _ROLES:
        role = "unknown"
    by_goal: dict[str, dict[str, Any]] = {}

    def group(goal: str) -> dict[str, Any]:
        return by_goal.setdefault(goal, _new_group())

    malformed_proposals = 0
    proposal_rows: dict[str, list[dict]] = defaultdict(list)
    for row in proposals[:MAX_ROWS] if isinstance(proposals, list) else []:
        if not isinstance(row, Mapping):
            malformed_proposals += 1
            continue
        if row.get("decision") != "accepted":
            continue
        goal = row.get("goal_id")
        if not _valid_step(row.get("step_id")) or not _valid_goal(goal):
            malformed_proposals += 1
            continue
        proposal_rows[row["step_id"]].append({"goal": goal})

    if not isinstance(proposals, list):
        malformed_proposals += 1
    else:
        malformed_proposals += max(0, len(proposals) - MAX_ROWS)
    journal_rows, malformed_journal = _count_map(journal.get("pending"), "goal_id", goal_bound_only=True)
    agenda_rows, malformed_agenda = _count_map(agenda.get("receipt_steps"), "step_id")

    agenda_id_owners: dict[str, set[str]] = defaultdict(set)
    for owner, rows in agenda_rows.items():
        for arow in rows:
            evidence = arow.get("evidence")
            rid = evidence.get("evidence_id") if isinstance(evidence, Mapping) else None
            if (arow.get("status") == "done" and isinstance(evidence, Mapping)
                    and evidence.get("label") == "OBSERVED" and _valid_receipt(rid)):
                agenda_id_owners[rid].add(owner)

    canonical_raw = journal.get("canonical_receipts")
    canonical_rows: dict[str, list[dict]] = defaultdict(list)
    malformed_canonical_ids: set[str] = set()
    malformed_receipts = 0
    if canonical_raw is not None and not isinstance(canonical_raw, list):
        malformed_receipts += 1
    for row in canonical_raw[:MAX_ROWS] if isinstance(canonical_raw, list) else []:
        if not isinstance(row, dict):
            malformed_receipts += 1
            continue
        rid = row.get("id")
        valid_id = _valid_receipt(rid)
        if (not valid_id
                or type(row.get("useful")) is not bool
                or (row.get("kind") is not None and row.get("kind") not in USEFUL_OUTCOME_KINDS)
                or (row.get("useful") is True and row.get("kind") not in USEFUL_OUTCOME_KINDS)):
            malformed_receipts += 1
            if valid_id:
                malformed_canonical_ids.add(rid)
            continue
        canonical_rows[rid].append(row)
    if isinstance(canonical_raw, list):
        malformed_receipts += max(0, len(canonical_raw) - MAX_ROWS)

    journal_id_owners: dict[str, set[str]] = defaultdict(set)
    for owner, rows in journal_rows.items():
        for jrow in rows:
            if jrow.get("goal_bound") is True and _valid_receipt(jrow.get("id")):
                journal_id_owners[jrow["id"]].add(owner)

    for step_id, proposals_for_step in proposal_rows.items():
        goals = {p["goal"] for p in proposals_for_step}
        duplicated_proposal = len(proposals_for_step) != 1 or len(goals) != 1
        if duplicated_proposal:
            for goal in goals:
                group(goal)["identity_conflicts"] += 1
                group(goal)["malformed_records"] += 1
                group(goal)["unmatched_goals"] += 1
            continue

        goal = next(iter(goals))
        row = group(goal)
        row["accepted_proposals"] += 1
        journal_matches = journal_rows.get(step_id, [])
        agenda_matches = agenda_rows.get(step_id, [])
        journal_ids: set[str] = set()
        journal_states: list[str] = []
        unsafe = False

        for jrow in journal_matches:
            if jrow.get("goal_bound") is not True:
                continue
            rid = jrow.get("id")
            if not _valid_receipt(rid):
                row["malformed_records"] += 1
                unsafe = True
                continue
            journal_ids.add(rid)
            journal_states.append(str(jrow.get("status") or "unknown"))
            if len(journal_rows.get(step_id, [])) > 1 and sum(1 for r in journal_matches if r.get("id") == rid) > 1:
                row["identity_conflicts"] += 1
                unsafe = True

        agenda_ids: set[str] = set()
        for arow in agenda_matches:
            if arow.get("goal_kind") is not None and arow.get("goal_kind") != goal:
                row["identity_conflicts"] += 1
                unsafe = True
            evidence = arow.get("evidence")
            rid = evidence.get("evidence_id") if isinstance(evidence, Mapping) else None
            if (arow.get("status") == "done" and isinstance(evidence, Mapping)
                    and evidence.get("label") == "OBSERVED" and rid is not None):
                if not _valid_receipt(rid):
                    row["malformed_records"] += 1
                    unsafe = True
                else:
                    agenda_ids.add(rid)
        if len(agenda_matches) > 1:
            unsafe = True

        if len(agenda_matches) > 1 or len(agenda_ids) > 1:
            row["identity_conflicts"] += 1
            unsafe = True
        ids = journal_ids | agenda_ids
        if unsafe:
            row["unmatched_goals"] += 1
            row["unknown_actions"] += max(1, len(journal_matches))
            continue
        if not ids:
            row["unmatched_goals"] += 1
            row["no_settled_receipt"] += 1
            row["unknown_actions"] += 1
            continue

        saw_settled = False
        saw_useful = False
        for rid in sorted(ids):
            source_rows = [r for r in journal_matches if r.get("id") == rid and r.get("goal_bound") is True]
            state = source_rows[0].get("status") if source_rows else "accepted"
            receipt_owners = journal_id_owners.get(rid, {step_id}) | agenda_id_owners.get(rid, {step_id})
            if (receipt_owners != {step_id}
                    or len(source_rows) > 1 or len(canonical_rows.get(rid, [])) > 1):
                row["identity_conflicts"] += 1
                row["malformed_records"] += 1
                row["unknown_actions"] += 1
                continue
            if state in ("rejected",):
                if canonical_rows.get(rid):
                    row["identity_conflicts"] += 1
                    row["unknown_actions"] += 1
                    continue
                row["refused_actions"] += 1
                continue
            if state in ("unknown", "abandoned_unknown", None):
                if canonical_rows.get(rid):
                    row["identity_conflicts"] += 1
                row["unknown_actions"] += 1
                continue
            receipts = canonical_rows.get(rid, [])
            if rid in malformed_canonical_ids:
                row["malformed_records"] += 1
                row["unknown_actions"] += 1
                continue
            if state != "accepted":
                row["unknown_actions"] += 1
                continue
            if not receipts and rid in agenda_ids:
                row["missing_canonical_receipts"] += 1
                row["unknown_actions"] += 1
                continue
            if not receipts:
                row["unsettled_actions"] += 1
                continue
            receipt_row = receipts[0]
            saw_settled = True
            if receipt_row["useful"] is True:
                row["useful_receipts"] += 1
                saw_useful = True
            else:
                row["non_useful_receipts"] += 1
        if saw_settled:
            row["goals_with_settled_receipt"] += 1
        if saw_useful:
            row["goals_with_useful_receipt"] += 1

    for goal in set(by_goal):
        by_goal[goal]["useful_rate"] = _rate(by_goal[goal]["goals_with_useful_receipt"],
                                             by_goal[goal]["goals_with_settled_receipt"])
        by_goal[goal]["useful_coverage"] = _rate(by_goal[goal]["goals_with_useful_receipt"],
                                                  by_goal[goal]["accepted_proposals"])

    role_malformed = malformed_proposals + malformed_journal + malformed_agenda + malformed_receipts
    return {
        "by_role": {role: {"by_goal": {g: by_goal[g] for g in sorted(by_goal)},
                           "malformed_proposal_rows": malformed_proposals,
                           "malformed_records": role_malformed}},
        "causal_effect": {"status": "NOT_COMPUTABLE", "reason": "offline linked outcomes are observational"},
    }


def _read_regular(path: Path, root: Path, limit: int) -> bytes:
    if path.is_symlink():
        raise ValueError("symlinked mind record refused")
    resolved = path.resolve(strict=False)
    if resolved != root and root not in resolved.parents:
        raise ValueError("mind record escapes supplied root")
    if not path.exists():
        return b""
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError("mind record is not a bounded regular file")
    return path.read_bytes()


def _json_file(path: Path, root: Path, limit: int) -> tuple[dict, int]:
    raw = _read_regular(path, root, limit)
    if not raw:
        return {}, 0
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}, 1
    return (value, 0) if isinstance(value, dict) else ({}, 1)


def _jsonl_file(path: Path, root: Path) -> tuple[list[dict], int]:
    raw = _read_regular(path, root, MAX_PROPOSAL_BYTES)
    if not raw:
        return [], 0
    rows, malformed = [], 0
    lines = raw.splitlines()
    if len(lines) > MAX_ROWS:
        raise ValueError("too many proposal rows")
    for line in lines:
        try:
            value = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            malformed += 1
            continue
        if isinstance(value, dict):
            rows.append(value)
        else:
            malformed += 1
    return rows, malformed


def evaluate_minds_root(minds_root: str | Path, *, roles: Mapping[str, str]) -> dict[str, Any]:
    """Read bounded mind records below a local root; return aggregate-only evidence."""
    root_arg = Path(minds_root)
    if root_arg.is_symlink() or not root_arg.exists() or not root_arg.is_dir():
        raise ValueError("minds root must be an existing, non-symlink directory")
    root = root_arg.resolve(strict=True)
    merged: dict[str, dict[str, Any]] = {}
    input_errors = 0
    mind_dirs_read = 0
    input_files_expected = 0
    missing_input_files = 0
    for member, role in sorted(roles.items()):
        if not isinstance(member, str) or not member or Path(member).name != member or member in (".", ".."):
            raise ValueError("invalid resident directory name")
        member_dir = root / member
        if member_dir.is_symlink():
            raise ValueError("symlinked resident directory refused")
        if not member_dir.exists():
            input_errors += 1
            continue
        mind = member_dir / "mind"
        if mind.is_symlink():
            raise ValueError("symlinked mind directory refused")
        if not mind.exists() or not mind.is_dir():
            input_errors += 1
            continue
        mind_dirs_read += 1
        paths = (mind / "goal_proposals.jsonl", mind / "outcome-journal.json", mind / "agenda.json")
        input_files_expected += len(paths)
        missing_input_files += sum(not path.exists() for path in paths)
        proposals, bad_lines = _jsonl_file(paths[0], root)
        journal, bad_journal = _json_file(paths[1], root, MAX_JOURNAL_BYTES)
        agenda, bad_agenda = _json_file(paths[2], root, MAX_AGENDA_BYTES)
        report = evaluate_records(proposals, journal, agenda, role=role)
        input_errors += bad_lines + bad_journal + bad_agenda
        for r, payload in report["by_role"].items():
            dest = merged.setdefault(r, {"by_goal": {}, "malformed_proposal_rows": 0, "malformed_records": 0})
            dest["malformed_proposal_rows"] += payload["malformed_proposal_rows"] + bad_lines
            dest["malformed_records"] += payload["malformed_records"] + bad_journal + bad_agenda
            for goal, row in payload["by_goal"].items():
                target = dest["by_goal"].setdefault(goal, _new_group())
                for key, value in row.items():
                    if key in ("useful_rate", "useful_coverage"):
                        continue
                    target[key] = target.get(key, 0) + value
    for payload in merged.values():
        for row in payload["by_goal"].values():
            row["useful_rate"] = _rate(row["goals_with_useful_receipt"], row["goals_with_settled_receipt"])
            row["useful_coverage"] = _rate(row["goals_with_useful_receipt"], row["accepted_proposals"])
        payload["by_goal"] = {g: payload["by_goal"][g] for g in sorted(payload["by_goal"])}
    return {
        "schema_version": 1,
        "mode": "goal-outcomes",
        "evidence_scope": "OFFLINE_GOAL_OUTCOMES",
        "claim_label": "INFERRED",
        "causal_effect": {"status": "NOT_COMPUTABLE", "reason": "offline linked outcomes are observational"},
        "mind_dirs_expected": len(roles),
        "mind_dirs_read": mind_dirs_read,
        "missing_mind_dirs": max(0, len(roles) - mind_dirs_read),
        "input_files_expected": input_files_expected,
        "input_files_present": input_files_expected - missing_input_files,
        "missing_input_files": missing_input_files,
        "input_errors": input_errors,
        "by_role": {r: merged[r] for r in sorted(merged)},
    }
