"""Read-only aggregate reports over retained Controller transition logs.

These counts describe telemetry, not authoritative world state. Missing outcome
labels remain unknown, including turns from sessions that have not closed yet.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re

from noema_orin.transitions import _rows

MEMBERS = ("m01", "m02", "m03", "m04", "m05", "m06", "maint")
_COUNTS = ("turns", "labelled", "accepted", "refused", "unknown")
_SEGMENT = re.compile(r"transitions-\d{6}\.jsonl\.gz")
_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _window(since, until):
    if not _finite(since) or (until is not None and
                              (not _finite(until) or until <= since)):
        raise ValueError("window requires finite bounds with until greater than since")


def _empty(status):
    return {"status": status, **dict.fromkeys(_COUNTS, 0),
            "refusals": {}, "first_ts": None, "last_ts": None}


def summarize_member(mind, since, until=None):
    """Join every retained segment by session/turn without exposing log payloads."""
    _window(since, until)
    mind = Path(mind)
    turns, outcomes, outcome_fingerprints, conflicts = {}, {}, {}, set()
    selected = {}
    try:
        if not mind.exists():
            return _empty("NO_LOGS")
        if not any(p.name == "transitions.jsonl" or _SEGMENT.fullmatch(p.name)
                   for p in mind.iterdir()):
            return _empty("NO_LOGS")
        for row in _rows(mind):
            session, turn = row.get("session"), row.get("turn")
            if not isinstance(session, str) or not session or type(turn) is not int or turn < 0:
                continue
            key = (session, turn)
            # Retain digests rather than private observations or argument payloads.
            fingerprint = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).digest()
            if row.get("kind") == "outcome":
                if key in outcome_fingerprints and outcome_fingerprints[key] != fingerprint:
                    conflicts.add(key)
                outcome_fingerprints[key] = fingerprint
                outcomes[key] = {"ok": row.get("ok"), "code": row.get("code")}
                continue
            ts = row.get("ts")
            if not _finite(ts):
                continue
            if key in turns and turns[key] != fingerprint:
                conflicts.add(key)
            turns[key] = fingerprint
            if ts >= since and (until is None or ts < until):
                selected.setdefault(key, ts)
    except (OSError, EOFError, UnicodeError):
        return _empty("READ_ERROR")

    result = _empty("OK")
    refusals = Counter()
    for key in selected:
        outcome = outcomes.get(key, {})
        ok = outcome.get("ok")
        # An acceptance carrying a refusal code is contradictory telemetry.
        if key in conflicts or type(ok) is not bool or (ok and outcome.get("code")):
            result["unknown"] += 1
        elif ok:
            result["accepted"] += 1
        else:
            result["refused"] += 1
            code = outcome.get("code")
            refusals[code if isinstance(code, str) and _CODE.fullmatch(code) else "OTHER"] += 1
    result["turns"] = len(selected)
    result["labelled"] = result["accepted"] + result["refused"]
    result["refusals"] = dict(sorted(refusals.items()))
    if selected:
        result["first_ts"] = min(selected.values())
        result["last_ts"] = max(selected.values())
    return result


def summarize_fleet(root, since, until=None, members=MEMBERS):
    """Report selected known members, preserving missing/error statuses."""
    _window(since, until)
    members = tuple(dict.fromkeys(members))
    if any(member not in MEMBERS for member in members):
        raise ValueError("unknown fleet member")
    reports = [{"member": member, **summarize_member(Path(root) / member / "mind", since, until)}
               for member in members]
    return {"claim_label": "TELEMETRY", "evidence_scope": "RETAINED_CONTROLLER_LOGS",
            "since": since, "until": until, "members": reports,
            "totals": {key: sum(row[key] for row in reports) for key in _COUNTS}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.home() / "noema-players")
    parser.add_argument("--since", type=float, required=True)
    parser.add_argument("--until", type=float)
    parser.add_argument("--member", action="append", choices=MEMBERS)
    args = parser.parse_args(argv)
    try:
        result = summarize_fleet(args.root.expanduser(), args.since, args.until,
                                 args.member if args.member is not None else MEMBERS)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return int(any(row["status"] == "READ_ERROR" for row in result["members"]))


if __name__ == "__main__":
    raise SystemExit(main())
