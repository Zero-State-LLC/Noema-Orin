"""Typed, controller-private evidence layered over an explicitly scoped Memory.

This store is a local projection only; it is not world authority. Existing scoped
fact rows are imported as legacy_unclassified. Unscoped Memory instances are
rejected before schema inspection or mutation.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Mapping
from typing import Any, Callable

from .scope import PersistenceScope, require_scope

_SCHEMA_VERSION = 1
_KINDS = frozenset({
    "observed_event",
    "settled_outcome",
    "inference",
    "communicated_claim",
    "intention",
    "legacy_unclassified",
})
_TRANSITION_KINDS = frozenset({"contradicted", "superseded", "invalidated", "reaffirmed"})
_SCOPE_COLUMNS = ("world_id", "genesis_id", "profile", "protocol", "controller_id", "player_id")


def _identifier(value: object, name: str) -> str:
    if (
        type(value) is not str
        or not value
        or len(value) > 256
        or value != value.strip()
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ValueError(f"invalid {name}")
    return value


def _sequence(value: object, name: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"invalid {name}")
    return value


def _json_payload(value: object) -> str:
    if not isinstance(value, Mapping):
        raise TypeError("payload must be a mapping")
    data = dict(value)

    def validate(item: object) -> None:
        if item is None or type(item) in (str, bool, int):
            return
        if type(item) is float:
            if not math.isfinite(item):
                raise ValueError("payload must contain finite numbers")
            return
        if type(item) is list:
            for child in item:
                validate(child)
            return
        if type(item) is dict:
            if any(type(key) is not str for key in item):
                raise ValueError("payload object keys must be strings")
            for child in item.values():
                validate(child)
            return
        raise TypeError("payload must contain only JSON values")

    validate(data)
    return json.dumps(data, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False)


def _payload_digest(value: Mapping[str, object]) -> str:
    return hashlib.sha256(_json_payload(value).encode()).hexdigest()


def _same_scope(left: str, right: str) -> str:
    return " AND ".join(f"{left}.{column}={right}.{column}" for column in _SCOPE_COLUMNS)


class EvidenceStore:
    """Versioned append-only evidence tables inside one scoped private Memory DB."""

    def __init__(self, memory: Any) -> None:
        # Validate the scope before looking at or modifying the SQLite connection.
        self.scope: PersistenceScope = require_scope(getattr(memory, "scope", None))
        db = getattr(memory, "db", None)
        if type(db) is not sqlite3.Connection:
            raise TypeError("scoped Memory database required")
        self.db = db
        self._scope = tuple(getattr(self.scope, column) for column in _SCOPE_COLUMNS)
        self._migrate()

    def _migrate(self) -> None:
        version = int(self.db.execute("PRAGMA user_version").fetchone()[0])
        if version not in (0, _SCHEMA_VERSION):
            raise ValueError("unsupported private evidence schema version")
        if self.db.in_transaction:
            raise RuntimeError("cannot migrate private evidence inside an active transaction")
        # Use individual DDL statements inside one explicit transaction. SQLite's
        # executescript() commits an open transaction before executing its script.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            statements = (
                """CREATE TABLE IF NOT EXISTS memory_evidence (
                    world_id TEXT NOT NULL, genesis_id TEXT NOT NULL, profile TEXT NOT NULL,
                    protocol TEXT NOT NULL, controller_id TEXT NOT NULL, player_id TEXT NOT NULL,
                    record_id TEXT NOT NULL, kind TEXT NOT NULL, source_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL, sequence INTEGER, confidence REAL,
                    confidence_basis TEXT NOT NULL, schema_version INTEGER NOT NULL,
                    PRIMARY KEY (world_id, genesis_id, profile, protocol, controller_id, player_id, record_id)
                )""",
                """CREATE INDEX IF NOT EXISTS memory_evidence_source
                    ON memory_evidence(world_id, genesis_id, profile, protocol, controller_id, player_id, source_id)""",
                """CREATE INDEX IF NOT EXISTS memory_evidence_timeline
                    ON memory_evidence(world_id, genesis_id, profile, protocol, controller_id, player_id, sequence DESC, record_id ASC)""",
                """CREATE INDEX IF NOT EXISTS memory_evidence_legacy_timeline
                    ON memory_evidence(world_id, genesis_id, profile, protocol, controller_id, player_id,
                                       source_id, sequence DESC, record_id)
                    WHERE kind='legacy_unclassified'""",
                """CREATE TABLE IF NOT EXISTS memory_legacy_projection_exclusions (
                    world_id TEXT NOT NULL, genesis_id TEXT NOT NULL, profile TEXT NOT NULL,
                    protocol TEXT NOT NULL, controller_id TEXT NOT NULL, player_id TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    PRIMARY KEY (world_id, genesis_id, profile, protocol, controller_id, player_id, record_id),
                    FOREIGN KEY (world_id, genesis_id, profile, protocol, controller_id, player_id, record_id)
                        REFERENCES memory_evidence
                )""",
                """CREATE TABLE IF NOT EXISTS memory_evidence_transitions (
                    world_id TEXT NOT NULL, genesis_id TEXT NOT NULL, profile TEXT NOT NULL,
                    protocol TEXT NOT NULL, controller_id TEXT NOT NULL, player_id TEXT NOT NULL,
                    transition_id TEXT NOT NULL, record_id TEXT NOT NULL, kind TEXT NOT NULL,
                    source_id TEXT NOT NULL, payload_json TEXT NOT NULL, sequence INTEGER NOT NULL,
                    schema_version INTEGER NOT NULL,
                    PRIMARY KEY (world_id, genesis_id, profile, protocol, controller_id, player_id, transition_id)
                )""",
                """CREATE INDEX IF NOT EXISTS memory_evidence_transition_record
                    ON memory_evidence_transitions(world_id, genesis_id, profile, protocol, controller_id, player_id, record_id, sequence)""",
            )
            for statement in statements:
                self.db.execute(statement)
            if version == 0:
                self.db.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")
            self._validate_existing_scope()
            self._import_scoped_legacy_facts()
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def _validate_existing_scope(self) -> None:
        for table in ("memory_evidence", "memory_evidence_transitions", "memory_legacy_projection_exclusions"):
            row = self.db.execute(
                f"SELECT 1 FROM {table} WHERE "
                + " OR ".join(f"{column} IS NOT ?" for column in _SCOPE_COLUMNS)
                + " LIMIT 1",
                self._scope,
            ).fetchone()
            if row is not None:
                raise ValueError("private evidence scope conflict")

    def _where_scope(self) -> str:
        return " AND ".join(f"{column}=?" for column in _SCOPE_COLUMNS)

    def _import_scoped_legacy_facts(self) -> None:
        # The database path is derived from this complete PersistenceScope. Never
        # invoke this importer for an unscoped Memory; no epistemic upgrade occurs.
        exists = self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='facts'"
        ).fetchone()
        if exists is None:
            return
        rows = self.db.execute(
            "SELECT f.id, f.sequence, f.room, f.kind, f.text, f.source_sequence, f.stale, "
            "e.record_id, e.kind, e.source_id, e.payload_json, e.sequence, e.confidence, "
            "e.confidence_basis, e.schema_version FROM facts f LEFT JOIN memory_evidence e "
            "ON e.record_id='legacy.fact.' || f.id AND "
            + " AND ".join(f"e.{column}=?" for column in _SCOPE_COLUMNS)
            + " ORDER BY f.id",
            self._scope,
        ).fetchall()
        for fact_id, sequence, room, old_kind, text, source_sequence, stale, *imported in rows:
            record_id = source_id = f"legacy.fact.{int(fact_id)}"
            sequence = sequence if type(sequence) is int and sequence >= 0 else None
            payload = {
                "legacy_kind": old_kind,
                "room": room,
                "source_sequence": source_sequence,
                "stale": bool(stale),
                "text": text,
            }
            if imported[0] is not None:
                _, import_kind, import_source, import_payload, import_seq, confidence, basis, version = imported
                if (import_kind, import_source, confidence, basis, version) != (
                    "legacy_unclassified", source_id, None, "legacy_unclassified", _SCHEMA_VERSION,
                ):
                    raise ValueError("evidence record ID reused with different content")
                if import_seq == sequence and import_payload == _json_payload(payload):
                    continue
                original = json.loads(import_payload)
                if not isinstance(original, dict) or original.keys() != payload.keys():
                    raise ValueError("invalid imported legacy evidence payload")
                # Keep the initial import immutable. SQLite can reuse a deleted
                # row ID, so a different fact gets a separate source lineage.
                source_fields = ("legacy_kind", "room", "text")
                if any(original[field] != payload[field] for field in source_fields):
                    identity = {field: payload[field] for field in source_fields}
                    source_id = f"{source_id}.reused.{_payload_digest(identity)}"
                snapshot = _payload_digest({"payload": payload, "sequence": sequence})
                record_id = f"{source_id}.revision.{snapshot}"
            inserted = self._record(
                record_id=record_id,
                kind="legacy_unclassified",
                source_id=source_id,
                payload=payload,
                sequence=sequence,
                confidence=None,
                confidence_basis="legacy_unclassified",
            )
            if inserted and imported[0] is not None and sequence is not None:
                # Arrival order is known at insertion only. Exact replays and
                # pre-existing revision rows never change their eligibility.
                self.db.execute(
                    f"INSERT INTO memory_legacy_projection_exclusions ({','.join(_SCOPE_COLUMNS)}, record_id) "
                    "SELECT ?,?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM memory_evidence "
                    f"WHERE {self._where_scope()} AND kind='legacy_unclassified' AND source_id=? AND sequence>?)",
                    (*self._scope, record_id, *self._scope, source_id, sequence),
                )

    def _record(
        self, *, record_id: str, kind: str, source_id: str, payload: Mapping[str, object],
        sequence: int | None, confidence: float | None, confidence_basis: str,
    ) -> bool:
        payload_json = _json_payload(payload)
        args = (
            *self._scope, record_id, kind, source_id, payload_json, sequence,
            confidence, confidence_basis, _SCHEMA_VERSION,
        )
        select = self.db.execute(
            f"SELECT kind, source_id, payload_json, sequence, confidence, confidence_basis, schema_version "
            f"FROM memory_evidence WHERE {self._where_scope()} AND record_id=?",
            (*self._scope, record_id),
        ).fetchone()
        expected = (kind, source_id, payload_json, sequence, confidence, confidence_basis, _SCHEMA_VERSION)
        if select is not None:
            if tuple(select) != expected:
                raise ValueError("evidence record ID reused with different content")
            return False
        self.db.execute(
            "INSERT INTO memory_evidence("
            + ",".join((*_SCOPE_COLUMNS, "record_id", "kind", "source_id", "payload_json",
                        "sequence", "confidence", "confidence_basis", "schema_version"))
            + ") VALUES (" + ",".join("?" for _ in args) + ")",
            args,
        )
        return True

    def record(
        self, *, record_id: str, kind: str, source_id: str, payload: Mapping[str, object],
        sequence: int | None, confidence: float | None, confidence_basis: str,
    ) -> bool:
        """Append one typed assertion; return False only for exact idempotent replay."""
        record_id = _identifier(record_id, "record_id")
        source_id = _identifier(source_id, "source_id")
        if kind not in _KINDS - {"legacy_unclassified"}:
            raise ValueError("unsupported evidence kind")
        sequence = _sequence(sequence, "sequence")
        confidence_basis = _identifier(confidence_basis, "confidence_basis")
        if confidence is not None:
            if type(confidence) not in (int, float):
                raise ValueError("invalid confidence")
            try:
                confidence = float(confidence)
            except (OverflowError, ValueError) as exc:
                raise ValueError("invalid confidence") from exc
            if not math.isfinite(confidence) or not 0 <= confidence <= 1:
                raise ValueError("invalid confidence")
        with self.db:
            return self._record(
                record_id=record_id, kind=kind, source_id=source_id, payload=payload,
                sequence=sequence, confidence=confidence, confidence_basis=confidence_basis,
            )

    def transition(
        self, *, transition_id: str, record_id: str, kind: str, source_id: str,
        sequence: int, payload: Mapping[str, object],
    ) -> bool:
        """Append a scoped contradiction/supersession/validity transition."""
        transition_id = _identifier(transition_id, "transition_id")
        record_id = _identifier(record_id, "record_id")
        source_id = _identifier(source_id, "source_id")
        if kind not in _TRANSITION_KINDS:
            raise ValueError("unsupported evidence transition")
        sequence = _sequence(sequence, "sequence")
        if sequence is None:
            raise ValueError("transition sequence required")
        payload_json = _json_payload(payload)
        with self.db:
            found = self.db.execute(
                f"SELECT 1 FROM memory_evidence WHERE {self._where_scope()} AND record_id=?",
                (*self._scope, record_id),
            ).fetchone()
            if found is None:
                raise ValueError("transition target not found in this scope")
            prior = self.db.execute(
                f"SELECT record_id, kind, source_id, payload_json, sequence, schema_version "
                f"FROM memory_evidence_transitions WHERE {self._where_scope()} AND transition_id=?",
                (*self._scope, transition_id),
            ).fetchone()
            expected = (record_id, kind, source_id, payload_json, sequence, _SCHEMA_VERSION)
            if prior is not None:
                if tuple(prior) != expected:
                    raise ValueError("transition ID reused with different content")
                return False
            args = (*self._scope, transition_id, record_id, kind, source_id,
                    payload_json, sequence, _SCHEMA_VERSION)
            self.db.execute(
                "INSERT INTO memory_evidence_transitions("
                + ",".join((*_SCOPE_COLUMNS, "transition_id", "record_id", "kind", "source_id",
                            "payload_json", "sequence", "schema_version"))
                + ") VALUES (" + ",".join("?" for _ in args) + ")",
                args,
            )
            return True

    def records(self) -> list[dict[str, object]]:
        """Return this resident's evidence with decoded payload and explicit provenance."""
        rows = self.db.execute(
            f"SELECT {','.join(_SCOPE_COLUMNS)}, record_id, kind, source_id, payload_json, "
            f"sequence, confidence, confidence_basis FROM memory_evidence "
            f"WHERE {self._where_scope()} ORDER BY sequence IS NULL, sequence, record_id",
            self._scope,
        ).fetchall()
        output = []
        for row in rows:
            item = dict(zip((*_SCOPE_COLUMNS, "record_id", "kind", "source_id", "payload_json",
                             "sequence", "confidence", "confidence_basis"), row))
            item["payload"] = json.loads(item.pop("payload_json"))
            output.append(item)
        return output

    def transitions(self, record_id: str) -> list[dict[str, object]]:
        record_id = _identifier(record_id, "record_id")
        rows = self.db.execute(
            f"SELECT {','.join(_SCOPE_COLUMNS)}, transition_id, record_id, kind, source_id, "
            f"payload_json, sequence FROM memory_evidence_transitions "
            f"WHERE {self._where_scope()} AND record_id=? ORDER BY sequence, transition_id",
            (*self._scope, record_id),
        ).fetchall()
        output = []
        for row in rows:
            item = dict(zip((*_SCOPE_COLUMNS, "transition_id", "record_id", "kind", "source_id",
                             "payload_json", "sequence"), row))
            item["payload"] = json.loads(item.pop("payload_json"))
            output.append(item)
        return output

    def retrieve(
        self,
        *,
        expected_scope: PersistenceScope,
        observation: Mapping[str, object],
        validator: Callable[[Mapping[str, object]], PersistenceScope] | None,
        kind: str | None = None,
        limit: int = 100,
        include_inactive: bool = False,
    ) -> list[dict[str, object]]:
        """Return bounded evidence as it was valid at an authenticated observation.

        Legacy sources contribute their latest eligible sequenced snapshot. A
        tie excludes that source. Full snapshots and transitions remain in the
        evidence archive, including late arrivals with an older sequence.
        """
        require_scope(expected_scope)
        if expected_scope != self.scope:
            raise PermissionError("private evidence scope mismatch")
        if not isinstance(observation, Mapping) or not callable(validator):
            raise PermissionError("validated canonical observation required")
        try:
            verified_scope = validator(observation)
        except (TypeError, ValueError, KeyError) as exc:
            raise PermissionError("canonical observation validation failed") from exc
        if type(verified_scope) is not PersistenceScope or verified_scope != self.scope:
            raise PermissionError("canonical observation scope mismatch")
        as_of_sequence = _sequence(observation.get("sequence"), "as_of_sequence")
        if as_of_sequence is None:
            raise ValueError("as_of_sequence required")
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        if kind is not None and kind not in _KINDS:
            raise ValueError("unsupported evidence kind")

        base_sql = (
            f"SELECT {','.join(_SCOPE_COLUMNS)}, record_id, kind, source_id, payload_json, "
            "sequence, confidence, confidence_basis FROM memory_evidence AS evidence "
            f"WHERE {self._where_scope()} AND sequence IS NOT NULL AND sequence<=?"
        )
        base_values: tuple[object, ...] = (*self._scope, as_of_sequence)
        if kind is not None:
            base_sql += " AND kind=?"
            base_values += (kind,)
        if kind is None or kind == "legacy_unclassified":
            # Resolve legacy revisions before paging. A competing snapshot at
            # the same sequence rules out both candidates, and a newer stale
            # snapshot still prevents fallback to an older active one.
            base_sql += (
                " AND (evidence.kind<>'legacy_unclassified' OR evidence.record_id IN ("
                "SELECT MIN(candidate.record_id) FROM eligible_legacy AS candidate "
                "JOIN latest_legacy AS latest ON latest.source_id=candidate.source_id "
                "AND latest.sequence=candidate.sequence "
                "GROUP BY candidate.source_id HAVING COUNT(*)=1))"
            )
            base_sql = (
                "WITH eligible_legacy AS ("
                "SELECT evidence.record_id, evidence.source_id, evidence.sequence "
                "FROM memory_evidence AS evidence "
                f"WHERE {self._where_scope()} AND evidence.kind='legacy_unclassified' "
                "AND evidence.sequence<=? "
                "AND NOT EXISTS (SELECT 1 FROM memory_legacy_projection_exclusions AS excluded WHERE "
                f"{_same_scope('excluded', 'evidence')} AND excluded.record_id=evidence.record_id)), "
                "latest_legacy AS (SELECT source_id, MAX(sequence) AS sequence "
                "FROM eligible_legacy GROUP BY source_id) "
                + base_sql
            )
            base_values = (*self._scope, as_of_sequence, *base_values)

        result: list[dict[str, object]] = []
        cursor: tuple[int, str] | None = None
        page_size = min(max(limit, 32), 128)
        while len(result) < limit:
            sql = base_sql
            values = base_values
            if cursor is not None:
                sql += " AND (sequence<? OR (sequence=? AND record_id>?))"
                values += (cursor[0], cursor[0], cursor[1])
            sql += " ORDER BY sequence DESC, record_id ASC LIMIT ?"
            raw = self.db.execute(sql, (*values, page_size)).fetchall()
            if not raw:
                break
            for row in raw:
                item = dict(zip((*_SCOPE_COLUMNS, "record_id", "kind", "source_id", "payload_json",
                                 "sequence", "confidence", "confidence_basis"), row))
                item["payload"] = json.loads(item.pop("payload_json"))
                transitions = self.transitions(str(item["record_id"]))
                history = [t for t in transitions if t["sequence"] <= as_of_sequence]
                terminal = [t for t in history if t["kind"] in {"invalidated", "superseded", "reaffirmed"}]
                if terminal:
                    latest_sequence = max(int(t["sequence"]) for t in terminal)
                    latest = {t["kind"] for t in terminal if t["sequence"] == latest_sequence}
                    if len(latest) != 1:
                        raise ValueError("ambiguous evidence lifecycle at sequence")
                    lifecycle = next(iter(latest))
                else:
                    lifecycle = "active"
                latest_reaffirmation = max(
                    (int(t["sequence"]) for t in history if t["kind"] == "reaffirmed"),
                    default=-1,
                )
                latest_contradiction = max(
                    (int(t["sequence"]) for t in history if t["kind"] == "contradicted"),
                    default=-1,
                )
                if latest_contradiction == latest_reaffirmation and latest_contradiction >= 0:
                    raise ValueError("ambiguous evidence lifecycle at sequence")
                item["validity"] = "active" if lifecycle == "reaffirmed" else lifecycle
                if (
                    item["kind"] == "legacy_unclassified" and item["validity"] == "active"
                    and item["payload"].get("stale") is not False
                ):
                    item["validity"] = "stale"
                item["contested"] = latest_contradiction > latest_reaffirmation
                item["transitions"] = history
                if include_inactive or item["validity"] == "active":
                    result.append(item)
                    if len(result) >= limit:
                        break
            last = raw[-1]
            cursor = (int(last[10]), str(last[6]))
            if len(raw) < page_size:
                break
        return result

    def rebuild_indexes(self, *, expected_scope: PersistenceScope) -> None:
        """Rebuild derived indexes without deleting evidence or transition rows."""
        require_scope(expected_scope)
        if expected_scope != self.scope:
            raise PermissionError("private evidence scope mismatch")
        if self.db.in_transaction:
            raise RuntimeError("cannot rebuild private evidence indexes inside a transaction")
        self.db.execute("REINDEX memory_evidence_source")
        self.db.execute("REINDEX memory_evidence_timeline")
        self.db.execute("REINDEX memory_evidence_legacy_timeline")
        self.db.execute("REINDEX memory_evidence_transition_record")
        check = self.db.execute("PRAGMA integrity_check").fetchone()
        if check is None or check[0] != "ok":
            raise sqlite3.DatabaseError("private evidence index integrity check failed")
