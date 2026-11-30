"""Private, bounded settlement journal. Action receipts are not world-state claims.

No mutating action is ever replayed here. Identity hashes include the complete final
proposal, but only an explicit structural observation allowlist reaches disk.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .transitions import outcome_of, store_failure

MAX_PENDING = 64
MAX_PROCESSED = 256
MAX_SNAPSHOT_BYTES = 8192
MAX_FILE_BYTES = 700_000
_FIELDS = frozenset({
    "sequence", "cycle", "self", "location", "room_id", "entities", "entity_id",
    "resources", "energy", "attention", "compute", "storage", "condition", "status",
    "integrity", "damage", "target_id", "player_id", "players_here", "organizations",
    "org_id", "governance_rule", "published", "admission_mode", "open_contracts",
    "contract_id", "contracts", "scars", "scar_id", "strength", "fossilized",
    "contests", "contest_id", "lore_attractors", "attractor_id", "basin", "inventory",
    "material_lots", "lot_id", "quantity", "quality", "material", "equipment",
    "agreements", "agreement_id", "parties", "subject_ref", "record_id", "records",
    "world", "world_id", "genesis_id", "genesis_hash", "item_id", "poster_id", "shop_listings",
    "listing_id", "fills_remaining", "stall_id", "reconstruction_confidence", "exits", "to_room_id",
    "completed", "fulfilled", "progress", "capacity", "used", "free",
    "profile", "protocol", "protocol_version", "controller_id",
})


def _get(obj: Any, key: str, default=None):
    return obj.get(key, default) if isinstance(obj, Mapping) else getattr(obj, key, default)


def _definitive_rejection(result: Any, command: Any, outcome: dict) -> bool:
    """A failed send is not proof that the world rejected its mutation.

    Ambiguous transport/store metadata wins over the SDK's generic rejection
    class and masked-error normalization. Only a terminal or explicit rejection
    receipt (including a local invalid proposal) releases pending eligibility.
    """
    failures = {str(_get(value, "value", value)) for value in
                (outcome.get("failure"), _get(result, "failure"), _get(command, "failure"))}
    error = _get(command, "error")
    codes = {str(outcome.get("code") or "")}
    if isinstance(error, Mapping):
        codes.add(str(error.get("code") or ""))
    status = _get(command, "http_status")
    if (failures & {"RETRYABLE_TRANSPORT", "PROTOCOL", "SETTLEMENT_FAILURE", "SETTLEMENT_RESYNC"}
            or any(code in {"RETRYABLE_TRANSPORT", "SETTLEMENT_RETRY", "SETTLEMENT_RESYNC"}
                   or store_failure(code) for code in codes)
            or (type(status) is int and status >= 500)):
        return False
    raw = _get(command, "raw")
    body = raw.get("body") if isinstance(raw, Mapping) else None
    return (_get(command, "settled") is True
            or bool(failures & {"ACTION_REJECTED", "INVALID_PROPOSAL"})
            or (isinstance(body, Mapping) and body.get("ok") is False)
            or (isinstance(_get(command, "observation"), Mapping)
                and isinstance(error, Mapping) and bool(error.get("code"))))


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def communication_key(text: str) -> str:
    """Opaque equality key for an accepted notice. Never stores its contents."""
    return "communication:" + _digest(str(text))


def _identity(proposal: Any) -> str:
    return _digest({"action": _get(proposal, "action"), "target_id": _get(proposal, "target_id"),
                    "arguments": _get(proposal, "arguments") or {}})


def observation_identity_conflicts(before: Mapping, after: Mapping) -> bool:
    """Reject contradictory observed identity without inventing absent evidence.

    This is a consistency guard, not an independent activation/binding proof.
    The hosted SDK's world label is compared only with another world label.
    """
    return any(before.get(key) is not None and after.get(key) is not None
               and before[key] != after[key]
               for key in ("self", "world", "world_id", "genesis_id", "genesis_hash"))


def _snapshot(value: Any) -> dict:
    def clean(v, depth=0, key=None):
        if depth > 5:
            return None
        if isinstance(v, Mapping):
            return {k: clean(item, depth + 1, k) for k, item in v.items() if k in _FIELDS}
        if isinstance(v, (list, tuple)):
            return [clean(item, depth + 1) for item in v] if len(v) <= 24 else None
        if isinstance(v, str):
            if key in {"profile", "protocol", "protocol_version", "controller_id"}:
                return v if len(v) <= 256 else None
            if key == "world":
                return v if len(v) <= 160 else None
            return _identifier(v)
        if type(v) is float and not math.isfinite(v):
            return None
        if v is None or type(v) in (bool, int, float):
            return v
        return None
    result = clean(value) if isinstance(value, Mapping) else {}
    # Keep essential scalar/room context if a structural list exhausts the budget.
    if len(json.dumps(result)) > MAX_SNAPSHOT_BYTES:
        result = {k: result[k] for k in ("sequence", "cycle", "self", "world", "world_id", "genesis_id",
                                        "genesis_hash", "profile", "protocol", "protocol_version",
                                        "controller_id", "resources", "location") if k in result}
        if isinstance(result.get("location"), dict):
            result["location"] = {"room_id": result["location"].get("room_id")}
        result["snapshot_truncated"] = True
    return result


def _identifier(value: Any) -> str | None:
    # IDs are atomic, not an avenue to persist arbitrary messages or prompts.
    if not isinstance(value, str) or not value or len(value) > 160:
        return None
    if not all(c.isalnum() or c in "._:/-" for c in value):
        return None
    return value


def _markers(canonical: dict, proposal: Any, metadata: dict) -> list[list]:
    action = _get(proposal, "action")
    args = _get(proposal, "arguments") or {}
    target = _identifier(_get(proposal, "target_id"))
    room = _identifier((canonical.get("location") or {}).get("room_id"))
    rows = []
    def add(text, kind, where=None):
        if text:
            rows.append([text, kind, where])
    if action == "BOARD" and isinstance(args.get("text"), str) and args["text"]:
        add(communication_key(args["text"]), "noticed")
    elif action == "ORG_OFFICE_ACT" and isinstance(args.get("notice"), str) and args["notice"]:
        add(communication_key(args["notice"]), "noticed")
    elif action == "MESSAGE" and metadata.get("welcome") is True:
        add(_identifier(args.get("recipient_id")) or _identifier(args.get("player_id")) or target, "welcomed")
    elif action == "ORG_GOVERNANCE_RULE":
        org = _identifier(args.get("org_id")) or target
        if org and (args.get("rule") or {}).get("admission_mode") == "OPEN_CHARTER":
            add("open_charter:" + org, "governance_rule")
    elif action == "COMMEMORATE":
        add(_identifier(args.get("attractor_id")) or _identifier(args.get("scar_id")) or target,
            "commemorated", room)
    elif action in ("RECONSTRUCT_PUBLISH", "RECONSTRUCT_SUPERSEDE"):
        subject = _identifier(args.get("subject_ref"))
        if subject:
            add(("revised:" if action == "RECONSTRUCT_SUPERSEDE" else "") + subject, "published")
            from .orin_adapter import _subject_state_fingerprint
            add(_subject_state_fingerprint(canonical, subject), "subject_state")
    elif action == "AGREEMENT_FORM":
        party = _identifier(args.get("player_id")) or target
        if party:
            add("agreement:" + party, "published")
    return rows


def _one_shot_keys(markers: list, track: str | None = None) -> set[str]:
    # Scheduling keys are not completion facts. Exclude corroborating state
    # fingerprints: a subject's changing state does not identify another action.
    keys = {_digest([kind, text]) for text, kind, _ in markers if kind != "subject_state"}
    if track:
        keys.add(_digest(["focus", track]))
    return keys


class OutcomeJournal:
    """One ordered client session at a time, with durable, non-retriable unknowns.

    `reconcile` consumes a complete cumulative play report, not an incremental
    suffix. It stops at the first identity mismatch. Repeated reports are safe.
    `telemetry` contains aggregate counters only, never observation payloads.
    """
    def __init__(self, mind: Path | None):
        self.path = Path(mind) / "outcome-journal.json" if mind is not None else None
        self.session: str | None = None
        self.rows: list[dict] = []
        self.abandoned: list[dict] = []
        self.processed: list[str] = []
        self.counters = {k: 0 for k in ("accepted", "rejected", "abandoned_unknown", "evicted_unknown", "corrupt")}
        self.overflow = 0
        if self.path and self.path.exists():
            try:
                if self.path.stat().st_size > MAX_FILE_BYTES:
                    raise ValueError("oversize")
                state = json.loads(self.path.read_text())
                if not isinstance(state, dict) or not all(isinstance(state.get(k, []), list) for k in ("pending", "abandoned", "processed")):
                    raise ValueError("invalid journal")
                self.abandoned = list(state.get("abandoned", []))[-MAX_PENDING:]
                self.rows = list(state.get("pending", []))[:MAX_PENDING]
                if not all(isinstance(r, dict) and {"id", "identity", "status", "before", "markers", "action", "target_id"} <= r.keys()
                           and r["status"] in {"unknown", "accepted", "rejected"} for r in self.rows):
                    raise ValueError("invalid pending rows")
                self.processed = list(state.get("processed", []))[-MAX_PROCESSED:]
                self.counters.update({k: max(0, int(state.get("counters", {}).get(k, 0))) for k in self.counters})
            except (ValueError, TypeError, OSError, AttributeError):
                self.counters["corrupt"] += 1
                self.rows = []
        # Deliberately do not restore a live session. Restart cannot bind a report.

    @property
    def telemetry(self) -> dict:
        return {"label": "TELEMETRY", **self.counters,
                "pending_unknown": sum(r.get("status") == "unknown" for r in self.rows) + self.overflow,
                "retained_unknown": len(self.abandoned)}

    def _save(self):
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        state = {"v": 1, "pending": self.rows, "abandoned": self.abandoned,
                 "processed": self.processed[-MAX_PROCESSED:], "counters": self.counters}
        data = json.dumps(state, separators=(",", ":"), allow_nan=False)
        if len(data.encode()) > MAX_FILE_BYTES:
            raise ValueError("bounded outcome journal exceeded")
        fd, name = tempfile.mkstemp(prefix=".outcomes-", dir=self.path.parent)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
            directory = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def begin_session(self) -> str:
        unknown = [r for r in self.rows if r.get("status") == "unknown"]
        self.counters["abandoned_unknown"] += len(unknown)
        self.abandoned.extend({"id": r["id"], "identity": r["identity"], "status": "abandoned_unknown",
                               "markers": r["markers"], "track": r.get("track"),
                               "before": {k: r["before"][k] for k in
                                          ("self", "world", "world_id", "genesis_id", "genesis_hash")
                                          if k in r["before"]}} for r in unknown)
        excess = max(0, len(self.abandoned) - MAX_PENDING)
        self.counters["evicted_unknown"] += excess
        self.abandoned = self.abandoned[-MAX_PENDING:]
        self.rows = []
        self.overflow = 0
        self.session = uuid.uuid4().hex
        self._save()
        return self.session

    def is_pending(self, canonical: dict, proposal: Any, metadata: dict | None = None) -> bool:
        """Suppress retained unresolved one-shots, never infer their acceptance.

        Rejections release eligibility. Unknowns retain bounded suppression over
        session/restart boundaries rather than blindly replaying the mutation.
        """
        args = _get(proposal, "arguments") or {}
        track = (_identifier(str(args.get("track") or "").strip().lower())
                 if _get(proposal, "action") in ("FOCUS", "COMMIT.FOCUS") else None)
        keys = _one_shot_keys(_markers(canonical, proposal, metadata or {}), track)
        if not keys:
            return False
        if len(self.rows) >= MAX_PENDING:
            # Do not return unjournalled one-shot work after exhausting capacity.
            return True
        for row in self.rows + self.abandoned:
            if (row.get("status") in ("unknown", "abandoned_unknown")
                    and not observation_identity_conflicts(row.get("before") or {}, canonical)
                    and keys & _one_shot_keys(row.get("markers") or [], row.get("track"))):
                return True
        return False

    def note(self, canonical: dict, proposal: Any, metadata: dict | None = None) -> str | None:
        if self.session is None:
            raise RuntimeError("begin_session required")
        if len(self.rows) >= MAX_PENDING:
            self.overflow += 1
            self.counters["evicted_unknown"] += 1
            self._save()
            return None
        identity = _identity(proposal)
        eid = _digest([self.session, len(self.rows), identity])
        before = _snapshot(canonical)
        self.rows.append({"id": eid, "identity": identity, "before": before,
                          "action": _identifier(_get(proposal, "action")) or "UNKNOWN",
                          "target_id": _identifier(_get(proposal, "target_id")),
                          "goal_bound": metadata is not None and "goal_id" in metadata,
                          "goal_id": _identifier((metadata or {}).get("goal_id")),
                          "track": (_identifier(str((_get(proposal, "arguments") or {}).get("track") or "").strip().lower())
                                    if _get(proposal, "action") in ("FOCUS", "COMMIT.FOCUS") else None),
                          "supply_party": ((_identifier((_get(proposal, "arguments") or {}).get("player_id"))
                                            or _identifier(_get(proposal, "target_id")))
                                           if _get(proposal, "action") == "SUPPLY" else None),
                          "markers": _markers(canonical, proposal, metadata or {}), "status": "unknown"})
        self._save()
        return eid

    def dependency_receipts(self, goal) -> dict[str, str]:
        """Expose only original attempt IDs and proof states, never report payloads."""
        if self.session is None:
            return {}  # A persisted report is not an authenticated live session.
        states = {}
        for row in self.rows:
            before = _get(row.get("before"), "sequence")
            eid = row.get("id")
            if (row.get("goal_bound") is not True or row.get("goal_id") != goal.step_id
                    or type(before) is not int or not goal.created_seq <= before < goal.expires_seq
                    or not isinstance(eid, str) or len(eid) != 64):
                continue
            if row.get("dependency_disputed") is True:
                states[eid] = "disputed"
            elif (type(goal.completed_seq) is int
                  and _get(row.get("dependency_proof"), "seq") == goal.completed_seq):
                states[eid] = "verified"
            else:
                states[eid] = row["status"] if row["status"] != "accepted" else "unavailable"
        return states

    def reconcile(self, report: Any, memory: Any, agenda_manager: Any = None, *,
                  on_evidence=None, observation_validator=None, on_terminal=None) -> dict:
        """Reconcile exact receipts, validating raw scope before lossy projection.

        The optional strict consumer must return True or the row stays unknown.
        It is applied before markers, goals, callbacks or processed checkpoints.
        Legacy consumers retain their existing observation-identity checks.
        on_terminal receives original ordinals only after validated reconciliation:
        explicit settled acceptance with observed after, or definitive rejection.
        """
        def valid_observation(observation):
            if observation_validator is None:
                return True
            try:
                return observation_validator(observation) is True
            except (ValueError, TypeError):
                return False

        counts = {k: 0 for k in ("accepted", "rejected", "unknown", "duplicate", "mismatch", "markers", "after_missing")}
        confirmed_tracks = []
        turns = report if isinstance(report, (list, tuple)) else _get(report, "turns", [])
        results = [r for r in (turns or []) if _get(r, "proposal") is not None]
        aligned = self.session is not None
        for index, row in enumerate(self.rows):
            result = results[index] if index < len(results) else None
            if aligned and result is not None:
                try:
                    aligned = _identity(_get(result, "proposal")) == row["identity"]
                except (TypeError, ValueError):
                    aligned = False
                if not aligned:
                    counts["mismatch"] += 1
            if not aligned or result is None:
                counts["unknown"] += row["status"] == "unknown"
                continue
            if not valid_observation(row["before"]):
                counts["mismatch"] += 1
                counts["unknown"] += row["status"] == "unknown"
                continue
            duplicate = row["id"] in self.processed
            if duplicate:
                counts["duplicate"] += 1
            outcome = outcome_of(result)
            command = _get(result, "result")
            # Unknown settlement is not a rejection: a response can be lost after
            # the mutation landed. Do not process it or release one-shot guards.
            if (command is None or (outcome["ok"] and _get(command, "settled") is False)
                    or (not outcome["ok"] and not _definitive_rejection(result, command, outcome))):
                counts["unknown"] += 1
                continue
            status = "accepted" if outcome["ok"] else "rejected"
            observation = _get(command, "observation")
            after = None
            if isinstance(observation, Mapping):
                raw_after = observation.get("canonical", observation)
                # Preserve contradictory namespace and identity evidence: neither
                # snapshot allowlisting nor SDK aliases may erase it first.
                if not valid_observation(raw_after):
                    counts["mismatch"] += 1
                    counts["unknown"] += row["status"] == "unknown"
                    continue
                if isinstance(raw_after, Mapping):
                    raw_after = dict(raw_after)
                    if isinstance(raw_after.get("world_name"), str):
                        raw_after["world"] = raw_after["world_name"]
                    if "resources" not in raw_after and isinstance(raw_after.get("budgets"), Mapping):
                        raw_after["resources"] = raw_after["budgets"]
                    if "self" not in raw_after and "player_id" in raw_after:
                        raw_after["self"] = raw_after["player_id"]
                after = _snapshot(raw_after)
            if after is None and outcome["ok"] and index + 1 < len(self.rows):
                # A later pre-action observation can corroborate an independently
                # accepted receipt, never establish acceptance on its own.
                after = self.rows[index + 1]["before"]
                if not valid_observation(after):
                    counts["mismatch"] += 1
                    counts["unknown"] += row["status"] == "unknown"
                    continue
            if after is not None and observation_identity_conflicts(row["before"], after):
                # Matching proposal bytes do not excuse contradictory canonical identity.
                # Keep the receipt unresolved and make no durable fact or progress write.
                counts["mismatch"] += 1
                counts["unknown"] += row["status"] == "unknown"
                continue
            if duplicate and row.get("outcome") is not None and row["outcome"].get("ok") != outcome["ok"]:
                # Disputing established proof is itself a durable scope-sensitive write.
                # Require a direct, validated observation (not an absent or fallback snapshot).
                if (not outcome["ok"] and isinstance(observation, Mapping)
                        and isinstance(observation.get("canonical", observation), Mapping)
                        and after and row.get("dependency_proof") is not None
                        and not row.get("dependency_disputed")):
                    row["dependency_disputed"] = True
                    self._save()
                counts["unknown"] += 1
                continue
            if outcome["ok"] and not duplicate:
                for text, kind, room in row["markers"]:
                    if memory is not None:
                        memory.remember(text, kind=kind, room=room, sequence=(after or {}).get("sequence"))
                        counts["markers"] += 1
                if row.get("supply_party") and memory is not None and hasattr(memory, "note_player"):
                    memory.note_player(row["supply_party"], "accepted SUPPLY receipt:" + row["id"],
                                       sign=1, sequence=row["before"].get("sequence"))
                if row.get("track"):
                    confirmed_tracks.append(row["track"])
            # memory.remember is an upsert on (text,kind,room). A crash before this
            # checkpoint repeats that same fact, not a duplicate. Agenda evidence
            # IDs supply the equivalent idempotency boundary for goal completion.
            goal_allowed = not row.get("goal_bound") or row.get("goal_id") is not None
            after_identity = _digest(after) if after is not None else None
            proof = row.get("dependency_proof")
            direct_settled = (outcome["ok"] and _get(command, "settled") is True
                              and isinstance(observation, Mapping) and after is not None)
            if (direct_settled and isinstance(proof, dict) and proof.get("seq") == after.get("sequence")
                    and proof.get("digest") != after_identity):
                row["dependency_disputed"] = True
            if (after is not None and agenda_manager is not None and goal_allowed
                    and row.get("agenda_after") != after_identity):
                kwargs = {"canonical": after, "before": row["before"], "outcome": outcome,
                          "evidence_id": row["id"], "action": row["action"],
                          "target_id": row["target_id"], "current_seq": after.get("sequence") or 0}
                if row.get("goal_id") is not None:
                    kwargs["step_id"] = row["goal_id"]
                completed = agenda_manager.mark_progress(**kwargs)
                row["agenda_after"] = after_identity
                if direct_settled and row.get("goal_id") and proof is None and completed is True:
                    row["dependency_proof"] = {"seq": after["sequence"], "digest": after_identity}
            if (outcome["ok"] and _get(command, "settled") is True
                    and after is not None and on_evidence is not None):
                # Optional scoped consumers receive only the same matched accepted
                # evidence used above. A repeated report may retry this callback:
                # consumers must fence its original evidence ID idempotently.
                on_evidence(row, after)
            if after is None:
                counts["after_missing"] += 1
            row["status"] = status
            row["outcome"] = {"ok": outcome["ok"]}
            if not duplicate:
                self.processed.append(row["id"])
                self.processed = self.processed[-MAX_PROCESSED:]
                counts[status] += 1
                self.counters[status] += 1
            self._save()
            if (on_terminal is not None
                    and (not outcome["ok"] or (_get(command, "settled") is True and after is not None))):
                # Preserve the original report ordinal. Overflow and all early
                # unknown/mismatch branches never certify a training label.
                on_terminal(index, result)
        update_waits = getattr(agenda_manager, "reconcile_dependency_waits", None)
        if callable(update_waits):
            update_waits()
        counts["overflow_unknown"] = self.overflow
        counts["unknown"] += self.overflow
        return {"label": "TELEMETRY", **counts, "confirmed_tracks": confirmed_tracks}
