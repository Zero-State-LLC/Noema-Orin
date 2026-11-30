"""Bounded pure aging projection over existing Memory.relations evidence.

The input is already scope-filtered by its store owner. No new persistence, text
interpretation, sensitive attributes, social permission score or fact invention.
Sequence age measures observation distance, NOT elapsed time or a probability of
trust. Historical receipts retain their original sign even after becoming stale.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from itertools import islice

MAX_RECEIPTS = 2048
MAX_PLAYERS = 32
MAX_PROVENANCE = 8


def _valid_id(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and all(c.isalnum() or c in "._:-" for c in value)


def evaluate_relationships(rows, *, sequence: int | None, max_age: int = 128) -> list[dict]:
    """Evaluate tuple rows (player_id,note,sign,sequence) or equivalent mappings.

    Same player/sequence/sign counts at most once even if receipt wording changes.
    Opposite signs at one sequence remain contested. Missing sequence contributes
    an unknown observation, never a reliability vote. Future/malformed rows abstain.
    Input consumption is capped at 2048 rows. Store callers should query a bounded
    deterministic newest-first scoped window, not private fleet-wide material.
    """
    if type(sequence) is not int or sequence < 0 or type(max_age) is not int or not 1 <= max_age <= 100000:
        return []
    if rows is None or isinstance(rows, (str, bytes, Mapping)):
        return []
    try:
        iterator = iter(rows)
    except TypeError:
        return []
    receipts = set()
    supply_receipts = {}
    sources = {}
    for row in islice(iterator, MAX_RECEIPTS):
        if isinstance(row, Mapping):
            player, sign, seq = row.get("player_id"), row.get("sign"), row.get("sequence")
            note = row.get("note")
        elif isinstance(row, (tuple, list)) and len(row) == 4:
            player, note, sign, seq = row
        else:
            continue
        if not _valid_id(player) or type(sign) is not int or sign not in (-1, 0, 1):
            continue
        if seq is not None and (type(seq) is not int or not 0 <= seq <= sequence):
            continue
        match = re.fullmatch(r"accepted SUPPLY receipt:([0-9a-f]{64})", note) if isinstance(note, str) and len(note) <= 200 else None
        if match:
            supply_receipts.setdefault((player, match[1]), set()).add((seq, sign))
        else:
            receipts.add((player, seq, sign))
    for (player, receipt_id), values in supply_receipts.items():
        if len(values) != 1 or next(iter(values))[1] != 1:
            # A replay with conflicting provenance cannot become two interactions.
            receipts.add((player, None, 0))
            continue
        seq, sign = next(iter(values))
        receipts.add((player, seq, sign))
        sources.setdefault((player, seq, sign), set()).add(receipt_id)
    players = sorted({r[0] for r in receipts})[:MAX_PLAYERS]
    result = []
    for player in players:
        evidence = sorted([(seq, sign) for pid, seq, sign in receipts if pid == player],
                          key=lambda r: (r[0] is not None, r[0] or 0, r[1]), reverse=True)
        numbered = [(seq, sign) for seq, sign in evidence if seq is not None]
        recent = [(seq, sign) for seq, sign in numbered if sequence - seq <= max_age]
        supporting = sum(sign == 1 for _, sign in numbered)
        opposing = sum(sign == -1 for _, sign in numbered)
        recent_supporting = sum(sign == 1 for _, sign in recent)
        recent_opposing = sum(sign == -1 for _, sign in recent)
        signed = [(seq, sign) for seq, sign in numbered if sign]
        confidence_rows = signed or numbered
        age = sequence - confidence_rows[0][0] if confidence_rows else None
        confidence = ("UNKNOWN" if age is None else "STALE" if age > max_age
                      else "AGING" if age > max_age // 2 else "RECENT")
        if recent_supporting and recent_opposing:
            category = "CONTESTED_EVIDENCE"
        elif recent_supporting:
            # Retained contradictory receipts are never erased by decay.
            category = "CONTESTED_EVIDENCE" if opposing else "SUPPORTING_EVIDENCE"
        elif recent_opposing:
            category = "CONTESTED_EVIDENCE" if supporting else "OPPOSING_EVIDENCE"
        elif supporting or opposing:
            category = "HISTORICAL_ONLY"
        elif numbered:
            category = "CONTACT_ONLY"
        else:
            category = "UNKNOWN"
        provenance = [{"receipt_id": sorted(sources[(player, seq, sign)])[0] if (player, seq, sign) in sources
                       else hashlib.sha256(f"{player}:{seq}:{sign}".encode()).hexdigest()[:24],
                       "source": "accepted_supply_receipt" if (player, seq, sign) in sources else "relation_observation",
                       "sequence": seq, "sign": sign} for seq, sign in numbered[:MAX_PROVENANCE]]
        result.append({"player_id": player, "category": category,
                       "evidence_status": "OBSERVED" if numbered else "NOT_COMPUTABLE",
                       "confidence": confidence,
                       "supporting": supporting, "opposing": opposing,
                       "neutral": sum(sign == 0 for _, sign in numbered),
                       "unknown": sum(seq is None for seq, _ in evidence),
                       "recent_supporting": recent_supporting, "recent_opposing": recent_opposing,
                       "last_sequence": numbered[0][0] if numbered else None,
                       "provenance": provenance})
    return result
