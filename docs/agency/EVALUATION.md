# Reproducible persistent-agency fixture evaluation

Status: measured local acceptance, 2026-11-30. This evaluates actual Controller-local modules with synthetic observations and result envelopes. It does not evaluate a model, connect to NOEMA, run a fleet Controller, activate a charter or establish live effectiveness. Companion contracts: [SPEC.md](SPEC.md), [BASELINE.md](BASELINE.md), [OPERATIONS.md](OPERATIONS.md), [CHARTERS.md](CHARTERS.md).

## Reproduce

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p test_agency_evaluation.py -q
python3 scripts/evaluate-agency.py
python3 scripts/evaluate-agency.py --measure
```

The default report is deterministic for the same evaluated module bytes. `--measure` adds nondeterministic wall time and peak traced Python allocation. The evaluator accepts no fleet-root, credential, endpoint, model or live-apply argument. Temporary directories are removed after evaluation. No package installation, network request, service action or world mutation is performed. Exit zero means all expected fixture behaviors were observed, not production health. A mismatched expectation produces a failed case and exit one. Unexpected Python faults remain test failures, not silently converted passes.

## Actual module coverage

The evaluator imports and executes `AgendaManager`/`AgendaStep`, `OutcomeJournal`, real SQLite `Memory`, `get_charter`, `evaluate_strategy` and `dashboard.agency.agency_summary` (`scripts/evaluate-agency.py:24-29`). It does not reimplement their completion or result classification rules. `SimpleNamespace` result/proposal envelopes substitute for network/client transport, not for Controller behavior. Each case writes a new temporary mind, saves/reloads the real agenda, reconciles actual journal results into real memory/agenda and reads the actual redacted dashboard projection (`scripts/evaluate-agency.py:77-126`).

Six roles are each evaluated under eight cases, 48 total:

| Role | Synthetic eligible consequence | Positive expectation |
|---|---|---|
| founder | New matching posted contract, room, poster and org | Accepted matching action plus observed new contract can complete POST_CONTRACT |
| quartermaster | New listing at matching stall with fills remaining | Accepted TRADE plus new listing can complete RESTOCK_STALL |
| custodian | Matching infrastructure condition rises 20 to 60 | Accepted REPAIR plus condition delta can complete REPAIR_INFRA |
| archivist | Matching scar reconstruction confidence rises .1 to .5 | Accepted RECONSTRUCT plus confidence delta can complete INSPECT_SCAR |
| speaker | BOARD acceptance with no qualified useful-communication consequence shape | Receipt is accepted, HERALD_DIGEST completion stays NOT_COMPUTABLE |
| surveyor | INSPECT reveals a new exit at the matching room | Accepted INSPECT plus new exit evidence can complete SURVEY_FRONTIER |

| Scenario | Expected observed behavior |
|---|---|
| accepted | One accepted receipt. Five supported role goals complete, speaker remains unknown |
| refused | One rejected receipt, no completion |
| masked | Client-style ok envelope with body ok=false is rejected, no completion |
| missing | Missing report remains one unknown, no acceptance/completion |
| mismatch | Argument mismatch cannot consume another proposal's receipt, one unknown |
| duplicate | Repeated cumulative result yields one accepted receipt and one duplicate, no second completion |
| restart | New journal session retains old unresolved proposal as unknown, does not reattribute late receipt |
| expiry | Receipt may be accepted while the expired goal is blocked, never completed |

Every case additionally checks stable goal identity across two real save/load boundaries and the public dashboard's private-sentinel exclusion. Bare accepted receipts without canonical consequence remain zero in `useful_outcomes` (and missing/mismatch/restart cases without settled canonical observations stay `NOT_COMPUTABLE`), while verified settled canonical deltas (`CONTRACT_POST`, `TRADE`, `REPAIR`, `RECONSTRUCT`) produce `status: "OBSERVED"` with exact `numerator`/`denominator`. Maintenance is explicitly excluded with unchanged operator policy, not silently counted as a seventh resident. The suite also suppresses the actual `AgendaManager.mark_progress` method to prove a completion regression causes failed evaluation cases, rather than returning hardcoded success.

## Measured local result

At 2026-11-30 12:00:36Z on the operator Mac, `PYTHONPATH=src python3 -m unittest discover -s tests -p test_agency_evaluation.py -q` returned **6 tests OK in 1.594 s**. The immediately following measured evaluator returned **48 cases passed, 0 failed**, elapsed **277.654 ms**, peak traced Python allocation **944,462 bytes**. Evaluated module digest: `e8654de7c10eb341788aa85aa38802e354da35c8e3d3007740aff80fb89741fc`.

A later acceptance checkpoint at 12:02:46Z reran the six tests: **6 OK in 1.650 s**, evaluator **48 passed / 0 failed**, with then-current module digest `c290f88523bab0ca9cd7189a93458a639201eb0f3091189d54db3e10f7cd83f8`. The shared implementation changed between checkpoints, so the differing digest is expected and must not be hidden. Neither checkpoint claims the final integrated revision is installed.

A final integrated source checkpoint at 12:11:06Z used commit `b047d7074426f4fa2452b119c6af4e6b7020efe7`: **48 passed / 0 failed**, module digest `a0242f14581aa68057c2bb866cccd2f89ff00681bcc6332b38cce7a6aeb8c164`, measured **358.620 ms** and **949,986 peak traced Python bytes** on the Mac. The full official-client suite on these source bytes passed **650 tests in 70.226 s, one skip**. The no-client run passed **650 tests in 13.083 s, 139 explicit skips**. This verifies the integrated local candidate, not an installed fleet or a healthy-world experiment.

That digest covers the six evaluated module files, not the installed fleet package, dependencies, this evaluator's own semantics or a world pin. Record the checked git revision and script bytes when archiving a later result. Measurements include fixture directory creation, atomic JSON persistence and SQLite work. They are not inference latency, process RSS, GPU memory, Orin capacity, sustained throughput or a before/after improvement. Tracemalloc omits allocations outside traced Python memory.

Tests were written first. At 11:59:51Z, before the evaluator existed, the six-test run failed with one CLI assertion failure and five missing-file errors. The completed acceptance suite includes real behavior mutation detection, deterministic repetition, missing/restart/mismatch nonacceptance, speaker uncertainty, duplicate idempotence, CLI exit behavior and JSON/sentinel checks. No assertion-red claim is made for the five preimplementation import errors.

## Complementary-role integration

`PYTHONPATH=src:<official-client-0.2.0-source> python3 -m unittest discover -s tests -p test_civic_coordination.py -v` passed five tests at 12:16Z. The no-client profile passed two tests with three explicit SDK skips. These fixtures connect actual WorldMap discovery, independent agenda selection/persistence, final-guard lease contention, exact receipt reconciliation, observed repair delta and grounded communication deduplication. They also verify quiet stewardship does not fabricate a contract. They do not add live-world benefit evidence to the 48-case evaluator.

## Bounded physical resource observation, faulted runtime

One read-only SSH call sampled 2026-11-30 12:00:49Z and 12:00:51Z, separated by two seconds. It did not read env files, prompts, memories, journal payloads or command lines. This is the existing faulted runtime, **not the new agency implementation**. The preexisting handoff records frozen sequence 106984 and engine TOOBIG; this call did not independently query canonical progress or attribute a root cause.

| Aggregate | 12:00:49Z | 12:00:51Z | Permitted inference |
|---|---:|---:|---|
| MemTotal, kB | 7,661,320 | 7,661,320 | Physical host memory total in these samples |
| MemAvailable, kB | 2,269,688 | 2,256,732 | Availability during fault/restarts, not representative healthy workload |
| SwapTotal / SwapFree, kB | 16,777,212 / 15,898,364 | unchanged | Allocated swap exists, no swap-pressure cause established |
| pswpin / pswpout | 511,325 / 2,590,192 | unchanged | Zero sampled interval page-counter increase, not zero historical swapping |
| pgmajfault | 232,307 | unchanged | Zero sampled major-fault increase over two seconds |
| llama-server MemoryCurrent, bytes | 2,783,326,208 | unchanged | Shared service cgroup accounting, not model-only allocation |
| embed-server MemoryCurrent, bytes | 56,987,648 | unchanged | Service cgroup accounting |
| dashboard MemoryCurrent, bytes | 48,762,880 | unchanged | Service cgroup accounting |

Resident restart counters m01-m06 were 159/132/111/97/88/78 in the first sample and 159/132/111/98/88/78 in the second. Maintenance counter was 55 in both. m01/m02/maint were auto-restarting both times, m03 transitioned running to auto-restart, m04 auto-restart to running, m05/m06 remained running. This demonstrates process churn, not successful actions or source deployment. Missing MemoryCurrent for restarting units is unavailable, not zero.

Exact read-only measurement command:

```bash
ssh -o BatchMode=yes -o ConnectTimeout=8 orin \
 'for sample in 1 2; do date -u +%FT%TZ; grep -E "MemTotal:|MemAvailable:|SwapTotal:|SwapFree:" /proc/meminfo; grep -E "^(pswpin|pswpout|pgmajfault) " /proc/vmstat; systemctl --user show noema-player@m01 noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06 noema-maint-patrol noema-llama-server noema-embed-server noema-dashboard -p Id -p ActiveState -p SubState -p MemoryCurrent -p NRestarts; if [ "$sample" = 1 ]; then sleep 2; fi; done' < /dev/null
