# Persistent agency delivery and continuation

Status: source implemented and published in Orin#297 for normal independent review, not installed or activated. D-117, specification Orin#292, implementation tickets #293 through #296. Qualification checkpoints and independent review repairs are recorded below. Source `b69f24f` is requalified below. Published documentation head `abcebe67c35941989e0720f7d55185f653bb55d7` passed all 11 CI checks, workflow `46425829194`, verified at 13:12Z. Fresh external automated comment 7279509060 at 13:12:28Z reports no major issues on that head. This is not independent human approval. Normal review requests remain with Badri-Rajendran and prabu-openclaw. This receipt changes documentation only; any later published head must independently pass its checks before merge. No review bypass, merge or live change is authorized by these results.

## What this candidate actually delivers

| Requirement | Implementation and executable evidence | Verdict and boundary |
|---|---|---|
| No proposal becomes a completed fact | `outcome_memory.py`, adapter final-proposal journal, session-end reconciliation; `test_outcome_memory.py`, `test_adapter_outcomes.py`, `test_speculative_memory.py` | OBSERVED in fixtures. Exact action, target and argument identity; masked rejection, missing, delayed, duplicate and restart cases covered. No new client callback is invented. |
| Pending one-shots do not repeat before receipts arrive | Journal semantic suppression, welcome/founder/archivist eligibility, FOCUS menu and final WAIT guard; `test_pending_one_shots.py` | OBSERVED in 11 regressions, including rejection release, different targets/tracks, scope contradictions, full journal and restart. Retained unknowns are local scheduling blocks, not completed facts. Bounded retention eviction and old abandoned records lacking semantic metadata do not establish replay safety. |
| Goals need consequences, not activity | `agenda.py`; `test_agenda_outcomes.py` | OBSERVED for supported canonical deltas. Missing target, MOVE-only survey, unrelated governance and rejected work cannot complete goals. SUPPLY_PEER and HERALD_DIGEST benefit remain NOT_COMPUTABLE. |
| Durable objectives and compatible agendas | Stable goal IDs, bounded evidence, refresh preservation, original-goal receipt binding, persisted strategy; agenda and adapter tests | OBSERVED across fixture restarts. Existing unbound agendas remain eligible without genesis. Previously bound agendas require fresh matching evidence. Sequence expiry is not reinterpreted as a cycle count. |
| Identity-preserving Civic Steward preparation | Immutable six-role `charters.py`, `charter_migration.py`; charter, migration and failure tests | OBSERVED dry-run, atomic apply, interruption, guarded rollback and unchanged identity/history bytes. Internal `founder`, persona name/role, Player identity and role permissions are unchanged. Live activation BLOCKED. |
| Enduring six-role missions and bounded strategy | Canonical charter registry, deterministic `strategy.py`, opt-in steward playbook; strategy and adapter tests | OBSERVED need-gated priorities, legitimate bootstrap, quiet WAIT without inference/wandering and safe planner failure. Ambitions are local charters, not evidence of intelligence or consciousness. No new process or model loop. |
| Coordination without canonical authority | Atomic conditional WorldMap lease acquisition; `test_claim_atomicity.py`, adapter claim guards and `test_civic_coordination.py` | OBSERVED concurrent single-winner behavior, expiry, restart, release and scoped route reads. Observed world/genesis produce one shared claim namespace. The legacy namespace stays explicit when genesis is unavailable. Shared map roots still require world/profile separation; claims do not establish canonical reservations or solve starvation fairness. |
| Grounded social continuity | Remove proposed SUPPLY evidence, deduplicate actual receipt evidence, treat heard reports as neutral contact; relationship and journal tests | OBSERVED idempotency and retained contradictory evidence. Acceptance is not proof of trustworthiness, agreement fulfillment or useful communication. No intrusive human profiles. |
| Private native dashboard | `dashboard/agency.py`, existing loopback reader/UI; dashboard tests and JavaScript syntax check | OBSERVED redaction, bounded categories, unknown settlement counts and configured-not-active display. Accepted receipts are not reported as useful outcomes. Existing operator controls are not widened. |
| Bounded reflection and human stop | Existing role knob filter/ratchet/rollback unchanged; full RSI/world-stop suites and `test_agency_failures.py` | OBSERVED fixture boundaries including actual scoped SIGTERM handling. No new fitness rewards or self-modifying code. Stop does not undo an already submitted command. |
| Reproducible evaluation | `scripts/evaluate-agency.py`, `test_agency_evaluation.py`, EVALUATION.md | OBSERVED 48 actual-module fixture cases. These are not a coordinated live-world experiment, model benchmark or causal performance comparison. |

## Integrated verification receipt

