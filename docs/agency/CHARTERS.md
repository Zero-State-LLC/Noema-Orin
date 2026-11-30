# Persistent agency charter proposals

Charters are bounded Controller-local metadata, not world authority, a new verb
allowlist, a scheduler, persona replacement, or permission for live changes.
The six internal role keys remain stable. In particular, `founder` is presented
as **Civic Steward**, not renamed in identity or history. Maintenance remains
separate and has no persistent-agency charter.

## API and opt-in boundary

`get_charter(role)` returns an immutable proposal (`Charter`) with `role`,
`presentation`, `version`, `persistent_mission`, `personal_ambition`, and bounded
`objectives`. Each `ObjectiveDescriptor` has a stable `key`, `description`,
`evidence_requirements`, `max_steps`, and `expires_after_cycles`.
These are proposed purposes, not claims that outcomes have occurred. Evidence
requirements call for canonical observations and accepted outcomes, not telemetry
as canonical proof. No descriptor grants additional verbs or authority.

`load_active_charter(mind, role, player_id, world_id, genesis_id)` returns `None`
unless `mind/charter.json` explicitly enables the supported charter version and
all identity bindings match. Missing, malformed, oversized, unsupported, disabled
or mismatched configurations fail closed. Merely importing this module or asking
for proposal metadata never activates a charter. Runtime integration is separate.

The active configuration is a strict bounded metadata document:

```json
{"schema_version": 1, "enabled": true, "charter_version": 1, "role": "founder", "player_id": "USER_SUPPLIED", "world_id": "USER_SUPPLIED", "genesis_id": "USER_SUPPLIED"}
```

No free-form prompt, objective completion, credentials or persona values are
accepted in this file. `enabled: false` is a supported inactive configuration.

## Proposal registry

| Stable role | Presentation | Persistent mission | Personal ambition |
| --- | --- | --- | --- |
| founder | Civic Steward | Sustain accountable civic cooperation beyond founding | Become trusted for commitments kept |
| quartermaster | Quartermaster | Sustain fair, resilient material provision | Be known for reliable provision without waste |
| custodian | Custodian | Preserve useful shared infrastructure | Leave the Reach more serviceable than found |
| archivist | Archivist | Preserve grounded, revisable public memory | Earn trust through accurate provenance |
| speaker | Speaker | Connect people through grounded, useful communication | Become a trusted bridge between communities |
| surveyor | Surveyor | Keep routes and local knowledge current | Make the unknown navigable without reckless claims |

Missions persist after any one bounded objective completes. Ambitions are
motivational metadata, not fabricated autobiographical claims or persona patches.
Objectives expire, require accepted outcomes and canonical observations, and
must be selected only within the existing role's allowlist and world authority.

## Local migration

Run `python3 -m noema_orin.charter_migration --mind PATH --identity-binding PATH
--role founder --player-id PLAYER --world-id WORLD --genesis-id GENESIS`.
The default is a read-only dry run. `--apply` explicitly opts in locally.
The user supplies the binding manifest, with exactly these fields:

```json
{"schema_version": 1, "role": "founder", "player_id": "USER_SUPPLIED", "world_id": "USER_SUPPLIED", "genesis_id": "USER_SUPPLIED"}
```

The tool does not discover, invent, authenticate or independently attest identity.
It verifies that the manifest exactly matches the supplied arguments and the
existing persona's immutable role. The operator must obtain the binding from a
trusted source. No secrets, private prompts or persona text belong in the
manifest. Output is bounded status metadata only, never supplied values or paths.
Live activation still requires the separately gated rollout and identity checks.

Apply writes only `charter.json` and a bounded `charter.rollback.json` snapshot.
It never edits persona, name, role, memory, historical persona versions, identity,
environment, credentials or live state. Unsupported existing charter files are
rejected rather than normalized. Repeat apply is idempotent. Each replacement
uses a flushed temporary file and atomic same-directory rename. An interruption
at replacement leaves the previous file or a complete valid new file.

Add `--rollback` for a dry-run rollback, or `--rollback --apply` to restore only
the prior charter configuration (or remove opt-in when no prior configuration
existed). Rollback requires the same binding and refuses to overwrite a charter
that differs from the recorded applied configuration. It is not a persona or
memory rollback. Keep the snapshot until the local migration is accepted.
Concurrent operators are serialized with an advisory lock on the mind directory.
No new lock file is needed. Other writers must honor the same lock.

## Preservation acceptance

Before applying on a copied mind, compare the bytes of `persona.json`, every
`persona.v*.json`, identity records and memory files before and after apply,
repeat apply and rollback. They must remain unchanged. This follows the existing
persona boundary (`persona.py:166-211`), where name, role and mission are
immutable to reflection and historical persona versions are retained. A charter
is deliberately stored outside that reflection schema. A wrong role, Player,
world or genesis must reject without creating an active charter. A failed atomic
replacement must leave the previous configuration or the full new configuration,
never a partially written JSON document.

## Local verification record

On 2026-11-30 the initial `test_charter*.py` run produced ten assertion failures
for missing registry/migration modules before implementation. The completed slice
passes fifteen tests with `PYTHONPATH=src python3 -m unittest discover -s tests
-p 'test_charter*.py' -v`, including before-rename and after-rename interruption,
existing disabled configuration recovery, identity mismatch, stale rollback,
private CLI error handling, malformed bounded files, and preservation of persona
history and memory. The unchanged persona suite passes eight tests (one optional
client skip). This is local synthetic acceptance, not live-world evidence.
