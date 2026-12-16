"""Typed, controller-private evidence layered over an explicitly scoped Memory.

This store is a local projection only; it is not world authority. Existing scoped
fact rows are imported as legacy_unclassified. Unscoped Memory instances are
rejected before schema inspection or mutation.
"""
from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Mapping
from typing import Any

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
        for table in ("memory_evidence", "memory_evidence_transitions"):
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
            "SELECT id, sequence, room, kind, text, source_sequence, stale FROM facts ORDER BY id"
        ).fetchall()
        for fact_id, sequence, room, old_kind, text, source_sequence, stale in rows:
            record_id = f"legacy.fact.{int(fact_id)}"
            payload = {
                "legacy_kind": old_kind,
                "room": room,
                "source_sequence": source_sequence,
                "stale": bool(stale),
                "text": text,
            }
            values = dict(
                record_id=record_id,
                kind="legacy_unclassified",
                source_id=record_id,
                payload=payload,
                sequence=sequence if type(sequence) is int and sequence >= 0 else None,
                confidence=None,
                confidence_basis="legacy_unclassified",
            )
            self._record(**values)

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
