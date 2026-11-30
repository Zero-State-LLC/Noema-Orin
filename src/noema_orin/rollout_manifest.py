"""Validate supplied public preparation metadata, never discover or activate state.

This module has no runtime integration. Digest syntax is checked, not the artifact
contents, provenance, authentication, availability, or permission to activate.
"""
import json
import re
import sys

LABEL = 'NOT_ACTIVATION_AUTHORITY'
RECOMMENDED_MEMBER = 'm03'
_RESIDENT_ROLES = {
    'm01': 'founder', 'm02': 'quartermaster', 'm03': 'custodian',
    'm04': 'archivist', 'm05': 'speaker', 'm06': 'surveyor',
}
_DIGEST_FIELDS = (
    'artifact_sha256', 'client_artifact_sha256', 'rollback_artifact_sha256',
    'rollback_config_sha256', 'migration_preview_sha256',
)
_FIXED = {
    'schema_version': 1, 'label': LABEL, 'state': 'inactive',
    'phase2_enabled': False, 'activation_approved': False,
    'migration_preview_scope': 'SYNTHETIC_FIXTURE', 'stop_owner': 'operator',
}
_FIELDS = frozenset(_FIXED) | frozenset(_DIGEST_FIELDS) | {
    'member', 'role', 'client_version', 'migration_preview_result',
    'window_seconds', 'max_turns',
}
_MAX_INPUT = 16384


def validate_manifest(metadata: object) -> list[str]:
    """Return fixed diagnostic codes, or [] for an inactive metadata packet.

    No paths or identities are accepted. The input is never changed. Success
    establishes structure only, not factual evidence or activation authority.
    The stop owner is a public responsibility label, not authenticated identity.
    """
    if type(metadata) is not dict or set(metadata) != _FIELDS:
        return ['INVALID_FIELDS']
    errors = []
    if any(type(metadata[key]) is not type(value) or metadata[key] != value
           for key, value in _FIXED.items()):
        errors.append('INVALID_INACTIVE_BOUNDARY')
    member = metadata['member']
    if (type(member) is not str or member not in _RESIDENT_ROLES
            or type(metadata['role']) is not str
            or metadata['role'] != _RESIDENT_ROLES.get(member)):
        errors.append('INVALID_RESIDENT_ROLE')
    if any(type(metadata[key]) is not str
           or re.fullmatch(r'[0-9a-f]{64}', metadata[key]) is None
           for key in _DIGEST_FIELDS):
        errors.append('INVALID_DIGEST')
    version = metadata['client_version']
    if type(version) is not str or re.fullmatch(r'(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})', version) is None:
        errors.append('INVALID_CLIENT_VERSION')
    preview = metadata['migration_preview_result']
    if type(preview) is not str or preview not in ('WOULD_APPLY', 'UNCHANGED'):
        errors.append('INVALID_PREVIEW')
    if any(type(metadata[key]) is not int or not 1 <= metadata[key] <= limit
           for key, limit in (('window_seconds', 3600), ('max_turns', 100))):
        errors.append('INVALID_WINDOW')
    return errors


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate field')
        result[key] = value
    return result


def main(argv: list[str] | None = None) -> int:
    """Validate bounded stdin JSON only. No file/output options or input echo."""
    args = sys.argv[1:] if argv is None else argv
    try:
        if args:
            raise ValueError('no arguments accepted')
        raw = sys.stdin.read(_MAX_INPUT + 1)
        if len(raw) > _MAX_INPUT:
            raise ValueError('input limit')
        value = json.loads(raw, object_pairs_hook=_unique_object)
        if validate_manifest(value):
            raise ValueError('invalid metadata')
    except (ValueError, TypeError, OSError, RecursionError):
        print('REFUSED ' + LABEL, file=sys.stderr)
        return 2
    print('VALID_INACTIVE ' + LABEL)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
