# Shared civic project evidence

D-118 source-only extension. These are bounded advisory Controller-local records,
not canonical projects, reservations, task assignments or accepted world commands.
No live installation, new service, database file or permission is introduced.

## API and ownership

```python
from noema_orin.civic_projects import SharedProjects

# scope is already verified from a canonical observation by the caller.
shared_hash = scope.shared_path(root).parent.name
projects = SharedProjects(world_map.db, scope=shared_hash, ttl=128)
projects.observe(canonical, role)
rows = projects.current_rows(current_seq=canonical["sequence"])
telemetry = projects.snapshot(current_seq=canonical["sequence"])
```

The supplied `WorldMap.db` is reused. The constructor requires an explicit
64-character lowercase hexadecimal shared namespace hash, not a private actor
hash or a readiness/configuration substitute. Hash syntax alone does not prove
that the caller authenticated scope. Physical scoped persistence and verified
canonical input remain the root integrator's responsibility.

`observe(canonical, role) -> int` reads only sequence, location room ID,
`location.entities` infrastructure target IDs/conditions and matching public
REPAIR material-block affordances. Entities must explicitly have
`entity_type="INFRASTRUCTURE"`, valid bounded atomic IDs and integer condition
0 through 100. Initial healthy sightings create no need. The six existing roles
are accepted. Player/Controller IDs, prompts, descriptions, messages, arbitrary
reason strings and private text are never copied into project records.

Project identity is SHA-256 over a version tag, shared scope and actual target
ID. It deliberately excludes role, actor and sequence. Compatible roles can
observe the same need independently, without one Controller directing another.
`current_rows()` returns at most 64 public need rows including target, room,
observed condition/sequence, role categories, contribution count and bounded
assess/materials/work/verify dependency metadata. Dependency states are advisory
and do not certify that an action is currently affordable or advertised.
`snapshot()` returns aggregate TELEMETRY counts only, never targets or text.

## Receipt contract

`record_outcome(project_id, role, receipt_evidence) -> bool` accepts exactly:

```python
{
    "label": "OBSERVED", "status": "accepted", "settled": True,
    "scope": shared_hash,
    "receipt_id": "bounded.atomic.receipt.id",
    "target_id": "original.infrastructure.target",
    "action": "REPAIR",
    "before_sequence": 10, "after_sequence": 11,
    "before_condition": 20, "after_condition": 100,
}
```

The root journal must normalize and authenticate this exact evidence. This
module cannot authenticate an arbitrary mapping labelled OBSERVED. Raw SDK
objects or arbitrary observation dictionaries are not accepted receipt proofs.
Both sequence and condition pairs must be exact non-boolean integers. Sequence
must advance and condition must strictly improve. Wrong targets/scopes, unknown
or rejected settlement, inference, extra fields, stale need epochs and
same-sequence condition conflicts fail closed. Only condition 100 with accepted
original-target benefit evidence completes a need. Partial benefit records a
contribution, not completion.

A later observed restoration alone yields `restored_observed` with no fabricated
accepted contribution or completed project. New observed damage reopens the
need and advances its need epoch, preventing an older receipt from completing
that new need. Stale and same-sequence contradictory observations cannot replace
newer evidence. Equal-sequence room identity is immutable even when the condition
matches, preventing a conflicting observation from redirecting another role.
Receipt IDs are stored only as hashes with role and sequence
interval, not raw receipt content. Duplicate hashes and overlapping receipt
intervals cannot count twice, even with different supplied receipt IDs.

## Bounds, concurrency and expiry

Each shared scope retains at most 64 projects, deterministically keeping newest
sequence then project identity. Each project retains at most 32 receipt hashes.
A separate table in the same scoped SQLite connection retains at most 2048
single-use receipt hashes across all projects. A receipt cannot be credited to a
second target, even after its original project expires or is evicted. Both caps
fail closed rather than discarding replay protection. Fence insertion and project
credit commit or roll back together under the same transaction. Constructor
migration preserves all surviving legacy per-project hashes, but cannot recover
already deleted historical evidence. Exhausting the scope fence requires an
explicit future retention decision, not automatic eviction or reset.
Each scope has a persisted sequence watermark, and observation/accepted
receipt writes prune expired rows. Default TTL is 128 canonical sequence steps,
configurable from 1 through 10000. `current_rows(current_seq=...)` can exclude
expired rows without mutating the database. Without that argument it uses the
persisted watermark, not wall time. No ambient clock or configuration is read.

Writes and schema initialization use `BEGIN IMMEDIATE` with commit/rollback
owned solely by this operation. An existing caller transaction is rejected
before any commit, rollback or schema mutation. The object never closes the
connection or changes SQLite settings. Storage/lock errors propagate, allowing
the root to abstain. Local atomicity is not world authority or distributed
consensus. Bounded rows can expire or be evicted, so counts are retained-window
telemetry, never complete historical effectiveness evidence.

## Integrated runtime qualification

The coordinator wires this store only after full scope and approved local charter checks. Perigee can record an observed public need; Rivet independently selects a reachable unclaimed need and proposes one affordable, currently advertised MOVE hop. Arrival requires a fresh local observation before a REPAIR proposal. Movement never completes repair work. An exact accepted, explicitly settled journal match normalizes original and after target conditions into `record_outcome`. Observation-only restoration remains separate.

Eight actual-adapter/SDK tests in `tests/test_phase2_shared_projects.py` cover cross-role routing, missing or conflicting scope, legal-offer withdrawal, unknown/settled=None controls, idempotent benefit contribution and precommit/postcommit-ack-loss retries. Ten module tests additionally reject same-sequence before-condition contradictions. All pass within the 843-test exact-source qualification at `c68ef4f1bd1d254af4df5df055c7c142885a0fc1`. This is fixture evidence, not actual civic restoration or live authority.

## TDD receipts

- Assertion RED, 2026-11-30 13:46:52Z: `PYTHONPATH=src python3 -m unittest discover -s tests -p test_civic_projects.py -v`, 7 failures explicitly stating `Shared civic projects must retain cross-role observed needs`. No import-error substitute.
- GREEN, 2026-11-30 13:48:38Z: expanded same command, 9 tests passed in 0.152 s. Coverage includes compatible roles, observed restoration without invented acceptance, exact receipt/benefit controls, material dependency, duplicate/overlapping receipts, eight concurrent writers, reopened needs, restart, TTL/caps, actual physically scoped world/genesis/profile/protocol separation, sentinel redaction, caller transaction preservation and injected SQL failure rollback. `git diff --check` was clean for owned code/tests.

All evidence is local source qualification, not runtime activation permission or
a live improvement claim. No commit, deployment, enrollment or world command was
performed by this lane.