```

## What remains unqualified

- Full live effectiveness and current accepted goal-completion rates: **NOT_COMPUTABLE**, no deployment authorized and world recovery separately gated.
- Charter runtime activation: **BLOCKED by missing genesis evidence** in pinned hosted canonical observations. Local binding files and fixture genesis values do not repair this. See OPERATIONS.
- Strategy quality: all six real strategy functions are invoked, but deterministic need categories do not prove intelligent choices or institutional benefit.
- SUPPLY_PEER/HERALD_DIGEST useful outcomes, independent observation-to-benefit attribution, long-run welfare and causal before/after effects: **NOT_COMPUTABLE** with these fixtures.
- Optional real-client transport, model selection, private-memory recall quality, policy admission, long-running queueing, crash-at-every-write behavior and whole-fleet deployment acceptance remain separate suite/runbook responsibilities. This 48-case evaluator does not replace them.

## Hardened source checkpoint, November 30 at 12:25Z

OBSERVED source `480680b138ea28d03dcbd4aec07b6829c2fbdb25`, published in Orin#297:

- Physical Orin isolated-source suite: 658 tests in 96.701 s, OK, no skips. No package installation, migration or service changes.
- Mac official-client profile: 658 tests in 68.731 s, OK, one explicit skip. Repository REVIEW acceptance separately passed both profiles: 658 tests with one and 142 explicit skips.
- Six-role actual-module evaluation: 48 passed, zero failed. Module digest `1465d26f5ef09924389a5b4a440524d5804fb1a472f85c74717d486df92036c5`.
- Measured Mac evaluator run: 303.603 ms, 950,432 peak traced Python bytes. This is neither model throughput nor fleet RSS.
- The suite includes five complementary-role integration cases and three identity-consistency regressions. Known contradictory Player/world/genesis attribution stays unknown rather than creating local completion facts.

Historical 650/655-test checkpoints above remain intact. No live effectiveness comparison, activation qualification or independent adversarial approval is inferred from this receipt. Normal source review and separately authorized deployment remain gates.

## Pending-one-shot review repair, November 30 at 12:37Z

OBSERVED source `5909b196e53ea2c6fbb269322212035cbdef9ffb` addresses automated finding 4739168720 without restoring speculative facts. Eleven regression tests cover semantic pending suppression and progression, rejection release, retained unknown restart, scope contradictions, capacity and non-wandering WAIT. Physical isolated Orin: 669 tests OK, no skips, 97.504 s. Repository REVIEW acceptance: 669 official-client tests OK, one skip, 71.303 s; 669 no-client tests OK, 153 skips, 12.968 s. Actual-module evaluator remains 48 passed, zero failed, with new module digest `a9a051a784af2fd1037d6bfa59478046db5770f1ebbbe45ef547fa7debb068cf`. The earlier digest and timing above describe the earlier bytes, not this repair. No new live performance or usefulness claim is made.

## Unknown-transport review repair, November 30 at 12:50Z

OBSERVED source `3d8860f7a8b4a7026b4cacd2b0de185a6e2bd767` addresses automated finding 4739304232. An actual SDK-shaped unanswered RETRYABLE_TRANSPORT result reproduced the incorrect rejection by assertion RED at 12:43:23Z. Ten new regressions verify unknown/no-proof results, command-only classification, masked store/HTTP ambiguity, retained one-shot suppression after restart, delayed terminal acceptance and definitive rejection release. Unknown results cannot create facts/progress or consume processed receipt IDs.

- Physical Orin isolated-source suite: **679 tests in 97.207 s, OK, no skips**.
- Repository REVIEW: **679 official-client tests in 71.735 s, OK, one skip**, then **679 no-client tests in 15.776 s, OK, 154 explicit skips**.
- Evaluator: **48 passed, zero failed**, module digest `200a5871fd720eee22b3b2665913ebd96aa12dc145a44361116f3f530148c3c4`.

The evaluator's eight scenarios and 48 cases are unchanged. The ten ambiguity regressions belong to the full suite, not ten additional evaluator cases. No new inference/resource benchmark, live installation or healthy-world effectiveness claim is made. Earlier measured timings and digests remain historical.

## Receipt-bound goal review repair, November 30 at 13:05Z

OBSERVED source `b69f24f4eaa04e62d1eb3f089a5c7eac2b84fd3c` addresses finding 4739459150 after assertion RED against `bf3c403`. Six new regressions cover original-goal retention beyond runnable history, save/reload coalescing, delayed exact-once completion, ordinary terminal recency, unknown/refused/unsettled/restart/scope controls, real adapter persistence and full-session overflow without eviction of current receipt references.

- Physical isolated Orin: **685 tests in 98.450 s, OK, no skips**.
- Repository REVIEW: **685 official-client tests in 71.630 s, OK, one skip**, then **685 no-client tests in 15.784 s, OK, 156 explicit skips**.
- Actual-module evaluator: **48 passed, zero failed**, module digest `004902c3d22f5403467df32da3aa078bdb5583174eac16a5c1c47eab697733c3`.

The six retention tests are full-suite regressions, not new evaluator scenarios. No live package install, state migration, service restart, mutating world action or new inference/resource benchmark was performed. All earlier receipts remain historical.

## Offline replay over D-078 transitions (T-6, #399)

`scripts/benchmark_inference_backends.py --mode offline-replay` scores a policy against transition logs already on disk. It never contacts the world, the Gateway or a model server. The code is in `src/noema_orin/replay_eval.py`.

```bash
python3 scripts/benchmark_inference_backends.py --mode offline-replay \
  --minds-root ~/noema-players --policy repeat-previous --heldout-pct 20 --split-salt d078-heldout-v1
