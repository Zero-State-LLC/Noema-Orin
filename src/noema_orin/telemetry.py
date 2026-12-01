"""Secret-free session telemetry (slice S1). Codes, verbs and argument key names only; never values."""

from collections import Counter
from types import SimpleNamespace

from .transitions import masked_rejection, world_code


def _entry_turn(entry):
    """Wrap `PlayReport.opening_entry` (`CommandResult`) as a turn-like ENTER_WORLD record."""
    return SimpleNamespace(
        ok=getattr(entry, "ok", True),
        reason=None,
        failure=getattr(entry, "failure", None),
        proposal=SimpleNamespace(action="ENTER_WORLD", arguments={}),
        result=entry,
    )


def _iter_entries(report_or_turns):
    """Yield `(is_opening, turn_like)` across `PlayReport` (`opening_entry` + `turns`) or a turn iterable."""
    if report_or_turns is None:
        return
    if hasattr(report_or_turns, "opening_entry"):
        opening = getattr(report_or_turns, "opening_entry", None)
        if opening is not None:
            yield True, _entry_turn(opening)
        turns = getattr(report_or_turns, "turns", report_or_turns)
        for turn in turns or ():
            yield False, turn
        return
    for turn in report_or_turns:
        yield False, turn


def _refusal(t) -> tuple[str, str] | None:
    """`(verb, code)` of a refused turn, or `None` when accepted."""
    masked = masked_rejection(t)
    if getattr(t, "ok", True) and masked is None:
        return None
    verb = str(getattr(getattr(t, "proposal", None), "action", None) or "?").upper()
    res = getattr(t, "result", None)
    err = (getattr(res, "error", None) or {}) if res is not None else {}
    code = str(masked or err.get("code") or getattr(t, "reason", None) or getattr(getattr(t, "failure", None), "value", None) or "?")
    return verb, code


def rejection_summary(turns) -> dict:
    """Count rejected turns by VERB:CODE and list sorted argument key names per VERB:CODE."""
    counts: Counter = Counter()
    keys: dict[str, list[str]] = {}
    for _, t in _iter_entries(turns):
        refused = _refusal(t)
        if refused is None:
            continue
        key = f"{refused[0]}:{refused[1]}"
        counts[key] += 1
        args = getattr(getattr(t, "proposal", None), "arguments", None) or {}
        if key not in keys:
            keys[key] = sorted(args)
    return {"by_verb_code": dict(counts), "arg_keys": keys}


def world_refused_all(turns) -> bool:
    """D-114: every refused turn carried a world/connection code and no Player-chosen action landed."""
    refused = 0
    for is_opening, turn in _iter_entries(turns):
        verdict = _refusal(turn)
        if verdict is None:
            if is_opening:
                continue  # client's opening ENTER_WORLD succeeded; not a Player choice
            return False  # an action the Player chose was accepted
        if not world_code(verdict[1]):
            return False
        refused += 1
    return refused > 0


def stop_detail(report) -> str | None:
    """Sanitized single reason detail from PlayReport.detail (reason/failure/error code; no free text)."""
    detail = getattr(report, "detail", None)
    return str(detail) if detail else None
