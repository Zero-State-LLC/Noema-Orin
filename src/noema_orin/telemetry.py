"""Secret-free session telemetry (slice S1). Codes, verbs and argument key names only; never values."""

from collections import Counter
from types import SimpleNamespace

from .transitions import masked_rejection, world_code


def _opening_entry(t) -> bool:
    """D-101: noema-client's play() reports the session-opening ENTER_WORLD as the bare CommandResult from act(),
    not as a TurnResult. Only a CommandResult has `idempotency_key`; a TurnResult always has `proposal`, even when
    it is None."""
    return not hasattr(t, "proposal") and hasattr(t, "idempotency_key")


def _as_turn(t):
    """D-101: read the session-opening ENTER_WORLD as the ENTER_WORLD turn it stands for. It has no proposal or result
    of its own, so it was counted as "?:ACTION_REJECTED" and its code (WORLD_INCIDENT in 678 of 681 live sessions) was
    lost."""
    if not _opening_entry(t):
        return t
    return SimpleNamespace(ok=getattr(t, "ok", True), reason=None, failure=getattr(t, "failure", None),
                           proposal=SimpleNamespace(action="ENTER_WORLD", arguments={}), result=t)


def _refusal(t) -> tuple[str, str] | None:
    """(verb, code) of a refused turn already read through _as_turn, or None when the turn was accepted.

    A turn the client reported ok but the server rejected (noema-client#58) is refused too.
    """
    masked = masked_rejection(t)
    if getattr(t, "ok", True) and masked is None:
        return None
    verb = str(getattr(getattr(t, "proposal", None), "action", None) or "?").upper()
    res = getattr(t, "result", None)
    err = (getattr(res, "error", None) or {}) if res is not None else {}
    code = str(masked or err.get("code") or getattr(t, "reason", None) or getattr(getattr(t, "failure", None), "value", None) or "?")
    return verb, code


def rejection_summary(turns) -> dict:
    """Count failed turns by (verb, code) and record the argument keys that were sent.

    A turn the client reported ok but the server rejected (noema-client#58) counts as failed too.
    """
    counts: Counter = Counter()
    keys: dict[str, list[str]] = {}
    for t in turns or []:
        t = _as_turn(t)
        refused = _refusal(t)
        if refused is None:
            continue
        label = "%s:%s" % refused
        counts[label] += 1
        args = getattr(getattr(t, "proposal", None), "arguments", None) or {}
        keys.setdefault(label, sorted(str(k) for k in args))
    return {"by_verb_code": dict(counts.most_common(10)), "arg_keys": {k: keys[k] for k, _ in counts.most_common(10)}}


def world_refused_all(turns) -> bool:
    """D-114: whether the world refused everything the session asked for.

    True when at least one turn was refused, every refusal carried a world code (`transitions.world_code`: an outage,
    a lost connection, a store failure, a revision race), and no action the Player chose was accepted. The opening
    ENTER_WORLD is the client's, not the Player's choice, so its acceptance doesn't count as one.

    D-107 leaves a session unscored only when a refusal said WORLD_INCIDENT or WORLD_PAUSED. Through INCIDENT 12 the
    store stalled and many commands got no answer, so 14 sessions saw only RETRYABLE_TRANSPORT until the client's
    breaker ended them, and all 14 were scored. Fitness reads the turns a session tried, not what landed, so 11 of them
    scored 0.4625 whatever the persona. The 14 rolled back three candidates.
    """
    refused = 0
    for raw in turns or []:
        verdict = _refusal(_as_turn(raw))
        if verdict is None:
            if _opening_entry(raw):
                continue
            return False  # an action the Player chose was accepted
        if not world_code(verdict[1]):
            return False
        refused += 1
    return refused > 0


def stop_detail(report) -> str | None:
    """Short, already secret-free detail string from the client (error code)."""
    detail = getattr(report, "detail", None)
    return str(detail)[:80] if detail else None