```

- **Split.** Whole sessions are split, by `sha256(salt:session)[:8] mod 100 < heldout_pct`. The salt and share are written into every report, so a later run can reproduce the same held-out set.
- **Held-out metrics** (`INFERRED`):
  - `json_schema_validity`: the policy's whole output must parse as one JSON value and validate against the proposal schema.
  - `agreement_with_accepted`: the proposed `(action, target_id)` equals the logged one. The denominator is only turns the world accepted, never refused or unknown ones.
- **Goal and speech rates, from the private logs** (`TELEMETRY`). These are not held-out replays: each member's own log is read as it stands, and the sums across the fleet go into `replay.metrics`.
  - `goal_proposal_validity`: T-7's `proposal_validity()`, summed over each `mind/goal_proposals.jsonl`. Only model answers count. Rejections are counted by rule. Abstains, empty replies and errors are reported apart as `no_answer`.
  - `speech_citation_survival`: T-8's `citation_survival()`, summed over each `mind/speech_drafts.jsonl`: drafted sentences kept out of sentences drafted, with drops counted by rule.
  - Each rate is `NOT_COMPUTABLE` while no resident has answered or drafted. That holds until `NOEMA_GOAL_PLANNER` or `NOEMA_GROUNDED_SPEECH` is on for a resident, which is an owner decision. Only counts leave the logs: no goal target, cited id or drafted text.
- **Per role, all logged turns** (`TELEMETRY`):
  - Outcome counts: accepted; refused (a verdict on the action); world-refused (stale head, outage and similar, not about the action); and unknown.
  - The model-decided share.
  - `compute_useful_outcomes` from each outcome journal. A per-closed-session count, and blocked and expired counts, are `NOT_COMPUTABLE` because the log and journal do not record them.
- **Hardware.** With `--hardware-samples` (a JSON list of `{t, mem_available_mib, watts}`), the report adds peak RAM used and INA3221 joules per useful outcome. The `--load` that was running is recorded as stated.
- **Rubric.** The §4.3 additions are scored in their own `v1_rubric` block, weighted agreement 0.4, schema validity 0.2, GoalProposal validity 0.2 and RAM headroom 0.2. GoalProposal validity is the fleet rate above. Headroom scores 0 at T-3's 768 MiB RED floor and 1 at its 1,536 MiB AMBER floor. The M3 rubric is unchanged, so the 2026-12-03 receipt stays comparable. Fitness, action counts and tokens are never dimensions.
- **Reports are aggregates only.** No observation, message, target, room or other Player's identity is copied into a report.
- **Model-free baselines.** `wait` and `repeat-previous` set the floor a model policy has to beat.
- **A candidate's GoalProposal validity** comes from `--mode goal-replay`, below. The private-log rate above counts only what a resident's own model answered.
- **Fleet data exists.** `NOEMA_TRANSITION_LOG=1` has been set for all six residents since 2026-11-27, through `~/.config/noema-orin/runtime-overrides.env` (observed 2026-12-08; see [the deploy receipt](../evidence/DEPLOY-MAIN-2026-12-08.md)). Rotation keeps up to 32 gzip segments per member, so a replay covers what is still on disk. An earlier version of this page said capture was off. That was wrong.

## Goal-boundary replay (T-9, #402; D-138)

`--mode goal-replay` scores a policy's GoalProposal validity on the goal boundaries the residents captured. It never contacts the world or the Gateway. The code is in `src/noema_orin/goal_replay.py`.

```bash
# the model-free floor
python3 scripts/benchmark_inference_backends.py --mode goal-replay --minds-root ~/noema-players
# a candidate, on a cand-* slot (R10); the residents' :8081 is refused
python3 scripts/benchmark_inference_backends.py --mode goal-replay --minds-root ~/noema-players \
  --goal-policy endpoint --goal-url http://127.0.0.1:<cand port>/v1 --goal-model <candidate>
