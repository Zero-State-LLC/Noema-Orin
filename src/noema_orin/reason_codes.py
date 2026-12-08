"""T-4 (#397, v1 SPEC R2): the closed, versioned reason codes for a turn choice.

The turn call returns `{choice, reason_code}`. This module is the only place the codes are defined. A new code
is a new VERSION. Codes are private cognition (SPEC R8): they are counted, never sent to the world, and never
logged per turn.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

VERSION = 1
REASON_CODES = ("role_work", "goal_step", "need", "social", "explore", "vary", "wait")
MEANINGS = {
    "role_work": "your role's own work",
    "goal_step": "a step toward your current goal",
    "need": "restore a budget you are short of",
    "social": "deal with another Player",
    "explore": "go somewhere new",
    "vary": "break a repeat",
    "wait": "nothing better now",
}


@dataclass(frozen=True)
class TurnChoice:
    """A checked turn answer. `rejected` names the first rule it broke: shape, choice or reason_code."""

    index: int | None
    reason_code: str | None
    rejected: str | None

    @property
    def ok(self) -> bool:
        return self.rejected is None


def parse_choice(data: Any, menu_size: int) -> TurnChoice:
    """Check a turn call's JSON against the menu and the enum. Other keys are ignored and not kept."""
    if not isinstance(data, dict) or not data:
        return TurnChoice(None, None, "shape")
    index = data.get("choice")
    if type(index) is not int or not 0 <= index < menu_size:
        return TurnChoice(None, None, "choice")
    code = data.get("reason_code")
    if type(code) is not str or code not in REASON_CODES:
        return TurnChoice(None, None, "reason_code")
    return TurnChoice(index, code, None)


def instruction() -> str:
    """The reply format for the turn prompt, naming every code once."""
    codes = "; ".join(f"{code} = {MEANINGS[code]}" for code in REASON_CODES)
    return ('Reply ONLY with JSON {"choice": <index>, "reason_code": <code>}, where <code> is one of: '
            + codes + ". Do not echo the input.")
