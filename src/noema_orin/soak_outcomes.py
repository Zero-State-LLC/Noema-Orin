"""Useful outcomes per role over a soak window, from an outcome-journal mark (#355, step 3).

A canonical receipt carries no time or session key, so a window is counted as a journal
delta: ``mark`` saves each member's receipt ids and settled-row counters, and ``report``
counts the receipts that are new since that mark. The journal keeps only the last
``MAX_PROCESSED`` receipts. Every receipt write comes with one ``accepted`` or ``rejected``
counter increment, so when those counters rose by at most ``MAX_PROCESSED`` since the mark
no new receipt can have left the ring and the count is ``EXACT``; otherwise it is a
``LOWER_BOUND``, which still proves "at least one" but leaves a zero ``UNKNOWN``.

Read-only. A mark holds receipt ids, so it stays on the Orin with mode 0600; what this
prints is aggregate counts only. Telemetry, not canonical evidence.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import time
from typing import Any, Mapping

from .outcome_memory import MAX_PROCESSED, USEFUL_OUTCOME_KINDS
from .replay_eval import DEFAULT_ROLES

MARK_VERSION = 1
_SETTLED = ("accepted", "rejected")


def _valid_id(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64


def _read(path: Path) -> dict[str, Any]:
    """One journal read: its status, receipt rows and settled-row total."""
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"status": "NO_JOURNAL"}
    except (OSError, ValueError, UnicodeError):
        return {"status": "READ_ERROR"}
    if not isinstance(state, dict):
        return {"status": "READ_ERROR"}
    receipts, counters = state.get("canonical_receipts", []), state.get("counters", {})
    if type(receipts) is not list or not isinstance(counters, dict):
        return {"status": "READ_ERROR"}
    settled = [counters.get(key, 0) for key in _SETTLED]
    if any(type(n) is not int or n < 0 for n in settled):
        return {"status": "READ_ERROR"}
    return {"status": "OK", "receipts": [r for r in receipts if type(r) is dict],
            "settled": sum(settled)}


def _snapshot(root: Path, members) -> dict[str, dict[str, Any]]:
    return {m: _read(Path(root) / m / "mind" / "outcome-journal.json") for m in members}


def _as_mark(snapshot: Mapping[str, Mapping[str, Any]], taken_at: float) -> dict[str, Any]:
    members = {}
    for member, read in snapshot.items():
        if read["status"] == "OK":
            members[member] = {"status": "OK", "settled": read["settled"],
                               "ids": sorted({r["id"] for r in read["receipts"] if _valid_id(r.get("id"))})}
        elif read["status"] == "NO_JOURNAL":
            # A journal created after the mark is new in full.
            members[member] = {"status": "OK", "settled": 0, "ids": []}
        else:
            members[member] = {"status": read["status"]}
    return {"v": MARK_VERSION, "taken_at": taken_at, "max_processed": MAX_PROCESSED, "members": members}


def take_mark(root: Path, members=tuple(DEFAULT_ROLES)) -> dict[str, Any]:
    """Each member's receipt ids and settled-row total, to count a window from."""
    return _as_mark(_snapshot(root, members), time.time())


def check_mark(mark: Any) -> dict[str, Any]:
    """Refuse a mark that is not one this module wrote."""
    ok = (isinstance(mark, dict) and mark.get("v") == MARK_VERSION
          and type(mark.get("taken_at")) in (int, float) and math.isfinite(mark["taken_at"])
          and isinstance(mark.get("members"), dict))
    for row in (mark.get("members", {}).values() if ok else ()):
        if not isinstance(row, dict) or row.get("status") not in ("OK", "READ_ERROR"):
            ok = False
        elif row["status"] == "OK" and not (
                type(row.get("settled")) is int and row["settled"] >= 0
                and type(row.get("ids")) is list and all(_valid_id(i) for i in row["ids"])):
            ok = False
    if not ok:
        raise ValueError("not a soak_outcomes mark")
    return mark


def _not_computable(member: str, reason: str) -> dict[str, Any]:
    return {"member": member, "role": DEFAULT_ROLES.get(member), "status": "NOT_COMPUTABLE",
            "reason": reason, "new_receipts": None, "useful": None, "kinds": {},
            "count": None, "processed_delta": None}