```

- **Cases.** At every goal boundary, the GoalPlanner writes its input to `mind/goal_boundaries.jsonl` (0600, at most 1 MiB, keeping the newest half). It does this whether or not `NOEMA_GOAL_PLANNER` is on: with the flag off, it captures and never asks. A case holds the eligible facts with their text, the observation's IDs and budgets, the agenda, and the journal's pending one-shots for every ID a proposal could ground. `NOEMA_GOAL_BOUNDARY_LOG=0` turns capture off. Cases exist only from the deploy that carries D-138 onwards.
- **Faithful replay** (tested): `planner_prompt(case)` is the live system text, user text and `response_format`, byte for byte, and `validate_case(raw, case)` gives the live validator's verdict.
- **Split.** Only held-out sessions are scored, by the same `sha256(salt:session)` split as above, keyed by the transition log's session. Cases from another catalog version, or without a session, are skipped and counted.
- **A limit.** `--max-cases N` gives each member an equal share of N, evenly spaced over its log. The report names the limit, and every candidate run over the same logs answers the same cases (D-168).
- **Metric** (`INFERRED`). `goal_proposal_validity` is valid answers out of answers, with rejections counted by rule. A non-JSON reply, or a failed call, is `no_answer`, as `no_reply` and `error` are for the live planner. The report also gives the same per role, and the call latency p50 and p95. Each `missing_target` or `unknown_target` rejection is also counted by cause in `target_detail` (D-175): for example `no_target`, `room_goal_target_in_id`, `id_observed_not_cited`, `id_not_offered` or `id_no_goal_affordance` (D-177: observed, but none of the goal's verbs offered for it). `cases.scored_with_goal_targets` counts the scored cases that record offered targets; the rest were captured before D-177 and keep the old rule. The report names the `prompt_version` it ran.
- **Floor.** `first-untargeted` proposes the role's first goal that needs no target, citing the observation. Validity alone is cheap: a candidate has to beat this floor, and the grounded targets it proposes matter more than the rate.
- **Reports are aggregates only.** No fact text, ID, target or prompt is in a report. The cases are private cognition (R8): read them on the box, never into model context (OPERATIONS.md §4).

## World-clock measures (CW-2, #424; spec #422 R5)

`scripts/cycle_rate.py` reads the fleet's transition logs offline and reports, per wall-time window, the measures that judge the once-per-cycle WAIT rule (CW-1, #423). Every value is `TELEMETRY`.

```bash
~/noema-players/.venv/bin/python scripts/cycle_rate.py --minds-root ~/noema-players \
    --window 2026-12-07T19:00Z 2026-12-08T19:00Z --exclude <restart start> <restart end>
