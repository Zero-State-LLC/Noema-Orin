"""Opt-in Controller-local transition log (D-078).

One JSON line per decided turn: the full canonical observation the Controller acted on and the
proposal it returned. The next line of the same session is the resulting observation, so
`iter_transitions` yields (observation, action, next_observation) triples.

When a session ends, `record_outcomes` appends one outcome row per decided turn from the client's own
turn results (accepted, or rejected with its code), and `iter_outcomes` joins them back to the turns.
A refused row also keeps the world's refusal message, bounded, for diagnosis from this file only:
`outcome_of` and every reader leave it out, so it reaches no model, memory, export or report.

Boundaries:
- Off unless `NOEMA_TRANSITION_LOG=1`. Merging this code captures nothing.
- Telemetry, not evidence (AGENTS.md): every row is labelled TELEMETRY and nothing here is a claim.
- Controller-local (Noema-Specs ADR-0002): files live in the member's private `mind/` directory, mode 0600. They
  are never placed on the NOEMA wire, in model context, or in the cloud memory sync.
- Bounded disk: the live file rotates into gzip segments and the oldest segments are pruned.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Iterator, Mapping

SCHEMA_VERSION = 1
LIVE_NAME = "transitions.jsonl"
_SEGMENT_RE = re.compile(r"^transitions-(\d{6})\.jsonl\.gz$")
# Key names that must never reach disk, whatever depth they appear at. Observations should not carry
# these; this is a backstop for "no tokens or private prompts in telemetry".
_SECRET_KEY_RE = re.compile(r"token|secret|passw|credential|authorization|api[_-]?key|cookie|bearer|prompt", re.IGNORECASE)

OUTCOME_KIND = "outcome"  # rows without a "kind" are turn rows (everything written before C1)
MAX_CODE_CHARS = 80
MAX_MESSAGE_CHARS = 200

DEFAULT_MAX_MB = 16
DEFAULT_KEEP = 32
_READ_ATTEMPTS = 5  # each retry needs another rotation inside one read

_WORLD_SERVER_CODES = frozenset({
    "INCIDENT", "PAUSED", "NOT_ACTIVE", "STALE_HEAD",
    # D-086: the session is not in the world (ENTER_WORLD failed, usually during an INCIDENT); any verb fails.
    "NOT_IN_WORLD",
    # D-112 / Noema#985: transient store retry & rate limiting at pre-admission.
    "SETTLEMENT_RETRY", "PACE_LIMITED",
})
_FALLBACK_FAILURE_CLASSES = frozenset({
    "RETRYABLE_TRANSPORT", "RATE_LIMITED", "STORE_UNAVAILABLE",
    "AUTH_REQUIRED", "WORLD_NOT_READY", "WORLD_PAUSED", "WORLD_INCIDENT",
    "PLAYER_UNAVAILABLE", "WORLD_FORBIDDEN", "SETTLEMENT_FAILURE", "SETTLEMENT_RESYNC",
    "COMMAND_RECEIPT_MISSING", "IDEMPOTENCY_CONFLICT", "PROTOCOL", "SEAL",
})


def _world_failure_classes() -> frozenset[str]:
    try:
        from noema_client.errors import FailureClass
    except ImportError:
        return _FALLBACK_FAILURE_CLASSES
    return frozenset(
        fc.value for fc in FailureClass
        if fc not in {FailureClass.ACTION_REJECTED, FailureClass.INVALID_PROPOSAL}
    )


# Client failure classes and server codes that describe the world or the connection, not the proposed
# action: an outage, store unavailability, rate limit, a lost connection, or a revision race with another
# writer. A turn that failed this way is logged as it happened, but it is not a verdict on the action.
NOT_ABOUT_ACTION = _world_failure_classes() | _WORLD_SERVER_CODES
# D-112: a store failure on the settle (delegated to noema_client.transport.classify when installed).
STORE_FAILURE_TEXT = "canceling statement due to statement timeout"
_HTTP_5XX_RE = re.compile(r"^HTTP_5\d\d$", re.IGNORECASE)


def store_failure(code: Any) -> bool:
    """D-112: whether a refusal code is a transient store failure on the settle, not about the action."""
    if not isinstance(code, str):
        return False
    c = code.strip()
    if not c:
        return False
    try:
        from noema_client.errors import FailureClass
        from noema_client.transport import classify
    except ImportError:
        return (
            c == "57014"
            or STORE_FAILURE_TEXT in c.lower()
            or bool(_HTTP_5XX_RE.match(c))
            or c.upper() in {"STORE_UNAVAILABLE", "SETTLEMENT_RETRY", "SETTLEMENT_UNCERTAIN", "UNAVAILABLE"}
        )
    return classify({"error": {"code": c}}, None) == FailureClass.STORE_UNAVAILABLE


def world_code(code: Any) -> bool:
    """A refusal code that is the world's or the connection's, not the action's (NOT_ABOUT_ACTION or a store failure)."""
    return str(code or "").upper() in NOT_ABOUT_ACTION or store_failure(code)


