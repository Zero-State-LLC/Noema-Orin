"""CW-2 (#424, spec #422 R5): measure the world clock from the fleet's transition logs (D-078).

Everything here is TELEMETRY: Controller-local logs, read offline. The output carries counts, cycle
numbers, member names and verbs only, never observation text, prompts or tokens.

A WAIT sent at cycle c is confirmed when the same session's next observation shows a later cycle, or
cycle c with a `last_consequence` beginning "You wait"; for a session's last turn, when the client
recorded it as accepted. Only WAIT writes `wait_until_cycle` (engine `acfac76`), so one confirmed WAIT
covers a Controller for the cycle.
"""

from __future__ import annotations

import datetime as dt
import statistics
from pathlib import Path
from typing import Iterable, Sequence

from .planner import SHARED
from .transitions import OUTCOME_KIND, _rows

NOT_COMPUTABLE = "NOT_COMPUTABLE"
FLEET = ("m01", "m02", "m03", "m04", "m05", "m06", "maint")
WORK_VERBS = ("RECHARGE", "HARVEST")
OUTSIDE_HOLD_S = 300  # a covered cycle still uncommitted this long after the fleet's last WAIT is reported
_EMPTY = {"status": NOT_COMPUTABLE, "reason": "no_turns_in_window"}


def parse_time(text: str) -> int:
    """Epoch seconds from an integer string or an ISO 8601 time with a zone (Z or an offset)."""
    raw = str(text).strip()
    if raw.isdigit():
        return int(raw)
    try:
        when = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"not a time: {text!r}") from exc
    if when.tzinfo is None:
        raise ValueError(f"time needs a zone (Z or +hh:mm): {text!r}")
    return int(when.timestamp())


def load_turns(minds_root: Path, members: Sequence[str] = FLEET) -> list[dict]:
    """One dict per logged turn, with its WAIT confirmation worked out and no observation text kept."""
    turns: list[dict] = []
    for member in members:
        mind = Path(minds_root) / member / "mind"
        if not mind.is_dir():
            continue
        rows = list(_rows(mind))
        outcomes = {(r.get("session"), r.get("turn")): r.get("ok") for r in rows if r.get("kind") == OUTCOME_KIND}
        steps = [r for r in rows if r.get("kind") != OUTCOME_KIND and isinstance(r.get("ts"), (int, float))]
        for i, row in enumerate(steps):
            nxt = steps[i + 1] if i + 1 < len(steps) else None
            if nxt is not None and not (nxt.get("session") == row.get("session")
                                        and nxt.get("turn") == row.get("turn", -2) + 1):
                nxt = None
            action = str(((row.get("action") or {}).get("action")) or "").upper()
            ok = outcomes.get((row.get("session"), row.get("turn")))
            confirmed = None
            if action == "WAIT":
                confirmed = _confirmed(row, nxt, ok)
            energy = ((row.get("obs") or {}).get("resources") or {}).get("energy")
            turns.append({
                "member": member, "ts": int(row["ts"]), "session": row.get("session"), "turn": row.get("turn"),
                "cycle": row.get("cycle") if type(row.get("cycle")) is int else None,
                "source": row.get("source"), "action": action, "replaced": row.get("replaced"),
                "energy": energy if type(energy) in (int, float) else None,
                "ok": ok if isinstance(ok, bool) else None, "confirmed": confirmed,
                "last_in_session": nxt is None,
            })
    return turns


def _confirmed(row: dict, nxt: dict | None, ok) -> bool:
    cycle = row.get("cycle")
    if nxt is None:
        return ok is True
    nxt_cycle = nxt.get("cycle")
    if type(cycle) is not int or type(nxt_cycle) is not int:
        return False
    consequence = str((nxt.get("obs") or {}).get("last_consequence") or "")
    return nxt_cycle > cycle or (nxt_cycle == cycle and consequence.startswith("You wait"))


