"""Read-only D-178 telemetry for one closed window. Never export transition rows."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import zlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from noema_orin import transitions as tr
from noema_orin.replay_eval import DEFAULT_ROLES
from noema_orin.scope import _identity, _observed

MAX_ROWS = 100_000
MAX_LINE = 2 * 1024 * 1024
MAX_BYTES = 768 * 1024 * 1024
FLAGS = ("scheduler", "reflection", "goal", "speech", "swap")
VERBS = frozenset("WAIT HARVEST REPAIR SUPPLY INSPECT MOVE MESSAGE SURVEY BUILD RECHARGE RESTORE "
                  "TRADE POST BUY_ORDER SELL_ORDER CRAFT COMMIT LOOK".split())
CODES = frozenset("FORBIDDEN BUDGET_EXCEEDED MOVE_REJECTED ACTION_REJECTED INVALID_REQUEST "
                  "INVALID_PROPOSAL NOT_FOUND".split())
# Fixed categories from D-176. No interpolation, free-form templates or observations.
MESSAGES = {
    "Not enough stock available.": "stock_unavailable",
    "They are not here to receive supplies.": "recipient_absent",
    "Not enough storage in the treasury.": "treasury_storage",
    "That is not repairable here.": "not_repairable",
}


def _natural(value):
    return type(value) is int and 0 <= value < 2**63


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _segments(mind):
    # A rotating or growing input is not a reproducible closed-window snapshot.
    if mind.parent.is_symlink() or mind.is_symlink():
        raise ValueError
    files = {}
    for path in mind.iterdir():
        match = tr._SEGMENT_RE.fullmatch(path.name)
        if not match and path.name != tr.LIVE_NAME:
            continue
        if path.is_symlink() or not path.is_file() or len(files) >= 129:
            raise ValueError
        stat = path.stat()
        if stat.st_nlink != 1:
            raise ValueError
        index = int(match[1]) if match else 1_000_000
        files[index] = (path, stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
    numbers = sorted(key for key in files if key != 1_000_000)
    if any(b != a + 1 for a, b in zip(numbers, numbers[1:])):
        raise ValueError
    return files


def _snapshot(mind):
    before = _segments(mind)
    total = rows = 0
    for index in sorted(before):
        path = before[index][0]
        with (gzip.open(path, "rb") if path.suffix == ".gz" else path.open("rb")) as fh:
            while line := fh.readline(MAX_LINE + 1):
                total += len(line)
                rows += 1
                if not line.endswith(b"\n") or len(line) > MAX_LINE or rows > MAX_ROWS or total > MAX_BYTES:
                    raise ValueError
                row = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
                if (not isinstance(row, dict) or type(row.get("v")) is not int
                        or row["v"] != tr.SCHEMA_VERSION or row.get("label") != "TELEMETRY"):
                    raise ValueError
                yield row
    if before != _segments(mind):
        raise ValueError


def _outcome(row):
    # Preserve conflicts even when two different messages have the same public bucket.
    digest = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).digest()
    if type(row.get("ok")) is not bool:
        return digest, "unknown", None
    if row["ok"]:
        return digest, "accepted" if not any(k in row for k in ("code", "failure", "message")) else "unknown", None
    if any(not isinstance(row[k], str) for k in ("code", "failure", "message") if k in row):
        return digest, "unknown", None
    if not tr.about_action(row):
        return digest, "world_or_transport", None
    code = row.get("code") or row.get("failure")
    if code in ("INVALID_PROPOSAL", "POLICY_DENIED") or row.get("failure") == "INVALID_PROPOSAL":
        return digest, "proposal_denied", None
    if code not in CODES and row.get("failure") != "ACTION_REJECTED":
        return digest, "unknown", None
    label = code if code in CODES else "OTHER"
    message = MESSAGES.get(row.get("message"), "other" if row.get("message") else "missing")
    return digest, "refused", f"{label} {message}"


def _summary(c):
    turns = sum(c.values())
    return {"turns": turns, "accepted": c["accepted"], "refused": c["refused"],
            "proposal_denied": c["proposal_denied"],
            "world_or_transport": c["world_or_transport"], "unknown": c["unknown"],
            "refusal_share": c["refused"] / turns if turns and not c["unknown"] else None}


def _member(mind, start, end):
    selected, outcomes, sessions = {}, {}, set()
    decisions = set()
    previous = scope = None
    left = right = False
    for row in _snapshot(mind):
        session, turn = row.get("session"), row.get("turn")
        if not isinstance(session, str) or not 0 < len(session) <= 128 or not _natural(turn):
            raise ValueError
        key = session, turn
        if row.get("kind") == tr.OUTCOME_KIND:
            # Labels follow decisions. An orphan after the left bracket can
            # hide a lost turn, including the last decision before a restart.
            if left and key not in decisions:
                raise ValueError
            result = _outcome(row)
            outcomes[key] = result if outcomes.get(key, result) == result else (None, "unknown", None)
            continue
        ts = row.get("ts")
        if "kind" in row or not _natural(ts):
            raise ValueError
        if key in decisions or key in outcomes:
            raise ValueError
        decisions.add(key)
        if previous and ts < previous[0]:
            raise ValueError
        # Check the contiguous decision span from the last left bracket through the first right one.
        if previous and ts >= start and not right:
            if session == previous[1]:
                if turn != previous[2] + 1:
                    raise ValueError
            elif session in sessions or turn != 0:
                raise ValueError
        previous = ts, session, turn
        sessions.add(session)
        if ts < start:
            left = True
            continue
        if ts >= end:
            right = True
            continue
        obs, action = row.get("obs"), row.get("action")
        if not isinstance(obs, dict) or not isinstance(action, dict) or key in selected:
            raise ValueError
        # Default SDK 0.3.7 observations carry world and self, without S16 identity.
        genesis = (_observed(obs, "genesis_id", "genesis_hash")
                   if "genesis_id" in obs or "genesis_hash" in obs else None)
        identity = (_observed(obs, "world_id", "world"), genesis,
                    _observed(obs, "self", "player_id"),
                    tuple(_identity(obs[k], k) if k in obs else None
                          for k in ("controller_id", "profile", "protocol", "protocol_version")))
        if scope is not None and scope != identity:
            raise ValueError
        scope = identity
        verb = action.get("action")
        if not isinstance(verb, str) or not verb:
            raise ValueError
        verb = verb.upper() if verb.upper() in VERBS else "OTHER"
        target = action.get("target_id")
        target = target if isinstance(target, str) and 0 < len(target) <= 512 else None
        cycle = row.get("cycle")
        if not _natural(cycle) or obs.get("cycle", cycle) != cycle:
            cycle = None
        selected[key] = verb, cycle, target
    if not left or not right or not selected:
        raise ValueError

    overall, by_verb, refusals = Counter(), defaultdict(Counter), Counter()
    inspections = defaultdict(Counter)
    complete = True
    for key, (verb, cycle, target) in selected.items():
        _, status, reason = outcomes.get(key, (None, "unknown", None))
        overall[status] += 1
        by_verb[verb][status] += 1
        if status == "refused":
            refusals[f"{verb} {reason}"] += 1
        if verb == "INSPECT":
            if cycle is None or not target:
                complete = False
            else:
                inspections[cycle][target] += 1
    return {"status": "OBSERVED", **_summary(overall), "refusals": dict(refusals),
            "identity_fields": "world_genesis_player" if scope[1] else "world_and_player_only",
            "by_verb": {verb: _summary(group) for verb, group in by_verb.items()},
            "inspections": {str(c): {"tries": sum(t.values()), "distinct": len(t),
                                     "repeats": sum(t.values()) - len(t)}
                            for c, t in inspections.items()} if complete else None}


def window(root: Path, start: int, end: int, active_flags: list[str]) -> dict:
    if (not _natural(start) or not _natural(end) or start >= end or end > 253402300799
            or not active_flags or any(f not in FLAGS for f in active_flags)
            or len(set(active_flags)) != len(active_flags)):
        raise ValueError("Invalid window or active flags")
    roles = {}
    for member, role in DEFAULT_ROLES.items():
        try:
            roles[role] = _member(root / member / "mind", start, end)
        except (ValueError, OSError, OverflowError, EOFError, RecursionError, zlib.error):
            roles[role] = {"status": "NOT_COMPUTABLE"}

    def utc(t):
        return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")

    return {"label": "TELEMETRY", "coverage": "bracketed_retained_decisions_only",
            "start_utc": utc(start), "end_utc_exclusive": utc(end),
            "active_flags": active_flags, "roles": roles}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--start", type=int, required=True, help="UTC epoch second, inclusive")
    parser.add_argument("--end", type=int, required=True, help="UTC epoch second, exclusive")
    parser.add_argument("--active", nargs="+", choices=FLAGS, required=True)
    args = parser.parse_args()
    print(json.dumps(window(args.root, args.start, args.end, args.active), sort_keys=True))