All commands ran during this turn on the checked implementation bytes:

| Check | Result |
|---|---|
| Mac, pinned official-client source profile | `PYTHONPATH=src:<official-client-0.2.0-source> python3 -m unittest discover -s tests`: 650 tests, 70.226 s, OK, one explicit skip |
| Mac, no optional client | `PYTHONPATH=src python3 -m unittest discover -s tests`: 650 tests, 13.083 s, OK, 139 explicit skips |
| Physical Orin, existing official-client interpreter | Isolated `~/noema-orin-agency-candidate`, `PYTHONPATH=src ~/noema-players/.venv/bin/python -m unittest discover -s tests`: 650 tests, 95.685 s, OK, no skips |
| Six-role evaluation | 48 passed, zero failed; module digest `a0242f14581aa68057c2bb866cccd2f89ff00681bcc6332b38cce7a6aeb8c164` |
| Evaluator process sample on Mac | 358.620 ms, 949,986 peak traced Python bytes. Not model latency, RSS or Orin fleet overhead |
| Privacy and configuration | Charter/migration CLI, dashboard, sentinel, malformed input and journal replacement-failure tests included in the full suites |
| Syntax and state | `node --check` dashboard app, agent-machine check and docs-machine check passed |

The Orin qualification copied source to an isolated test directory only. It did not install a package, apply a charter, read private agent cognition, restart a service, invoke gameplay, alter an environment file or change world state. Live controllers still use their previously installed code. Read-only resource samples in EVALUATION.md describe the existing faulted runtime, not this candidate under healthy fleet load.

## Hardened source qualification, 12:25Z

Checked revision `480680b138ea28d03dcbd4aec07b6829c2fbdb25` includes the identity-consistency guard and explicit dashboard test connection cleanup. The earlier checkpoints remain historical.

- Mac official-client profile: **658 tests in 68.731 s, OK, one skip**.
- Repository acceptance: **658 official-client tests in 68.965 s, OK, one skip**, then **658 no-client tests in 14.276 s, OK, 142 explicit skips**. The machine advanced to REVIEW at 12:24:59Z.
- Isolated physical Orin source: **658 tests in 96.701 s, OK, zero skips**. No live installation, restart or migration.
- Actual-module evaluator: **48 passed, zero failed**, module digest `1465d26f5ef09924389a5b4a440524d5804fb1a472f85c74717d486df92036c5`. The measured Mac sample was 303.603 ms and 950,432 peak traced Python bytes, not inference or fleet RSS.
- Packet links, whitespace, dashboard JavaScript syntax and agent/docs checks passed. Existing optional-client fixture ResourceWarnings are not claimed eliminated globally.

Any subsequent documentation-only commit preserves these source and test bytes. Published-head CI remains a separate exact-head requirement and normal source review remains pending.

## Complementary-role integration checkpoint

At 12:16Z, five additional synthetic integration tests passed with official-client types. The no-client run passed two and explicitly skipped three SDK-dependent cases. Actual shared discovery by Perigee selects a persistent custodian repair goal, concurrent final guards allow one repair proposal, accepted repair needs an observed condition delta, Cantor's generated notice waits for exact accepted delivery, and quiet stewardship creates no generic contract. These are actual local module interactions, not independently verified live multi-party benefit.

## Coordinator review

The coordinator reviewed both repository standards and the behavior contract using the installed code-review workflow. Implementation workers owned disjoint code/docs/test tasks, not independent review verdicts. No claim of independent human or code-owner approval is made.

Integration findings repaired before the verification receipt:

1. Unconditional identity binding would disable unactivated legacy agendas on the current SDK. Binding is now conditional for explicitly activated or already-bound goals, with actual adapter regressions for both cases.
2. Advisory leases were atomic but consumers were not using their optional namespace. One observed-identity scope helper now connects acquisition, routing and agenda reads. Assertion RED demonstrated cross-genesis leakage before the fix.
3. Proposal generation still wrote notice/publication markers and SUPPLY relationship evidence. These now wait for matching accepted receipts; notice equality uses opaque hashes, not raw text in the journal.
4. Accepted/rejected journal rows must not count as pending unknown. Mixed-status dashboard tests protect the counter.
5. Missing canonical genesis must not be filled from configuration or a fixture. Activation is revoked on current identity mismatch, malformed configuration and missing evidence. A failed opted-in plan waits rather than falling back to inference or wandering.