def measure(turns: Iterable[dict], start: int, end: int, *,
            exclude: Iterable[tuple[int, int]] = ()) -> dict:
    """M1 to M5 for one wall-time window [start, end), minus any excluded intervals (restarts).

    Counts come from the turns inside the window. Cycle starts and WAITs come from every loaded turn,
    because a cycle can begin before the window and a WAIT sent then still covers that cycle.
    """
    turns = list(turns)
    exclude = [(int(a), int(b)) for a, b in exclude]
    excluded_s = sum(max(0, min(b, end) - max(a, start)) for a, b in exclude)
    seconds = max(0, end - start - excluded_s)
    rows = [t for t in turns if start <= t["ts"] < end and not any(a <= t["ts"] < b for a, b in exclude)]
    report = {
        "label": "TELEMETRY",
        "window": {"start": _iso(start), "end": _iso(end), "seconds": end - start, "excluded_seconds": excluded_s},
        "turns": len(rows),
        "members_seen": sorted({t["member"] for t in rows}),
    }
    if not rows or seconds == 0:
        return {**report, **{k: dict(_EMPTY) for k in (
            "m1_cycle_rate", "m2_wait_coverage", "m3_accepted", "m4_cost", "m5_session_end_energy")}}
    per_day = 86400 / seconds
    first_seen: dict[int, int] = {}
    for t in turns:
        if t["cycle"] is not None:
            first_seen[t["cycle"]] = min(t["ts"], first_seen.get(t["cycle"], t["ts"]))
    report["m1_cycle_rate"], closed, last = _m1(rows, first_seen, end, per_day)
    report["m2_wait_coverage"] = _m2(turns, first_seen, closed, last)
    report["m3_accepted"] = _m3(rows, per_day)
    report["m4_cost"] = _m4(rows)
    report["m5_session_end_energy"] = _m5(rows)
    return report


def _m1(rows: list[dict], first_seen: dict[int, int], end: int, per_day: float):
    cycles = sorted({t["cycle"] for t in rows if t["cycle"] is not None})
    if not cycles:
        return {"status": NOT_COMPUTABLE, "reason": "no_cycle_in_window"}, {}, None
    later = sorted(first_seen)
    closed = {}  # cycle -> when the next cycle was first seen, if before the window's end
    for c in cycles:
        nxt = next((n for n in later if n > c), None)
        if nxt is not None and first_seen[nxt] < end:
            closed[c] = first_seen[nxt]
    holds = [(closed[c] - first_seen[c], c, False) if c in closed else (end - first_seen[c], c, True) for c in cycles]
    longest = max(holds, key=lambda h: (h[0], -h[1]))
    committed = cycles[-1] - cycles[0]
    return {
        "first_cycle": cycles[0], "last_cycle": cycles[-1], "committed": committed,
        "committed_per_24h": round(committed * per_day, 2),
        "longest_hold_s": {"cycle": longest[1], "seconds": longest[0], "open": longest[2]},
    }, closed, cycles[-1]