def outcome_of(result: Any) -> dict:
    """One client turn result as an outcome: `{"ok": True}` or `{"ok": False, "code": ..., "failure": ...}`.

    `noema-client 0.3.2` natively sets `ok=False` when a WebSocket `ACT_RESULT` carries `body.ok=False` (#58);
    `masked_rejection` remains only as a defensive check for synthetic/legacy `ok=True` frames with `body.ok=False`.
    """
    masked = masked_rejection(result)
    out: dict = {"ok": bool(getattr(result, "ok", False)) and masked is None}
    if masked is not None:
        out["code"] = masked[:MAX_CODE_CHARS]
        out["failure"] = "ACTION_REJECTED"
        return out
    if not out["ok"]:
        error = getattr(getattr(result, "result", None), "error", None) or {}
        failure = getattr(result, "failure", None)
        failure = getattr(failure, "value", failure)
        code = error.get("code") if isinstance(error, Mapping) else None
        out["code"] = str(code or getattr(result, "reason", None) or failure or "?")[:MAX_CODE_CHARS]
        if failure:
            out["failure"] = str(failure)[:MAX_CODE_CHARS]
    return out


def masked_rejection(result: Any) -> str | None:
    """Defensive guard for synthetic/legacy frames where `result.ok` is True despite `body.ok is False`."""
    if not getattr(result, "ok", False):
        return None
    command = getattr(result, "result", None)
    raw = getattr(command, "raw", None)
    if not isinstance(raw, Mapping):
        return None
    body = raw.get("body") if isinstance(raw.get("body"), Mapping) else {}
    if body.get("ok") is not False:
        return None
    error = getattr(command, "error", None)
    if not isinstance(error, Mapping):
        error = body.get("error") if isinstance(body.get("error"), Mapping) else {}
    code = str(error.get("code") or "") if isinstance(error, Mapping) else ""
    return code or "ACTION_REJECTED"


def refusal_message(result: Any) -> str | None:
    """The world's message for a refused turn, whitespace collapsed and bounded, or None.

    Only `record_outcomes` writes it, and only into the private file. Text that `_SECRET_KEY_RE`
    matches is not kept: the same backstop the observation gets on key names.
    """
    command = getattr(result, "result", None)
    error = getattr(command, "error", None)
    if not isinstance(error, Mapping):
        raw = getattr(command, "raw", None)
        body = raw.get("body") if isinstance(raw, Mapping) and isinstance(raw.get("body"), Mapping) else {}
        error = body.get("error") if isinstance(body.get("error"), Mapping) else {}
    text = " ".join(str(error.get("message") or "").split())
    if not text or _SECRET_KEY_RE.search(text):
        return None
    return text[:MAX_MESSAGE_CHARS]


def about_action(outcome: Any) -> bool:
    """False when a recorded failure was the world's or the connection's, not the action's."""
    if not isinstance(outcome, Mapping) or outcome.get("ok") is not False:
        return True
    return not any(world_code(outcome.get(k)) for k in ("code", "failure"))


def _scrub(value: Any, dropped: list[int]) -> Any:
    if isinstance(value, Mapping):
        out = {}
        for key, item in value.items():
            if _SECRET_KEY_RE.search(str(key)):
                dropped[0] += 1
                continue
            out[str(key)] = _scrub(item, dropped)
        return out
    if isinstance(value, (list, tuple)):
        return [_scrub(item, dropped) for item in value]
    return value


def _open_private(path: Path, flags: int) -> int:
    return os.open(path, flags | getattr(os, "O_BINARY", 0), 0o600)


