"""Private, bounded settlement journal. Action receipts are not world-state claims.

No mutating action is ever replayed here. Identity hashes include the complete final
proposal, but only an explicit structural observation allowlist reaches disk.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import uuid
from collections.abc import Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .engine_rules import COMMEMORATED_ALREADY
from .scope import PersistenceScope, require_scope
from .transitions import outcome_of, refusal_message, store_failure

MAX_PENDING = 64
MAX_PROCESSED = 256
MAX_FORMATIONS = 1024
MAX_SNAPSHOT_BYTES = 8192
MAX_FILE_BYTES = 700_000
_FIELDS = frozenset({
    "sequence", "cycle", "self", "location", "room_id", "entities", "entity_id",
    "resources", "energy", "attention", "compute", "storage", "condition", "status",
    "integrity", "damage", "target_id", "player_id", "players_here", "organizations",
    "org_id", "governance_rule", "published", "admission_mode", "open_contracts",
    "contract_id", "contracts", "scars", "scar_id", "strength", "fossilized",
    "contests", "contest_id", "resolved", "sanctions", "sanction_id",
    "lore_attractors", "attractor_id", "basin", "inventory",
    "material_lots", "lot_id", "quantity", "quality", "material", "equipment",
    "agreements", "agreement_id", "trades", "trade_id", "parties", "subject_ref", "record_id", "records",
    "world", "world_id", "genesis_id", "genesis_hash", "item_id", "poster_id", "shop_listings",
    "listing_id", "fills_remaining", "stall_id", "reconstruction_confidence", "reconstruction_fidelity", "fidelity",
    "exits", "to_room_id",
    "completed", "fulfilled", "progress", "level", "capacity", "used", "free",
    "profile", "protocol", "protocol_version", "controller_id",
})

USEFUL_OUTCOME_KINDS = frozenset({
    "trade_completed",
    "contract_fulfilled",
    "contract_posted",
    "agreement_formed",
    "infra_repaired",
    "infra_constructed",
    "item_crafted",
    "reconstruction_published",
    "contest_resolved",
    "governance_published",
})


def _num(value: Any) -> float | None:
    return float(value) if type(value) in (int, float) and math.isfinite(value) else None


def _indexed(rows: Any, key_field: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not isinstance(rows, list):
        return out
    for row in rows:
        if isinstance(row, Mapping):
            key = row.get(key_field)
            if isinstance(key, str) and key:
                out[key] = dict(row)
    return out


def _entities(snap: Mapping[str, Any]) -> dict[str, dict]:
    loc = snap.get("location")
    return _indexed(loc.get("entities") if isinstance(loc, Mapping) else None, "entity_id")


def _classify_useful_outcome(
    action: str,
    target_id: str | None,
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    *,
    outcome_ok: bool,
) -> tuple[bool, str | None]:
    """Verify a concrete canonical in-world outcome delta strictly from before/after observations."""
    if not outcome_ok or not isinstance(before, Mapping) or not isinstance(after, Mapping):
        return False, None
    before_seq, after_seq = before.get("sequence"), after.get("sequence")
    if type(before_seq) is int and type(after_seq) is int and after_seq <= before_seq:
        return False, None
    if observation_identity_conflicts(before, after):
        return False, None

    act = str(action or "").upper()
    target = str(target_id) if target_id is not None else None

    if act in {"REPAIR", "RESTORE", "REMEDIATE"}:
        old_e, new_e = _entities(before), _entities(after)
        if target and target in old_e and target in new_e:
            for metric in ("condition", "integrity"):
                a, b = _num(old_e[target].get(metric)), _num(new_e[target].get(metric))
                if a is not None and b is not None and b > a:
                    return True, "infra_repaired"
        return False, None

    if act in {"CONSTRUCT", "UPGRADE"}:
        old_e, new_e = _entities(before), _entities(after)
        if target and target in new_e and target not in old_e:
            return True, "infra_constructed"
        if target and target in old_e and target in new_e:
            for metric in ("condition", "integrity", "level", "progress"):
                a, b = _num(old_e[target].get(metric)), _num(new_e[target].get(metric))
                if a is not None and b is not None and b > a:
                    return True, "infra_constructed"
            if new_e[target].get("completed") is True and old_e[target].get("completed") is not True:
                return True, "infra_constructed"
            if new_e[target].get("status") == "ACTIVE" and old_e[target].get("status") != "ACTIVE":
                return True, "infra_constructed"
        return False, None

    if act == "CRAFT":
        old_inv, new_inv = _indexed(before.get("inventory"), "item_id"), _indexed(after.get("inventory"), "item_id")
        if new_inv.keys() - old_inv.keys():
            return True, "item_crafted"
        old_lots, new_lots = _indexed(before.get("material_lots"), "lot_id"), _indexed(after.get("material_lots"), "lot_id")
        if new_lots.keys() - old_lots.keys():
            return True, "item_crafted"
        for lid in new_lots.keys() & old_lots.keys():
            q0, q1 = _num(old_lots[lid].get("quantity")), _num(new_lots[lid].get("quantity"))
            if q0 is not None and q1 is not None and q1 > q0:
                return True, "item_crafted"
        return False, None

    if act in {"TRADE", "TRADE_ACCEPT", "SHOP_BUY", "SHOP_POST"}:
        old_l, new_l = _indexed(before.get("shop_listings"), "listing_id"), _indexed(after.get("shop_listings"), "listing_id")
        for lid in sorted(new_l.keys() - old_l.keys()):
            row = new_l[lid]
            fills = _num(row.get("fills_remaining"))
            if (target is None or row.get("stall_id") in (None, target)) and fills is not None and fills > 0:
                return True, "trade_completed"
        for lid in sorted(new_l.keys() & old_l.keys()):
            f0, f1 = _num(old_l[lid].get("fills_remaining")), _num(new_l[lid].get("fills_remaining"))
            if f0 is not None and f1 is not None and f1 < f0:
                return True, "trade_completed"
        old_inv, new_inv = _indexed(before.get("inventory"), "item_id"), _indexed(after.get("inventory"), "item_id")
        if new_inv.keys() - old_inv.keys():
            return True, "trade_completed"
        old_lots, new_lots = _indexed(before.get("material_lots"), "lot_id"), _indexed(after.get("material_lots"), "lot_id")
        if new_lots.keys() - old_lots.keys():
            return True, "trade_completed"
        for lid in new_lots.keys() & old_lots.keys():
            q0, q1 = _num(old_lots[lid].get("quantity")), _num(new_lots[lid].get("quantity"))
            if q0 is not None and q1 is not None and q1 > q0:
                return True, "trade_completed"
        old_t, new_t = _indexed(before.get("trades"), "trade_id"), _indexed(after.get("trades"), "trade_id")
        for tid in sorted(new_t.keys()):
            st = str(new_t[tid].get("status") or "").upper()
            if st in {"COMPLETED", "SETTLED", "ACCEPTED"} and (
                tid not in old_t or str(old_t[tid].get("status") or "").upper() != st
            ):
                return True, "trade_completed"
        return False, None

    if act == "CONTRACT_FULFILL":
        for key in ("open_contracts", "contracts"):
            old_c, new_c = _indexed(before.get(key), "contract_id"), _indexed(after.get(key), "contract_id")
            if old_c.keys() - new_c.keys():
                return True, "contract_fulfilled"
            for cid in new_c.keys() & old_c.keys():
                done_now = (new_c[cid].get("fulfilled") is True or new_c[cid].get("completed") is True
                            or str(new_c[cid].get("status") or "").upper() in {"FULFILLED", "COMPLETED"})
                done_before = (old_c[cid].get("fulfilled") is True or old_c[cid].get("completed") is True
                               or str(old_c[cid].get("status") or "").upper() in {"FULFILLED", "COMPLETED"})
                if done_now and not done_before:
                    return True, "contract_fulfilled"
        return False, None

    if act == "CONTRACT_POST":
        room = after.get("location", {}).get("room_id") if isinstance(after.get("location"), Mapping) else None
        for key in ("open_contracts", "contracts"):
            old_c, new_c = _indexed(before.get(key), "contract_id"), _indexed(after.get(key), "contract_id")
            for cid in sorted(new_c.keys() - old_c.keys()):
                row = new_c[cid]
                if target is not None and row.get("org_id") is not None and row.get("org_id") != target:
                    continue
                if room is not None and row.get("room_id") is not None and row.get("room_id") != room:
                    continue
                if after.get("self") and row.get("poster_id") is not None and row.get("poster_id") != after["self"]:
                    continue
                return True, "contract_posted"
        return False, None

    if act in {"RECONSTRUCT", "RECONSTRUCT_PUBLISH", "RECONSTRUCT_SUPERSEDE"}:
        # Noema-Specs#492 (USEFUL-OUTCOMES-ACCOUNTS-AND-NOTICES.md), Rule 1 only:
        # Count published accounts when settled confidence/fidelity rises or status leaves
        # Contested, or on the first non-contested account of an unrecorded subject.
        # Re-publishing or superseding the same subject with identical evidence never counts.
        def _metric_rose(old_row: Mapping[str, Any], new_row: Mapping[str, Any]) -> bool:
            for key in ("reconstruction_confidence", "reconstruction_fidelity", "fidelity"):
                a, b = _num(old_row.get(key)), _num(new_row.get(key))
                if a is not None and b is not None and b > a:
                    return True
            old_st = str(old_row.get("status") or "").upper()
            new_st = str(new_row.get("status") or "").upper()
            return old_st == "CONTESTED" and bool(new_st) and new_st != "CONTESTED"

        old_s, new_s = _indexed(before.get("scars"), "scar_id"), _indexed(after.get("scars"), "scar_id")
        candidates = [target] if target and target in old_s and target in new_s else sorted(new_s.keys() & old_s.keys())
        for sid in candidates:
            if _metric_rose(old_s[sid], new_s[sid]):
                return True, "reconstruction_published"
            if (
                act != "RECONSTRUCT_SUPERSEDE"
                and new_s[sid].get("published") is True
                and old_s[sid].get("published") is not True
                and str(new_s[sid].get("status") or "").upper() != "CONTESTED"
            ):
                return True, "reconstruction_published"
        old_r, new_r = _indexed(before.get("records"), "record_id"), _indexed(after.get("records"), "record_id")
        for rid in sorted(new_r.keys() & old_r.keys()):
            if _metric_rose(old_r[rid], new_r[rid]):
                return True, "reconstruction_published"
        for rid in sorted(new_r.keys() - old_r.keys()):
            row = new_r[rid]
            subj = row.get("subject_ref")
            new_st = str(row.get("status") or "").upper()
            prior = [r for r in old_r.values() if subj and r.get("subject_ref") == subj]
            if act == "RECONSTRUCT_SUPERSEDE" or prior:
                if any(_metric_rose(prev, row) for prev in prior):
                    return True, "reconstruction_published"
                continue
            if new_st != "CONTESTED":
                return True, "reconstruction_published"
        return False, None

    if act in {"SANCTION", "CONTEST", "CONTEST_DECLARE", "CONTEST_DEFEND", "CONTEST_RESOLVE"}:
        done_states = {"RESOLVED", "SANCTIONED", "UPHELD", "REJECTED", "CLOSED", "SETTLED"}
        old_ct, new_ct = _indexed(before.get("contests"), "contest_id"), _indexed(after.get("contests"), "contest_id")
        for cid in sorted(new_ct.keys()):
            row = new_ct[cid]
            now_done = (row.get("resolved") is True or row.get("completed") is True
                        or str(row.get("status") or "").upper() in done_states)
            prev = old_ct.get(cid)
            prev_done = bool(prev and (prev.get("resolved") is True or prev.get("completed") is True
                                       or str(prev.get("status") or "").upper() in done_states))
            if now_done and not prev_done:
                return True, "contest_resolved"
        if act == "SANCTION":
            old_sn, new_sn = _indexed(before.get("sanctions"), "sanction_id"), _indexed(after.get("sanctions"), "sanction_id")
            if new_sn.keys() - old_sn.keys():
                return True, "contest_resolved"
        return False, None

    if act == "ORG_OFFICE_ACT":
        old_o, new_o = _indexed(before.get("organizations"), "org_id"), _indexed(after.get("organizations"), "org_id")
        for oid in sorted(new_o.keys()):
            if target is not None and target.startswith("org.") and oid != target:
                continue
            new_gov = new_o[oid].get("governance_rule") if isinstance(new_o[oid].get("governance_rule"), Mapping) else {}
            old_gov = old_o.get(oid, {}).get("governance_rule") if isinstance(old_o.get(oid, {}).get("governance_rule"), Mapping) else {}
            if new_gov.get("published") is True and old_gov.get("published") is not True:
                return True, "governance_published"
        return False, None

    return False, None


def compute_useful_outcomes(journal: Mapping[str, Any] | None) -> dict[str, Any]:
    """Compute canonical useful in-world outcomes strictly from verified settled receipts.

    Returns ``NOT_COMPUTABLE`` (with ``count: None``) ONLY when ``denominator == 0``.
    When ``denominator > 0``, returns ``status: "OBSERVED"`` with explicit ``numerator``,
    ``denominator``, and ``source: "canonical_receipts"``.
    """
    receipts = journal.get("canonical_receipts") if isinstance(journal, Mapping) else None
    if type(receipts) is not list or not receipts:
        return {
            "status": "NOT_COMPUTABLE",
            "count": None,
            "numerator": 0,
            "denominator": 0,
            "source": "canonical_receipts",
        }
    seen: set[str] = set()
    numerator = 0
    denominator = 0
    for row in receipts[:MAX_PROCESSED]:
        if type(row) is not dict:
            continue
        rid = row.get("id")
        useful = row.get("useful")
        kind = row.get("kind")
        if not isinstance(rid, str) or len(rid) != 64 or rid in seen or type(useful) is not bool:
            continue
        if kind is not None and (type(kind) is not str or kind not in USEFUL_OUTCOME_KINDS):
            continue
        if useful and kind is None:
            continue
        seen.add(rid)
        denominator += 1
        if useful:
            numerator += 1
    if denominator == 0:
        return {
            "status": "NOT_COMPUTABLE",
            "count": None,
            "numerator": 0,
            "denominator": 0,
            "source": "canonical_receipts",
        }
    return {
        "status": "OBSERVED",
        "count": numerator,
        "numerator": numerator,
        "denominator": denominator,
        "source": "canonical_receipts",
    }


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
    if (failures & {"RETRYABLE_TRANSPORT", "RATE_LIMITED", "STORE_UNAVAILABLE", "COMMAND_RECEIPT_MISSING", "PROTOCOL", "SETTLEMENT_FAILURE", "SETTLEMENT_RESYNC"}
            or any(code in {"RETRYABLE_TRANSPORT", "RATE_LIMITED", "STORE_UNAVAILABLE", "COMMAND_RECEIPT_MISSING", "SETTLEMENT_RETRY", "SETTLEMENT_RESYNC"}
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


def _sync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _replace_private_json(path: Path, state: dict, limit: int) -> None:
    data = json.dumps(state, separators=(",", ":"), allow_nan=False).encode()
    if len(data) > limit:
        raise ValueError("bounded outcome journal exceeded")
    fd, name = tempfile.mkstemp(prefix=".outcomes-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        _sync_directory(path.parent)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class PendingPreparedScope(RuntimeError):
    """The requested Controller owns an unresolved attempt in another origin scope."""

    def __init__(self, scope: PersistenceScope):
        super().__init__("pending prepared action belongs to another scope")
        self.origin_scope = scope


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


_MAX_LIST = 24
# Long lists whose readers only look up the action's own target, or intersect before with after:
# the useful-outcome rules for REPAIR/CONSTRUCT and RECONSTRUCT, and the REPAIR_INFRA and
# INSPECT_SCAR goal rules. Keeping just the target's row preserves exactly what they read (#355).
# Every other long list stays all-or-nothing: a partial contract, listing or inventory list would
# read as fulfilled or new rows by set difference.
_TARGET_LISTS = {"entities": "entity_id", "scars": "scar_id"}


def _snapshot(value: Any, keep_ids: Any = ()) -> dict:
    keep = frozenset(k for k in keep_ids if isinstance(k, str) and k)
    filtered: set[str] = set()

    def clean(v, depth=0, key=None):
        if depth > 5:
            return None
        if isinstance(v, Mapping):
            return {k: clean(item, depth + 1, k) for k, item in v.items() if k in _FIELDS}
        if isinstance(v, (list, tuple)):
            if len(v) <= _MAX_LIST:
                return [clean(item, depth + 1) for item in v]
            id_key = _TARGET_LISTS.get(key)
            if id_key is None or not keep:
                return None
            filtered.add(key)
            return [clean(item, depth + 1) for item in v
                    if isinstance(item, Mapping) and item.get(id_key) in keep]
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
        location = result.get("location")
        if isinstance(location, dict):
            result["location"] = {"room_id": location.get("room_id")}
            # The size cap must not drop the action's own target either.
            entities = location.get("entities")
            if keep and isinstance(entities, list):
                result["location"]["entities"] = [
                    e for e in entities if isinstance(e, Mapping) and e.get("entity_id") in keep]
                filtered.add("entities")
        result["snapshot_truncated"] = True
    if filtered:
        result["snapshot_filtered"] = sorted(filtered)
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
    # T-8: a drafted text also records its playbook template's key, so the fact it came from is not announced again.
    template = metadata.get("speech_template")
    template_key = communication_key(template) if isinstance(template, str) and template else None
    if action == "BOARD" and isinstance(args.get("text"), str) and args["text"]:
        add(communication_key(args["text"]), "noticed")
        add(template_key, "noticed")
    elif action == "ORG_OFFICE_ACT":
        if isinstance(args.get("notice"), str) and args["notice"]:
            add(communication_key(args["notice"]), "noticed")
            add(template_key, "noticed")
        gov = args.get("governance_rule")
        org = _identifier(args.get("org_id")) or target
        if org and isinstance(gov, dict) and gov.get("admission_mode") == "OPEN_CHARTER":
            add("open_charter:" + org, "governance_rule")
    elif action == "MESSAGE" and metadata.get("welcome") is True:
        add(_identifier(args.get("recipient_id")) or _identifier(args.get("player_id")) or target, "welcomed")
    elif action == "COMMEMORATE":
        add(_identifier(args.get("attractor_id")) or _identifier(args.get("scar_id")) or target,
            "commemorated", room)
    elif action in ("RECONSTRUCT_PUBLISH", "RECONSTRUCT_SUPERSEDE"):
        subject = _identifier(args.get("subject_ref"))
        if subject:
            add(("revised:" if action == "RECONSTRUCT_SUPERSEDE" else "") + subject, "published")
            from .orin_adapter import _subject_evidence_fingerprint, _subject_state_fingerprint
            add(_subject_state_fingerprint(canonical, subject), "subject_state")
            add(_subject_evidence_fingerprint(canonical, subject, proposal), "subject_evidence")
    elif action == "AGREEMENT_FORM":
        party = _identifier(args.get("player_id")) or target
        if party:
            add("agreement:" + party, "published")
    return rows


def _is_institution_notice(row: Mapping[str, Any]) -> bool:
    """True for ORG_OFFICE_ACT notice posts (not governance_rule publication).

    Per Noema-Specs#492 (USEFUL-OUTCOMES-ACCOUNTS-AND-NOTICES.md), institution notices
    remain NOT_COMPUTABLE (neither useful=True nor zero-by-design) until canonical
    attribution links exist.
    """
    if str(row.get("action") or "").upper() != "ORG_OFFICE_ACT":
        return False
    markers = row.get("markers") or []
    kinds = {m[1] for m in markers if isinstance(m, (list, tuple)) and len(m) >= 2}
    return "noticed" in kinds and "governance_rule" not in kinds


def _agreement_evidence(row: Mapping, after: Mapping, result: Any, command: Any) -> tuple[bool, str | None] | None:
    """Return (formed, replay key) for verified acceptance, or None for uncertain evidence."""
    before = row["before"]
    actor = _identifier(before.get("self"))
    world = _identifier(before.get("world_id") or before.get("world"))
    b_seq, a_seq = before.get("sequence"), after.get("sequence")
    if (not actor or not world or after.get("self") != actor
            or type(b_seq) is not int or type(a_seq) is not int or a_seq < b_seq):
        return None
    args = _get(_get(result, "proposal"), "arguments")
    if not isinstance(args, Mapping) or not isinstance(args.get("agreement_type"), str):
        return None
    requested = args.get("party_ids")
    if (not isinstance(requested, (tuple, list)) or len(requested) not in (1, 2)
            or not all(_identifier(p) for p in requested)):
        return None
    others = set(requested) - {actor}
    if len(set(requested)) != len(requested) or len(others) != 1:
        return None
    peer = next(iter(others))
    if row.get("target_id") not in (None, peer):
        return None
    raw = _get(command, "raw")
    request_id = _get(command, "request_id")
    if not isinstance(raw, Mapping) or not isinstance(request_id, str) or not request_id:
        return None
    if "body" in raw:
        if raw.get("type") != "ACT_RESULT" or raw.get("request_id") != request_id:
            return None
        raw = raw["body"]
    if (not isinstance(raw, Mapping) or raw.get("request_id") != request_id
            or raw.get("ok") is not True or raw.get("settled") is not True
            or raw.get("observation") != _get(command, "observation")):
        return None
    provenance, events = raw.get("provenance"), raw.get("events")
    if (not isinstance(provenance, Mapping) or provenance.get("player_id") != actor
            or not isinstance(events, list) or len(events) > MAX_PROCESSED
            or any(not isinstance(e, Mapping) or not isinstance(e.get("event_type"), str)
                   or not e["event_type"] for e in events)):
        return None
    formed = [e.get("payload") for e in events if e["event_type"] == "AGREEMENT_FORMED"]
    if not formed:
        return False, None  # A verified settled offer is observed, but not useful.
    if a_seq <= b_seq or len(formed) != 1 or not isinstance(formed[0], Mapping):
        return None
    event = formed[0]
    parties = event.get("party_ids")
    agreement = _identifier(event.get("agreement_id"))
    if (not agreement or event.get("cost_payer_id") != actor
            or event.get("agreement_type") != args["agreement_type"].strip().upper()
            or not isinstance(parties, list) or len(parties) != 2
            or not all(isinstance(p, str) for p in parties) or set(parties) != {actor, peer}):
        return None
    return True, _digest(["agreement_formed", world, actor, agreement])


def _names_memory(proposal: Any) -> bool:
    """D-163: whether a proposal names the memory the engine checks (`attractor_id` or `scar_id`)."""
    args = _get(proposal, "arguments") or {}
    return isinstance(args, Mapping) and bool(args.get("attractor_id") or args.get("scar_id"))


def _one_shot_keys(markers: list, track: str | None = None) -> set[str]:
    # Scheduling keys are not completion facts. Exclude corroborating state/evidence
    # fingerprints: a subject's changing state or evidence does not identify another action.
    keys = {_digest([kind, text]) for text, kind, _ in markers if kind not in ("subject_state", "subject_evidence")}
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
        self.canonical_receipts: list[dict] = []
        self.recovered_receipts: list[dict] = []
        self._prepared_scope: PersistenceScope | None = None
        self._prepared_origin: Path | None = None
        self._prepared_closed = False
        self._load_failed = False
        self.formations: set[str] = set()
        self.counters = {k: 0 for k in (
            "accepted", "rejected", "abandoned_unknown", "evicted_unknown", "corrupt", "formation_fence_full",
        )}
        self.overflow = 0
        if self.path and self.path.exists():
            try:
                if self.path.stat().st_size > MAX_FILE_BYTES:
                    raise ValueError("oversize")
                state = json.loads(self.path.read_text())
                if not isinstance(state, dict) or not all(
                    isinstance(state.get(k, []), list) for k in
                    ("pending", "abandoned", "processed", "canonical_receipts", "recovered_receipts")
                ):
                    raise ValueError("invalid journal")
                self.abandoned = list(state.get("abandoned", []))[-MAX_PENDING:]
                self.rows = list(state.get("pending", []))[:MAX_PENDING]
                if not all(isinstance(r, dict) and {"id", "identity", "status", "before", "markers", "action", "target_id"} <= r.keys()
                           and r["status"] in {"unknown", "accepted", "rejected"} for r in self.rows):
                    raise ValueError("invalid pending rows")
                raw_receipts = list(state.get("canonical_receipts", []))[-MAX_PROCESSED:]
                if not all(
                    isinstance(r, dict)
                    and isinstance(r.get("id"), str) and len(r["id"]) == 64
                    and type(r.get("useful")) is bool
                    and (r.get("kind") is None or (isinstance(r.get("kind"), str) and r["kind"] in USEFUL_OUTCOME_KINDS))
                    for r in raw_receipts
                ):
                    raise ValueError("invalid canonical receipts")
                formations = state.get("formations", [])
                if (not isinstance(formations, list) or len(formations) > MAX_FORMATIONS
                        or not all(isinstance(k, str) and re.fullmatch(r"[a-f0-9]{64}", k) for k in formations)):
                    raise ValueError("invalid formation ledger")
                self.formations = set(formations)
                self.canonical_receipts = raw_receipts
                recovered = state.get("recovered_receipts", [])
                if len(recovered) > MAX_PROCESSED or not all(
                    isinstance(record, dict) and set(record) in (
                        {"id", "revision", "sequence"}, {"id", "revision", "sequence", "recovered"},
                    )
                    and type(record.get("recovered", True)) is bool
                    and isinstance(record["id"], str) and re.fullmatch(r"[0-9a-f]{64}", record["id"])
                    and type(record["revision"]) is int and record["revision"] >= 1
                    and type(record["sequence"]) is int and record["sequence"] >= 0
                    for record in recovered
                ):
                    raise ValueError("invalid recovered receipt coordinates")
                self.recovered_receipts = recovered
                self.processed = list(state.get("processed", []))[-MAX_PROCESSED:]
                self.counters.update({k: max(0, int(state.get("counters", {}).get(k, 0))) for k in self.counters})
            except (ValueError, TypeError, OSError, AttributeError):
                self._load_failed = True
                self.counters["corrupt"] += 1
                self.rows = []
                self.canonical_receipts = []
        # Deliberately do not restore a live session. Restart cannot bind a report.

    @property
    def telemetry(self) -> dict:
        return {"label": "TELEMETRY", **self.counters,
                **({"recovered": sum(record.get("recovered", True) for record in self.recovered_receipts)}
                   if self.recovered_receipts else {}),
                "pending_unknown": sum(r.get("status") == "unknown" for r in self.rows) + self.overflow,
                "retained_unknown": len(self.abandoned)}

    def _save(self):
        if self.path is None:
            return
        if self._prepared_closed:
            raise RuntimeError("prepared journal must hold the Controller lock before writing")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        state = {"v": 1, "pending": self.rows, "abandoned": self.abandoned,
                 "processed": self.processed[-MAX_PROCESSED:], "counters": self.counters,
                 "canonical_receipts": self.canonical_receipts[-MAX_PROCESSED:],
                 "formations": sorted(self.formations)}
        if self.recovered_receipts:
            state["recovered_receipts"] = self.recovered_receipts
        _replace_private_json(self.path, state, MAX_FILE_BYTES)

    @staticmethod
    def _read_prepared_origin(path: Path):
        import stat

        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("invalid prepared origin file")
            raw = stream.read(4097)
        if len(raw) > 4096:
            raise ValueError("prepared origin exceeds its byte limit")
        origin = json.loads(raw)
        if (not isinstance(origin, dict)
                or set(origin) != {"v", "scope", "attempt", "identity", "prepared_digest", "request_id"}
                or type(origin["v"]) is not int or origin["v"] != 1
                or not isinstance(origin["scope"], dict)
                or not isinstance(origin["request_id"], str) or not 1 <= len(origin["request_id"]) <= 256
                or not all(isinstance(origin[k], str) and re.fullmatch(r"[0-9a-f]{64}", origin[k])
                           for k in ("attempt", "identity", "prepared_digest"))):
            raise ValueError("invalid prepared origin record")
        return origin

    @staticmethod
    def _clear_prepared_origin(path: Path) -> None:
        path.unlink()
        _sync_directory(path.parent)

    @classmethod
    @contextmanager
    def open_prepared(cls, root: Path, scope: PersistenceScope):
        """Own a private prepared-action journal for the Controller lifetime."""
        import fcntl
        import stat

        root = Path(root)
        require_scope(scope)
        try:
            root.mkdir(mode=0o700)
        except FileExistsError:
            pass
        else:
            _sync_directory(root.parent)
        lock_key = _digest([scope.world_id, scope.controller_id])
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

        def open_directory(stack, name, parent=None, *, private=False, create=True):
            if parent is not None and create:
                try:
                    os.mkdir(name, 0o700, dir_fd=parent)
                except FileExistsError:
                    pass
                else:
                    os.fsync(parent)
            fd = os.open(name, directory_flags, dir_fd=parent)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or info.st_mode & (0o077 if private else 0o022):
                raise ValueError("unsafe prepared journal directory")
            return fd

        def open_journal(target, *, create):
            mind = target.private_path(root)
            path = mind / "outcome-journal.json"
            parent = root_fd
            namespace = mind.relative_to(root).parts
            for index, part in enumerate(namespace):
                parent = open_directory(stack, part, parent, private=index == len(namespace) - 1, create=create)
            if path.is_symlink() or (path.exists() and (
                not path.is_file() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077
            )):
                raise ValueError("invalid prepared journal file")
            journal = cls(mind)
            if journal._load_failed:
                raise ValueError("cannot open a corrupt prepared journal")
            return journal

        with ExitStack() as stack:
            root_fd = open_directory(stack, root)
            lock_root_fd = open_directory(stack, "controller-journal-locks", root_fd, private=True)
            lock_fd = os.open(lock_key, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=lock_root_fd)
            stack.callback(os.close, lock_fd)
            info = os.fstat(lock_fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("invalid prepared journal lock")
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            origin_path = root / "controller-journal-locks" / (lock_key + ".pending.json")
            origin = cls._read_prepared_origin(origin_path)
            journal = None
            if origin is not None:
                source = PersistenceScope(**origin["scope"])
                if (source.world_id, source.controller_id) != (scope.world_id, scope.controller_id):
                    raise ValueError("prepared origin belongs to another Controller")
                original = open_journal(source, create=False)
                row = next((r for r in original.rows if r["id"] == origin["attempt"]), None)
                if row is None or row["identity"] != origin["identity"]:
                    raise ValueError("prepared origin has no matching journal attempt")
                pending = original._pending_prepared()
                if pending is not None:
                    if pending is not row or _digest(row["prepared_action"]) != origin["prepared_digest"]:
                        raise ValueError("prepared origin disagrees with the journal attempt")
                    original._prepared_scope = source
                    if original._prepared_envelope(row, row["prepared_action"])["request_id"] != origin["request_id"]:
                        raise ValueError("prepared origin has a different request identity")
                    if source != scope:
                        raise PendingPreparedScope(source)
                    journal = original
                elif row["status"] == "unknown" or (
                    row["status"] == "accepted" and any(r["id"] == row["id"] for r in original.recovered_receipts)
                ):
                    cls._clear_prepared_origin(origin_path)
                else:
                    raise ValueError("prepared origin has no recoverable journal state")
            if journal is None:
                journal = open_journal(scope, create=True)
                if journal._pending_prepared() is not None:
                    raise ValueError("prepared journal has no durable origin")
            journal._prepared_scope = scope
            journal._prepared_origin = origin_path
            try:
                yield journal
            finally:
                journal._prepared_scope = None
                journal._prepared_origin = None
                journal._prepared_closed = True
                journal.session = None

    def _pending_prepared(self):
        rows = [row for row in self.rows if "prepared_action" in row]
        if len(rows) > 1:
            raise ValueError("multiple prepared actions in a single Controller journal")
        return rows[0] if rows else None

    def _prepared_envelope(self, row, record):
        from noema_client.prepared import PreparedHttpAction

        scope = self._prepared_scope
        if scope is None or row["status"] != "unknown":
            raise ValueError("a locked, pending prepared journal is required")
        sequence = row["before"].get("sequence")
        if type(sequence) is not int or sequence < 0:
            raise ValueError("prepared action requires a verified observation sequence")
        PersistenceScope.from_canonical(row["before"], profile=scope.profile, protocol=scope.protocol,
                                        controller_id=scope.controller_id, expected=scope)
        saved = json.loads(PreparedHttpAction.from_json(record).to_json())
        envelope = saved["envelope"]
        arguments = envelope["arguments"]
        action = arguments.get("operation")
        proposal_arguments = {key: value for key, value in arguments.items() if key != "operation"}
        safe_craft = action == "CRAFT" and proposal_arguments == {"recipe_id": "power_cell", "grade": "SOUND"}
        safe_delivery = (action == "CONTRACT_FULFILL" and set(proposal_arguments) == {"contract_id"}
                         and isinstance(proposal_arguments["contract_id"], str)
                         and re.fullmatch(r"contract\.[0-9a-f]{8}", proposal_arguments["contract_id"]))
        if ((saved["player_id"], saved["controller_id"], envelope["world_id"])
                != (scope.player_id, scope.controller_id, scope.world_id)
                or envelope["command"] != "COMMIT" or envelope["request_id"] != envelope["idempotency_key"]
                or not (safe_craft or safe_delivery)
                or row["identity"] != _identity({"action": action, "arguments": proposal_arguments})):
            raise ValueError("prepared action does not match the journaled attempt")
        return envelope

    def stage_prepared(self, attempt_id, prepared) -> None:
        """Attach the exact, credential-free SDK record before the first send."""
        if self.session is None or self._pending_prepared() is not None:
            raise RuntimeError("a new session and available prepared-action slot are required")
        if not self.rows or self.rows[-1]["id"] != attempt_id:
            raise ValueError("prepared action must match the last journaled attempt")
        row = self.rows[-1]
        record = prepared.to_json()
        envelope = self._prepared_envelope(row, record)
        row["prepared_action"] = record
        try:
            _replace_private_json(self._prepared_origin, {
                "v": 1, "scope": asdict(self._prepared_scope), "attempt": row["id"], "identity": row["identity"],
                "prepared_digest": _digest(record), "request_id": envelope["request_id"],
            }, 4096)
            self._save()
        except (OSError, ValueError):
            self._load_failed = True
            raise

    @property
    def prepared_pending(self) -> bool:
        return self._pending_prepared() is not None

    def stage_prepared_proposal(self, attempt_id, proposal, prepared) -> None:
        """Bind the validated Runner proposal to the adapter's existing attempt."""
        if not self.rows or self.rows[-1]["identity"] != _identity(proposal):
            raise ValueError("prepared Runner proposal has no matching journal attempt")
        self.stage_prepared(attempt_id, prepared)

    def recover_prepared(self, client, lookup, *, require_visible: bool = False) -> bool:
        """Resolve from scoped authority before starting a new report session."""
        return self._resolve_prepared(client, lookup, recovered=True, require_visible=require_visible)

    def settle_prepared(self, client, lookup, *, expected_outcome=None, require_visible: bool = False) -> bool:
        """Finish an acknowledged live attempt through the same scoped receipt read."""
        if self.session is None:
            raise RuntimeError("live settlement requires an active journal session")
        return self._resolve_prepared(client, lookup, recovered=False, expected_outcome=expected_outcome,
                                      require_visible=require_visible)

    def _resolve_prepared(self, client, lookup, *, recovered: bool, expected_outcome=None,
                          require_visible: bool) -> bool:
        row = self._pending_prepared()
        if row is None:
            return False
        if self._load_failed:
            raise RuntimeError("reopen the prepared journal after a failed save")
        if recovered and self.session is not None:
            raise RuntimeError("recovery requires a restarted journal")
        scope = self._prepared_scope
        record = row["prepared_action"]
        envelope = self._prepared_envelope(row, record)
        if client.transport_pref != "http":
            raise ValueError("prepared action recovery requires explicit HTTP transport")
        saved_endpoint = urlsplit(json.loads(record)["url"])
        current_server = urlsplit(client.server)
        if (saved_endpoint.scheme, saved_endpoint.netloc) != (current_server.scheme, current_server.netloc):
            raise ValueError("prepared action belongs to another Gateway origin")
        observed = client.observe_readonly(require_identity=True, expected_genesis_id=scope.genesis_id)
        identity = observed.identity
        if identity is None or PersistenceScope(
            identity.world_id, identity.genesis_id, identity.profile, identity.protocol,
            identity.controller_id, identity.player_id,
        ) != scope:
            raise ValueError("prepared action belongs to another Controller scope")
        response = lookup(scope, envelope)
        if (not isinstance(response, dict) or set(response) != {"status", "genesis_id", "revision", "sequence", "outcome"}
                or response["status"] != "COMMITTED" or response["genesis_id"] != scope.genesis_id
                or type(response["revision"]) is not int or response["revision"] < 1
                or type(response["sequence"]) is not int or response["sequence"] < row["before"]["sequence"]):
            return False
        if require_visible and identity.sequence < response["sequence"]:
            return False
        outcome = response["outcome"]
        if (not isinstance(outcome, dict) or outcome.get("ok") is not True or outcome.get("settled") is not True
                or outcome.get("request_id") != envelope["request_id"]
                or not isinstance(outcome.get("provenance"), dict)
                or outcome["provenance"].get("player_id") != scope.player_id
                or outcome["provenance"].get("controller_id") != scope.controller_id):
            return False
        if expected_outcome is not None and outcome != expected_outcome:
            return False
        previous = self.recovered_receipts
        coordinates = {"id": row["id"], "revision": response["revision"], "sequence": response["sequence"]}
        if not recovered:
            coordinates["recovered"] = False
        self.recovered_receipts = (previous + [coordinates])[-MAX_PROCESSED:]
        row["status"] = "accepted"
        del row["prepared_action"]
        try:
            self._save()
        except (OSError, ValueError):
            self._load_failed = True
            self.recovered_receipts = previous
            row["status"] = "unknown"
            row["prepared_action"] = record
            raise
        try:
            self._clear_prepared_origin(self._prepared_origin)
        except OSError:
            self._load_failed = True
            raise
        return True

    def begin_session(self) -> str:
        if self._prepared_closed:
            raise RuntimeError("prepared journal must hold the Controller lock before writing")
        if self._prepared_scope is not None and self._load_failed:
            raise RuntimeError("reopen the prepared journal after a failed save")
        if self._pending_prepared() is not None:
            raise RuntimeError("recover the pending prepared action before beginning a session")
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

    @property
    def has_capacity(self) -> bool:
        """Whether this session can retain another proposal for reconciliation."""
        return (not self._prepared_closed and len(self.rows) < MAX_PENDING
                and self._pending_prepared() is None)

    def note(self, canonical: dict, proposal: Any, metadata: dict | None = None) -> str | None:
        if self.session is None:
            raise RuntimeError("begin_session required")
        if self._pending_prepared() is not None:
            raise RuntimeError("pending prepared action must be settled before another proposal")
        if not self.has_capacity:
            self.overflow += 1
            self.counters["evicted_unknown"] += 1
            self._save()
            return None
        identity = _identity(proposal)
        eid = _digest([self.session, len(self.rows), identity])
        before = _snapshot(canonical, keep_ids=(_get(proposal, "target_id"),))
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
                  on_evidence=None, observation_validator=None, on_terminal=None,
                  on_settlement=None) -> dict:
        """Reconcile exact receipts, validating raw scope before lossy projection.

        The optional strict consumer must return True or the row stays unknown.
        It is applied before markers, goals, callbacks or processed checkpoints.
        Legacy consumers retain their existing observation-identity checks.
        on_terminal receives original ordinals only after validated reconciliation:
        explicit settled acceptance with observed after, or definitive rejection.
        """
        if self._prepared_closed:
            raise RuntimeError("prepared journal must hold the Controller lock before writing")
        def valid_observation(observation):
            if observation_validator is None:
                return True
            try:
                return observation_validator(observation) is True
            except (ValueError, TypeError):
                return False

        counts = {k: 0 for k in (
            "accepted", "rejected", "unknown", "duplicate", "mismatch", "markers", "after_missing",
            "formation_fence_full", "settled_evidence", "evidence_write_errors",
        )}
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
            if not aligned or result is None or "prepared_action" in row:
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
                after = _snapshot(raw_after, keep_ids=(row.get("target_id"),))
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
                    self.canonical_receipts = [
                        r for r in self.canonical_receipts if r.get("id") != row["id"]
                    ]
                    self._save()
                counts["unknown"] += 1
                continue
            if outcome["ok"] and not duplicate:
                for text, kind, room in row["markers"]:
                    if memory is not None:
                        memory.remember(text, kind=kind, room=room, sequence=(after or {}).get("sequence"))
                        counts["markers"] += 1
                if (
                    memory is not None
                    and after is not None
                    and row["action"] in ("RECONSTRUCT_PUBLISH", "RECONSTRUCT_SUPERSEDE")
                ):
                    from .orin_adapter import _subject_evidence_fingerprint, _subject_state_fingerprint
                    for text, kind, room in row["markers"]:
                        if kind != "published" or not isinstance(text, str):
                            continue
                        subj = text.removeprefix("revised:")
                        for fp, fp_kind in (
                            (_subject_state_fingerprint(after, subj), "subject_state"),
                            (_subject_evidence_fingerprint(after, subj), "subject_evidence"),
                        ):
                            if fp:
                                memory.remember(fp, kind=fp_kind, room=room, sequence=after.get("sequence"))
                if row.get("supply_party") and memory is not None and hasattr(memory, "note_player"):
                    memory.note_player(row["supply_party"], "accepted SUPPLY receipt:" + row["id"],
                                       sign=1, sequence=row["before"].get("sequence"))
                if row.get("track"):
                    confirmed_tracks.append(row["track"])
            elif (not outcome["ok"] and not duplicate and memory is not None and row["action"] == "COMMEMORATE"
                  and outcome.get("code") == "FORBIDDEN" and refusal_message(result) == COMMEMORATED_ALREADY
                  and _names_memory(_get(result, "proposal"))):
                # D-162, narrowed by D-163: the world says the memory this proposal named already has its monument here.
                # Without an attractor_id or scar_id the engine checked some other memory, so nothing is recorded.
                for text, kind, room in row["markers"]:
                    memory.remember(text, kind=kind, room=room, sequence=row["before"].get("sequence"))
                    counts["markers"] += 1
            # memory.remember is an upsert on (text,kind,room). A crash before this
            # checkpoint repeats that same fact, not a duplicate. Agenda evidence
            # IDs supply the equivalent idempotency boundary for goal completion.
            goal_allowed = not row.get("goal_bound") or row.get("goal_id") is not None
            after_identity = _digest(after) if after is not None else None
            proof = row.get("dependency_proof")
            direct_settled = (outcome["ok"] and _get(command, "settled") is True
                              and isinstance(observation, Mapping) and after is not None)
            if (direct_settled and isinstance(proof, dict)
                    and (proof.get("seq") != after.get("sequence") or proof.get("digest") != after_identity)):
                row["dependency_disputed"] = True
                self.canonical_receipts = [
                    r for r in self.canonical_receipts if r.get("id") != row["id"]
                ]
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
                direct_canonical = (_get(command, "settled") is True
                                    and isinstance(observation, Mapping) and after is not None)
                if direct_canonical and not row.get("dependency_disputed"):
                    b_seq, a_seq = row["before"].get("sequence"), after.get("sequence")
                    if not (type(b_seq) is int and type(a_seq) is int and a_seq < b_seq):
                        score = None
                        if outcome["ok"] and _is_institution_notice(row):
                            # Noema-Specs#492: accepted institution notices stay NOT_COMPUTABLE.
                            pass
                        elif row["action"] == "AGREEMENT_FORM" and outcome["ok"]:
                            evidence = _agreement_evidence(row, after, result, command)
                            if evidence is not None:
                                formed, key = evidence
                                if not formed:
                                    score = False, None
                                # Never evict a fence identity to make room for new credit.
                                elif key and key not in self.formations and not self.counters["corrupt"]:
                                    if len(self.formations) >= MAX_FORMATIONS:
                                        counts["formation_fence_full"] += 1
                                        self.counters["formation_fence_full"] += 1
                                    else:
                                        self.formations.add(key)
                                        score = True, "agreement_formed"
                        else:
                            score = _classify_useful_outcome(
                                row["action"], row.get("target_id"), row["before"], after,
                                outcome_ok=bool(outcome["ok"]),
                            )
                        if score is not None:
                            useful, useful_kind = score
                            self.canonical_receipts = [
                                r for r in self.canonical_receipts if r.get("id") != row["id"]
                            ]
                            self.canonical_receipts.append(
                                {"id": row["id"], "useful": useful, "kind": useful_kind}
                            )
                            self.canonical_receipts = self.canonical_receipts[-MAX_PROCESSED:]
                self.processed.append(row["id"])
                self.processed = self.processed[-MAX_PROCESSED:]
                counts[status] += 1
                self.counters[status] += 1
            self._save()
            if (on_settlement is not None and observation_validator is not None
                    and outcome["ok"] and _get(command, "settled") is True):
                # Typed evidence is opt-in and fail-closed: without the trusted
                # scope validator no callback may write it. Receipts are saved
                # first, so a local evidence failure cannot rewrite settlement.
                try:
                    direct_after = (
                        isinstance(observation, Mapping) and after is not None
                        and _get(command, "settled") is True
                    )
                    written = on_settlement(row, after if direct_after else None)
                    counts["settled_evidence"] += int(written or 0)
                except Exception:
                    counts["evidence_write_errors"] += 1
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