6. Matching proposal bytes did not reject contradictory canonical Player/world labels before receipt-derived facts, and oversized snapshots dropped their identity scalars. Assertion-red tests reproduced both defects. One consistency guard now protects journal facts and legacy unbound agenda deltas, retaining observed identity through truncation. Missing fields still do not manufacture activation proof.
7. A dashboard test used SQLite's transaction context as if it closed the connection. Tracemalloc plus per-test garbage collection reproduced the leaked handle caught later by the memory-sync suite. Explicit closing preserves the transaction and removes the leak without suppressing ResourceWarning or weakening the check.

Release claims are deliberately narrower than the entire long-term program. External review, CI on the published exact head and live acceptance remain separate steps. A green source candidate does not authorize live changes.

## Automated-review repair and qualification, 12:37Z

OBSERVED: automated review finding 4739168720 correctly identified that removing speculative success markers without pending suppression left one-shots eligible until session-end reconciliation. The assertion RED was captured at 12:32:43Z before implementation. Source `5909b196e53ea2c6fbb269322212035cbdef9ffb` adds read-only semantic pending queries, preselection filters for greetings, governance, fossils and focus, and a final WAIT guard before loop breaking. Known rejections release work. Retained unresolved records stay blocked across sessions/restarts within the existing 64-record retention bound. This does not infer acceptance or mutate held tracks. Repeatable resource work stays eligible.

Eleven new tests cover progression to another target, governance-to-lore progression, unknown restart retention, known scope conflict, rejection release, full journal and final WAIT even after repeated WAITs. Exact source qualification:

- Physical Orin isolated-source full suite: 669 tests, 97.504 s, OK, no skips.
- Repository REVIEW acceptance: 669 Mac official-client tests, 71.303 s, OK, one explicit skip; 669 no-client tests, 12.968 s, OK, 153 explicit skips.
- Actual-module evaluator: 48 passed, zero failed, digest `a9a051a784af2fd1037d6bfa59478046db5770f1ebbbe45ef547fa7debb068cf`.

No live install, service restart, charter migration, credential or world change occurred. Normal independent review remains required. Older abandoned records without semantic metadata and bounded retention eviction cannot establish safe mutation replay. This is scheduling suppression, not full recovery of every historically ambiguous result.

## Ambiguous-transport review repair

OBSERVED: fresh review finding 4739304232 at `7545c6a` identified that a submitted one-shot with an unanswered transport result was incorrectly recorded as rejected and processed. At 12:43:23Z, an actual SDK-shaped RETRYABLE_TRANSPORT result (`ok=False`, `settled=None`, no observation or HTTP status) reproduced this by assertion: rejected count 1, processed ID count 1, pending suppression false.

The journal now requires definitive rejection evidence. Transport/protocol/store/settlement ambiguity and HTTP 5xx remain unknown even when generic SDK or masked-response normalization labels them ACTION_REJECTED. They do not write facts, advance goals, increment rejection counters or consume processed IDs. Retained unknowns preserve one-shot suppression through session rollover and restart. A later matching terminal reply in the same ordered report can resolve once. Explicit local invalid proposals and definitive world rejections still release eligibility. This does not replay any mutation or invent a settlement callback. The earlier rejection fixtures now carry explicit terminal/rejection metadata instead of relying on an unclassified false flag.

Exact source `3d8860f7a8b4a7026b4cacd2b0de185a6e2bd767` was requalified at 12:50Z:

- Ten new ambiguous-outcome tests pass, including actual SDK no-answer types and dependency-free controls. The worker also captured baseline assertion RED before qualification.
- Physical isolated Orin: 679 tests in 97.207 s, OK, no skips.
- Repository REVIEW acceptance: 679 Mac official-client tests in 71.735 s, OK, one explicit skip; 679 no-client tests in 15.776 s, OK, 154 explicit skips. Machine advanced to REVIEW at 12:50:02Z.
- Actual-module evaluator: 48 passed, zero failed, digest `200a5871fd720eee22b3b2665913ebd96aa12dc145a44361116f3f530148c3c4`.
- Ruff passed on the changed journal and regression files. Agent/docs checks and whitespace passed. No global lint-clean or live-effectiveness claim is made.

The physical test used only archived source in `~/noema-orin-agency-3d8860f` with the existing interpreter. No live package installation, service restart, migration, credential or world change occurred. Final published-head CI and normal independent review remain separate gates.

## Receipt-bound agenda review repair

OBSERVED: finding 4739459150 at `969134b` reproduced by assertion RED against `bf3c403`: custodian refreshes at sequences 1, 50 and 100 discarded a goal created at 50 before session-end reconciliation of its accepted repair and condition increase at 51. Keeping the tail of the terminal list also preferred older retained records over newer expirations.

