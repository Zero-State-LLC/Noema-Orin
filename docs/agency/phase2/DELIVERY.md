# Phase II source delivery and operator decision packet

Authority: D-118, [spec #298](https://github.com/Zero-State-LLC/Noema-Orin/issues/298), tickets #299–304. Source review: [PR #305](https://github.com/Zero-State-LLC/Noema-Orin/pull/305), base `feat/persistent-agency-foundation`, initially published at `b81bce6bac5f2a8112f3242a88dde526b5bb28d1`. Normal reviews requested from Badri-Rajendran and prabu-openclaw. All 11 CI checks passed on exact reviewed head `73fb92a8fa7149a44afaede4b22476a86f3c6d04`, workflow `46441583912`, fetched 14:42:15Z. Fresh independent automated receipt `7281828602`, created 14:43:26Z, reports no major issues on that exact head. Later documentation-only commits preserve source identity and require their own CI. Normal human review remains pending. This is a stacked source candidate, not an installation, migration, charter activation or deployment order.

## Dependency and ownership disposition

- **OBSERVED:** foundation dependency is PR #297 at `e47055df8eef04bd1472542ff1e90394e37c5cc1`. It remains OPEN with independent human review requested. This branch preserves that history and does not replace or merge it.
- **OBSERVED:** engine recovery PR #1004 remains OPEN at `fb8cd1567347fd365d2a2e50e01809256e6fac02` in the read-only dependency repository. Its recovery/rollout is independent of this source work.
- **OBSERVED:** D-080 issue #194 authorizes existing consequence-model Stage 1. This candidate adds offline measurement and compatible private metadata, not veto, candidate ranking, new rewards or synthesized actions. D-076 issue #154 is historical role/GPU work, not a fresh deployment grant.
- **OBSERVED:** seven implementers delivered disjoint code, tests or documentation. Root owned runtime/session/journal integration and source review. The swarm API exposes no model override or model receipt, so the requested Astra/cheaper model assignment cannot be independently verified and is not claimed.

The implementation dependency graph and per-file ownership are in [PLAN.md](PLAN.md). The behavior-first acceptance contract is [SPEC.md](SPEC.md).

## Implemented source surface

| Ticket | Integrated capability | Evidence boundary |
| --- | --- | --- |
| #299 | Immutable world/genesis/profile/protocol/Controller/Player namespace, scoped private/shared stores, legacy quarantine inventory, stale/scope-change report affinity, private transition metadata | Shape/consistency validation requires an authenticated caller. No existing SDK genesis is fabricated. Historical bytes are not migrated. |
| #300 | Existing agenda extended with dependencies, suspension/resumption, alternatives, observed budgets, bounded fairness, milestones and stable role projects | Five runnable slots and original receipt-only goal retention remain separate. Next action requires a current authorized menu match. |
| #301 | Actual existing Stage 1 model fit/predict evaluation with whole-session chronological holdouts, coverage, abstention, calibration/Brier, budget error and deterministic baseline | Legacy unscoped rows abstain. Aggregate fixture results do not establish real-data accuracy, decision utility or promotion. |
| #302 | Institutional assessment, six-role project intentions, trait-sensitive priorities, evidence-based relationship aging, shared public-need projects and accepted-benefit contributions | Missing evidence is unknown, not healthy. Office continuity is assessment-only without an existing legal goal mapping. No central command authority. |
| #303 | SQLite bounded admission with capacity, priority aging, dead-owner expiry, stop/backpressure, real process contention and actual adapter backend wrapper | Pressure must be explicitly supplied. Per-scope capacity is not a global cross-profile GPU scheduler. Reboot clock-domain and hard in-flight deadline qualification remain activation gates. |
| #304 | Native read-only redacted Phase II pulse, dependency/project/milestone counters, relationship/admission summaries and reproducible longitudinal actual-module scenarios | No raw prompts, relationship edges, target IDs or private memory reach the dashboard pulse. No scope-directory scan or legacy-agenda substitution. |

Detailed contracts: [ISOLATION.md](ISOLATION.md), [PLANNING.md](PLANNING.md), [PROJECTS.md](PROJECTS.md), [INSTITUTION.md](INSTITUTION.md), [CONSEQUENCE.md](CONSEQUENCE.md), [ADMISSION.md](ADMISSION.md), [DASHBOARD.md](DASHBOARD.md).

## Six-role behavior and limits

Aphelia retains the `founder` compatibility key, immutable Player identity and persona lineage. Grounded stewardship may assess legitimate office vacancies, unresolved commitments and infrastructure needs, commission only through the existing role playbook and advertised contract action, or monitor quietly. It cannot appoint an office merely because a local assessment found a vacancy.

Rivet selects a specific observed repair project, checks current resources/offers, and reconciles accepted original-target condition improvement. Perigee can contribute shared infrastructure observations without claiming the repair. Tallow's stock/capacity projects require observed inventory and a usable existing stall. Vellum's evidence-review projects remain grounded in observed scars and existing actions. Cantor's notice projects use existing grounded communication and acceptance markers, not message volume. Each uses its existing legal playbook and authorization boundary.

**INFERRED:** bounded trait-sensitive project priorities and aged relationship categories are useful local interpretations, not world facts. Relationship aging preserves conflicting history and cannot grant permission. Rich diplomacy, general economic forecasting, causal reflection improvement and sustained institutional effectiveness remain longitudinal research, not completed live capabilities.

## Qualification ledger

Qualified production, test and script source: **`de48e16e809c2e0acad7ed750ff22aa1ef174495`**. Later documentation-only commits must retain a zero diff in `src/`, `tests/` and `scripts/` against this pin. Final published-head CI is a separate requirement.

| Exact-source check, November 30, 2026 | Observed result |
| --- | --- |
| Repository REVIEW, official-client source profile | 861 tests OK, one existing optional skip, 74.837 s; completed 14:38:03Z |
| Repository REVIEW, dependency-free profile | 861 tests OK, 220 explicit SDK-dependent skips, 19.287 s |
| Physical Orin, existing Python 3.12.3/client interpreter, archived source and empty HOME | 861 tests OK, zero skips, 135.489 s; completed 14:39:18Z |
| Preserved six-role foundation evaluator | 48 cases passed, zero failed; digest `34ef848f142579ab21455bbbde92567ce2cde15f991e7791d6b4b7a5d2a31a4c` |
| Phase II evaluator, Mac and physical Orin | 13 scenarios passed on both; same module digest `427603ce90a3615722205506a1bcb4d7b0883e6eb9bfe057a9cd76d584d3728f` |
| Additional checks | Agent/docs machines, native JavaScript syntax and base-relative whitespace checks passed |

The physical harness used `env -i` with an empty isolated HOME, the existing `/home/scrimshawlife/noema-players/.venv/bin/python`, and no package installation. Harness elapsed time was 136.585 s; Python `resource.getrusage(RUSAGE_CHILDREN)` reported test-process maximum RSS 54,552 KiB. This is a fixture test-process high-water mark, not six-agent RAM, GPU, model-server or service performance. Physical evaluator measurement was 1,281.664 ms and 203,072 Python-traced peak bytes. The Mac evaluator measured 162.448 ms and 331,491 bytes. These measurements are not directly comparable fleet benchmarks and do not establish a performance improvement.

Earlier 830/842/843/850-test receipts, including qualified `776a2b4`, remain historical checkpoints, not substitutes for this repaired exact-source acceptance. All 11 CI checks passed on published `7aec466459fdc8d46f6617ef2e99d090298289e5` (workflow `46439066036`, fetched 14:28Z), including native Python 3.10 on ARM and x86. Independent review then found the terminal-label P2, so that historical CI does not qualify this newer source. Fresh published-head CI and independent review remain required.

The longitudinal evaluator currently exercises 13 actual-module fixture scenarios, including observation-only versus accepted contribution, dependency failure, restart, ambiguity, scope isolation, quiet behavior, bounded resources and mutation controls. [EVALUATION.md](EVALUATION.md) records scenario semantics and limitations. Scripted observation stages are not live sessions. Fixture `--measure` is evaluator Python allocation/time, not six-agent RSS, power or GPU latency.

**NOT_COMPUTABLE:** live usefulness, causal improvement, real-world contract/commitment fulfillment, fleet tokens per useful outcome, real-data calibration under the new authenticated scope, sustained global GPU fairness and power/thermal improvement. No live installation was used to manufacture these metrics.

## Coordinator security and correctness review

Root reviewed the candidate against the spec and authority invariants, then added assertion-first repairs for:

1. stale/missing sequence detaching the original report owner's stores;
2. deterministic planning failure or pulse-write failure falling into unconstrained legacy model/fallback activity;
3. repeated useful repairs triggering activity-based wandering;
4. stop controls being checked too late;
5. conflicting `protocol_version` aliases bypassing scope compatibility checks;
6. shared restoration observations being confused with accepted actor contributions;
7. an accepted receipt's before-condition contradicting a stored observation at the same sequence;
8. raw receipt namespace fields being dropped before strict reconciliation, allowing contradictory profile/protocol/Controller metadata to reach durable memory or project credit;
9. aggregate mismatch counters being mistaken for per-receipt transition-label validation, allowing journal-overflow or ambiguous results to bypass the stricter cognitive path.

Independent P2 `4740552156` reproduced the latter on published `7aec466`: the 65th result was outside the bounded journal yet received a training label. Eleven new actual-SDK regressions captured assertion RED before source repair. Phase II now admits labels only through individually matched, raw-scope-validated journal terminal callbacks with original report ordinals. Accepted training labels require explicit `settled=True` and validated after-observation. Definitive rejection remains distinct from transport ambiguity. Mixed valid and invalid results preserve ordinal holes, corrected receipts remain eligible, and strict labels deduplicate only after successful writes. A lost transition append causes a conservative count-mismatch abstention rather than pairing equal verbs with the wrong receipt. Legacy callers without strict validation retain their existing API contract.

Finding `4740368020` was independently reported on PR #305. Assertion RED reproduced 32 failing subcases before the repair. The strict consumer now validates the original receipt mapping and persisted next-observation fallback before projection, semantic markers, agenda progress, callbacks or processed checkpoints. Explicit conflicting or invalid namespace/identity aliases stay unknown; a later correct receipt can reconcile exactly once. A mismatched receipt cannot supply a transition label, while independently valid rows in the same report retain their original ordinals. Legacy consumers retain their existing validation contract. Seven SDK-backed regression methods cover these boundaries.

CI additionally exposed a Python 3.10-only test-fixture authorizer reset. Both resets now use an explicit `SQLITE_OK` callback without weakening any assertion. Local simulated-version RED/GREEN is not a substitute for the final native Python 3.10 CI jobs. Earlier committed whitespace-only fixture lines were removed after the base-relative CI check caught them; AST equivalence was verified.

Dedicated tests exercise actual SDK proposal/report types where available. Shared contribution publication additionally requires an exact accepted journal match, explicit terminal settlement, full original/after scope, advancing sequence and original-target condition improvement. Repeated reports are fenced by original evidence identity. No automatic mutating retry is introduced. This coordinator review is not independent human approval or a comprehensive security certification. [SECURITY.md](SECURITY.md) retains unresolved boundaries rather than hiding them.

### Pocock review axes

- **Standards, coordinator review:** reuse the existing agenda, journal and SQLite stores, preserve explicit ownership and authority checks, keep dependency-free unittest discovery, bound persistence and redacted projections, and retain stop controls. The base-relative whitespace check and native Python matrix are acceptance gates, not rules to waive. The Python 3.10 fixture repair preserves all assertions.
- **Spec, coordinator review:** tickets #299–304 map to the capability/evidence table above. Scope isolation and receipt lifecycle are tested through actual adapter paths. Consequence work remains approved Stage 1; office actions, causal reflection gains, global GPU arbitration and live efficacy are explicitly not delivered. The staged client/world/install/canary gates remain unresolved dependencies, not inferred success.

These are separate coordinator assessments. Independent GitHub review supplied both the raw-receipt P1 and terminal-label P2, and normal human source approval remains pending. No swarm implementer is represented as an independent reviewer.

## Operator decisions and stop gates

1. Review this stacked source independently after PR #297 review. Neither PR is auto-merged or bypassed by this work.
2. Obtain the smallest owning-client contract described in [ACTIVATION.md](ACTIVATION.md): guaranteed read-only authenticated observation without auto-entry, immutable Player/world/genesis identity and sequence preserved through public context projection.
3. Resolve healthy progressing world/settlement recovery independently. Public readiness is not proof of progression or authenticated scope.
4. Before any installation, qualify exact default-path correctness and preserve a verified rollback artifact. Installation itself changes code and is not authorized here.
5. Before activation, separately approve one named existing Controller, charter, time window and resource/stop conditions. Resolve admission clock domain and actual global capacity policy as applicable. Do not remove the current exit-4 gate casually.
6. Evaluate actual outcomes and resource impact before considering widening. Configuration rollback does not undo already settled canonical consequences.

The present CLI `--agency-phase2` exits **4** before credentials, official-client construction, roles or cognition stores are accessed. Current SDK `observe()` can auto-ENTER on `NOT_IN_WORLD` and lacks authenticated genesis. No private Gateway workaround or readiness/configuration substitution was introduced.

Continuation and exact current head live in `docs/handoff/NEXT.md`. All source-only checks run in isolated temporary directories. No production service, installed package, persona history, live actor, credential scope or sibling repository was modified by this phase.