```

- **What is counted where.**
  - Counts come from turns inside the window.
  - Cycle starts and WAITs come from the whole log, because a cycle can start before the window, and a WAIT sent then still covers that cycle.
- **When a WAIT is confirmed.** The same session's next observation shows a later cycle, or the same cycle with a consequence beginning `You wait`. For a session's last turn, the client's accepted outcome confirms it.
- **The measures.**
  - **M1:** cycles committed, per 24 h, and the longest hold.
  - **M2:** WAIT coverage per closed cycle, with:
    - the holdouts;
    - who WAITed last, and how long after the cycle began;
    - cycles still uncommitted 300 s after every acting fleet Controller had WAITed. These are `NOT_COMPUTABLE`: the holdout is outside the fleet, or is a fleet member without a log.
  - **M3:** accepted, rejected and unknown RECHARGE and HARVEST.
  - **M4:** forced WAITs, and the share whose replaced verb was role work (a verb outside the planner's shared set).
  - **M5:** median energy at session end, per resident.
- **Members without logs are named,** not guessed. `maint` writes no transition log today, so its WAITs are invisible here.
- **First reading** (2026-12-08 at 18:55Z, window 2026-12-07T19:00Z to 2026-12-08T19:00Z):
  - 5 cycles committed (24665 to 24670).
  - Cycle 24665 was held for 130,288 s. m06 WAITed last, 130,221 s after it began.
  - The open cycle 24670 waits on m04.
  - All 6 accepted RECHARGEs and all 20 accepted HARVESTs in the window came after 16:30Z, once the clock moved.

## Goal-bound settled outcome accounting (T-14, #595; D-170; Spec #594)

This read-only evaluator checks how much canonical outcome evidence is bound to each accepted planner goal. It complements T-9 validity replay; it does not measure model quality or a causal effect. It only reads local copies of resident mind records and returns aggregates.

```bash
PYTHONPATH=src python3 scripts/evaluate-goal-outcomes.py \
  --minds-root /path/to/copied-minds \
  --roles m01=founder,m02=quartermaster,m03=custodian,m04=archivist,m05=speaker,m06=surveyor
