# GoalPlanner (T-7)

T-7 (#400) implements the v1 SPEC's R6. At a goal boundary, the model may propose the resident's next goal. A validator decides whether the proposal enters the agenda. When it is rejected, the deterministic `AgendaManager.refresh()` decides, exactly as before T-7.

It is behind `NOEMA_GOAL_PLANNER=1`, and off by default. `players.py` attaches a planner only when the flag is set.

## When it asks

`_plan()` asks the planner before the deterministic refresh, on every turn outside Phase 2. The planner calls the model only at a goal boundary:

- **No active goal** (an empty agenda, or nothing eligible). It asks at most once per 10 turns, the agenda refresh period.
- **A goal just ended**: a step newly `done` or `blocked`, expiry included. It asks at once, even inside the cooldown.

It never asks while the agenda's world binding is unverified. Phase 2 never asks.

## What the model sees

One call, in the R3 `goal` class (400 tokens, the scheduler's 6-second deadline):

- **The catalog** for the role (see below), with each goal's target kind, default room, charter objectives and needs.
- **The agenda**: unfinished goals, and the outcomes of finished or blocked ones.
- **Eligible facts**, with ID and age in sequences. These are the same facts grounded speech uses (T-8), less any older than 160 sequences.
- **The observation**: its cite ID `o<sequence>`, the room, the world IDs it names, and the budgets.
- **The step IDs**: the role's playbook states.

`local_first` sends a JSON schema whose goals, steps, cites and reason codes are pinned enums. `cloud_first` replies are checked after the call. Extra keys are ignored and never kept.

**Target slots (prompt version 2, D-175).** For a role with a targeted goal, the schema also pins `target.id` to the world IDs that are not rooms, and `target.room` to the room IDs, each drawn from the observation and the offered facts. A slot with nothing to pin is left out. The system text says which slot each target kind fills, and that a target taken from `observation.ids` needs `observation.id` in `cites`. Roles without a targeted goal keep the free target object. Pinning only stops a model inventing an ID: the validator still decides.

**Offered targets (prompt version 3, D-177).** An entity goal's observed target must be one the observation offers an affordance for with one of the goal's `TARGET_VERBS`, available or not: REPAIR, RESTORE or REMEDIATE for `REPAIR_INFRA`, the verbs `refresh()` and `propose_projects` bind it through. So `target.id` holds those targets, plus any named only in an offered fact. When it is empty, the entity goal leaves the goal menu, since no answer could validate. A boundary case records what each entity goal is offered (`observation.goal_targets`). A case captured before D-177 has none: it keeps the old rule and gets version 2's request.

## The proposal

```json
{"goal_id": "REPAIR_INFRA", "target": {"id": "infra.relay-7", "room": "room.archive"},
 "steps": ["EQUIPMENT_UPKEEP"], "cites": ["f11"], "reason_code": "role_work"}
```

## The catalog

The catalog is derived, not authored (catalog version 1). It holds the goal kinds each role's `refresh()` already creates (`agenda.ROLE_GOAL_KINDS`), kept only where the role allowlist holds one of the goal's completion verbs. Each goal is annotated with the charter objectives it serves (`strategy.GOAL_NEEDS` against `strategy._OBJECTIVE_NEEDS`).

| Role | Goals |
|---|---|
| custodian | `REPAIR_INFRA` (entity), `CRAFT_FOR_FLEET` |
| quartermaster | `RESTOCK_STALL` (the storefront room, D-092), `SUPPLY_PEER` |
| founder | `POST_CONTRACT` |
| archivist | `INSPECT_SCAR` (room) |
| speaker | `HERALD_DIGEST` |
| surveyor | `SURVEY_FRONTIER` |

Maintenance has no catalog, so it never calls the model. An explicit catalog would be a versioned charter change through `charter_migration` (dry run by default). T-7 does not write one.

Two tests keep the catalog honest. One checks that `ROLE_GOAL_KINDS` equals what `refresh()` emits for each role. The other checks that every step ID is a state in that role's playbook sources.

## The validator

A proposal is rejected by the first rule it breaks. Each rejection is counted as `rejected:<rule>`.

| Rule | Rejects |
|---|---|
| `shape` | not an object; `steps` (1 to 6) or `cites` (1 to 4) not a list of strings; `target` not an object |
| `unknown_goal` | a goal kind outside the agenda's completion table |
| `role_not_allowed` | a goal outside this role's catalog |
| `unknown_step` | a step that is not one of the role's playbook states |
| `bad_cite` | a cite that is neither an offered fact nor this observation |
| `stale_cite` | a fact older than 160 sequences, or with no sequence |
| `missing_target` | an entity goal without an entity, or without a room for an entity seen only in a fact; a room goal without a room |
| `unknown_target` | a target or room that is not a world ID named by the cited observation or the text of a cited fact; an observed entity-goal target with none of its goal's `TARGET_VERBS` offered for it (D-177) |
| `reason_code` | a reason code outside the closed T-4 enum |
| `duplicate_pending` | the same goal and target unfinished in the agenda, or one of its completion verbs on that target still an unsettled one-shot in the outcome journal |

Goals with a fixed or derived room take it from the catalog, whatever the target says.

## What an accepted proposal does

It becomes an `AgendaStep`:

- **Fields.** Priority 1.0, the usual 40-sequence TTL, the steps as `milestones`, and evidence `INFERRED`, `goal_planner:<reason_code>`, with the cites as `basis`.
- **Placement.** `AgendaManager.adopt()` puts it first.
- **What adopt() never does.** It never evicts unfinished work, or a prerequisite record of it. It returns False, and changes nothing, for a duplicate or a full agenda; that outcome is counted as `not_adopted`.
- **Selection.** Selection stays with `active_step()`. The planned goal wins only on priority and position; fairness and dependencies still apply.

Completion is unchanged (D-117). A planned goal completes through `mark_progress` exactly as a refreshed one does.

## What leaves the mind

- **The proposal log.** `mind/goal_proposals.jsonl`, mode 0600. Each row holds the decision, rule, goal, target, steps, cites and reason code, and the proposal's own keys. It never holds the prompt. Past 256 KiB, it keeps the newest half.
- **The boundary log** (D-138). `mind/goal_boundaries.jsonl`, mode 0600, at most 1 MiB, keeping the newest half. At every boundary, asked or not, it records what the planner reads: the eligible facts with their text, the observation's IDs and budgets, the agenda, the default rooms, and the journal's pending one-shots. This is the planner's input, so unlike the proposal log, it is private cognition (R8). On by default; `NOEMA_GOAL_BOUNDARY_LOG=0` turns it off. With `NOEMA_GOAL_PLANNER` off, `from_env` gives a capture-only planner that never asks a model and never changes the agenda. Its one extra `active_step` poll runs just before `needs_refresh` polls at the same sequence, and polling is pure (tested). It adds no session-line counts.
- **The session line.** It gets `goal_planner`: counts of `accepted`, `rejected:<rule>`, `not_adopted`, `abstained` (scheduler deadline), `no_reply` (every backend failed) and `error`.
- **Never the world.** Nothing reaches the world but the actions the playbooks already take.

## Evidence

- **Validity rate.** `proposal_validity(mind_dir)` reads the private log and gives the R9 rubric's GoalProposal validity rate, labelled `TELEMETRY`. Only model answers count: accepted, `not_adopted` and rejected. An abstain, empty reply or error is reported apart and never lowers the rate. It is NOT_COMPUTABLE until a resident has answered. T-6's `--mode offline-replay` sums it over the fleet as `goal_proposal_validity` and scores it in the `v1_rubric` block.
- **Replay.** D-078 transition rows hold no goal boundaries, so the boundary log above records them. `--mode goal-replay` (EVALUATION.md) replays the held-out ones against a candidate and scores its answers with this validator. The replayed prompt and verdict equal the live ones (tested). It is `NOT_COMPUTABLE` until a deploy carrying D-138 has captured boundaries in held-out sessions.
- **Live effect.** The effect on `useful_outcomes` is NOT_COMPUTABLE until the flag is on for a resident. Turning it on is an owner decision.
