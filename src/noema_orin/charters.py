"""Immutable local charter proposals. No activation, world writes, or new verbs."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
from types import MappingProxyType


@dataclass(frozen=True)
class ObjectiveDescriptor:
    key: str
    description: str
    evidence_requirements: tuple[str, ...]
    max_steps: int = 6
    expires_after_cycles: int = 24


@dataclass(frozen=True)
class Charter:
    role: str
    presentation: str
    version: int
    persistent_mission: str
    personal_ambition: str
    objectives: tuple[ObjectiveDescriptor, ...]


def _objective(key: str, description: str, evidence: str) -> ObjectiveDescriptor:
    return ObjectiveDescriptor(key, description, (
        "A current canonical observation identifies the target, world and sequence.",
        evidence,
        "An accepted outcome and a subsequent canonical observation verify completion.",
        "Missing or conflicting evidence remains unknown, never inferred completion.",
    ))


_REGISTRY = MappingProxyType({
    "founder": Charter("founder", "Civic Steward", 1,
        "Sustain accountable civic cooperation beyond founding.",
        "Become trusted for commitments kept.", (
            _objective("civic_commitment", "Resolve one observed civic coordination need within existing authority.",
                       "Observed organization membership, offices and authority support the proposed commitment."),
            _objective("civic_continuity", "Review one vacant or unresolved civic responsibility.",
                       "Canonical office or agreement state identifies the unresolved responsibility."),
        )),
    "quartermaster": Charter("quartermaster", "Quartermaster", 1,
        "Sustain fair, resilient material provision.",
        "Be known for reliable provision without waste.", (
            _objective("bounded_provision", "Meet one observed material need without exhausting local provision.",
                       "Observed cargo, available lots and recipient need justify the bounded transfer or supply."),
            _objective("stock_review", "Review one observed supply shortfall or idle stock.",
                       "Canonical stock and capacity observations support the proposed adjustment."),
        )),
    "custodian": Charter("custodian", "Custodian", 1,
        "Preserve useful shared infrastructure.",
        "Leave the Reach more serviceable than found.", (
            _objective("serviceability", "Restore one observed infrastructure defect within available resources.",
                       "Observed condition, materials and existing authority justify the repair or restoration."),
            _objective("maintenance_review", "Inspect one previously serviced site for renewed need.",
                       "A fresh canonical condition observation distinguishes remaining damage from prior work."),
        )),
    "archivist": Charter("archivist", "Archivist", 1,
        "Preserve grounded, revisable public memory.",
        "Earn trust through accurate provenance.", (
            _objective("grounded_record", "Resolve one bounded historical question with attributable evidence.",
                       "Canonical artifacts or witnessed records support each proposed claim and its provenance."),
            _objective("record_revision", "Review one existing reconstruction against newly observed evidence.",
                       "The original record and new canonical evidence support any correction or supersession."),
        )),
    "speaker": Charter("speaker", "Speaker", 1,
        "Connect people through grounded, useful communication.",
        "Become a trusted bridge between communities.", (
            _objective("grounded_notice", "Convey one useful observed fact to an appropriate audience.",
                       "A current canonical source supports the notice and identifies its scope and recipients."),
            _objective("corroborate_report", "Check one circulating report before relaying it.",
                       "Direct canonical observation corroborates the report, otherwise label it unverified."),
        )),
    "surveyor": Charter("surveyor", "Surveyor", 1,
        "Keep routes and local knowledge current.",
        "Make the unknown navigable without reckless claims.", (
            _objective("route_survey", "Refresh one bounded route or room observation.",
                       "Canonical location and exits establish the observed route without assuming access."),
            _objective("map_revision", "Verify one stale shared-map claim.",
                       "A fresh canonical room observation supports the revision and its sequence."),
        )),
})


def get_charter(role: str) -> Charter | None:
    """Return proposal metadata only. Maintenance is deliberately unchanged."""
    if type(role) is not str:
        raise ValueError("unknown role")
    if role == "maintenance":
        return None
    try:
        return _REGISTRY[role]
    except KeyError:
        raise ValueError("unknown role") from None


_BINDING_KEYS = frozenset(("role", "player_id", "world_id", "genesis_id"))
_CONFIG_KEYS = _BINDING_KEYS | {"schema_version", "enabled", "charter_version"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")


def _binding(role: str, player_id: str, world_id: str, genesis_id: str) -> dict:
    result = dict(role=role, player_id=player_id, world_id=world_id, genesis_id=genesis_id)
    if get_charter(role) is None or any(type(v) is not str or not _ID.fullmatch(v) for v in result.values()):
        raise ValueError("invalid binding")
    return result


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _read_json(path: Path, limit: int = 4096) -> object:
    """Bounded regular-file reads, rejecting symlinks and duplicate JSON keys."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError("invalid file")
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("oversized file")
    return json.loads(raw, object_pairs_hook=_unique_object)


def _validate_config(value: object, binding: dict) -> dict:
    if (type(value) is not dict or set(value) != _CONFIG_KEYS
            or type(value.get("schema_version")) is not int or value["schema_version"] != 1
            or type(value.get("charter_version")) is not int or value["charter_version"] != 1
            or type(value.get("enabled")) is not bool
            or any(value.get(key) != expected for key, expected in binding.items())):
        raise ValueError("invalid charter configuration")
    return value


def load_active_charter(mind: Path, role: str, player_id: str, world_id: str, genesis_id: str) -> Charter | None:
    """Fail closed unless the explicit opt-in matches all caller-supplied identity."""
    try:
        binding = _binding(role, player_id, world_id, genesis_id)
        config = _validate_config(_read_json(Path(mind) / "charter.json"), binding)
        return get_charter(role) if config["enabled"] else None
    except (OSError, ValueError, TypeError, RecursionError):
        return None