def _m2(turns: list[dict], first_seen: dict[int, int], closed: dict[int, int], last) -> dict:
    if last is None:
        return {"status": NOT_COMPUTABLE, "reason": "no_cycle_in_window"}
    acting: dict[int, set] = {}
    waited: dict[int, dict[str, int]] = {}
    last_wait: dict[int, dict[str, int]] = {}
    for t in turns:
        c = t["cycle"]
        if c is None:
            continue
        acting.setdefault(c, set()).add(t["member"])
        if t["action"] == "WAIT" and t["confirmed"]:
            seen = waited.setdefault(c, {})
            seen[t["member"]] = min(t["ts"], seen.get(t["member"], t["ts"]))
            latest = last_wait.setdefault(c, {})
            latest[t["member"]] = max(t["ts"], latest.get(t["member"], t["ts"]))
    holdouts, outside, covered = {}, [], 0
    explained: dict[str, list[str]] = {}
    last_waiter: dict[str, int] = {}
    slowest = None
    for c in sorted(closed):
        missing = acting.get(c, set()) - set(waited.get(c, {}))
        if missing:
            holdouts[str(c)] = sorted(missing)
            late = _late_waiters(c - 1, acting, waited, last_wait)
            if missing & late:
                explained[str(c)] = sorted(missing & late)
            continue
        covered += 1
        member, at = max(waited[c].items(), key=lambda kv: (kv[1], kv[0]))
        last_waiter[member] = last_waiter.get(member, 0) + 1
        after = at - first_seen[c]
        if slowest is None or after > slowest["seconds"]:
            slowest = {"cycle": c, "member": member, "seconds": after}
        lag = closed[c] - at
        if lag > OUTSIDE_HOLD_S:
            outside.append({"cycle": c, "lag_s": lag})
    return {
        "closed_cycles": len(closed),
        "covered": covered,
        "share": round(covered / len(closed), 4) if closed else NOT_COMPUTABLE,
        "holdouts": holdouts,
        "last_waiter": dict(sorted(last_waiter.items())),
        "slowest_last_wait": slowest if slowest is not None else NOT_COMPUTABLE,
        "late_waits": {
            "label": "INFERRED",
            "rule": "a confirmed WAIT filed under cycle c-1 but sent after c-1's last first-WAIT most likely "
                    "reached the world after c-1 committed, so it covers c",
            "holdouts_explained": explained,
            "share_counting_late_waits": round(
                (covered + sum(1 for c, m in explained.items() if m == holdouts[c])) / len(closed), 4)
            if closed else NOT_COMPUTABLE,
        },
        "open_cycle": {"cycle": last, "acting": sorted(acting.get(last, set())),
                       "waited": sorted(waited.get(last, {}))},
        "held_after_fleet_waited": {
            "status": NOT_COMPUTABLE,
            "reason": f"every acting fleet Controller had WAITed; still uncommitted after {OUTSIDE_HOLD_S} s",
            "cycles": outside,
        },
    }


def _late_waiters(c: int, acting: dict[int, set], waited: dict[int, dict[str, int]],
                  last_wait: dict[int, dict[str, int]]) -> set[str]:
    """Members whose confirmed WAIT filed under cycle c came after c's last first-WAIT (its likely commit).

    Only for a cycle every acting member WAITed in; otherwise its commit time is not estimated.
    """
    firsts = waited.get(c)
    if not firsts or acting.get(c, set()) - set(firsts):
        return set()
    commit = max(firsts.values())
    return {m for m, ts in last_wait.get(c, {}).items() if ts > commit}


def _m3(rows: list[dict], per_day: float) -> dict:
    out = {}
    for verb in WORK_VERBS:
        mine = [t for t in rows if t["action"] == verb]
        accepted = sum(t["ok"] is True for t in mine)
        out[verb] = {"accepted": accepted, "rejected": sum(t["ok"] is False for t in mine),
                     "unknown": sum(t["ok"] is None for t in mine),
                     "accepted_per_24h": round(accepted * per_day, 2)}
    return out


def _m4(rows: list[dict]) -> dict:
    forced = [t for t in rows if t["source"] == "cycle_wait"]
    out = {"forced_waits": len(forced), "forced_share": round(len(forced) / len(rows), 4)}
    if forced and any(not t.get("replaced") for t in forced):
        out["displaced_role_work"] = NOT_COMPUTABLE
        out["displaced_role_share"] = NOT_COMPUTABLE
        out["reason"] = "forced WAIT rows without a replaced verb"
        return out
    displaced = sum(str(t["replaced"]).upper() not in SHARED for t in forced)
    out["displaced_role_work"] = displaced
    out["displaced_role_share"] = round(displaced / len(rows), 4)
    return out


def _m5(rows: list[dict]) -> dict:
    ends: dict[str, list] = {}
    last: dict[tuple, dict] = {}
    for t in rows:
        key = (t["member"], t["session"])
        if key not in last or (t["turn"] or 0) >= (last[key]["turn"] or 0):
            last[key] = t
    for (member, _session), t in last.items():
        if t["energy"] is not None:
            ends.setdefault(member, []).append(t["energy"])
    return {m: statistics.median(v) for m, v in sorted(ends.items())}


def _iso(epoch: int) -> str:
    return dt.datetime.fromtimestamp(epoch, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