class TransitionLog:
    def __init__(self, mind: Path, *, max_bytes: int = DEFAULT_MAX_MB * 1024 * 1024, keep: int = DEFAULT_KEEP, scope=None) -> None:
        from .scope import require_scope
        self.scope = require_scope(scope) if scope is not None else None
        self.mind = Path(mind)
        self.path = self.mind / LIVE_NAME
        self.max_bytes = max(1, int(max_bytes))
        self.keep = max(1, int(keep))
        self.session: str | None = None
        self.turn = 0
        self._actions: list[str] = []  # this session's logged actions, in turn order
        self._validated_labels: set[int] = set()

    @classmethod
    def from_env(cls, mind: Path, env: Mapping[str, str] | None = None, *, scope=None) -> "TransitionLog | None":
        env = os.environ if env is None else env
        if str(env.get("NOEMA_TRANSITION_LOG", "0")).strip() != "1":
            return None
        try:
            max_mb = float(env.get("NOEMA_TRANSITION_LOG_MAX_MB", DEFAULT_MAX_MB))
            keep = int(env.get("NOEMA_TRANSITION_LOG_KEEP", DEFAULT_KEEP))
        except (TypeError, ValueError):
            max_mb, keep = DEFAULT_MAX_MB, DEFAULT_KEEP
        return cls(mind, max_bytes=int(max_mb * 1024 * 1024), keep=keep, scope=scope)

    def new_session(self) -> str:
        """Start a new run of consecutive turns. Rows are only ever paired within one session."""
        self.session = os.urandom(6).hex()
        self.turn = 0
        self._actions = []
        self._validated_labels = set()
        return self.session

    def append(self, *, canonical: Mapping[str, Any], proposal: Any, source: str, replaced: str | None = None) -> None:
        if self.scope is not None:
            from .scope import PersistenceScope
            try:
                observed = PersistenceScope.from_canonical(
                    canonical, profile=self.scope.profile, protocol=self.scope.protocol,
                    controller_id=self.scope.controller_id, expected=self.scope)
                if ("protocol_version" in canonical
                        and canonical["protocol_version"] != self.scope.protocol):
                    return
            except (ValueError, TypeError):
                return
            # These local namespace labels are private training metadata, not
            # authenticated server claims. Identity normalization uses only
            # identities that were present and validated in this observation.
            canonical = dict(canonical)
            canonical.update(world_id=observed.world_id, genesis_id=observed.genesis_id,
                             self=observed.player_id, profile=self.scope.profile,
                             protocol_version=self.scope.protocol,
                             controller_id=self.scope.controller_id)
        if self.session is None:
            self.new_session()
        dropped = [0]
        row = {
            "v": SCHEMA_VERSION,
            "label": "TELEMETRY",
            "ts": int(time.time()),
            "session": self.session,
            "turn": self.turn,
            "seq": canonical.get("sequence"),
            "cycle": canonical.get("cycle"),
            "source": source,
            "obs": _scrub(canonical, dropped),
            "action": {
                "action": getattr(proposal, "action", None),
                "target_id": getattr(proposal, "target_id", None),
                "arguments": _scrub(getattr(proposal, "arguments", None) or {}, dropped),
            },
        }
        if replaced:
            row["replaced"] = str(replaced)[:40]  # CW-1 (#423): the verb a forced cycle WAIT replaced
        if dropped[0]:
            row["redacted_keys"] = dropped[0]
        self._write([row])
        self._actions.append(str(getattr(proposal, "action", "") or "").upper())
        self.turn += 1

    def record_outcomes(self, report: Any, *, validated_turns: frozenset[int] | None = None) -> int:
        """Label this session's logged turns from the client's turn results (C1, #196).

        `report` is what `client.play()` returned. Every decided turn yields one result that carries a
        proposal, in order; entries without one (the ENTER_WORLD result, a tripped breaker) are not
        decided turns. Labelling stops at the first result whose action differs from the logged one,
        so an outcome is never guessed. Returns the number of turns labelled.
        Strict callers supply validated original decided-turn ordinals. Filtering
        occurs after pairing so a gap never shifts another receipt into its place.
        """
        if self.session is None:
            return 0
        if validated_turns is not None:
            # A missing append loses its original ordinal. Even equal verbs
            # cannot safely pair a shortened log with a complete client report.
            report = list(report or [])
            decided_count = sum(getattr(result, "proposal", None) is not None for result in report)
            if decided_count != len(self._actions):
                return 0
        rows = []
        for turn, result in decided_results(self._actions, report):
            if validated_turns is not None and (turn not in validated_turns or turn in self._validated_labels):
                continue
            outcome = outcome_of(result)
            row = {"v": SCHEMA_VERSION, "kind": OUTCOME_KIND, "label": "TELEMETRY", "session": self.session,
                   "turn": turn, **outcome}
            if not outcome["ok"]:
                message = refusal_message(result)
                if message:
                    row["message"] = message
            rows.append(row)
        if rows:
            self._write(rows)
            if validated_turns is not None:
                self._validated_labels.update(row["turn"] for row in rows)
        return len(rows)

    def _write(self, rows: list[dict]) -> None:
        data = "".join(json.dumps(row, sort_keys=True, separators=(",", ":"), default=str) + "\n" for row in rows).encode("utf-8")
        fd = _open_private(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT)
        try:
            os.write(fd, data)
            size = os.fstat(fd).st_size
        finally:
            os.close(fd)
        if size >= self.max_bytes:
            self._rotate()

    def _segments(self) -> list[tuple[int, Path]]:
        found = []
        for path in self.mind.iterdir():
            match = _SEGMENT_RE.match(path.name)
            if match:
                found.append((int(match.group(1)), path))
        return sorted(found)

    def _rotate(self) -> None:
        segments = self._segments()
        index = (segments[-1][0] + 1) if segments else 1
        target = self.mind / f"transitions-{index:06d}.jsonl.gz"
        partial = target.with_name(target.name + ".part")
        fd = _open_private(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
        with os.fdopen(fd, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as packed, self.path.open("rb") as live:
            shutil.copyfileobj(live, packed, 1 << 16)
        os.replace(partial, target)
        self.path.unlink()
        for _index, old in (segments + [(index, target)])[: -self.keep]:
            old.unlink(missing_ok=True)


def decided_results(actions: list[str], report: Any) -> Iterator[tuple[int, Any]]:
    """Pair a session's decided turns, in order, with the client's results for them.

    `actions` are the upper-cased actions `decide()` returned, in turn order; `report` is what
    `client.play()` returned. Every decided turn yields one result that carries a proposal; entries
    without one (the ENTER_WORLD result, a tripped breaker) are not decided turns. Pairing stops at the
    first result whose action differs from the decided one, so a result is never attributed by guess.
    """
    results = [t for t in (report or []) if getattr(t, "proposal", None) is not None]
    for turn, (decided, result) in enumerate(zip(actions, results)):
        if str(getattr(result.proposal, "action", "") or "").upper() != decided:
            return
        yield turn, result


def _rows(mind: Path, newest_segments: int | None = None) -> Iterator[dict]:
    """Every row of the retained segments, oldest first, then the live file's.

    The writer is another process, so the live file can rotate while this reads. The live file is
    opened first: a rotation after that cannot take its rows away. Then every segment is opened
    before any is read: a prune after that cannot remove one. A rotation between the two copies the
    open live file into a new segment; reading both would count its rows twice, so read again.
    """
    mind = Path(mind)
    for _attempt in range(_READ_ATTEMPTS):
        opened = _open_snapshot(mind, newest_segments)
        if opened is None:
            continue
        try:
            for fh in opened:
                yield from _parse(fh)
        finally:
            for fh in opened:
                fh.close()
        return
    raise RuntimeError(f"the transition log in {mind} kept rotating while it was read")


def _open_snapshot(mind: Path, newest_segments: int | None) -> list | None:
    """Open handles on the chosen segments and then the live file, or None if a rotation raced.

    A missing `mind` directory still raises FileNotFoundError, as it did before.
    """
    try:
        live = (mind / LIVE_NAME).open("r", encoding="utf-8")
    except FileNotFoundError:  # rotated, and nothing written since (or no directory: iterdir raises)
        live = None
    opened = [live] if live is not None else []
    try:
        segments = sorted(p for p in mind.iterdir() if _SEGMENT_RE.match(p.name))
    except BaseException:
        for fh in opened:
            fh.close()
        raise
    if newest_segments is not None:
        segments = segments[-newest_segments:] if newest_segments > 0 else []
    try:
        head = _first_line(live) if live is not None else ""
        for segment in segments:
            fh = gzip.open(segment, "rt", encoding="utf-8")
            opened.insert(len(opened) - (live is not None), fh)
            if head and _first_line(fh) == head:
                raise _Rotated  # this segment is a copy of the live file already open
        return opened
    except (FileNotFoundError, _Rotated):  # pruned after listing, or rotated after the live open
        for fh in opened:
            fh.close()
        return None
    except BaseException:
        for fh in opened:
            fh.close()
        raise


def _first_line(fh) -> str:
    line = fh.readline()
    fh.seek(0)
    return line


class _Rotated(Exception):
    pass


def _parse(lines) -> Iterator[dict]:
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:  # a torn final line after a crash
            continue
        if isinstance(row, dict) and row.get("v") == SCHEMA_VERSION:
            yield row


def iter_transitions(mind: Path) -> Iterator[tuple[dict, dict, dict]]:
    """Yield (observation, action, next_observation) for consecutive turns of the same session.

    The last turn of a session has no recorded outcome and is not yielded. A gap (pruned segment,
    crash, new session) is never bridged.
    """
    prev = None
    for row in _rows(mind):
        if row.get("kind") == OUTCOME_KIND:
            continue
        if prev is not None and row.get("session") == prev.get("session") and row.get("turn") == prev.get("turn", -2) + 1:
            yield prev["obs"], prev["action"], row["obs"]
        prev = row


def iter_outcomes(mind: Path) -> Iterator[tuple[dict, dict, dict | None]]:
    """Yield (observation, action, outcome) for every logged turn, including a session's last.

    `outcome` is `{"ok": True}`, or `{"ok": False, "code": ..., "failure": ...}` with the client's own
    rejection code, or None when no result was recorded for that turn (transport drop, crash, a
    session logged before C1, or a pruned segment). None means unknown, never accepted.
    """
    outcomes = {}
    for row in _rows(mind):
        if row.get("kind") == OUTCOME_KIND:
            outcomes[(row.get("session"), row.get("turn"))] = {k: row[k] for k in ("ok", "code", "failure") if k in row}
    for row in _rows(mind):
        if row.get("kind") != OUTCOME_KIND:
            yield row["obs"], row["action"], outcomes.get((row.get("session"), row.get("turn")))


def iter_session_turns(mind: Path, newest_segments: int | None = None) -> Iterator[dict]:
    """Like `iter_labelled`, but one dict per turn that also keeps `session`, `turn` and `source` (T-6).

    Keys: session, turn, source, obs, action, next_obs (None for a session's last turn or across a
    gap), outcome (None when unknown). The offline replay harness splits by `session`.
    """
    outcomes = {}
    for row in _rows(mind, newest_segments):
        if row.get("kind") == OUTCOME_KIND:
            outcomes[(row.get("session"), row.get("turn"))] = {k: row[k] for k in ("ok", "code", "failure") if k in row}

    def _turn(row: dict, next_obs: dict | None) -> dict:
        return {"session": row.get("session"), "turn": row.get("turn"), "source": row.get("source"),
                "obs": row["obs"], "action": row["action"], "next_obs": next_obs,
                "outcome": outcomes.get((row.get("session"), row.get("turn")))}

    prev = None
    for row in _rows(mind, newest_segments):
        if row.get("kind") == OUTCOME_KIND:
            continue
        if prev is not None:
            follows = row.get("session") == prev.get("session") and row.get("turn") == prev.get("turn", -2) + 1
            yield _turn(prev, row["obs"] if follows else None)
        prev = row
    if prev is not None:
        yield _turn(prev, None)


def iter_labelled(mind: Path, newest_segments: int | None = None) -> Iterator[tuple[dict, dict, dict | None, dict | None]]:
    """Yield (observation, action, next_observation, outcome) for every logged turn (C2, #197).

    `next_observation` is None for a session's last turn or across a gap; `outcome` is None when no
    result was recorded. Either can be missing without the other. `newest_segments` limits the read
    to the live file and that many newest rotated segments.
    """
    outcomes = {}
    for row in _rows(mind, newest_segments):
        if row.get("kind") == OUTCOME_KIND:
            outcomes[(row.get("session"), row.get("turn"))] = {k: row[k] for k in ("ok", "code", "failure") if k in row}
    prev = None
    for row in _rows(mind, newest_segments):
        if row.get("kind") == OUTCOME_KIND:
            continue
        if prev is not None:
            follows = row.get("session") == prev.get("session") and row.get("turn") == prev.get("turn", -2) + 1
            yield prev["obs"], prev["action"], row["obs"] if follows else None, outcomes.get((prev.get("session"), prev.get("turn")))
        prev = row
    if prev is not None:
        yield prev["obs"], prev["action"], None, outcomes.get((prev.get("session"), prev.get("turn")))
