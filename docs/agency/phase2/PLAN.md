# Phase II implementation plan

Base: PR #297, e47055df8eef04bd1472542ff1e90394e37c5cc1. Candidate branch: feat/cognitive-depth-phase2. D-118 authorizes source-only development, not activation.

## Dependency graph

```mermaid
flowchart TD
  F[PR297 foundation, independent review pending] --> S[Scope isolation and quarantine]
  F --> P[Durable dependency plans and projects]
  F --> C[D080 Stage1 holdout evaluation only]
  S --> R[Grounded institutional and role depth]
  P --> R
  S --> Q[Fair advisory and inference admission]
  R --> O[Redacted dashboard and longitudinal scenarios]
  Q --> O
  C --> O
  O --> V[Exact-head suites and isolated Orin qualification]
  V --> H[Independent review and operator packet]
  H --> G[Separate activation gates, not executed]
```

Development completion of source prerequisites permits dependent integration in this isolated branch. Open parent/review/rollout issues are not falsely closed to make source tasks appear unblocked.

## Tracer-bullet slices

1. **Scoped persistence:** one immutable validated world/genesis/profile/protocol scope, private identity binding, safe hashed paths, quarantine inventory for legacy records, scoped Memory/WorldMap constructors and tests. No automatic migration or ambient defaults. Owner edits memory.py, scope.py and dedicated tests only. Root integrates adapter/session paths.
2. **Durable plans/projects:** extend AgendaStep/AgendaManager with bounded prerequisites, suspension, fairness, milestones and local project metadata in agenda.json. Existing accepted-outcome predicates and receipt retention remain the only completion path. Owner edits agenda.py and dedicated tests only. Root integrates role project selection.
3. **Consequence evaluation:** extend existing Stage1 consequence model with chronological/session-disjoint evaluation, coverage, abstention/calibration, deterministic baseline and safe aggregate CLI. Never change runtime action selection, Stage2/3 or pooled private data. Owner edits consequence_eval.py, script and dedicated tests only.
4. **Institutional/role depth:** deterministic institutional assessment and six-role project proposals, resource-aware next-step recommendations, evidence-linked role differentiation and bounded relationship confidence/decay. Reuse existing strategy and memory APIs, no new authority. Owner edits strategy.py, institutional.py, relationships.py and dedicated tests only; coordinate Memory integration through root.
5. **Fair resource admission:** bounded SQLite-backed advisory/inference queue using supplied existing connection, priority aging, dead-owner expiry, explicit capacity/pressure, stop-aware bounded waits and telemetry. No new daemon/service/config change. Owner edits admission.py and dedicated tests only; root owns llm/adapter hooks.
6. **Observability/evaluation/activation packet:** native redacted read-only summaries, multi-session actual-module scenarios, privacy/failure tests, source qualification, coordinator review and staged entry/stop/rollback/evidence/operator gates. Root owns integration; separate implementers can own dedicated dashboard/evaluation files after APIs settle.

## Shared ownership

Root alone edits orin_adapter.py, players.py, llm_client.py, outcome_memory.py, DECISIONS.md, workflow state, issue bodies and docs/handoff/NEXT.md. Workers must not edit each other's files, run live services, commit another worker's files or claim independent review. Shared isolated integration worktree avoids unnecessary branch conflicts, while source remains separated from the primary foundation worktree. Capture assertion RED before implementation and report exact GREEN commands and limitations. Root commits each integrated slice.

## Qualification and stop conditions

Preserve baseline 685 tests and 48 fixture cases. Run focused tests continuously, then official-client and dependency-free full suites, evaluator, syntax, whitespace, agent/docs checks and source-only physical Orin tests using the existing interpreter. No private transition rows or predictor tables leave the host. Exact candidate head CI and independent review remain separate gates. If identity evidence is unavailable, show BLOCKED rather than fabricate it. No live step is authorized by this plan.