def _member_delta(member: str, then: Mapping[str, Any] | None, now: Mapping[str, Any]) -> dict[str, Any]:
    if then is None or then.get("status") != "OK":
        return _not_computable(member, "no readable journal at the mark")
    if now["status"] != "OK":
        return _not_computable(member, "no readable journal now" if now["status"] == "NO_JOURNAL"
                               else "journal unreadable now")
    delta = now["settled"] - then["settled"]
    if delta < 0:
        return _not_computable(member, "journal reset since the mark (settled counters went back)")
    seen, marked = set(), set(then["ids"])
    new = useful = 0
    kinds: Counter[str] = Counter()
    for row in now["receipts"]:
        rid, is_useful, kind = row.get("id"), row.get("useful"), row.get("kind")
        # The same validity rules as compute_useful_outcomes.
        if not _valid_id(rid) or rid in seen or rid in marked or type(is_useful) is not bool:
            continue
        if kind is not None and (type(kind) is not str or kind not in USEFUL_OUTCOME_KINDS):
            continue
        if is_useful and kind is None:
            continue
        seen.add(rid)
        new += 1
        if is_useful:
            useful += 1
            kinds[kind] += 1
    return {"member": member, "role": DEFAULT_ROLES.get(member), "status": "OBSERVED", "reason": None,
            "new_receipts": new, "useful": useful, "kinds": dict(sorted(kinds.items())),
            "count": "EXACT" if delta <= MAX_PROCESSED else "LOWER_BOUND", "processed_delta": delta}


def _verdict(row: Mapping[str, Any]) -> str:
    if row["status"] != "OBSERVED":
        return "UNKNOWN"
    if row["useful"] >= 1:
        return "AT_LEAST_ONE"
    return "ZERO" if row["count"] == "EXACT" else "UNKNOWN"


def report_since(root: Path, mark: Mapping[str, Any],
                 members=tuple(DEFAULT_ROLES)) -> tuple[dict[str, Any], dict[str, Any]]:
    """The window's report, and a mark from the same journal reads to chain the next window."""
    mark = check_mark(mark)
    snapshot, now = _snapshot(root, members), time.time()
    rows = [_member_delta(m, mark["members"].get(m), snapshot[m]) for m in members]
    report = {"claim_label": "TELEMETRY", "evidence_scope": "OUTCOME_JOURNAL_DELTA",
              "since": mark["taken_at"], "until": now, "max_processed": MAX_PROCESSED,
              "members": rows, "roles": {row["role"]: _verdict(row) for row in rows if row["role"]}}
    return report, _as_mark(snapshot, now)


def _write_private(path: Path, payload: Mapping[str, Any]) -> None:
    # O_EXCL: a mark is never overwritten, so a window's start cannot move.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, sort_keys=True, allow_nan=False)


def _summary(mark: Mapping[str, Any]) -> dict[str, Any]:
    return {"taken_at": mark["taken_at"], "members": {
        m: {"status": row["status"], "receipts": len(row.get("ids", [])), "settled": row.get("settled")}
        for m, row in mark["members"].items()}}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("mark", "report"):
        p = sub.add_parser(name)
        p.add_argument("--root", type=Path, default=Path.home() / "noema-players")
    sub.choices["mark"].add_argument("--out", type=Path, required=True)
    sub.choices["report"].add_argument("--mark", type=Path, required=True)
    sub.choices["report"].add_argument("--next-mark", type=Path)
    args = parser.parse_args(argv)
    root = args.root.expanduser()
    try:
        if args.cmd == "mark":
            mark = take_mark(root)
            _write_private(args.out, mark)
            print(json.dumps(_summary(mark), sort_keys=True))
            return 0
        report, next_mark = report_since(root, json.loads(args.mark.read_text(encoding="utf-8")))
        if args.next_mark is not None:
            _write_private(args.next_mark, next_mark)
    except FileExistsError as exc:
        parser.error(f"refusing to overwrite {exc.filename}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
