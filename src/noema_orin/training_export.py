"""Training export of accepted-outcome transitions, stripped of other Players' content (T-11, #404, R12).

D-079 authorizes training on this fleet's own D-078 rows. Whether rows that hold other Players' messages
and identities may be used is Noema-Specs' call under its consent rules (O-2). Until it rules, this export
keeps an allowlist of structured fields and nothing else:

- No free text of any kind: no message, line, label, name, description, reason, notice or play text.
- An identifier leaves raw only when the same observation shows it to be a world object (a room, an exit,
  an entity, a movement target, a material's origin room) and it neither equals nor contains any Player
  identity the log shows. Any other identifier becomes `SELF`, `PLAYER` or `OTHER`.
- Player identities are gathered from every row first (any key naming a player, agent, handle, holder,
  creator, member and the like, and the targets of Player-directed affordances), then from each row
  again as it is written, so an identity seen once is stripped everywhere.
- Only turns with exactly one receipt saying `ok: true` are exported. Refused, unknown and
  world-failure turns are counted and left out.
- Fields this module does not name never reach the file, including fields added to observations later.

This module writes one private file (mode 0600, refuses to overwrite, never inside `mind/`). Moving the
file off the device, and training on it or running a model trained on it, are separate owner decisions.
"""

from __future__ import annotations

from collections import Counter
import gzip
import json
import os
from pathlib import Path
import re
from typing import Any, Iterable, Mapping

from .consequence import BUDGETS, _arguments_of, features
from .transitions import OUTCOME_KIND, SCHEMA_VERSION, _rows, about_action

KIND = "accepted_transition"
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_IDENTITY_KEY_RE = re.compile(
    r"player|agent|handle|holder|creator|member|seller|buyer|owner|author|speaker|sender|recipient|"
    r"successor|acting_for|challenger|poster|counterparty|issuer", re.IGNORECASE)
_SENTINELS = frozenset({"none", "null", "unknown", "n/a", "self", "nobody", "-"})
MIN_SUBSTRING = 4  # shorter identities are only replaced on an exact match
_ARGUMENT_IDS = frozenset({"target_id", "player_id", "agent_id", "acting_for", "office_id", "org_id",
                           "entity_id", "room_id", "exit_id"})
_ARGUMENT_TOKENS = frozenset({"kind", "operation", "resource", "extent", "direction", "material", "grade"})
_ARGUMENT_NUMBERS = frozenset({"amount", "quantity"})
_WORLD_TARGET_KINDS = frozenset({"EXIT", "ROOM", "ENTITY"})


def _number(value: Any) -> bool:
    return type(value) in (int, float) and value == value and value not in (float("inf"), float("-inf"))


def _add(found: set, value: Any) -> None:
    if isinstance(value, str):
        value = value.strip()
        if value and value.lower() not in _SENTINELS:
            found.add(value)


def _collect(value: Any, found: set, depth: int = 0) -> None:
    """Every Player identity a structure names, at any depth."""
    if depth > 16:
        return
    if isinstance(value, Mapping):
        target = value.get("target")
        directed = (str(value.get("kind") or "").upper() == "AGENT"
                    or (isinstance(target, Mapping) and str(target.get("kind") or "").upper() == "AGENT"))
        for key, item in value.items():
            if _IDENTITY_KEY_RE.search(str(key)):
                if isinstance(item, str):
                    _add(found, item)
                    directed = True
                elif isinstance(item, list):
                    for entry in item:
                        _add(found, entry) if isinstance(entry, str) else None
            _collect(item, found, depth + 1)
        if directed:
            _add(found, value.get("target_id"))
    elif isinstance(value, list):
        for item in value:
            _collect(item, found, depth + 1)


def _identities(obs: Any, action: Any) -> tuple[set, set]:
    selves, others = set(), set()
    if isinstance(obs, Mapping):
        _add(selves, obs.get("self"))
        _collect(obs, others)
    if isinstance(action, Mapping):
        _collect(action.get("arguments"), others)
    return selves, others


