# Inactive single-resident canary preparation

**NOT_ACTIVATION_AUTHORITY. Source-only preparation, not an activation packet.**

This lane supplies a small validate-only tool rather than a directory scanner.
Scanning deployment roots risks following paths into private state. The tool takes
only intentionally supplied nonsecret JSON metadata on stdin. It never discovers
identity, reads artifacts/configuration, follows metadata paths, hashes files,
installs, migrates, changes services, or calls a network. There are no path or
output-file arguments. Supplying a path (including a symlink) as an argument is
refused without opening it. The caller controls stdin and must not redirect private
files or symlinks to it. Python module loading is not a filesystem sandbox.

## Public decision template

Recommended candidate: **m03 / custodian**. This is a recommendation, not selection
authority. The only permitted single member/role pairs are the existing resident
mapping: m01/founder, m02/quartermaster, m03/custodian, m04/archivist, m05/speaker,
m06/surveyor. `maint` is excluded. No list of members is accepted.

Prepare the following metadata in a trusted operator process, replacing digest
placeholders only with approved nonsecret metadata. The template intentionally
fails validation until real pins are supplied. Do not publish private config,
identity bindings, prompts, tokens, credential locations, session data, or artifact
contents. Even a configuration digest can disclose equality or support guessing:
only publish a digest when its owner explicitly classifies that metadata as public.
Otherwise retain the packet privately and do not claim public readiness.

```json
{
  "schema_version": 1,
  "label": "NOT_ACTIVATION_AUTHORITY",
  "state": "inactive",
  "phase2_enabled": false,
  "activation_approved": false,
  "member": "m03",
  "role": "custodian",
  "artifact_sha256": "REPLACE_WITH_EXACT_APPROVED_ARTIFACT_SHA256",
  "client_artifact_sha256": "REPLACE_WITH_EXACT_APPROVED_CLIENT_ARTIFACT_SHA256",
  "client_version": "0.2.0",
  "rollback_artifact_sha256": "REPLACE_WITH_PRIOR_ARTIFACT_SHA256",
  "rollback_config_sha256": "REPLACE_WITH_PRIOR_CONFIG_SHA256",
  "migration_preview_sha256": "REPLACE_WITH_SYNTHETIC_PREVIEW_EVIDENCE_SHA256",
  "migration_preview_result": "WOULD_APPLY",
  "migration_preview_scope": "SYNTHETIC_FIXTURE",
  "window_seconds": 300,
  "max_turns": 20,
  "stop_owner": "operator"
}
```

The displayed client version is an example, not a verified compatible release.
`client_version` requires an exact three-component numeric version and
`client_artifact_sha256` pins its exact bytes. All five digest fields require 64
lowercase hexadecimal characters. Neither a branch, tag, filename, nor `latest`
is an artifact pin. The tool checks syntax, not the underlying digest values,
artifact availability, compatibility, provenance, or truth of evidence.
`migration_preview_result` permits only `WOULD_APPLY` or `UNCHANGED`, scoped to
`SYNTHETIC_FIXTURE`. It does not attest to a live migration preview.

The public `stop_owner` responsibility label is exactly `operator`. The actual
named person, reachable stop channel, start/deadline, and authority must be bound
in a separate private authorization process. Never infer a real operator identity
from this string. `window_seconds` is 1..3600 and `max_turns` is 1..100, integers
only. These are conservative preparation ceilings, not a scheduler or an approved
canary duration. A later approved runtime must enforce both limits, stopping at
the first limit or human stop, and may require tighter limits.

## Local validation contract

API: `noema_orin.rollout_manifest.validate_manifest(metadata: object) -> list[str]`.
An empty list means structurally valid **inactive metadata only**. Diagnostics
are fixed codes and contain no supplied keys or values. Inputs are not modified.
The CLI reads at most 16,385 text characters and refuses above 16,384, duplicate
JSON keys, malformed JSON, missing/unknown fields, unsafe types, identity fields,
paths, enabled Phase II, and activation claims.

Invoke `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -B -m
noema_orin.rollout_manifest` with an intentionally prepared public JSON stream on
stdin. Do not use it to inspect a private-state directory. It accepts no arguments.
Success prints `VALID_INACTIVE NOT_ACTIVATION_AUTHORITY` and exits 0. Refusal prints
only `REFUSED NOT_ACTIVATION_AUTHORITY` on stderr and exits 2, with no stdout or
output files. Exit 0 is never a release, installation, migration, live activation,
or fleet-widen approval. Repeated-character hashes in tests are synthetic data,
not evidence pins suitable for any deployment.

## Separate runtime boot/session gates

Before any later release/install/live activation, the owning operator must
separately approve that exact step and pin compatible Controller, client, and
engine artifacts. At each runtime boot/session, the official authenticated client
must independently establish and validate player/world/genesis identity and
protocol context, authorize the resident role, and fail closed on missing or
mismatched identity. A local member label, supplied binding file, migration
preview, dashboard, or this manifest cannot authenticate that context. No identity
field is accepted here and no runtime integration was added.

Before a separately approved single-member canary, independently verify world
recovery/progress, settlement safety, receipt scope, admission/capacity/deadline
limits, exact artifact/install review, disabled Phase II, bounded stop behavior,
and reachable human stop ownership. Installation, canary activation, widening,
and Phase II each retain their own approval gates. No network or live command is
provided in this packet. Live effectiveness is **NOT_COMPUTABLE**.

## Migration and rollback boundary

`charter_migration.migrate` is qualified here only with temporary synthetic persona
and identity-binding fixtures and its default `apply=False`. The acceptance test
requires `WOULD_APPLY` and byte-for-byte unchanged fixture files. A second synthetic
snapshot qualifies rollback preview as `WOULD_ROLLBACK`, also without writes and
with synthetic memory unchanged. This is observed
local behavior, not authenticated identity or evidence about private resident
state. The validator itself never calls migration.

Prior artifact/configuration digests record rollback preparation metadata only.
A later approved rollback may restore local software and configuration only under
its own reviewed procedure. It cannot undo canonical actions already committed by
the hosted authoritative world, erase receipts, rewind settlement, or restore a
world snapshot. Human stop and bounded execution therefore remain mandatory even
when local rollback material is available.

## Acceptance receipt (2026-11-30)

- Tests first: actual assertion RED before source existed, 5 failures and 1 passing
  synthetic migration-preview test.
- GREEN: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -B -m unittest discover
  -s tests -p test_rollout_manifest.py -v` passed 7 tests (0.573 s). This covers all six
  resident mappings, maintenance exclusion, required fields/types/digests, unsafe
  metadata rejection, bounded windows, no API filesystem/network access, and real
  CLI refusal without value echo or file writes, including symlink path arguments.
- No private-state reads, runtime integration, installs, live migrations, service
  changes, network calls, commits, pushes, or machine transitions were performed
  by this lane. Root owns source integration and contract acceptance.
