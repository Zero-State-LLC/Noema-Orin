# Institutional and relationship depth (#302, D-118)

Source-only implementation for spec #298. This is Controller-local intention and telemetry, not new world authority, a deployment receipt, or a claim of live effectiveness. The existing founder key, Aphelia persona, immutable charters and role playbooks remain intact.

## APIs and integration boundary

```python
from noema_orin.strategy import institutional_projection
from noema_orin.relationships import evaluate_relationships

projection = institutional_projection(canonical, role, persona_traits, options=authorized_menu)
# Equivalent underlying pure functions:
# institutional.assess_institution(canonical)
# institutional.propose_projects(canonical, role, traits, options=authorized_menu)

# Query ONLY the existing memory connection belonging to the verified private scope.
rows = memory.db.execute(
    "SELECT player_id,note,sign,sequence FROM relations "
    "ORDER BY sequence DESC,player_id,note,sign LIMIT 2048"
).fetchall()
relationships = evaluate_relationships(rows, sequence=canonical["sequence"])
```

These functions create no files, database, background service, model call or ActionProposal. The caller owns verified scope, observation freshness and role authorization. Never call the query on quarantined historical unscoped memory, pool private fleet stores, or infer authenticated genesis from configuration. Raw relationship projections contain private Player IDs and receipt provenance. Public dashboard callers must reduce them to aggregate categories, not publish these objects verbatim.

Root owns adapter/session wiring and eagle owns agenda persistence and dependency scheduling. Project goal dictionaries roundtrip through the real `AgendaStep.from_dict`. Installation must merge by stable step identity, preserve original TTLs, attempts, pending receipt bindings and terminal history, and revalidate fresh offers, resources and authority before every action. Repeated projection alone does not complete, reset or advance anything. Projection updates are not canonical evidence.

## Institutional evidence

Assessment reads only existing canonical shapes: `organizations[].offices[]`, `open_contracts[]`, resources, current room entities and scars. Explicit vacancy and OPEN contracts retain bounded IDs and observation sequence. Missing, malformed, oversized or unrecognized status collections stay `UNKNOWN`, with `NOT_COMPUTABLE` overall evidence when incomplete. Empty observed collections establish no observed need, not HEALTHY institutions. No needs with complete bounded observations and a sequence yields `QUIET_MONITORING`, with no generic founder contract.

Needs reuse the current deterministic `observed_needs` thresholds and interpretation of storage as **free capacity**, not carried cargo. No agreements, promises, office powers or succession rules are invented. Contracts without explicit status remain unknown in this assessment even though their containing collection is named `open_contracts`.

## Six complementary project proposals

At most six projects are returned. IDs bind role, actual evidence target, actual work target, normalized observed Player/world/genesis fields and any supplied profile/protocol/Controller namespace fields. Equivalent `self`/`player_id`, `world_id`/`world`, `genesis_id`/`genesis_hash` and `protocol`/`protocol_version` aliases yield identical IDs. Conflicting or malformed supplied aliases reject projection rather than selecting one arbitrarily. Missing Player/world/genesis permits blocked diagnostic projections only, never executable work. IDs do not include sequence, traits, changing budgets or costs. No projection manufactures authenticated identity. Existing scope gates remain mandatory.

| Role | Observed need and bounded local intention | Existing goal kind |
| --- | --- | --- |
| Civic Steward (`founder`) | Coordinate repair of an observed defect through an existing member organization, suppressing matching listed contracts | `POST_CONTRACT` |
| Quartermaster | Relieve observed full capacity at a current serviceable barter stall using observed surplus stock, preserving the existing role loadout and at least one power cell | `RESTOCK_STALL` |
| Custodian | Service an explicitly damaged current infrastructure target | `REPAIR_INFRA` |
| Archivist | Review a real observed scar with attributable evidence | `INSPECT_SCAR` |
| Speaker | Propose a grounded notice about an observed civic/repair/evidence need in the current room | `HERALD_DIGEST` |
| Surveyor | Refresh a current room with explicitly observed exits | `SURVEY_FRONTIER` |

A vacancy also produces a Steward review project, but with no executable goals and `NO_EXISTING_GOAL_MAPPING`. This is deliberate: no appointment, authority or new goal/action mapping is invented just to make the UI look actionable.