class _Stripper:
    def __init__(self, selves: Iterable[str], others: Iterable[str]) -> None:
        self.selves = frozenset(selves)
        self.others = frozenset(others) - self.selves
        needles = sorted((s for s in self.selves | self.others if len(s) >= MIN_SUBSTRING), key=len, reverse=True)
        self.pattern = re.compile("|".join(map(re.escape, needles)), re.IGNORECASE) if needles else None

    def widened(self, selves: set, others: set) -> "_Stripper":
        if selves <= self.selves and others <= (self.others | self.selves):
            return self
        return _Stripper(self.selves | selves, self.others | others)

    def _names_someone(self, value: str) -> bool:
        return value in self.selves or value in self.others or bool(self.pattern and self.pattern.search(value))

    def ident(self, value: Any, world: set) -> str | None:
        """A world object's id as written, else SELF, PLAYER or OTHER."""
        if value is None:
            return None
        if not isinstance(value, str) or not value:
            return "OTHER"
        if value in self.selves:
            return "SELF"
        if value in self.others:
            return "PLAYER"
        if value in world and _TOKEN_RE.match(value) and not self._names_someone(value):
            return value
        return "OTHER"

    def token(self, value: Any) -> str | None:
        """A short code-like string (a verb, a type, a direction) that names nobody; else None."""
        if isinstance(value, str) and _TOKEN_RE.match(value) and not self._names_someone(value):
            return value
        return None


def _list(value: Any) -> list:
    return [item for item in value if isinstance(item, Mapping)] if isinstance(value, list) else []


def _world_ids(obs: Mapping[str, Any]) -> set:
    location = obs.get("location") if isinstance(obs.get("location"), Mapping) else {}
    ids = {location.get("room_id")}
    ids |= {x.get("to_room_id") for x in _list(location.get("exits"))}
    ids |= {e.get("entity_id") for e in _list(location.get("entities")) + _list(obs.get("entities"))}
    ids |= {lot.get("origin_room_id") for lot in _list(obs.get("material_lots"))}
    for aff in _list(obs.get("affordances")):
        if str(aff.get("kind") or "").lower() == "move":
            ids.add(aff.get("target_id"))
        target = aff.get("target")
        if isinstance(target, Mapping) and str(target.get("kind") or "").upper() in _WORLD_TARGET_KINDS:
            ids |= {target.get(k) for k in ("exit_id", "room_id", "entity_id", "target_id")}
    return {i for i in ids if isinstance(i, str)}


def _pick(source: Mapping[str, Any], fields: dict) -> dict:
    """Keep `fields` present in `source` whose cleaned value is not None. `fields` maps name -> cleaner."""
    out = {}
    for name, clean in fields.items():
        if name in source:
            value = clean(source[name])
            if value is not None:
                out[name] = value
    return out


def strip_observation(obs: Any, stripper: _Stripper) -> dict | None:
    if not isinstance(obs, Mapping):
        return None
    world = _world_ids(obs)
    ident = lambda v: stripper.ident(v, world)  # noqa: E731
    number = lambda v: v if _number(v) else None  # noqa: E731
    flag = lambda v: v if isinstance(v, bool) else None  # noqa: E731
    out = _pick(obs, {"cycle": number, "sequence": number, "in_world": flag,
                      "self": lambda v: stripper.ident(v, set())})
    resources = obs.get("resources")
    if isinstance(resources, Mapping):
        out["resources"] = {b: resources[b] for b in BUDGETS if _number(resources.get(b))}
    location = obs.get("location")
    if isinstance(location, Mapping):
        out["location"] = _pick(location, {"room_id": ident})
        out["location"]["exits"] = [_pick(x, {"direction": stripper.token, "to_room_id": ident})
                                    for x in _list(location.get("exits"))]
        out["location"]["entities"] = [
            _pick(e, {"entity_id": ident, "entity_type": stripper.token, "condition": number,
                      "harvestable": flag, "repairable": flag, "scar": flag,
                      "stock_resource": stripper.token, "stock_amount": number})
            for e in _list(location.get("entities"))]
    if "material_lots" in obs:
        out["material_lots"] = [_pick(lot, {"material": stripper.token, "grade": stripper.token,
                                            "amount": number, "origin_room_id": ident})
                                for lot in _list(obs.get("material_lots"))]
    affordances = []
    for aff in _list(obs.get("affordances")):
        row = _pick(aff, {"action": stripper.token, "verb": stripper.token, "operation": stripper.token,
                          "kind": stripper.token, "available": flag, "target_id": ident})
        requires = aff.get("requires")
        if isinstance(requires, Mapping):
            row["requires"] = {k: v for k, v in requires.items()
                               if stripper.token(k) is not None and _number(v)}
        target = aff.get("target")
        if isinstance(target, Mapping) and stripper.token(target.get("kind")) is not None:
            row["target_kind"] = target["kind"]
        affordances.append(row)
    out["affordances"] = affordances
    return out


