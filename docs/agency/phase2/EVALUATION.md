# Phase II actual-module longitudinal evaluator

D-118 / spec #298, source-only. Owned files are `scripts/evaluate-agency-phase2.py`, `tests/test_longitudinal_agency.py` and this document. No production-module edits, commits, pushes, live operations, private telemetry ingestion or training-data export are part of this lane. Coordinator review remains required. This is not independent adversarial review.

## Final integrated receipt

OBSERVED on November 30, 2026, source `c68ef4f1bd1d254af4df5df055c7c142885a0fc1`: all 13 scenarios pass on Mac and the physical Orin with identical eleven-module digest `4467dab96e5d94fbd0e506ced4192219ee4787d7ca6cd62714d9f7de01414fcb`. The exact full source suite passes 843 tests on Orin without skips, and repository REVIEW passes official-client and dependency-free profiles with one and 202 documented skips. The preserved foundation evaluator independently passes 48 cases. See [DELIVERY.md](DELIVERY.md) for commands, timing and resource-scope limits. Historical worker checkpoints below are retained, not mistaken for final-source receipts.

## API and exact commands

The hyphenated script is importable with `importlib.util.spec_from_file_location`, as the existing evaluator is. `evaluate()` returns a deterministic JSON-compatible aggregate dictionary. `main(argv=None)` writes one compact sorted JSON object and returns 0 only when all scenarios pass. Failure reasons are fixed strings, never exception messages. No input path, credentials, export flag or live mode exists.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p test_longitudinal_agency.py -v
PYTHONPATH=src python3 scripts/evaluate-agency-phase2.py
PYTHONPATH=src python3 scripts/evaluate-agency-phase2.py --measure
```

`--measure` adds nondeterministic wall elapsed milliseconds and Python tracemalloc peak bytes for the local evaluator execution, including temporary stores. Tracing begins after imports. It is not process RSS, GPU memory, inference performance, whole-fleet latency, or an embedded-device qualification. Unmeasured fields stay absent. The default report is exactly repeatable on identical module bytes. The digest hashes ordered names and bytes of the eleven exercised production modules, not a repository revision or a claim about deployed bytes.

## Stage 1 offline consequence report

The existing `evaluate-consequence.py` report compares the candidate with the global training rejection prevalence using the same scored holdout turns, both overall and within each allowlisted `by_verb` bucket. `brier` and `baseline_brier` are mean squared rejection-probability errors over that bucket's `scored` turns; neither has a value when `scored` is zero. The baseline is not fitted separately by action.

`known_label_coverage` is `scored / known_outcomes`, where `known_outcomes` excludes unknown, ambiguous and outage outcomes. It is `NOT_COMPUTABLE` with no known labels and zero when labels exist but every prediction abstained. The existing `prediction_coverage` and per-verb `coverage` still count any prediction over all eligible holdout turns, even when its outcome is unknown. These metrics qualify offline evidence only; they do not enable ranking or vetoes.

The predeclared screening floor per allowlisted action is 30 scored holdout turns across at least five distinct **scored** holdout sessions and at least 80% known-label coverage. Only aggregate session counts are exported, not session IDs. `screening_status` is `MEETS_EVIDENCE_FLOOR` or `INSUFFICIENT_EVIDENCE`; the mixed `OTHER` bucket is `NOT_APPLICABLE`. Meeting the floor is separate from beating the baseline and neither is authority to change policy.

## Actual scenarios and checks

The report's `sessions` metrics count scripted observation stages, not live sessions or actual network/session-loop execution. Actual reopen/serialization boundaries are called out below. Fixture observations are supplied facts. The harness has no world simulator and does not generate consequences from actions.

| Scenario | Actual-module behavior exercised |
| --- | --- |
| Shared cross-role project longitudinal | Actual SharedProjects on the existing scoped WorldMap SQLite connection, compatible actor close/reopen, three role observers, material-block clearing, partial/complete accepted normalized fixture evidence, duplicate/overlap rejection, observation-only restoration without completion, reopened epoch rejects old receipt, TTL and genesis isolation |
| Quiet stable | Three complete observations remain QUIET_MONITORING, with no unnecessary Custodian repair project |
| Restoration across restart | Scoped Memory and WorldMap close/reopen, agenda serializes/reloads with suspended dependency, actual accepted observed repair unlocks the original dependent |
| Shortage then materials | Agenda serializes/reloads at each of four observations, rejects unknown/insufficient budgets, resumes with sufficient fresh budget, rejects a later missing budget; institutional repair blocks empty cargo and accepts the existing nonempty-hold evidence screen |
| Failed/missing/cyclic dependency | All three controls block, including after serialization/reload |
| Exact delayed acceptance versus rejection/unknown | Actual OutcomeJournal, scoped Memory and AgendaManager, missing receipt remains unknown, original goal retained across agenda reload and expiry, accepted canonical condition increase completes original TTL/milestone exactly once, replay is duplicate, rejection with the same beneficial observation cannot complete |
| Negotiated contract evidence | The Controller reports explicit empty and valid OPEN-only same-room membership from the official SDK; missing, malformed, foreign-room and older SDK projections remain UNKNOWN. Disappearance does not establish an individual contract's terminal cause. |
| Complementary roles | All six actual institutional project branches produce distinct stable IDs, retain IDs at a later observation, and their actual AgendaStep metadata survives save/reload without fabricated completion |
| Route/frontier novelty | Actual scoped SQLite map chooses unseen frontier, finds a two-edge route, then changes least-recent destination only after a new observation |
| Relationship aging | Actual scoped Memory relation rows feed pure evaluator, duplicate inputs count once, recency becomes HISTORICAL_ONLY while the original sign survives |
| Agreement expiry/unknown institution | Actual assessment observes an OPEN contract then observed disappearance; missing offices remain unknown, never HEALTHY. Expiry cause is NOT_COMPUTABLE because this API cannot infer why a contract disappeared |
| Scope/profile switch | Physical fresh private stores exclude old facts across profile/world/genesis/protocol/Player changes; shared maps exclude prior observations across the four shared-scope changes |
| World outage/backpressure | Actual Stage 1 whole-session chronological evaluator trains only on earlier fixture session, holds out later session, excludes STALE_HEAD/missing labels from outcome scoring, reports model and baseline metrics; actual admission rejects unknown/saturated pressure |
| Queue fairness and stop | Existing scoped WorldMap SQLite connection, actual queue, bounded priority head-start loses to older waiter, fenced release, next waiter admitted, real set Event denies further acquisition |

## Verified late prerequisite recovery

D-122 adds one scoped exception to the historical terminal `dependency_failed` behavior. A still-live dependent can wait on a known original attempt even after its prerequisite expires. A matching settled receipt with direct canonical evidence before prerequisite expiry may clear only that edge. The fixture asserts the original dependent becomes eligible after agenda reload with the same SDK session owner, keeping its identity and deadline. Other prerequisites and ordinary current action filters still apply.

History keeps the start of the wait, canonical outcome sequence and later resolution separate. Rejection, unavailable evidence, expiry and a same-outcome contradiction are not recovery. Duplicate delivery does not record a second recovery. A recorded recovery survives session rotation; a restarted Controller cannot use persisted bytes to reattach an abandoned SDK session. This remains a scripted evaluation, not a live recovery or causal effectiveness measurement.

## Bounded comparisons, not claimed improvement

The shortage scenario runs the same four observations through the actual compatibility AgendaManager with resource metadata omitted and through Phase II with resource metadata present. Observed eligibility is `[true,true,true,true]` versus `[false,false,true,false]`. This is a **metadata ablation**, not historical release reconstruction or a claim of useful action improvement. The Stage 1 evaluator independently reports actual prediction metrics and its matched-denominator training-prevalence baseline. Its tiny synthetic holdout is deliberately not tuned to establish superiority. No prediction is passed to scheduling, project ranking or action choice. Action execution count is zero. Causal improvement, live effectiveness and rollout metrics remain NOT_COMPUTABLE.

## TDD and local receipt

Assertion RED was captured at 2026-11-30 13:37:42Z: the initial evaluator contract expected PASS and received NOT_COMPUTABLE. This was an assertion failure, not a missing-import substitute.

At 2026-11-30 13:40:29Z, the exact unit command above passed four tests in 1.399 s with no skips, covering repeated equality, twelve real-module scenarios, all six roles, no-network execution, temporary-store cleanup, unrelated-file preservation, aggregate privacy, fixed-error sanitization, CLI exit status and measured-field scope. Five critical mutations independently break their relevant scenarios: `AgendaManager.active_step`, `AgendaManager.mark_progress`, `WorldMap.next_hop`, `SQLiteAdmission.acquire` and `ConsequenceModel.predict`. The quiet control still passes under unrelated mutations, demonstrating that these are behavioral checks rather than static all-or-nothing counts.

The measured CLI at that time reported 12 PASS / 0 FAIL, elapsed 176.15 ms and Python peak 332040 bytes. Module digest was `021ba9e87fdc6fb21bb24307e26eb16a6a4f596b30e36b2c67dc170b7cf50bb4`. This is a checkpoint in a shared worktree: rerun to bind any later production-module changes. No raw identifiers, notes, action arguments, session IDs, scopes, lease tokens, SQL errors or private sentinel text appear in the emitted report. Raw intermediate fixtures and projection identities stay local and temporary.

The same four evaluator tests also passed with `PYTHONPATH=src:/Users/appliedalchemylabs/.jcode/scratch/nc-check/src` at 13:41:13Z in 1.432 s. This verifies availability-profile compatibility, not SDK wire behavior: receipt envelopes remain local SimpleNamespace fixtures. The assigned-file `git diff --check` passed.

## SharedProjects extension receipt

The coordinator separately authorized extending the original three evaluator files after freezing the eight adapter safety tests. Shared-project assertion RED was captured at 2026-11-30 13:53:35Z: the new test expected `shared_cross_role_project_longitudinal` and the existing report did not include it. After implementation, the same native-unittest command passed **five tests in 1.894 s, no skips**, at 13:54:09Z. The CLI reported **13 PASS / 0 FAIL**, module digest `7a062b667e0e23f7262aa2222881b756dd565bbc5fbdcc32ca99e17a553fc7cc`, local measured elapsed 171.026 ms and tracemalloc peak 331650 bytes. These supersede the earlier twelve-scenario checkpoint for the extension only.

The added scenario opens compatible Custodian and Quartermaster physical scope connections successively and retains the same shared need identity. A Founder later observes restoration. It asserts three role observers, two accepted contributions, observed-only restoration with zero completed needs, accepted full-benefit completion, then newly observed damage reopens the need and rejects old-epoch receipt replay. Rejected, unsettled, INFERRED, wrong-target and wrong-scope controls contribute nothing. Repeated receipt and overlapping interval with another ID cannot count twice. Current rows expire at the supplied sequence boundary, and changed genesis opens an empty physical store. Emission includes aggregate metrics only, never project IDs, need targets, receipt hashes, actor identities or scope hashes. The comparison is an observation-only versus normalized-accepted-evidence boundary, not a historical release or causal improvement baseline.

`SharedProjects.record_outcome` is also mutation-tested: replacing it with a no-op denial makes this specific scenario FAIL while quiet monitoring still passes. These normalized receipt mappings are synthetic caller-supplied evidence, not SDK receipt authentication or proof of the root journal-to-shared-project integration. The module's documented caller trust boundary is preserved.

Final dual-profile rerun at 13:54:41Z passed five tests with `PYTHONPATH=src` in 1.747 s and with `PYTHONPATH=src:/Users/appliedalchemylabs/.jcode/scratch/nc-check/src` in 2.026 s, no skips in either. The added privacy assertion permits the module digest as the report's only 64-hex string, excluding shared-scope, project and receipt hashes. Assigned-file `git diff --check` passed.

Limits: direct module calls do not establish root adapter integration, official-client wire behavior, authenticated genesis availability, process restart semantics beyond actual store close/reopen and agenda reload, arbitrary concurrency, long-run institutional utility, hardware limits or production readiness. Fixture scope is intentionally synthetic and grants no activation authority. Root's runtime tests, dual-profile suite and review are separate gates.

## Integrated independent-review repair qualification, 14:24Z

Exact source `776a2b48e4b4faa27da583cec5020666acf52f25` passes repository REVIEW: 850 tests with official-client source, one skip, 76.235 s; without SDK, 209 explicit skips, 21.021 s. Archived physical Orin source passes 850 tests with no skips in 132.556 s, using only an empty HOME and the existing interpreter. Seven new actual-adapter regression methods protect raw receipt namespace validation before durable outcomes, including corrected exact-once retries. They supplement rather than replace the normalized SharedProjects module scenarios.

Phase II evaluator: 13 PASS, zero FAIL on both Mac and Orin, identical digest `a5ae7340db6353e93b969b105482a15fb691c48961ae61de2ea0776c6daea3ef`. Mac measurement: 213.863 ms, 331491 Python-traced peak bytes. Orin: 1266.653 ms, 203308 Python-traced peak bytes. Preserved foundation evaluator: 48 cases passed, digest `23b7a4e500d40a714ff0edbebed5daf515dbdcfec98e665d0f17d25f7c85ad1e`. Measurements remain fixture-only, not fleet resource or causal learning claims. Native final-head CI and independent source approval remain separate gates.

## Terminal-label repair qualification, 14:39Z

Exact source `de48e16e809c2e0acad7ed750ff22aa1ef174495` passes repository REVIEW: 861 tests, official-client source profile one skip in 74.837 s, dependency-free profile 220 explicit skips in 19.287 s. Archived physical Orin source passes 861 tests with no skips in 135.489 s. Harness elapsed 136.585 s, test-process maximum RSS 54552 KiB. Eleven new SDK regressions supplement the prior raw-scope cases with journal overflow, unsettled/transport ambiguity, ordinal holes, lost append, exact-once retry and known rejection controls. RED preceded both source changes.

Both hosts pass 13 Phase II scenarios with digest `427603ce90a3615722205506a1bcb4d7b0883e6eb9bfe057a9cd76d584d3728f`, and 48 foundation cases with digest `34ef848f142579ab21455bbbde92567ce2cde15f991e7791d6b4b7a5d2a31a4c`. Mac evaluator measurement: 162.448 ms / 331491 Python peak bytes. Orin: 1281.664 ms / 203072 bytes. These remain fixture-only measurements, not live fleet, power or learning improvement. No installation or world interaction occurred. Published-head CI and independent review must be fetched separately.

## Copilot partner-review repair qualification, 15:03Z

Operator-authorized Copilot Lite review `6114406154` supplied four findings on `481565f`. Each was reproduced by assertion before source edits. Exact repaired source `92e31ac733326bafa40a27dc9b26c35df6b5feec` passes repository REVIEW: 884 tests, SDK-source profile one skip in 75.041 s, dependency-free profile 222 explicit skips in 16.868 s. Archived physical Orin source passes 884 tests with no skips in 137.046 s, completed 15:02:25Z. Harness elapsed 138.126 s and test-process maximum RSS 55192 KiB. No package installation, private-store use, service restart or world command occurred.

Twenty-three new regression methods exercise immutable equal-sequence room evidence, atomic durable scope-wide receipt replay fences, alias-normalized project identities and actual-adapter legacy goal selection/dispatch/persistence with target, menu, dependency and budget controls. They supplement rather than replace the earlier SDK receipt-scope and terminal-label regressions. The 2048-entry receipt fence fails closed and does not evict deduplication history; already deleted legacy history cannot be recovered.

Both hosts pass all 13 Phase II scenarios, digest `bb019472e989a84039b2fef1814608d42b7311a288a81be206dd45397c85fb65`, and all 48 foundation cases, digest `34ef848f142579ab21455bbbde92567ce2cde15f991e7791d6b4b7a5d2a31a4c`. Mac evaluator measurement: 182.747 ms / 331855 Python peak bytes. Orin: 1255.950 ms / 194574 bytes. These remain fixture-only measurements, not fleet resource gains or causal learning evidence. Fresh exact published-head CI and partner re-review remain required.
