"""Explicit Controller-local persistence namespaces, never world authority.

Callers must pass the authenticated canonical Player observation to
``from_canonical``. This module cannot authenticate an arbitrary mapping, and
never consults environment, configuration or public readiness endpoints.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields
import hashlib
import json
from pathlib import Path


def _identity(value: object, name: str) -> str:
    if (not isinstance(value, str) or not value or len(value) > 256
            or value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError(f"missing or invalid scope {name}")
    return value


def _observed(canonical: Mapping, primary: str, *aliases: str) -> str:
    values = [_identity(canonical[key], key) for key in (primary, *aliases) if key in canonical]
    if not values or len(set(values)) != 1:
        raise ValueError(f"missing or conflicting canonical {primary}")
    return values[0]


def _digest(values: list[str]) -> str:
    return hashlib.sha256(json.dumps(values, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class PersistenceScope:
    world_id: str
    genesis_id: str
    profile: str
    protocol: str
    controller_id: str
    player_id: str

    def __post_init__(self) -> None:
        for field in fields(self):
            _identity(getattr(self, field.name), field.name)

    @classmethod
    def from_canonical(cls, canonical: Mapping, *, profile: str, protocol: str,
                       controller_id: str, expected=None):
        """Validate observed identity and optional expected scope, without fallback.

        Profile, protocol and Controller identity are explicit local namespace
        inputs, not claims that those fields were authenticated by the server.
        ``expected`` only compares and can never fill missing observation data.
        """
        if not isinstance(canonical, Mapping):
            raise ValueError("canonical Player observation required")
        scope = cls(_observed(canonical, "world_id", "world"),
                    _observed(canonical, "genesis_id", "genesis_hash"),
                    profile, protocol, controller_id, _observed(canonical, "self", "player_id"))
        for key in ("profile", "protocol", "controller_id", "protocol_version"):
            expected_value = scope.protocol if key == "protocol_version" else getattr(scope, key)
            if key in canonical and _identity(canonical[key], key) != expected_value:
                raise ValueError(f"conflicting canonical {key}")
        if expected is not None and (type(expected) is not cls or scope != expected):
            raise ValueError("canonical persistence scope conflict")
        return scope

    def _path(self, root: Path, *, private: bool) -> Path:
        values = ["noema.persistence.v1", self.world_id, self.genesis_id, self.profile, self.protocol]
        shared = _digest(values)
        parts = ["scoped", "v1", shared]
        if private:
            parts.extend(["private", _digest(values + [self.controller_id, self.player_id])])
        else:
            parts.append("shared")
        path = Path(root)
        # Do not follow preexisting namespace symlinks into another scope/store.
        for part in parts:
            path = path / part
            if path.is_symlink():
                raise ValueError("symlink in persistence namespace")
        return path

    def shared_path(self, root: Path) -> Path:
        return self._path(root, private=False)

    def private_path(self, root: Path) -> Path:
        return self._path(root, private=True)


def require_scope(scope: object) -> PersistenceScope:
    if type(scope) is not PersistenceScope:
        raise ValueError("explicit PersistenceScope required")
    return scope


def quarantine_inventory(root: Path) -> list[dict]:
    """Dry-run inventory of unscoped files, leaving every byte in place.

    Quarantine is logical exclusion from strict namespaces, not a filesystem
    move or assignment to a world. No database is opened or migrated. Sidecars
    and other historical private state are inventoried too. Output is local
    operator evidence and must not be exported as public telemetry.
    """
    root = Path(root)
    result = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if relative.parts[0] == "scoped" or path.is_symlink() or not path.is_file():
            continue
        if any(parent.is_symlink() for parent in path.parents if parent != root):
            continue
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        result.append({"path": relative.as_posix(), "size": path.stat().st_size,
                       "sha256": digest.hexdigest(), "status": "QUARANTINED_UNSCOPED"})
    return result
