"""Credential-free local charter migration. Default dry run, configuration only."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import tempfile

from .charters import _binding, _read_json, _validate_config


def _optional_config(path: Path, binding: dict) -> dict | None:
    try:
        return _validate_config(_read_json(path), binding)
    except FileNotFoundError:
        # A dangling symlink is not an absent configuration.
        if path.is_symlink():
            raise ValueError("invalid configuration") from None
        return None


def _sync_directory(mind: Path) -> None:
    fd = os.open(mind, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_json(path: Path, value: dict) -> None:
    """Same-directory durable atomic replacement, never a partial target file."""
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if len(raw) > 4096 or path.is_symlink():
        raise ValueError("invalid configuration")
    fd, temporary = tempfile.mkstemp(prefix=".charter-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _sync_directory(path.parent)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _snapshot(path: Path, binding: dict, desired: dict) -> dict | None:
    try:
        value = _read_json(path)
    except FileNotFoundError:
        if path.is_symlink():
            raise ValueError("invalid snapshot") from None
        return None
    if (type(value) is not dict or set(value) != {"schema_version", "before", "after"}
            or type(value.get("schema_version")) is not int or value["schema_version"] != 1):
        raise ValueError("invalid snapshot")
    if value["before"] is not None:
        _validate_config(value["before"], binding)
    if _validate_config(value["after"], binding) != desired:
        raise ValueError("snapshot mismatch")
    return value


def migrate(mind: Path, identity_binding: Path, *, role: str, player_id: str,
            world_id: str, genesis_id: str, apply: bool = False, rollback: bool = False) -> str:
    """Validate user-supplied binding and migrate only charter configuration.

    No identity discovery or authentication is implied. Callers must supply a
    manifest from a trusted source. Status strings deliberately contain no input.
    """
    if type(apply) is not bool or type(rollback) is not bool:
        raise ValueError("invalid mode")
    binding = _binding(role, player_id, world_id, genesis_id)
    manifest = _read_json(Path(identity_binding))
    if (type(manifest) is not dict or set(manifest) != set(binding) | {"schema_version"}
            or type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1
            or any(manifest.get(key) != value for key, value in binding.items())):
        raise ValueError("identity binding mismatch")
    mind = Path(mind)
    if mind.is_symlink():
        raise ValueError("invalid mind")
    # Lock the existing directory, not a new file. Dry run writes nothing.
    directory = os.open(mind, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        persona = _read_json(mind / "persona.json", limit=1024 * 1024)
        if type(persona) is not dict or persona.get("role") != role:
            raise ValueError("persona role mismatch")
        desired = dict(schema_version=1, enabled=True, charter_version=1, **binding)
        path, backup = mind / "charter.json", mind / "charter.rollback.json"
        current = _optional_config(path, binding)
        snapshot = _snapshot(backup, binding, desired)
        if rollback:
            if snapshot is None:
                raise ValueError("no rollback snapshot")
            before = snapshot["before"]
            if current == before:
                return "UNCHANGED"
            if current != desired:
                raise ValueError("stale rollback")
            if not apply:
                return "WOULD_ROLLBACK"
            if before is None:
                path.unlink()
                _sync_directory(mind)
            else:
                _atomic_json(path, before)
            return "ROLLED_BACK"
        if current == desired:
            return "UNCHANGED"
        if snapshot is not None and current != snapshot["before"]:
            raise ValueError("stale migration snapshot")
        if not apply:
            return "WOULD_APPLY"
        if snapshot is None:
            _atomic_json(backup, dict(schema_version=1, before=current, after=desired))
        _atomic_json(path, desired)
        return "APPLIED"
    finally:
        os.close(directory)


class _PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # argparse's default error includes unknown argument values.
        print(json.dumps({"status": "REFUSED"}))
        raise SystemExit(2)


def main(argv: list[str] | None = None) -> int:
    parser = _PrivateArgumentParser(description="Local charter configuration preparation (dry run by default)")
    parser.add_argument("--mind", required=True, type=Path)
    parser.add_argument("--identity-binding", required=True, type=Path)
    for key in ("role", "player-id", "world-id", "genesis-id"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args(argv)
    try:
        status = migrate(**vars(args))
    except (ValueError, OSError, TypeError, RecursionError):
        print(json.dumps({"status": "REFUSED"}))
        return 2
    print(json.dumps({"status": status}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