Each project has `eligible_roles`, `stage`, `depends_on`, `blocked_reason`, `completion_criterion`, `need_target_id`, bounded goal metadata and assess/work/verify milestones. The currently supported pattern has one existing work goal with an empty prerequisite list. Assessment is observed, work and verification remain pending. The actual outcome journal and agenda own receipt-plus-benefit completion. Multi-goal dependencies are supported by the agenda lane, not fabricated by this projection.

Only a matching target and verb in the already-authorized current menu can clear the offer blocker. Resource metadata comes from the existing affordance `raw.requires`, not an invented wire field. Missing, empty, malformed or insufficient budgets block. A storage requirement remains unknown because free capacity is not spendable cargo. A budget-only repair offer cannot hide explicitly empty cargo. Passing this conservative screen means `REVALIDATE_BEFORE_ACTION`, not proven engine acceptance or permission. Actual material quality, treasury escrow, text grounding, argument conversion and dynamic authority checks remain with existing adapters/playbooks.

The actual persona traits (`caution`, `curiosity`, `sociability`, `thrift`) influence only otherwise equal local project priorities by at most 0.01. They cannot add a target, clear a blocker, change eligibility or grant safety authority. No learned predictions or D-080 rankings are used.

## Relationship evolution

Input is the actual existing `Memory.relations` row shape `(player_id, note, sign, sequence)` or equivalent mappings, not a competing social database. The evaluator consumes at most 2048 rows, emits at most 32 Players and eight provenance entries per Player. The store caller should query a deterministic bounded newest-first window. Permuting a retained input window does not change the result. Overflow is intentionally a bounded window, not an assertion about all history.

Stored signs are evidence categories, not human traits or a permission/reliability score. The evaluator never interprets arbitrary note content. Neutral contact establishes contact only. Missing sequence contributes unknown evidence, not a support/opposition vote. Malformed and future-sequence rows abstain. Same Player/sequence/sign counts once even if wording changes. Both signs are retained as contested evidence.

The existing exact `accepted SUPPLY receipt:<64 lowercase hex>` marker is recognized to retain the original receipt ID. Replay is idempotent. Conflicting provenance for the same stored receipt becomes unknown rather than two interactions. Legacy observations receive a deterministic local provenance fingerprint clearly labeled `relation_observation`, not a fabricated settlement receipt. No note text or sensitive attribute is returned.

Confidence is observation-distance recency, not elapsed wall time or a probability: default window 128 sequences, `RECENT` through half-window, `AGING` through the window, then `STALE`. Missing provenance is `UNKNOWN`. Signed support/opposition counts are retained after aging, while recent counts decay to zero. New neutral contact cannot refresh old signed evidence. Historical contradiction is never erased to manufacture trust. No category changes allowed actions, contracts, role permissions or proposal ranking.

## Exercised behavior and remaining limits

Assertion RED was captured before implementation: seven institutional and six relationship tests failed by assertion, not by import errors. Later assertion REDs reproduced missing-sequence quiet claims, organization-target identity reuse, empty-cargo repair optimism, role-loadout stocking, incorrect original receipt provenance and neutral-contact freshness laundering. These were repaired before final verification.

On 2026-11-30, isolated Mac execution passed 12 institutional tests and nine relationship tests without the optional SDK. The same 21 tests passed with the local official client source path. Thirteen existing strategy/playbook compatibility tests passed with the client, exercising legal repair, need-gated commission, office review, quiet WAIT and unsafe-target rejection. The new relationship integration runs the real `OutcomeJournal`, real existing `Memory` SQLite table, accepted and rejected SUPPLY result envelopes, then the pure evaluator. The institutional integration roundtrips real `AgendaStep` project metadata without inventing completion. `git diff --check` passed.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_institutional_depth.py' -v
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_relationship_evolution.py' -v
PYTHONPATH=src:/Users/appliedalchemylabs/.jcode/scratch/nc-check/src python3 -m unittest discover -s tests -p 'test_institutional_depth.py' -v
PYTHONPATH=src:/Users/appliedalchemylabs/.jcode/scratch/nc-check/src python3 -m unittest discover -s tests -p 'test_relationship_evolution.py' -v
PYTHONPATH=src:/Users/appliedalchemylabs/.jcode/scratch/nc-check/src python3 -m unittest discover -s tests -p 'test_strategy.py' -v
```

No live world, physical rollout, full root integration, long-running institutional effectiveness, social trust calibration or newly invented office execution has been qualified by this lane. Legacy note rows are observed stored evidence, not independently re-certified canonical facts. Root qualification and independent review remain separate. No memory, agenda, adapter or players source files were edited by this lane. No commits or pushes were made by this lane.
