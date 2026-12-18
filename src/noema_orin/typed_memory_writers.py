"""Fail-closed private evidence writers for authenticated observations and outcomes."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any, Callable

from .memory_evidence import EvidenceStore
from .scope import PersistenceScope, require_scope


def _bound_scope(memory: Any, observation: object, validator: Callable | None) -> PersistenceScope | None:
    if validator is None or not callable(validator):
        return None
    try:
        scope = require_scope(getattr(memory, "scope", None))
        verified = validator(observation)
    except (TypeError, ValueError, KeyError):
        return None
    if type(verified) is not PersistenceScope or verified != scope:
        return None
    return scope


def _digest(values: list[object]) -> str:
    encoded = json.dumps(values, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                         allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def record_observation_evidence(
    memory: Any,
    observation: Mapping[str, Any],
    facts: Sequence[tuple[str, str]],
    *,
    validator: Callable | None,
    evidence_store: EvidenceStore | None = None,
) -> int:
    """Record only facts sourced from a validator-bound canonical observation.

    Returns the number of new records; exact replay returns zero. Missing or
    invalid source validation abstains without inspecting or changing a legacy DB.
    Each distinct fact keeps the shared observation source ID and its own stable
    record ID, so one observation may support multiple assertions.
    """
    scope = _bound_scope(memory, observation, validator)
    if scope is None or not isinstance(observation, Mapping):
        return 0
    sequence = observation.get("sequence")
    if type(sequence) is not int or sequence < 0:
        return 0
    location = observation.get("location")
    room = location.get("room_id") if isinstance(location, Mapping) else None
    if room is not None and (type(room) is not str or not room or len(room) > 256):
        return 0
    if not isinstance(facts, Sequence) or isinstance(facts, (str, bytes)):
        return 0

    store = evidence_store or EvidenceStore(memory)
    if store.scope != scope:
        return 0
    source_id = f"observation:{sequence}"
    inserted = 0
    seen: set[tuple[str, str]] = set()
    for item in facts:
        if (not isinstance(item, tuple) or len(item) != 2
                or type(item[0]) is not str or type(item[1]) is not str
                or not item[0] or not item[1]):
            continue
        fact_kind, text = item
        slot = (fact_kind, text)
        if slot in seen:
            continue
        seen.add(slot)
        slot_digest = _digest([sequence, room, fact_kind, text])
        inserted += int(store.record(
            record_id=f"observation.{slot_digest}",
            kind="observed_event",
            source_id=source_id,
            payload={"fact_kind": fact_kind, "text": text, "room": room},
            sequence=sequence,
            confidence=1.0,
            confidence_basis="validated_canonical_observation",
        ))
    return inserted


def record_settled_outcome_evidence(
    memory: Any,
    row: Mapping[str, Any],
    after: Mapping[str, Any] | None,
    *,
    validator: Callable | None,
    evidence_store: EvidenceStore | None = None,
) -> int:
    """Record a settled receipt separately from any observed world-effect delta.

    The world-effect kind is derived internally from OutcomeJournal's canonical
    before/after classifier. A receipt with no direct verified effect creates
    only a settled_outcome record.
    """
    if not isinstance(row, Mapping):
        return 0
    outcome = row.get("outcome")
    if (row.get("status") != "accepted" or not isinstance(outcome, Mapping)
            or outcome.get("ok") is not True):
        return 0
    before = row.get("before")
    scope = _bound_scope(memory, before, validator)
    if scope is None or not isinstance(before, Mapping):
        return 0
    after_valid = (after is not None
                   and _bound_scope(memory, after, validator) == scope)

    receipt_id = row.get("id")
    action, target = row.get("action"), row.get("target_id")
    if (type(receipt_id) is not str or not receipt_id or len(receipt_id) > 256
            or type(action) is not str or not action
            or (target is not None and type(target) is not str)):
        return 0
    store = evidence_store or EvidenceStore(memory)
    if store.scope != scope:
        return 0

    source_id = "receipt:" + receipt_id
    receipt_key = _digest([receipt_id, "settled-outcome-v1"])
    before_sequence = before.get("sequence")
    if type(before_sequence) is not int or before_sequence < 0:
        before_sequence = None
    inserted = int(store.record(
        record_id="settled." + receipt_key,
        kind="settled_outcome",
        source_id=source_id,
        payload={"action": action, "status": "accepted", "target_id": target},
        sequence=before_sequence,
        confidence=1.0,
        confidence_basis="matched_settled_receipt",
    ))

    if not after_valid or after is None:
        return inserted
    from .outcome_memory import _classify_useful_outcome

    consequence = _classify_useful_outcome(
        action, target, before, after, outcome_ok=True, trade=row.get("trade"),
    )
    if consequence is None or consequence[0] is not True or not consequence[1]:
        return inserted
    effect_kind = consequence[1]
    after_sequence = after.get("sequence")
    if (type(after_sequence) is not int or after_sequence < 0
            or (before_sequence is not None and after_sequence <= before_sequence)):
        return inserted

    inserted += int(store.record(
        record_id="effect." + receipt_key,
        kind="observed_event",
        source_id=source_id,
        payload={
            "action": action,
            "effect_kind": effect_kind,
            "receipt_id": receipt_id,
            "target_id": target,
            "before_sequence": before_sequence,
            "after_sequence": after_sequence,
        },
        sequence=after_sequence,
        confidence=1.0,
        confidence_basis="matched_canonical_consequence",
    ))
    return inserted
