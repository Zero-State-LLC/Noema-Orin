# Phase II source delivery and operator decision packet

Authority: D-118, [spec #298](https://github.com/Zero-State-LLC/Noema-Orin/issues/298), tickets #299–304. Source review: [PR #305](https://github.com/Zero-State-LLC/Noema-Orin/pull/305), base `feat/persistent-agency-foundation`, initially published at `b81bce6bac5f2a8112f3242a88dde526b5bb28d1`. Normal human reviews remain requested from Badri-Rajendran and prabu-openclaw. At 14:46:08Z the operator additionally authorized accepting Copilot as a partner-agent reviewer. Lite review `6114406154` on `481565f`, submitted 14:54:01Z, supplied four valid findings, now repaired tests-first in source `92e31ac733326bafa40a27dc9b26c35df6b5feec`. Refreshed source head `05ea609f9e1addf5582a4139b60c4f4931548276` passed all 11 CI jobs (workflow `46446006711`, fetched 15:06:02Z). Copilot Lite re-request `RR_kwDOVelEVM72W_72` produced review `6114608678` at 15:04:59Z with insufficient requester quota, not a source verdict. No further quota retry or billing change was made. The original substantive Copilot review and accepted fixes remain valid partner evidence, but Copilot re-review clearance is not claimed. Fresh independent Codex receipt `7282489623`, created 15:08:14Z, reports no major issues on exact `05ea609f9e`. All four repaired Copilot conversations were resolved after the test and independent-review evidence was attached. GitHub reported both #297 and #305 `CLEAN` with empty `reviewDecision` at 15:08Z. Normal human requests remain, but no required approval or human-only blocker is invented. Later documentation-only heads retain identical qualified source and require their own CI. This is a stacked source candidate, not an installation, migration, charter activation or deployment order. Partner review does not invent a GitHub approval or bypass branch protection.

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

Qualified production, test and script source: **`92e31ac733326bafa40a27dc9b26c35df6b5feec`**. Later documentation-only commits must retain a zero diff in `src/`, `tests/` and `scripts/` against this pin. Final published-head CI is a separate requirement.

| Exact-source check, November 30, 2026 | Observed result |
| --- | --- |
| Repository REVIEW, official-client source profile | 884 tests OK, one existing optional skip, 75.041 s; completed 15:01:00Z |
| Repository REVIEW, dependency-free profile | 884 tests OK, 222 explicit SDK-dependent skips, 16.868 s |
| Physical Orin, existing Python 3.12.3/client interpreter, archived source and empty HOME | 884 tests OK, zero skips, 137.046 s; completed 15:02:25Z |
| Preserved six-role foundation evaluator | 48 cases passed, zero failed; digest `34ef848f142579ab21455bbbde92567ce2cde15f991e7791d6b4b7a5d2a31a4c` |
| Phase II evaluator, Mac and physical Orin | 13 scenarios passed on both; same module digest `bb019472e989a84039b2fef1814608d42b7311a288a81be206dd45397c85fb65` |
| Additional checks | Agent/docs machines, native JavaScript syntax and base-relative whitespace checks passed |

The physical harness used `env -i` with an empty isolated HOME, the existing `/home/scrimshawlife/noema-players/.venv/bin/python`, and no package installation. Harness elapsed time was 138.126 s; Python `resource.getrusage(RUSAGE_CHILDREN)` reported test-process maximum RSS 55,192 KiB. This is a fixture test-process high-water mark, not six-agent RAM, GPU, model-server or service performance. Physical evaluator measurement was 1,255.950 ms and 194,574 Python-traced peak bytes. The Mac evaluator measured 182.747 ms and 331,855 bytes. These measurements are not directly comparable fleet benchmarks and do not establish a performance improvement.

Earlier 830/842/843/850/861-test receipts, including qualified `776a2b4` and `de48e16`, remain historical checkpoints, not substitutes for this repaired exact-source acceptance. All 11 CI checks passed on `73fb92a` (workflow `46441583912`) and its docs-only successor `481565f` (workflow `46442293183`, fetched 14:46Z). Codex receipt `7281828602` at 14:43:26Z reported no major issues on `73fb92a`. The later Copilot partner review found four additional issues, so those earlier CI/review receipts do not qualify the new repair. The repaired published head `05ea609f9e1addf5582a4139b60c4f4931548276` subsequently passed all 11 checks (workflow `46446006711`, fetched 15:06:02Z), and fresh Codex receipt `7282489623` at 15:08:14Z found no major issues on that exact head. Copilot re-review was quota-blocked rather than clear. Later docs-only heads must be checked independently.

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

### Accepted Copilot partner findings

Review `6114406154` returned four actionable findings on `481565f`. The default-effort request first failed for requester quota; a single supported Lite retry produced this substantive review without any billing or protection changes. Each repair below followed an assertion RED, not an import-error substitute:

| Copilot finding | Repair and regression evidence |
| --- | --- |
| `4740881740`, same-sequence conflicting room | Reject equal-sequence room or condition conflicts before shared row updates. Existing immutable evidence cannot redirect another role. |
| `4740881813`, cross-target receipt replay | Atomically retain a scope-wide single-use receipt fence in the existing SQLite store. Credit and fence roll back together; 2048-entry capacity fails closed. Surviving legacy hashes migrate, but deleted history cannot be reconstructed. |
| `4740881889`, alias-only project identity | Normalize observed identity and namespace aliases consistently before hashing. Conflicting supplied aliases reject projection; missing required identity permits blocked diagnostics only. Shape validation is not authentication. |
| `4740881956`, hidden legacy goal | Preserve the single agenda's selected legacy goal and accept only its known action family, exact target and current authorized menu. Actual adapter CRAFT dispatch remains incomplete until outcome evidence, survives persistence and never invokes an LLM or wandering fallback. |

Two disjoint implementers delivered civic and identity fixes, then root integrated and repaired legacy dispatch. Twenty-three new regression methods pass; the existing 60 Phase II integration methods also pass. Bounded receipt retention, missing-history limitations and partial legacy action coverage remain explicit in the module contracts. No live store migration or deployment was used to obtain these results.

### Pocock review axes

- **Standards, coordinator review:** reuse the existing agenda, journal and SQLite stores, preserve explicit ownership and authority checks, keep dependency-free unittest discovery, bound persistence and redacted projections, and retain stop controls. The base-relative whitespace check and native Python matrix are acceptance gates, not rules to waive. The Python 3.10 fixture repair preserves all assertions.
- **Spec, coordinator review:** tickets #299–304 map to the capability/evidence table above. Scope isolation and receipt lifecycle are tested through actual adapter paths. Consequence work remains approved Stage 1; office actions, causal reflection gains, global GPU arbitration and live efficacy are explicitly not delivered. The staged client/world/install/canary gates remain unresolved dependencies, not inferred success.

These are separate coordinator assessments. Independent GitHub review supplied the raw-receipt P1 and terminal-label P2, followed by four substantive Copilot Lite findings accepted under the operator's partner-review instruction. Refreshed partner evidence may satisfy that instruction, but normal human requests and any required GitHub approvals are not fabricated or bypassed. No swarm implementer is represented as an independent reviewer.

## Operator decisions and stop gates

1. Review this stacked source independently after PR #297 review. Neither PR is auto-merged or bypassed by this work.
2. Obtain the smallest owning-client contract described in [ACTIVATION.md](ACTIVATION.md): guaranteed read-only authenticated observation without auto-entry, immutable Player/world/genesis identity and sequence preserved through public context projection.
3. Resolve healthy progressing world/settlement recovery independently. Public readiness is not proof of progression or authenticated scope.
4. Before any installation, qualify exact default-path correctness and preserve a verified rollback artifact. Installation itself changes code and is not authorized here.
5. Before activation, separately approve one named existing Controller, charter, time window and resource/stop conditions. Resolve admission clock domain and actual global capacity policy as applicable. Do not remove the current exit-4 gate casually.
6. Evaluate actual outcomes and resource impact before considering widening. Configuration rollback does not undo already settled canonical consequences.

The present CLI `--agency-phase2` exits **4** before credentials, official-client construction, roles or cognition stores are accessed. Current SDK `observe()` can auto-ENTER on `NOT_IN_WORLD` and lacks authenticated genesis. No private Gateway workaround or readiness/configuration substitution was introduced.

Continuation and exact current head live in `docs/handoff/NEXT.md`. All source-only checks run in isolated temporary directories. No production service, installed package, persona history, live actor, credential scope or sibling repository was modified by this phase.