The adapter now retains original goals only after successful final-proposal journaling. `receipt_steps` is bounded to the journal's 64-entry session capacity inside the existing private agenda store, separate from the five runnable slots. Refresh cannot erase these original receipt identities. Retention does not renew expiry, make archived goals runnable or bypass observation/binding checks. A matching accepted pre-expiry canonical consequence may complete its original goal exactly once, never the replacement. Save/reload coalesces current/history entries with the same ID. Ordinary terminal history uses sequence recency rather than list position. Older sessions may leave the explicitly bounded archive; this is not general recovery or mutation replay.

Root standards review: existing store and bounded API ownership are preserved, no client capability or authority is invented, and public payloads are unchanged. Root specification review: original-goal identity survives refresh and persistence while rejection, unknown settlement and scope constraints remain required. These coordinator checks do not replace independent human review.

Exact source `b69f24f4eaa04e62d1eb3f089a5c7eac2b84fd3c` was requalified at 13:05Z:

- Six new retention regressions pass, including real `OrinAdapter.decide` persistence and a full 64-entry journal whose 65th proposal cannot evict original goal references. Baseline assertion RED preceded implementation.
- Physical isolated Orin: **685 tests in 98.450 s, OK, no skips**.
- Repository REVIEW: **685 Mac official-client tests in 71.630 s, OK, one skip**; **685 no-client tests in 15.784 s, OK, 156 explicit skips**. Machine advanced to REVIEW at 13:05:37Z.
- Actual-module evaluator: **48 passed, zero failed**, digest `004902c3d22f5403467df32da3aa078bdb5583174eac16a5c1c47eab697733c3`.
- Ruff passed for the touched agenda module and new regression file. Existing unrelated lint warnings in adapter/RSI are not claimed fixed. Agent/docs and whitespace checks passed. Trail's lexical advisory matches were inspected and do not identify a prohibited alternative in this repair.

The physical run used archived source in `~/noema-orin-agency-b69f24f` and the existing interpreter only. No live install, service restart, migration, credential or gameplay action occurred. The new receipt history is not a live performance or usefulness result. Historical `bf3c403` has 11 green checks but cannot qualify these changed bytes. Final published-head CI and independent source review remain required.

## A1-A12 traceability

- A1, A2, A7, A12: `test_charters.py`, `test_charter_migration.py`, `test_agency_failures.py`.
- A3, A4, A5: `test_agenda_outcomes.py`, `test_outcome_memory.py`, `test_adapter_outcomes.py`, `test_receipt_retention.py`.
- A6: bounded retained state, explicit expiry/block reasons and quiet monitoring are covered. General dependency scheduling, starvation prevention and every repeatedly failing-world scenario are not claimed solved.
- A8, A11: existing policy, maint, RSI, world-stop and all-world-refused suites remain in the 685-test runs. No policy or RSI reward widening.
- A9, A10: `test_agency_dashboard.py`, `test_agency_evaluation.py`, charter CLI and failure-injection tests.

## Remaining program work and gates

1. **Independent source review:** obtain a review on the published source PR. Do not reuse the earlier engine-specific review-bypass instruction for this new agency program.
2. **Canonical identity integration:** the official-client 0.2.0 observation exposes Player/world but not genesis. Public readiness does expose world/genesis, but is not automatically a matching authenticated Player observation or an accepted new client integration. Resolve through the owning contract/client boundary without fabricating a field or trusting local configuration. Activation and active dashboard labels stay BLOCKED.
3. **Healthy world:** at 13:04Z public readiness still said ACTIVE/HEALTHY at sequence 106984, the same frozen sequence. Engine PR #1004 remained OPEN, REVIEW_REQUIRED, with no human review; its build/regression checks were green. Engine deployment/state repair remains separately gated.
4. **Actual institutional outcomes:** complete office succession, commitment fulfillment, meaningful diplomacy, multi-party need resolution and contract-benefit predicates only when existing authorized observations support them. Do not equate their receipt with their intended benefit. Source categories are not completed world work.
5. **Controlled longitudinal evaluation:** after recovery, identity integration and explicit live approval, collect comparable full closed sessions, role-specific useful outcomes, inference queue/token costs, memory grounding and sustained physical resource data. Low inference and quiet monitoring may be correct. Until then live improvement is NOT_COMPUTABLE.
6. **Remaining architecture work:** broader map/profile isolation, claim fairness/dependencies, durable relationship decay and full multi-role coordination should be separate behavior-first slices, not hidden behind this foundation's pass count. New world contracts remain outside this repository.

Recommended operator decision is source review now, not live activation. Deployment, charter approval, canary migration, widening and any engine action retain the separate gates in OPERATIONS.md. Historical private markers and persona versions are preserved, not silently cleansed. Continue from this file and docs/handoff/NEXT.md, not chat history.