def strip_action(action: Any, obs: Any, stripper: _Stripper) -> dict:
    action = action if isinstance(action, Mapping) else {}
    world = _world_ids(obs) if isinstance(obs, Mapping) else set()
    arguments = action.get("arguments") if isinstance(action.get("arguments"), Mapping) else {}
    keys = sorted(k for k in arguments if isinstance(k, str) and stripper.token(k) is not None)
    kept = {}
    for key in keys:
        value = arguments[key]
        if key in _ARGUMENT_IDS:
            kept[key] = stripper.ident(value, world)
        elif key in _ARGUMENT_TOKENS and stripper.token(value) is not None:
            kept[key] = value
        elif key in _ARGUMENT_NUMBERS and _number(value):
            kept[key] = value
    return {"action": stripper.token(str(action.get("action") or "").upper()),
            "target_id": stripper.ident(action.get("target_id"), world),
            "arguments": kept, "argument_keys": keys}


def _model_key(obs: Any, action: Any, stripper: _Stripper) -> list | None:
    """The consequence model's context key, computed on the raw row and then cleaned like the rest."""
    if not isinstance(obs, Mapping) or not isinstance(action, Mapping):
        return None
    key = list(features(obs, str(action.get("action") or ""), action.get("target_id"), _arguments_of(action)))
    key[0] = stripper.token(key[0])
    if key[4] != "?":
        key[4] = stripper.ident(key[4], _world_ids(obs))
    return key


def _first_pass(mind: Path, newest_segments: int | None) -> tuple[dict, set, set]:
    receipts, outcomes, selves, others = Counter(), {}, set(), set()
    for row in _rows(mind, newest_segments):
        if row.get("kind") == OUTCOME_KIND:
            key = (row.get("session"), row.get("turn"))
            receipts[key] += 1
            outcomes[key] = {k: row[k] for k in ("ok", "code", "failure") if k in row}
            continue
        s, o = _identities(row.get("obs"), row.get("action"))
        selves |= s
        others |= o
    return {k: v for k, v in outcomes.items() if receipts[k] == 1}, selves, others


def _pairs(mind: Path, newest_segments: int | None):
    """(turn row, next observation in the same session or None), in log order."""
    prev = None
    for row in _rows(mind, newest_segments):
        if row.get("kind") == OUTCOME_KIND:
            continue
        if prev is not None:
            follows = (row.get("session") == prev.get("session") and isinstance(prev.get("turn"), int)
                       and row.get("turn") == prev["turn"] + 1)
            yield prev, row.get("obs") if follows else None
        prev = row
    if prev is not None:
        yield prev, None


def export_accepted(mind: Path, out: Path, *, newest_segments: int | None = None) -> dict:
    """Write accepted-outcome transitions from one `mind/` to a new gzip JSONL file. Returns counts only."""
    mind, out = Path(mind), Path(out)
    if out.parent.resolve().is_relative_to(mind.resolve()):
        raise ValueError("output_inside_mind")
    if out.exists() or out.is_symlink():
        raise ValueError("output_exists")
    outcomes, selves, others = _first_pass(mind, newest_segments)
    base = _Stripper(selves, others)
    counts = Counter()
    sessions: dict = {}
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as packed:
            for row, next_obs in _pairs(mind, newest_segments):
                counts["turns"] += 1
                session = sessions.setdefault(row.get("session"), f"s{len(sessions) + 1:06d}")
                outcome = outcomes.get((row.get("session"), row.get("turn")))
                if not isinstance(outcome, Mapping) or type(outcome.get("ok")) is not bool:
                    counts["excluded_unknown"] += 1
                    continue
                if not outcome["ok"]:
                    counts["excluded_refused" if about_action(outcome) else "excluded_world"] += 1
                    continue
                obs, action = row.get("obs"), row.get("action")
                s1, o1 = _identities(obs, action)
                s2, o2 = _identities(next_obs, None)
                stripper = base.widened(s1 | s2, o1 | o2)
                record = {
                    "v": SCHEMA_VERSION, "label": "TELEMETRY", "kind": KIND, "session": session,
                    "turn": row.get("turn") if isinstance(row.get("turn"), int) else None,
                    "ts": int(row["ts"]) if _number(row.get("ts")) else None,
                    "cycle": row.get("cycle") if _number(row.get("cycle")) else None,
                    "source": stripper.token(row.get("source")),
                    "key": _model_key(obs, action, stripper),
                    "obs": strip_observation(obs, stripper),
                    "action": strip_action(action, obs, stripper),
                    "next_obs": strip_observation(next_obs, stripper),
                    "outcome": {"ok": True},
                }
                packed.write((json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
                              + "\n").encode("utf-8"))
                counts["exported"] += 1
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    return {"label": "TELEMETRY", "kind": "accepted_transition_export", "turns": counts["turns"],
            "exported": counts["exported"], "excluded_refused": counts["excluded_refused"],
            "excluded_world": counts["excluded_world"], "excluded_unknown": counts["excluded_unknown"]}