```

- **Exact identity only.** The same-session path joins accepted `goal_proposals.jsonl` `step_id` to `outcome-journal.json` rows with `goal_bound=true` and exact `goal_id`, then matches the exact receipt ID to `canonical_receipts`. After restart, a completed retained `agenda.json` `receipt_steps` entry may establish `step_id` → `evidence.evidence_id` → canonical receipt. No match by goal kind, target, time or nearby sequence is permitted. Missing or evicted history remains unknown.
- **Settlement.** Only an accepted journal row joined to a canonical receipt counts as settled. A restart-retained evidence ID whose canonical receipt has been evicted is `unknown` and counted in `missing_canonical_receipts`; it is not called unsettled. Canonical `useful=true` requires a recognized kind. Refused, unknown, malformed, duplicate, mismatched, unsettled or right-censored records never count as useful.
- **Denominators.** `useful_rate` is goals with at least one useful settled receipt / goals with at least one settled receipt. `useful_coverage` is goals with a useful receipt / accepted proposals; proposals without any exact receipt remain right-censored in `no_settled_receipt` and `unmatched_goals`, not silently dropped. Zero-denominator rates are `NOT_COMPUTABLE`.
- **Input completeness and privacy.** `input_files_expected`, `input_files_present`, `missing_input_files` and `missing_mind_dirs` distinguish absent logs from valid empty logs. The evaluator refuses symlinked roots/mind paths and oversized inputs. It reports counts by validated role and goal kind only; no resident names, target IDs, rooms, prompts, facts or memories. The output is `INFERRED`, scope `OFFLINE_GOAL_OUTCOMES`, and `causal_effect.status=NOT_COMPUTABLE`. A linked receipt is evidence recorded under a goal identity, not evidence the proposal caused an outcome or outperformed deterministic refresh. Current planner activation and live usefulness remain owner-gated and NOT_COMPUTABLE.

## Skill-transfer protocol

The held-out procedure-transfer design is specified in [SKILL-TRANSFER-EVALUATION.md](SKILL-TRANSFER-EVALUATION.md). It is a proposed offline evaluation protocol, not an implemented skill system or measured result. It requires an isolated candidate that can retain a procedure from an independently verified successful episode; no persistent runtime contract is introduced here.
