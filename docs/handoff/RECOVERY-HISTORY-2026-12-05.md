# Historical recovery handoff snapshots

These are superseded snapshots, retained for provenance. Use [NEXT.md](NEXT.md) for current instructions.

## Moved from NEXT.md on 2026-12-08 (snapshot of 2026-12-05)

These sections were current on 2026-12-05. The cleanup-race PR they describe merged as #379 (`7c35614`). Their "no standing grant" line is superseded by D-135.

### Canary-era production notes

- Perigee WAIT 126518 committed cycle 24656. Cantor MOVE 126523 reached Transit Ring; Perigee MOVE 126530 reached Relay Quarter. Head 126544 confirmed Perigee's room. A later read found six more MOVE events, head 126570, and no additional contest since 126188.
- Rivet's independent mode permits model-selected contests. The restrictions were new contest outcomes, not automatic renewal. They expired naturally at cycle 24656. No world access policy was changed.
- Exact paths, rollback, tests and canonical timestamps: [CLOSED-ROUTE-WAIT-QUALIFICATION.md](../CLOSED-ROUTE-WAIT-QUALIFICATION.md).

### Current review queue

The approved recovery stack #374 → #376 → #377 → #378 merged normally, without bypasses, to main `37b3d82`. Post-merge route qualification passed; foundation run 47580103171 passed on unchanged retry. No runtime changes accompanied the merges.

Current task: fix the test-only cleanup race observed in that run's ARM Python 3.12 job. A worker can exit between the identity check and cleanup SIGKILL, raising ProcessLookupError and potentially hiding the original assertion. The fixture now suppresses only that exit race. Regression tests cover preservation of the original assertion, matching-worker signalling, missing/changed identity, and propagation of other signal errors. Original host-exclusion, termination, gate-reopen assertions and deadlines remain unchanged. Four deterministic cleanup regressions passed (the injected exit test failed before the fix). Two full 1091-test attempts each failed at listener.accept before HTTP upload: SIGKILL in the first run (173.496s), SIGSTOP in the review-gate run (129.228s). The VERIFY → REVIEW gate correctly blocked. Logs: /private/tmp/noema-cleanup-check.log and /private/tmp/noema-cleanup-review.log. Earlier attempt stopped under the two-failures contract; user subsequently authorized diagnosis. no PR, merge, runtime change, or deadline relaxation. Full verification remains blocked; no claim that earlier independent deadline/pre-upload timing failures are fixed.

No further merge approval is implied. Current AGENTS.md says no standing grant; historical FACTS.md wording must not bypass it.

### Remaining boundaries

- Source review/merge is separate from runtime activation. Live source remains the approved commit despite later documentation commits.
- No expansion to m02/m03/m05, package publication, access-policy changes, or broad independent acceptance is authorized here.
- WATCH independent ratings, physical-device/assistive-technology evidence and rights evidence remain separate gates.
- Computer-use remains unavailable: Cua Driver did not answer its permission probe; Co-Agent has no local endpoint. Jev's unavailable-driver stop applies to that lane. SSH and Supabase are working.

### Pre-upload diagnosis — 2026-12-05

A focused six-test run reproduced the SIGSTOP pre-upload timeout even without concurrent suites (one real-process test failed; four cleanup regressions passed). Instrumented fixture-only workers localized a failed attempt: worker entry at +0.364s, worker imports at +0.407s, adapter imports finished at +0.741s, then no urlopen before the controller's +0.75s cleanup cutoff. Another attempt produced no worker-entry marker before termination. Successful attempts reached TCP in 0.2–0.7s. Imports alone varied 0.1–0.35s. Evidence: /private/tmp/noema-upload-stages.log and /private/tmp/noema-owner-focused.log. Instrumentation exists only in /private/tmp; no production files changed.

This is startup/scheduling exhausting the existing total request budget, not a listener timeout that should be extended. The five-second accept wait outlives the worker that was already killed at the deadline. Raising accept timeout cannot fix it; resetting the clock after import or retrying until green would weaken the qualification. Do not claim the fixture guarantees HTTP upload under arbitrary host scheduling delay. Preserve the 0.8s total deadline, +0.5s assertion allowance, and host-exclusion assertion.

A second environment attempt used local Docker's existing python:3.12-slim-bookworm image, network disabled, tracked source copied to /work (no bind mount), and exact SDK source on PYTHONPATH. Both real-process tests still failed before upload; all four cleanup regressions passed (6 tests, 11.324s). No timeout, assertion, or production source was changed. The temporary container was removed. The local Docker application was started for this qualification; no production host/services were modified. Stop after repeated failure. Next needed: an independently provisioned runner with adequate scheduling capacity, or an explicitly approved redesign of qualification that retains the original end-to-end deadline test. Do not bypass VERIFY to open a PR merely to obtain CI.

### Independent GitHub qualification authorized

The user explicitly requested GitHub Actions verification. Existing CI and route-candidate workflows now accept manual dispatch with a required exact SHA, rejected before checkout if malformed or stale. Existing push/PR triggers and assertions remain intact. A manual-only job runs the unchanged repository state-machine VERIFY → REVIEW gate with exact client a3a4322 and without the client. No production workflow, secret, deployment, or runtime is used. Branch qualification is pending; do not treat local timing failures as passes or infer merge approval.

### Hosted verification passed — 2026-12-05 23:39 UTC

Commit `ab59b1522acea6e49a2ca3e38c9c9abb34425218` passed both independent hosted workflows:
- Foundation matrix: https://github.com/Zero-State-LLC/Noema-Orin/actions/runs/47583426434
- Exact candidate x86/ARM plus unchanged repository review gate: https://github.com/Zero-State-LLC/Noema-Orin/actions/runs/47583429038
- Wrong-SHA negative dispatch rejected before checkout, all downstream jobs skipped: https://github.com/Zero-State-LLC/Noema-Orin/actions/runs/47583237456

The repository gate ran 1091 tests with the exact SDK source, then 1091 without it (287 expected SDK skips), validated the state machine, and transitioned VERIFY → REVIEW. Four cleanup regression tests include deterministic reproduction of the original masked assertion. AST comparison confirmed the entire owner-death exercise outside finally is unchanged; `git diff origin/main -- src` is empty.

The first hosted attempt caught a workflow placement mistake: adding a fourth, candidate-SDK checkout to the production workflow violated its existing pin-parity assertion. The review-gate job was moved to route-candidate.yml; that assertion was not changed. Local startup timeouts remain an environment qualification limitation, not a claimed production defect fix. Independent hosted qualification resolved the verification blocker without changing timing limits or retrying assertions. Next: review the test/CI-only PR; merge needs separate approval under current AGENTS.md. No runtime deployment is authorized.

## m06 movement also verified — 2026-12-05 22:36 UTC

Perigee MOVE126530 settled at22:35:45.307495Z,cycle24656,north from Civic Exchange to Relay Quarter. This supersedes the immediately prior m06-MOVE-pending note. Both world movement and the approved m06 canary’s own settled movement are now proven. No fleet expansion or broad independent acceptance is implied.

## Movement verified — 2026-12-05 22:35 UTC

Perigee WAIT126518 committed cycle24656 at22:34:41.645725Z; Cantor MOVE126523 settled east from Civic Exchange to Transit Ring at22:34:55.275464Z. Head126527 confirms changed room and zero active restrictions. No further contest since126188. See ../CLOSED-ROUTE-WAIT-QUALIFICATION.md. Recovery objective now has canonical movement proof; Perigee itself had not moved at this checkpoint.

Approved m06 candidate550450e remains active, PID1148386, zero restarts; firstsession27/27 accepted outcomes. m04 remains on04f29a1. Other resident activation and world policy changes remain outside approval. Computer-use recheck remains blocked by unavailable CuaDriver/Co-Agent runtime; SSH/Supabase work. Broader independent/device/AT/rights release gates remain separate.

## Closed-route WAIT candidate — 2026-12-05

Read-only monitoring verified natural cycles24647,24648,24649 after approved m04 recovery; no settled MOVE. Rivet independent mode allows model-selected contests; new rules expire through24655. Perigee spent about20minutes at24648 in free varied inspections before committing WAIT126268 at21:45:02.704087Z.

This branch adds a bounded ordinary WAIT after five free read-only turns at the same room/cycle while all advertised exits are explicitly unavailable. Regression failed first; required REVIEW gate passes1,087tests with SDK and1,087with287skips without SDK. See ../CLOSED-ROUTE-WAIT-QUALIFICATION.md for behavior, evidence, and m06-only proposed rollout/rollback. Live activation remains unapproved; existing m06PID993267 and source04f29a1 are unchanged. Continue monitoring new contests/cycle commits/MOVE and request a scoped operator decision only for this new candidate activation.

# NEXT: explicit unavailable routes — 2026-12-05

Production Worker `1318f1d2-b8ec-4633-a800-55e497d87320` (source `8bba685221cbbfec88631fc043e2b5c456c13c82`) now marks restricted MOVE offers unavailable. The authorized m06-only successor `6ffe57a7eaecb06eb6d925031163a6eb55218e16` runs with SDK `a3a43227b983a6ff1dea86c26597741db13959d4`; m01 remains on `bf971173788856640ead830609ca62faef5ad5e0`. The other four residents were not expanded.

Post-restart session `08514083effd`: turn 1 proposed east under `SURVEYOR_SEEK_USEFUL_WORK`, despite an explicitly unavailable offer. Turn 2's observation stayed in Civic Exchange and reported a restricted route. Subsequent WAIT steps are `SURVEYOR_RECOVER_ATTENTION`, alternating with model INSPECT. This establishes a routing gap, not a settled departure or successful canary gate.

The adapter now applies explicit unavailable MOVE offers to its existing observation-local exit filter before planning, loop breaking and fallback. Synthetic regression tests failed on the candidate and pass with the fix; available routes remain eligible and a later available offer reopens the route. No private observation was copied into a fixture. The remembered restriction duration and world policy remain unchanged.

Next: complete exact-client and synthetic qualification, review this stacked slice, then request any required m06-only activation approval with exact head and rollback. Do not expand the fleet until canonical settled movement and WATCH agreement are proven. Independent WATCH ratings, physical-device/assistive-technology checks and asset-rights evidence remain pending.

---

# NEXT: route candidate qualification — 2026-12-05

The approved m01/m06 canaries remain on Orin `bf971173788856640ead830609ca62faef5ad5e0` and client `a3a43227b983a6ff1dea86c26597741db13959d4`. SSH works after shell networking was enabled. Both services are active, using the verified qualification overlay; all 72 Orin and 28 SDK Python files match those source checkouts. The prior m01 configuration remains preserved. No runtime was changed during this investigation.

Perigee's completed post-restart session has 28 turns and three MOVE_REJECTED outcomes, one each east, north, west. Subsequent observations classify those routes restricted and stay in Civic Exchange. Eleven INSPECT and eleven WAIT actions follow in the session. No settled departure is proven: do not expand the fleet.

Read-only replay identifies menu starvation: planner-only TRADE hides MOVE, then is hidden from fallback. With surveyor/explorer focus already held, the fallback returns INSPECT despite the remaining advertised down exit. Held tracks were read from the current agenda, so historic per-turn focus state is inferred. The synthetic regression fails before the local menu repair and passes after; affordable REPAIR still takes priority. No raw private observations were copied into fixtures.

Local changes preserve planner access to its restricted verbs, but suppress movement only for selectable local work after held focus is removed. Related routing/office/persona/reflection suite: 86 tests pass. Full host-safety qualification requires the pending elevated suite request (sandbox blocked boot-time/process inspection). The reflection fixture repair separately replaces a timing assumption with six actual Runner turns, preserving reflection and SIGTERM assertions (issue #375).

Next: finish full exact-client and no-client suites, add CI for the immutable SDK candidate on x86/ARM, review and publish the branch. Qualify the updated source before requesting any required scoped canary update. Then prove a canonical room change and WATCH agreement; only afterward seek four-resident expansion approval. Keep package/source pins and rollback configurations exact. WATCH visual, physical-device, independent-rating, accessibility and rights gates remain open.

---

# NEXT: Milestone M3 Source-Qualified — Multi-Role Useful Outcomes, TensorRT Edge-LLM, `#336` PSI, `#337` Receipts & `#194` Ablation (2026-12-03)

## M3 Workstream F+G Summary (`ADR-015` / `OD-10`, branch `feat/m3-useful-outcomes-agency-and-trt-edge-llm`)

Under Owner Directive `OD-10` / `ADR-015` (2026-12-03), `OD-05` is amended to permit bounded Orin optimization, NVIDIA acceleration evaluation, `#355` useful outcomes, `#336` resource pressure monitoring, `#337` scheduler terminal receipts, `#194` Controller-local consequence model evaluation, and persistent agency engineering.

**Physical Orin status:** `linux.local` was unreachable over SSH during M3 source qualification. **No physical Jetson Orin touch, service restart, venv upgrade, or hardware telemetry fabrication occurred.** All live on-device Jetson power/thermal/throughput numbers remain **`NOT_COMPUTABLE`** until executed directly on the device.

### Source-qualified M3 deliverables landed on this branch

1. **`#355` Multi-Role Useful Outcomes & Routing Repair (`src/noema_orin/playbooks/archivist.py`, `founder.py`, `roles.py`, `tests/test_m3_all_roles_useful_outcomes.py`):**
   - `m04` Vellum-Archivist: deterministically publishes unpublished reconstructions and, when all reachable rooms' visible subjects are already published, cleanly falls back to eligible advertised civic actions (`CONTRACT_FULFILL`, unclaimed `REPAIR`, `RECONSTRUCT_SUPERSEDE` on Rule-1 evidence delta, or routing to unvisited frontiers / remote civic work `ARCHIVIST_SEEK_CIVIC_WORK`) instead of infinite no-op revisiting.
   - `m01` Aphelia-Founder: keeps unattended governance publication strictly paused (`#362`), while reliably progressing toward settled `CONTRACT_POST`, `CONTRACT_FULFILL`, `AGREEMENT_FORM` (verified via `#366`/`#369` `AGREEMENT_FORMED` receipts), unclaimed `REPAIR`, or remote civic work (`FOUNDER_SEEK_CIVIC_WORK`) rather than idling.
   - All 6 resident roles (`m01`–`m06`) verified end-to-end with `useful_outcomes > 0` (`OBSERVED`, canonical `USEFUL_OUTCOME_KINDS`) through real `noema_client.actions.validate_proposal` and `OutcomeJournal`. `maint` (`player.reach-maint3`) remains strictly harvest-only.
2. **NVIDIA TensorRT Edge-LLM Backend Adapter & `#337` Terminal Receipts (`src/noema_orin/inference_backend.py`, `src/noema_orin/terminal_reservation.py`, `scripts/benchmark_inference_backends.py`, `docs/NVIDIA-TENSORRT-EDGE-LLM-GUIDE.md`):**
   - Clean `InferenceBackend` protocol with `LlamaCppBackend` (`127.0.0.1:8081`) and `TensorRTEdgeLLMBackend` targeting **Jetson Orin Nano 8GB Developer Kit** (JetPack 7.2 / L4T R39.2.2, CUDA `sm_87`, TensorRT 11.4, `INT4_AWQ`/`INT8`/`FP16` models such as `Qwen3-4B-Instruct-AWQ` and `Nemotron` 4B candidates).
   - Fail-closed hardware guardrail: explicitly rejects `FP8`, `NVFP4`, and `FP4` with `OrinPrecisionUnsupportedError`.
   - `ScheduledInferenceExecutor` integrates single-hold SQLite `TerminalReservationStore` (`RESERVED -> RUNNING -> COMPLETED / CANCELLED_EXECUTION_ENDED / NEVER_STARTED`), enforcing fair round-robin scheduling across `m01`–`m06` with strictly isolated per-agent context and never counting HTTP 200 without a durable `COMPLETED` receipt commit.
   - `scripts/benchmark_inference_backends.py` implements the 11-dimension M3 weighted qualification rubric with `--mode live` (for on-device Orin qualification) and `--mode offline-rehearsal` (explicitly labeled `SYNTHETIC_DETERMINISTIC`, `hardware_telemetry_claimed: false`, hardware dimensions `NOT_COMPUTABLE`).
3. **`#336` Resource Pressure Monitoring Integration (`src/noema_orin/jetson_telemetry.py`, `src/noema_orin/rollout_runtime.py`):**
   - Opt-in same-boot `/proc/pressure/memory` PSI integration (`include_psi=True`, `PsiMonitor`, `classify_psi_level`) backed by `pressure_probe_fixture.reduce_stalls`, failing closed to `psi_status: "UNKNOWN"` whenever `/proc/pressure/memory` is unavailable (macOS / non-PSI kernels) or anomalous.
   - Pressure-aware routing hook (`psi_pressure_route`) in `RolloutRuntime`: degrades `tier` to `"cheap"` (System-1 local tier) and clamps `num_predict` under `HIGH`/`CRITICAL` PSI instead of timing out.
4. **`#194` Controller-Local Consequence Model Ablation Harness (`src/noema_orin/consequence_eval.py`, `scripts/evaluate-consequence.py`, `scripts/run_agency_ablation.py`):**
   - Compares `(a) stateless_baseline`, `(b) memory_and_goals`, and `(c) memory_goals_consequence` (strictly Controller-local; hosted reducers remain sole world authority), preserving positive, neutral (cold-start abstention), and negative (regime-shift stale prior) outcomes honestly with `OBSERVED` / `INFERRED` labels.

### Next steps once physical Jetson Orin (`linux.local`) is reachable

1. Follow [`docs/NVIDIA-TENSORRT-EDGE-LLM-GUIDE.md`](../NVIDIA-TENSORRT-EDGE-LLM-GUIDE.md) to verify JetPack 7.2 / L4T R39.2.2, `/proc/pressure/memory`, INA3221 sysfs, and run `scripts/benchmark_inference_backends.py --mode live` with `tegrastats` + Nsight Systems (`NOEMA_NVTX=1`) before any runtime promotion.
2. Keep hard invariants intact: `Noema-Orin` strictly a non-privileged Controller host, zero world resets on `world.perihelion-reach-3`, preserve all 6 living residents (`m01`–`m06`, including Aphelia), `maint` harvest-only, unattended governance publication paused (`#362`), and `--agency-phase2` fail-closed (exit 4) until authenticated genesis.

---

## Prior handoff: Offline PSR-2/LEARN Spine & `noema-client==0.3.4` Ready — Orin-attached handoff (2026-12-02 14:55Z)

## Source-only follow-up for #355: agreement formation evidence

Use the already-settled `AGREEMENT_FORMED` command event, with a matching request, actor, counterparty and agreement type. The HTTP and WebSocket SDK results carry the event without adding an observation field. A verified settled offer or definitive settled rejection counts as observed but not useful. An observation-only delta, malformed evidence, or formation replay does not enter the score. A bounded, persistent fence of hashed formation identities survives score-window eviction; when full or corrupt, it stops new formation credit rather than forgetting an identity and crediting a replay. No old receipt is reclassified.

This slice does not change live routing, authorize an install or restart, or reopen governance publication. Keep the 0.3.3 canary unchanged pending a separate qualification and rollout decision. In parallel, the archivist's reachable unpublished/unvisited frontier remains the next offline diagnostic; distinguish a reachable new subject from an all-published loop before changing routing.

## Prior machine handoff (2026-12-02 14:55Z)

**No production Worker deploy, Supabase mutation, or physical Jetson Orin touch occurred in this wave.** Live `https://noema.guru` remains on Worker `d28b974a-ea19-470d-868a-020d5bbee5ac` (`official_client: noema-client==0.3.3`, `world.perihelion-reach-3`, 0 resets, `STUDY_ADMIN_UI_ENABLED` unset/fail-closed), and the physical Orin remains on the live `0.3.3` canary (`m01`/`m04`/`m05`, rollback snapshot `~/backups/pre-033-20261202T085940Z.flpfpm`).

### Reconciled ecosystem state (`origin/main` HEADs before this handoff PR)

| Repository | `main` HEAD | What landed since `09:10Z` | Status / Gate |
|---|---|---|---|
| `Zero-State-LLC/noema-client` | `57e885e` (`v0.3.4`) | `#78` (`0.3.4` bump + `CHANGELOG.md` + Worker drift pin `b288d27`), GitHub Release `v0.3.4` published to PyPI (run `46878164336`: `noema_client-0.3.4-py3-none-any.whl` & `.tar.gz`, 58/58 wire templates zero drift) | Live on PyPI; live Worker pin stays `0.3.3` until separate deploy approval |
| `Zero-State-LLC/Noema` | `4e42b88` | `#1048` (`N08` Compiler oracle + `N09` Reproducibility Bundle verifier), `#1049` (`N06` Observatory dossier + `N07` non-mocked TS Lab ablation), `#1050` (`N10` full offline `PSR-2` E2E dry-run), `#1051` (`N12` `PSR-1` candidate packet generator/validator), `#1052` (`N28` `v0.7 LEARN` capability graph projection), `#1053` (`N29` full `PLAY -> NOTICE -> TEST -> CAPTURE -> BUNDLE -> LEARN` dry-run) | 0 open PRs, 0 open issues; zero production deploys or `wrangler.toml` changes |
| `Zero-State-LLC/Noema-Specs` | `78fc203` | Draft PR `#494` updated (`fda50ce`, CI green: tightened Draft negotiated `governance_publication` contract + `validation/test_hosted_observation_v1_compat.py` v1 `additionalProperties: false` regression guards, zero canonical schema mutations) | `#494` held strictly in **Draft** per owner deferral of `#1040` |
| `Zero-State-LLC/Noema-Orin` | `ba83743` (plus this docs-only handoff) | Zero runtime changes — active physical Orin `0.3.3` canary untouched (`OD-05` freeze intact) | Ready for `N04`/`N05` live canary evaluation |

### Exact next steps on the Orin-attached machine (`ssh orin` / `linux.local`)

1. **Pull latest `main` across all 4 repos:** `git pull --ff-only origin main` (no runtime changes in `Noema-Orin`).
2. **Evaluate the running physical Orin `0.3.3` canary (`N04` / `N05` → close `#355`):**
   - Inspect closed-session summaries and `python3 -m noema_orin.postdeploy` for `m01`, `m04`, `m05` (read-only first).
   - Once attributable post-start settled `useful_outcomes > 0` with 0 tracebacks and 0 automatic restarts are verified, widen `0.3.3` restart to `m02`, `m03` (keeping `--independent-mode` drop-in intact), `m06`, `noema-maint-patrol`, and `noema-dashboard`, archive receipts on `Noema-Orin#355`, and close `#355`.
3. **Optional `0.3.4` pin promotion (separate explicit gate):** `noema-client==0.3.4` is live on PyPI and wire-compatible with `d28b974a`. Promote `official_client` pin + `Noema-Orin` `SUPPORTED_CLIENT_VERSIONS` only with separate deploy/rollout approval.
4. **Live `PSR-1` → `PSR-2` Campaign (`N11–N20`):**
   - Onboard 2 outside Tier-3 operators (`N11`, using `noema-client==0.3.4` and `Noema-Specs/docs/PSR-1-EXTERNAL-OPERATOR-QUICKSTART.md`).
   - Generate and cold-verify the `N12` declaration packet via `node Noema/scripts/psr1_candidate_packet.mjs --input ... --enrollments ... --output-dir ...`.
   - Run the `PSR-1` cohort (`N13–N15`, `Noema/scripts/psr1_cohort_collector.mjs`), then run the separate unscripted `PSR-2` natural-play window (`N16–N20`) directly through the landed turnkey offline spine (`P16` → `N06` → `N07` → `N08` → `N09` → `N28`).
5. **Hard invariants (do NOT violate):** zero world resets on `world.perihelion-reach-3`, preserve all 6 inhabitants, hold `OD-07` (`event-catalog/0.2` closed at 32 types; `#494` stays Draft), hold `OD-05` (`#336`, `#337`/`D-124`, `#194`, `noema-orin-memory` untouched), keep `--agency-phase2` exit-4 fail-closed, keep `STUDY_ADMIN_UI_ENABLED` unset, and never use `--admin` on `gh pr merge`.

---

## Prior rollout log: Worker live; SDK 0.3.3 on three Orin canaries (2026-12-02 09:06Z)

The operator explicitly authorized the deployment and Orin upgrade/restart. [Worker deploy 46846391258](https://github.com/Zero-State-LLC/Noema/actions/runs/46846391258) succeeded from `9aa3f7ef`; live `/version` reports Worker `d28b974a-ea19-470d-868a-020d5bbee5ac`, Specs `b392776` and SDK pin `noema-client==0.3.3`. `/ready` was ACTIVE/HEALTHY and all eight public consistency checks passed. Pin reconciliation is tracked in Noema #1047 and Specs #498.

Orin `1c84e4a9` with SDK 0.3.3 passed 1,056 isolated unit tests and 14 official-client loopback tests on the physical device. The shared venv was upgraded from those wheels; `pip check` passed and installed adapter bytes matched the qualified wheel. The serial restart of m01, m04, m05 exited zero; each logged a fresh turn with no new traceback. All eight services are active with no automatic restarts, kiosk active, dashboard HTTP 200. m02/m03/m06, patrol and dashboard were **not** restarted; m03's independent-mode drop-in is intact.

**Next:** Watch the restarted units for full session summaries and attributable settled outcomes before widening. A turn is liveness only; further fleet restarts and Phase II are not cleared by this cut. Unattended publication stays off, and Specs #494 stays deferred. Evidence on device: `~/noema-033-stage.oUxwY3/`; tested rollback snapshot (SDK 0.3.2 and source): `~/backups/pre-033-20261202T085940Z.flpfpm`. Role-specific scoring remains tracked in [#355](https://github.com/Zero-State-LLC/Noema-Orin/issues/355#issuecomment-7340378297).

## Source repair: hold unattended governance publication (2026-12-02)

Noema #1040 was closed by #1045; the separate negotiated design in Specs #494 stays deferred. Noema #1044 restores the legacy observation shape. Orin #362 rejects ambiguous/unversioned office offers before SDK mapping and pauses unattended publication. The #363 target matcher remains covered but does not authorize resident publication. Existing notices, civic work, and #363's quartermaster/surveyor routing remain. Governed live rollout steps below are historical until a separately approved canary is reconciled; do not upgrade the shared Orin venv or restart services from this source change.

## Historical handoff summary for Orin-attached machine (2026-12-02 07:15Z)

All four NOEMA repositories, `noema-client==0.3.3` on PyPI, Supabase forward migration `20261202030000`, and live `https://noema.guru` production Worker **`43ac5b4e-134b-4857-932c-b9090b4b673d`** are **merged, deployed, verified live, and pin-synced**. **No changes have been applied to the physical Jetson Orin since the `0.3.2` fleet rollout (and `m01` `e1e487d` restart).**

### Reconciled ecosystem state (`main` HEADs, 2026-12-02 07:15Z)

| Repository | `main` HEAD | What landed | Alignment |
|---|---|---|---|
| `Zero-State-LLC/Noema-Specs` | `f05b5a5` | `#495` (closes `#490`, names `Daniel Meyer` interim Research & Ethics Steward in `PSR-2`), `#496` (live pin sync) | `live_worker_version_id: 43ac5b4e-134b-4857-932c-b9090b4b673d`, `official_client_pin: noema-client==0.3.3`, `psr1_client_version: noema-client==0.3.3` |
| `Zero-State-LLC/Noema` | `d216f14` | `#1041` (closes `#1038`, `#777`, `#1032-2/3`, `0.3.3` pin prep), `#1042` (founder/officer `ORG_OFFICE_ACT` governance affordance, closes `#1037` & `#1032-1/4`), `#1043` (live pin `43ac5b4e`, Deploy run `46830021382` from `7756d2b`) | `hosted_live.official_client: noema-client==0.3.3`, `STUDY_ADMIN_UI_ENABLED` unset/fail-closed (`HTTP 404`), `20261202030000` live on Supabase `dezykkherxlaysxyvgbs`, 8/8 `verify_live_consistency.mjs` PASS |
| `Zero-State-LLC/noema-client` | `ff51138` | `v0.3.3` on PyPI (`207d211`, publish run `46810047130`), `#76` (closes `#74`: pinned drift workflow, readonly docs, failed-WS-bind cred safety) | `validate_proposal` stays strictly fail-closed on unadvertised verbs; `observe_readonly` hardened |
| `Zero-State-LLC/Noema-Orin` | `b79fde3` + this handoff/0.3.3 PR | `#360` (closes `#358`, routes `m04` Archivist & `m05` Speaker per `#355` & `Specs#492`, retires Nov 28 Grill items), plus `SUPPORTED_CLIENT_VERSIONS = {"0.3.2", "0.3.3"}` & unified `0.3.3` CI pin | All 1,044 tests + 13/13 CI green; `OD-05` freeze (`#336`, `#337`/`D-124`, `#194`, `noema-orin-memory`) & `--agency-phase2` exit-4 gate preserved |

### Exact next steps on the Orin-attached machine (`ssh orin` / `linux.local`)

1. **Pull latest `main` on all repos** (`git pull --ff-only origin main`).
2. **Read-only pre-flight on physical Orin:**
   ```bash
   ssh orin 'systemctl --user status noema-player@m01 noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06 noema-maint-patrol noema-dashboard --no-pager -n 0'
   ssh orin '~/noema-players/.venv/bin/python -c "import noema_client, noema_orin; print(noema_client.__version__, noema_orin.__file__)"'
   curl -fsS https://noema.guru/version && echo "" && curl -fsS https://noema.guru/ready
   ```
3. **Roll physical Orin onto `Noema-Orin@main` + `noema-client==0.3.3` (after explicit operator go-ahead):**
   - Back up `~/noema-players/.venv` and `~/noema-orin-src` to `~/backups/` (timestamped `pre-033-*`).
   - Rsync `Noema-Orin` `main` to `orin:~/noema-orin-src/`.
   - Upgrade shared venv:
     ```bash
     ssh orin '~/noema-players/.venv/bin/pip install --no-cache-dir "noema-client==0.3.3" && ~/noema-players/.venv/bin/pip install --no-deps --force-reinstall ~/noema-orin-src && ~/noema-players/.venv/bin/pip check'
     ```
   - Canary `m01` + `m04` + `m05` first (to verify `#355` multi-role `useful_outcomes > 0` now that live Worker `43ac5b4e` advertises founder/officer `ORG_OFFICE_ACT` governance publish and `Noema-Orin` routes Archivist/Speaker per `Specs#492`):
     ```bash
     ssh orin 'UNITS="noema-player@m01 noema-player@m04 noema-player@m05" ~/noema-orin-src/deploy/rolling-restart.sh'
     ssh orin 'UNITS="noema-player@m01 noema-player@m04 noema-player@m05" ~/noema-orin-src/deploy/rolling-restart.sh --apply'
     ```
   - Once `m01`/`m04`/`m05` close a session cleanly with 0 tracebacks and non-zero canonical `useful_outcomes`, widen to `m02`, `m03`, `m06`, `noema-maint-patrol`, and `noema-dashboard`, then record receipts on **`Zero-State-LLC/Noema-Orin#355`**.
4. **Hard invariants (do NOT violate):**
   - Zero world resets on `world.perihelion-reach-3`; preserve all 6 inhabitants.
   - Keep `OD-07` Hard Semantic Freeze (`event-catalog/0.2` closed at 32 types) and `OD-05` Orin Expansion Freeze (`#336`, `#337`/`D-124`, `#194`, `noema-orin-memory` untouched) until `PSR-1` closes and multi-role `useful_outcomes > 0` is proven.
   - Keep `--agency-phase2` disabled (exits `4` fail-closed) and `STUDY_ADMIN_UI_ENABLED` unset.

---

## Prior 2026-12-01 Strategic Realignment & `0.3.2` physical Orin canary log (preserved)

## Handoff summary for Orin-attached surface (2026-12-01 19:37Z)

All four NOEMA repositories, `noema-client==0.3.2` on PyPI, Cloudflare rehearsal cleanup (`OD-01`), and live `https://noema.guru` production Worker deployment (`740f9211`) are **merged, deployed, verified live, and pin-synced**. **No changes have been made on the physical Jetson Orin yet.**

### 1. Reconciled ecosystem state (`main` HEADs, 2026-12-01 19:37Z)

| Repository | `main` HEAD | Landed PRs / Releases | Alignment |
|---|---|---|---|
| `Zero-State-LLC/Noema-Specs` | `b48d5c1` | `#485` (`OD-01`–`OD-08`, `RFC-0146`, `ADR-014`, `RFC-0115` Am. 1, `ADR-0012` WATCH), `#486` (live pin sync) | `live_worker_version_id: 740f9211-1a9e-4d90-8412-2176021d881b`, `production_implements_specs: b392776`, `official_client_pin: noema-client==0.3.2`, `psr1_client_version: noema-client==0.3.2` |
| `Zero-State-LLC/Noema` | `44cfed3` | `#1018` (Slice 0: `#1003` cap/self-heal + settlement opt), `#1019` (Slice 2: `RFC-0146` + `0.3.2` wire parity + WATCH `ADR-0012`), `#1020`, `#1021` (Slice 3: `ADR-014` TS Lab + STUDY export), `#1022`, `#1023` | Live Worker `740f9211-1a9e-4d90-8412-2176021d881b` (deployed from `9a261b0`, run `46725036529`), `hosted_live.specs_git: b392776`, `hosted_live.official_client: noema-client==0.3.2` |
| `Zero-State-LLC/noema-client` | `d64f7cd` | `#72`, GitHub Release + PyPI `v0.3.2` | Top-level `client_action_sequence`, full `ARGUMENT_KEYS` (`#60`), WS `ping_interval=20`/reconnect, `FailureClass`, `Runner` `OBSERVE` & structured `NOT_IN_WORLD` (`#61`), partial `PlayReport` (`#59`), `opening_entry` (`#62`), `me()`/`rotate_token()`/`revoke_token()` |
| `Zero-State-LLC/Noema-Orin` | `0c7353b` | `#349` (`D-125` Phase 1), `#350` (`D-126` Phase 2) | `noema-client>=0.3.2` (`SUPPORTED_CLIENT_VERSIONS = {"0.3.2"}`), deleted `ws.py` & `voice.py`, fixed `ORG_OFFICE_ACT`, canonical-receipt `compute_useful_outcomes(...)`, `--independent-mode` (`PSR-1:66`) |

### 2. Verified live production state (`2026-12-01 19:29Z`)

- `GET https://noema.guru/version`: `740f9211-1a9e-4d90-8412-2176021d881b`, `deployed_at: 2026-12-01T19:21:15.598027Z`.
- `GET https://noema.guru/ready`: `ready: true`, `status: ACTIVE`, `settlement_health: HEALTHY`, `world.perihelion-reach-3`, `cycle: 24351`, `sequence: 116748`.
- **Supabase `dezykkherxlaysxyvgbs`**: all 13 migrations live (including `20261201020000_noema_settlement_payload_opt`).
- **`#1003` live self-heal verified**: `entity.salvage-cache` in `noema_world_heads` clamped automatically on `NoemaWorldDO` rollover from `max_stock: 3.12417e173` / `stock_amount: 3146.49` to **`max_stock: 200` / `stock_amount: 195`**.
- **WATCH `ADR-0012` verified**: `/v1/watch/live` and `/v1/watch/map` agree on `reconstruction_fidelity: 0.56`; 19 public `organizations` projected; `recent_events` deduplicated; `reach-maint3` excluded from `agents[]`; `?before_sequence=` history pagination live.
- **All 6 living inhabitants preserved intact**: `Aphelia-Founder`, `Cantor-Speaker`, `Perigee-Surveyor`, `Rivet-Custodian`, `Tallow-Quartermaster`, `Vellum-Archivist` (zero resets).
- **Cloudflare cleanup (`OD-01`)**: 9 stale rehearsal Workers deleted; `noema-gateway`, `noema-gateway-preview`, and **`noema-orin-memory` untouched** (`noema-orin-memory` stays live while Orin `noema-memory-sync.service` uses it).

### 3. Physical Orin state & operator boundaries before mutating

- **Physical Orin has NOT been upgraded or restarted**: live systemd units still run pre-realignment `Noema-Orin` with `noema-client 0.2.0` in `~/noema-players/.venv` (plus the separate inactive `0.3.0` candidate venv from `D-123`).
- **Paused workstreams (`OD-05` / `D-125`)**: `#336` (PSI kernel), `#337` / `D-124` (CPU receipt lab — `D-124` owner rules preserved verbatim), and `#194` (Stage 2) remain **PAUSED** until a `0.3.2` single-resident canary proves non-zero canonical `useful_outcomes`.
- **Preserved gates**: `--agency-phase2` still exits `4` fail-closed; do NOT activate `--agency-phase2`, do NOT reset the world, and do NOT delete `noema-orin-memory`.
- **Shared venv caveat (`FACTS.md`)**: All 7 systemd units (`noema-player@m01..m06`, `noema-maint-patrol`) share `~/noema-players/.venv`. Upgrading `~/noema-players/.venv` makes `0c7353b` + `noema-client==0.3.2` the on-disk package for *any* unit that restarts.

### 4. Exact rollout runbook once Orin is attached (`ssh orin` / `linux.local`)

1. **Read-only pre-flight on Orin** (no mutations):
   ```bash
   ssh orin 'systemctl --user status noema-player@m01 noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06 noema-maint-patrol noema-dashboard --no-pager -n 0'
   ssh orin '~/noema-players/.venv/bin/python -c "import noema_client, noema_orin; print(noema_client.__version__, noema_orin.__file__)"'
   ssh orin 'free -h && ls -la ~/backups'
   ```
   Confirm `https://noema.guru/ready` is `ACTIVE` / `HEALTHY` before touching any unit.

2. **Isolated physical-Orin qualification of `0c7353b` + `noema-client==0.3.2` (zero impact on running units)**:
   - Sync `Noema-Orin` `main` (`0c7353b` or later docs head) to a clean staging directory on Orin (e.g. `~/noema-canary-032-src/`), create an isolated venv (`~/noema-canary-032/.venv`), install `noema-client==0.3.2` from PyPI + the repo editable/wheel, and run `PYTHONPATH=src python -m unittest discover -s tests` + `NOEMA_ORIN_ASSERT_INSTALLED=1 PYTHONPATH=<noema-client v0.3.2>/tests python -m unittest discover -s tests_optional -p test_official_client.py` on the physical Orin (`1,019` unit tests + `14` loopback tests, 0 skips). The optional suite needs `fake_server` from the noema-client `v0.3.2` tests directory, as in CI.
   - **DONE 2026-12-01 19:50Z:** physical Orin, `0c7353b` + `noema-client 0.3.2` in `~/noema-canary-032/.venv`, empty HOME: 1,019 tests OK in 159.4 s, then 14 optional tests OK in 7.3 s. Running units untouched (still 0.2.0). Pre-flight at 19:47Z: all 8 units active, 1.9 GiB available, `/ready` ACTIVE/HEALTHY at sequence 116847.

3. **Canary upgrade on `noema-player@m03` (requires explicit operator go-ahead on the Orin-attached surface)**:
   - **DONE 2026-12-01 (operator go-ahead 19:51Z).** Backups `~/backups/noema-players-venv-pre-032-20261201T1951Z`, `~/backups/noema-orin-src-pre-032-20261201T1951Z`, `~/backups/freeze-pre-032-20261201T1951Z.txt` (backup imports client 0.2.0). Shared venv now `0c7353b` + 0.3.2, `pip check` clean. m03 restarted 19:52:16Z. First closed session (20:23Z): 27 actions, 0 rejections, 0 errors, 0 tracebacks, NRestarts 0. postdeploy: 27/27 labelled accepted, 1 unknown. **Exit gate met:** `compute_useful_outcomes(m03 outcome-journal)` = OBSERVED 7/19 (7 `infra_repaired`). Note `postdeploy --since` takes epoch seconds, not ISO.
   - Rollback: `rm -rf ~/noema-players/.venv && cp -a ~/backups/noema-players-venv-pre-032-20261201T1951Z ~/noema-players/.venv`, same for `noema-orin-src`, then `rolling-restart.sh --apply`.
   - Back up current `~/noema-players/.venv` state / verify rollback copy (`noema-client 0.2.0` + prior `Noema-Orin` commit).
   - Rsync `Noema-Orin` `main` to `orin:noema-orin-src/`.
   - Install into `~/noema-players/.venv`:
     ```bash
     ssh orin '~/noema-players/.venv/bin/pip install --no-cache-dir "noema-client==0.3.2" && ~/noema-players/.venv/bin/pip install --no-deps --force-reinstall ~/noema-orin-src'
     ```
   - Dry-run then apply canary restart on **`m03` only** (per `FACTS.md`, `UNITS` requires full unit names and `--apply` is mandatory):
     ```bash
     ssh orin 'UNITS="noema-player@m03" ~/noema-orin-src/deploy/rolling-restart.sh'
     ssh orin 'UNITS="noema-player@m03" ~/noema-orin-src/deploy/rolling-restart.sh --apply'
     ```
   - Verify `m03` canary:
     - `systemctl --user show noema-player@m03 -p ActiveEnterTimestamp` advanced.
     - Zero Python tracebacks in `~/noema-players/logs/noema-player@m03.log` (especially confirming no `ws.py` import errors, no `CONVERT` `INVALID_REQUEST`, no `NOT_IN_WORLD` prose-scrape failures, and clean native `WebSocketGateway` keepalives).
     - After at least 1 closed session, run `python3 -m noema_orin.postdeploy` and verify settled canonical receipts produce non-zero `useful_outcomes` (the `OD-05` / `D-125` exit gate).
     - Check free RAM (`free -h`, target ~1.5 GB steady state) and `https://noema.guru/ready` (`ACTIVE`/`HEALTHY`, advancing `sequence`).

4. **Widen to remaining fleet (only after `m03` canary passes)**:
   - **DONE 2026-12-01 20:24Z to 20:33Z** under the same go-ahead: all 7 units + dashboard active on 0.3.2, every unit took a turn, 0 tracebacks, 0 restarts, dashboard HTTP 200, kiosk active, 1.9 GiB available, `/ready` ACTIVE/HEALTHY. Remaining: confirm useful_outcomes on the other members after their first closed sessions, then step 5.
   ```bash
   ssh orin 'UNITS="noema-player@m01 noema-player@m02 noema-player@m04 noema-player@m05 noema-player@m06 noema-maint-patrol" ~/noema-orin-src/deploy/rolling-restart.sh --apply'
   ssh orin 'systemctl --user restart noema-dashboard'
   ```
   Confirm all 7 units + `noema-dashboard` (`127.0.0.1:8787` HTTP 200) + kiosk active, and run `scripts/fleet.sh` + `python3 -m noema_orin.postdeploy`.

5. **Next campaign milestone after fleet stabilization**:
   - **2026-12-01 21:10Z fleet check:** every unit closed one session on 0.3.2 with 0 tracebacks and 0 restarts. Canonical useful_outcomes: m03 21/62 (all repairs); m01 0/9, m02 0/22, m04 0/13, m05 0/12, m06 0/15, maint 0/14. This is not a defect: their sessions were WAIT/MOVE/HARVEST/CONVERT/INSPECT/RECHARGE/SUPPLY plus one ORG_OFFICE_ACT that published nothing, and none of those verbs is a useful kind. Only infra repair currently produces useful work. Improving the non-custodian roles is a separate slice.
   - **2026-12-02 03:39Z, #355:** per-role diagnosis in issue #355. #356 (founder governance without the affordance) was refused client-side by noema-client 0.3.2 `advertised()`, so nothing reached the engine. #357 `e1e487d` reverts to offer-only and keeps the `DESIGNATED` mechanism fix. The shared venv holds `e1e487d`, and m01 restarted on it at 03:38Z. Other units still run `0c7353b` processes until they restart. **Next:** an engine PR in Noema to advertise governance `ORG_OFFICE_ACT` to founders/officers. Also needed: a decision on whether entity reconstruction publication and notices count as useful.
   - **2026-12-02 Post-Grill Cleanup Wave (`#358`, `#355`, `Noema-Specs#492`, Q9/Q12):**
     - `#358` (F1/F2/F3): Founder `ORG_OFFICE_ACT` governance publish remains strictly advertised-only (`mechanism="DESIGNATED"`), verified end-to-end against real `noema_client.actions.validate_proposal`; `--agency-phase2` founders are explicitly out of scope (phase2 defaults off, CLI stays fail-closed exit 4).
     - `#355` + `Noema-Specs#492`: `m04` Archivist routes toward rooms with unpublished subjects or unvisited rooms when local subjects are already published, and unlocks `RECONSTRUCT_SUPERSEDE` only on Rule 1 evidence/confidence gain or state delta (never loops on identical evidence). `m05` Speaker keeps accepted institution notices `NOT_COMPUTABLE` (neither useful nor zero-by-design) and routes to eligible advertised civic/governance or contract work (`ORG_OFFICE_ACT` governance for officers, `CONTRACT_FULFILL`, `CONTRACT_POST`, `AGREEMENT_FORM`, or moving toward rooms with eligible work) passing `noema_client` `validate_proposal`.
     - Nov 28 pre-realignment Orin Grill items (Round 1/Round 2 alert & "cohort" naming, `D-094` second generator/storage bay) are **RETIRED / SUPERSEDED** below by `OD-05` freeze + `PSR-1` gate (do not revive).
   - **Independent mode started on m03 only** (20:39:05Z) via drop-in `~/.config/systemd/user/noema-player@m03.service.d/psr1-independent.conf` (`ExecStart=... --independent-mode`). First session: 58 actions, 0 rejections, 0 tracebacks, no memory_sync/cohort/lease log lines, useful outcomes still accruing. Undo: delete the drop-in, `daemon-reload`, restart m03.
   - **PSR-1 itself stays BLOCKED** in Specs (`current-state.v1.yaml`): it needs a tier-3 non-first-party Controller enrollment path (Specs #383, OPEN), 6 Controllers on 3 integration paths, and Danny's human-yes. The Orin fleet is first-party only, so this local independent-mode soak is preparation, not a PSR-1 run. Specs also still records `psr1_client_version: noema-client==0.1.21`, which is stale against the 0.3.2 pin.
   - Execute `PSR-1` independent-operator soak using `--independent-mode` (which disables `MEMORY_SYNC_*`, `shared/map.db`, `cohort.tsv`, `shared/home_org`, and SQLite target leases per `PSR-1:66`).

---

## Historical D-123 checkpoint (2026-11-30, preserved)

### Current work (historical 2026-11-30)

D-123 / #322: **isolated inactive m03 installation completed**, explicitly approved
at 2026-11-30T22:01:57.303Z. Exact reviewed Orin wheel `cb14c852` and published
SDK0.3.0 wheel `9cb416d0` are installed in private candidate
`~/noema-inactive-m03-THY3CMwG/.venv`, not the running environment. Actual installed
Orin acceptance passed22:07:36Z and SDK acceptance passed22:08:42Z. All73/29 package
members match pinned artifacts, safe CLI gates refuse, and six resident PIDs,
restart counts and production package bytes remained unchanged. Two rounds of
independent review then exposed verifier-only bytecode, metadata-path and
output-bound gaps, and one CI job exposed a test-fixture race. Tests-first
repairs preserve all original controls. Final actual-host Orin and SDK
acceptance both passed at 22:47:27Z, and the production comparison at 22:47:28Z
again showed unchanged six resident processes/restarts and public package
bytes. No wheel was reinstalled or selected. Production SDK
is still 0.2.0. No service restart, private migration, live call or dashboard
selection occurred. Full bounded evidence and commands:
[INACTIVE-INSTALLATION.md](../agency/rollout/INACTIVE-INSTALLATION.md).

SDK **0.3.1** was released at 22:34:06Z from SDK `d7e0886`; its only behavior
change is SDK #68, room-contract array presence. The inactive candidate stays
pinned to the approved 0.3.0 wheel. Moving it to 0.3.1 needs its own approval
and fresh verification of the release-built wheel.

SDK publication is complete, not a pending gate: official v0.3.0 release and
PyPI publication succeeded at source9a8ba281, with full331 public-wheel tests.
The source handoff checkpoints below are historical. Parent #310 stays open.
Next prerequisites are bounded live entrypoint qualification, trusted hardware/
backend accounting and cancellation, authenticated private charter/migration and
named stop review, then **separate canary activation approval**. Do not select
the candidate, alter units/configuration, activate or widen on installation
approval alone. Useful outcomes and live effectiveness remain NOT_COMPUTABLE.

D-122 / [Spec #317](https://github.com/Zero-State-LLC/Noema-Orin/issues/317) / [ticket #318](https://github.com/Zero-State-LLC/Noema-Orin/issues/318): the first agenda/journal slice distinguishes a recoverable dependency wait from a terminal failure. It keeps the original dependent and deadline. Completed proof can survive a reload; an abandoned SDK report cannot be reattached. See [verification and limitations](../agency/phase2/EVALUATION.md#verified-late-prerequisite-recovery). Confirm exact-head CI and independent review before source landing.

D-121 / PR #316 merged at `509ced1e27bc30dd568c0af4b9469a7065afd917`. The [offline report fields](../agency/phase2/EVALUATION.md#stage-1-offline-consequence-report) do not authorize Stage 2. Parent Spec #194 remains open.

D-120 / PR #314 merged at `4103fef9e27aacd22be866435d712fc6ab71b5cc`. SDK 0.3.0 publication landed separately. No activation gate is waived; live effectiveness remains NOT_COMPUTABLE.

## Historical D-120 source qualification checkpoint

D-120 / Spec310 / tickets311..313: source prerequisites implemented on
`feat/living-civilization-rollout`, based on merged foundation main5b34105.
SDK PR64 and nonpublishing version PR65 are normally merged, SDK main9a8ba281.
SDK0.3.0 is **not published or installed**. Existing Orin units retain0.2.0.

Read [rollout/DELIVERY.md](../agency/rollout/DELIVERY.md) for exact artifacts,
commands, acceptance counts, original failures, current metadata and next gates.
Host-wide exclusion, boot-domain SQLite admission, safe standalone exec deadline,
strict observed-identity-first composition, inactive manifest and dashboard
truthfulness are source candidates. Existing live CLI still exits4 before client,
credentials or stores. No production migration, install, restart or activation.

Local repaired owning profiles:952 tests/1 skip with SDK,952/239 skips without
SDK. Direct-wheel real exec/composition21 pass without install. Actual paired
campaign67/16 files/schema+stability PASS. Initial948-test Linux receipts are
historical. Independent review found Controller-death host-lock loss, repaired
with worker-owned owner/deadline supervision and a retained flock duplicate.
Actual SIGKILL/SIGSTOP controls pass on macOS and Linux3.12. A local Docker3.10
full run hit one pre-HTTP startup deadline and is not passing crash evidence.
Final native13-job CI and fresh independent review must clear the repaired head
before landing. Record remote receipts on the PR, not in recursive docs commits.
Source merge is not rollout approval.

Next gate is separate SDK publication and isolated inactive m03 installation.
Before activation, bounded live entrypoint, trusted hardware probe, backend-side
accounting/cancellation and authenticated private charter/migration/stop review
remain requirements. Live effectiveness NOT_COMPUTABLE. Maint, offline research,
Draft0146 and Stage2 ranking/veto remain excluded. Rollback cannot undo world acts.

## Historical source-only authenticated integration, 2026-11-30 16:06Z

## Current continuation, supersedes historical checkpoints below

- D-119 / Spec #306 / ticket #307 is implemented on `feat/authenticated-civilization-integration`, explicitly stacked on PR #305 `1c107edcd3e86586644891ffb56305563e77ac7e`, itself dependent on unmerged PR #297. Exact source `0a10186e4fabb1d474ed0bcb724bb0c0aa04295e` adds only a strict official-client helper and tests, not activation.
- OBSERVED: initial892-test physical source qualification was repeated against repaired SDK `5ee1dc4cc59243e6dc50f4ce21d0c1e759bf3bd6` and documentation-only Orin e688e97:892 pass, zero skips,135.162 s. Foundation48/PhaseII13 digests unchanged. No installation/live command. Full receipts: `docs/agency/civilization/DELIVERY.md`.
- Source review is clear: all11 CI checks succeed on PR308 e688e97; independent summary7284157428 completed with no findings. SDK review4741806257 is repaired in5ee1dc4,331 full tests/green CI and fresh no-major-issues receipt7284318287. Specs Draft RFC0145 source25ee4ae has green build and independent no-major-issues receipt7284193058, but remains unaccepted. Runtime PR1008 has complete native3272/TypeScript/Python612 acceptance, source CI green; independent review pending.
- Next work: verify final documentation-only heads without recursively committing CI receipts, then obtain owning contract acceptance/revision and separate compatible landing/release decisions. Preserve every existing recovery/install/canary gate. `--agency-phase2` still exits4 before credentials/client/cognition. No installation, restart, migration, live command, release or deployment occurred. Live effectiveness is NOT_COMPUTABLE.

## Historical checkpoint, 2026-11-30 15:11Z

## Current continuation, supersedes historical checkpoints below

- **Latest operator instruction and result:** at 14:46:08Z, request Copilot review and accept it as partner-agent evidence. Default review `6114288615` reported quota failure, not clearance. A single supported Lite retry produced substantive review `6114406154` on `481565f` at 14:54:01Z, with four valid findings. No billing, quota, membership or branch-protection setting changed. All four were reproduced and repaired tests-first. All 11 CI checks passed on `05ea609f` at 15:06Z. Refreshed Copilot review `6114608678` reported quota exhaustion, not clearance; no further quota retry or billing change was attempted. Fresh independent Codex receipt `7282489623` at 15:08:14Z found no major issues on that exact head. Partner evidence does not invent a GitHub approval.

- **Source:** PR #305, stacked on unmerged PR #297 `e47055d`, branch `feat/cognitive-depth-phase2`, isolated worktree `.jcode/scratch/noema-agency-phase2`. D-118 / Spec #298 / tickets #299–304. Exact qualified code/tests/scripts pin `92e31ac733326bafa40a27dc9b26c35df6b5feec`. No live installation or activation occurred.
- **OBSERVED acceptance:** repository REVIEW 884 tests OK with SDK source (one skip, 75.041 s) and without SDK (222 explicit skips, 16.868 s), completed 15:01:00Z. Archived-source physical Orin 884 OK, zero skips, 137.046 s, completed 15:02:25Z, empty HOME and existing interpreter only. Phase II 13/13 and foundation 48/48 pass on both hosts, matching digests in `docs/agency/phase2/DELIVERY.md`. Test-process RSS 55192 KiB is not fleet/model performance.
- **Independent repair:** P1 raw receipt scope loss and P2 `4740552156` per-result label bypass are repaired. Eleven new actual-SDK tests captured RED before P2 edits. Training labels now require individually matched, validated terminal receipts at original ordinals. Unknown/overflow abstain, mixed rows preserve holes, lost appends abstain, strict labels deduplicate after successful writes. Generic legacy journal semantics remain compatible. All implementers stopped, no unverified Astra/cheaper-model assignment claimed.
- **Copilot repairs:** `4740881740` freezes same-sequence room evidence; `4740881813` adds atomic durable scope-wide single-use receipt fences, capped at 2048 without eviction; `4740881889` normalizes canonical identity aliases and blocks missing identity; `4740881956` preserves selected legacy work through strict existing action-family/menu dispatch. Twenty-three new regressions pass, including actual adapter CRAFT and restart, concurrency, rollback, bounded fence and cross-target replay. Two disjoint implementers are awaited and stopped. Earlier raw-scope and terminal-label fixes remain intact. No model-routing receipt is available, so Astra/cheaper assignments are not asserted.
- **Review verdict and next work:** source-only review is clear on `05ea609f`: all 11 CI jobs succeeded in workflow `46446006711`, with fresh independent Codex receipt `7282489623`. The four Copilot threads were resolved after exact receipts and independent clearance; disposition comment `7282520623` records the evidence. Copilot's own repeat review remains quota-blocked, not an approval. At 15:08Z GitHub reported both PR #297 and #305 CLEAN with empty reviewDecision, no auto-merge and normal human review requests still present. Do not invent a mandatory human-only protection gate. PR #305 remains stacked on unmerged PR #297, with no merge grant inferred. Verify all 11 checks on the final documentation-only head without recursively committing another CI receipt. Follow client/world/install/canary gates regardless of source clearance.
- **Unchanged gates:** PR #297 OPEN at `e47055d`, engine #1004 OPEN at `fb8cd15`, fetched 15:01Z. No auto-merge/bypass. SDK authenticated genesis and safe read-only observation remain unavailable. `--agency-phase2` exits 4 before client/credentials/cognition, with no readiness/config/private Gateway substitution. Independent progressing-world settlement recovery, installation review, admission reboot/global-capacity/deadline limits and explicit named canary authorization remain gates. Live/causal effectiveness is NOT_COMPUTABLE.

## Historical checkpoint, 2026-11-30 14:24Z

## Current Phase II continuation

- **D-118 / Spec #298 / tickets #299–304:** isolated branch `feat/cognitive-depth-phase2` in `.jcode/scratch/noema-agency-phase2`, stacked on PR #297 exact `e47055df8eef04bd1472542ff1e90394e37c5cc1`. Repaired source pin `776a2b48e4b4faa27da583cec5020666acf52f25`. Delivery/operator packet: `docs/agency/phase2/DELIVERY.md`, SPEC/PLAN, per-module contracts, SECURITY and ACTIVATION. Seven initial implementers plus two regression/portability implementers owned disjoint files. Root integrated and reviewed. No tool model-routing receipt is available, so Astra/cheap-agent assignment is not asserted. All implementers are stopped.
- **Verified exact repaired source:** repository REVIEW 850 tests OK with official-client source (one skip, 76.235 s) and without SDK (209 explicit skips, 21.021 s), completed 14:22:17Z. Archived-source physical Orin with empty HOME and existing interpreter: 850 tests OK, zero skips, 132.556 s, completed 14:23:25Z. No install, private-store access, package update, service restart or live world action. Foundation evaluator 48/48, digest `23b7a4e500d40a714ff0edbebed5daf515dbdcfec98e665d0f17d25f7c85ad1e`; Phase II 13/13 on both hosts, digest `a5ae7340db6353e93b969b105482a15fb691c48961ae61de2ea0776c6daea3ef`. Physical test-process RSS 54,556 KiB is fixture-only, not fleet/model performance.
- **Independent review/CI repairs:** P1 `4740368020` reproduced raw scope contradictions being dropped before memory/project validation. Seven new SDK regression methods verify strict preprojection receipt validation, no bad markers/goals/contributions/transition labels, preserved unknown settlement and exact-once corrected retry. Python 3.10 CI exposed test authorizer resets unsupported on that interpreter; explicit allow callbacks preserve all assertions. Earlier whitespace-only fixture cleanup is AST-equivalent. Full final-head CI, especially both native 3.10 jobs, and fresh independent automated review must be fetched after publishing. Do not reuse earlier source receipts as current-head CI.
- **Published source review:** PR #305 remains stacked on `feat/persistent-agency-foundation`; normal human reviews requested from Badri-Rajendran and prabu-openclaw. Docs-only receipt commits must have zero `src/`, `tests/`, `scripts/` diff against `776a2b4`. Reply to independent finding with exact evidence and request fresh review. No auto-merge or bypass. Two-axis coordinator Standards/Spec verdicts are in DELIVERY and are not independent approval.
- **Unchanged gates reverified 14:21Z:** PR #297 OPEN at `e47055d`, human reviewers requested, no auto-merge. Engine #1004 OPEN at `fb8cd1567347fd365d2a2e50e01809256e6fac02`. SDK lacks authenticated genesis and `observe()` can auto-ENTER. `--agency-phase2` exits 4 before roles/credentials/client/cognition. No private gateway, readiness or configured-identity substitution. Owning-client proposal is in ACTIVATION. Independent source review, progressing world/settlement, default-install correctness, admission reboot clock domain/in-flight limits/global capacity and separately approved canary remain gates. Live/causal effectiveness is NOT_COMPUTABLE.

## Prior foundation and operational record (preserved)

## State (2026-11-30 13:14Z)
- **D-117 source candidate published:** Orin#297, branch `feat/persistent-agency-foundation`, hardened source `b69f24f4eaa04e62d1eb3f089a5c7eac2b84fd3c`, specification Orin#292 and dependent tickets #293 through #296. Exact settled-outcome memory, consequence-based stable goals, opt-in six-role charters/Civic Steward, atomic configuration migration and advisory leases, deterministic need-gated strategy and redacted native dashboard are implemented. Normal reviews requested from Badri-Rajendran and prabu-openclaw. Full receipt, coordinator review, A1-A12 traceability and continuation: `docs/agency/DELIVERY.md`. Exact final published-head CI and independent source review are the shipping gates, not deployment permission.
- **D-117 verified, not deployed:** exact receipt-retention source `b69f24f` passed 685 physical Orin isolated-source tests with no skips in 98.450 s. Repository REVIEW acceptance passed 685 Mac tests with official client (one skip, 71.630 s) and without client (156 explicit skips, 15.784 s). Evaluator 48 cases passed, zero failed, digest `004902c3d22f5403467df32da3aa078bdb5583174eac16a5c1c47eab697733c3`. Agent/docs state-machine checks passed. The Orin run used only archived source in a separate directory and the existing interpreter. No package installation, charter apply, actor migration, service restart or gameplay occurred. Earlier 650/655/658/669/679-test receipts remain historical checkpoints.
- **Three automated findings repaired:** P1 findings 4739168720 and 4739304232 produced semantic pending suppression and conservative transport ambiguity handling. Fresh P2 finding 4739459150 reproduced receipt-bound goals being discarded before session-end reconciliation. Six new regressions verify a bounded receipt-only archive in the existing agenda store, delayed exact-once original-goal completion, newest terminal ordering, scope/unknown/rejection controls and actual adapter overflow non-eviction. Five runnable slots and original TTLs remain unchanged. All 11 CI checks passed on `abcebe67c35941989e0720f7d55185f653bb55d7`, workflow `46425829194`, verified 13:12Z. Fresh automated receipt 7279509060 at 13:12:28Z reports no major issues on that exact head. Normal independent human review is still pending. This documentation receipt is not a source change; verify checks on any later head before merge. Automated clearance is not human approval or deployment permission.
- **Live activation BLOCKED:** official-client 0.2.0 canonical observations expose Player/world but not genesis. Public readiness has world/genesis but is not automatically a matching authenticated Player observation. Never substitute charter/config/fixture identity. Existing unactivated legacy agendas remain compatible; already-bound goals fail closed without fresh identity. Charter content approval, client/contract identity integration, healthy-world evidence and a separately approved canary remain necessary. Keep historical persona versions and old private markers unchanged.
- **Engine review still gated:** Noema#1004 head `fb8cd1567347fd365d2a2e50e01809256e6fac02` remains OPEN at 13:04Z with requested review from galadriel-openclaw. Last review-state check at 12:47Z was REVIEW_REQUIRED with no human reviews; historical build and Worker regression were green. Public `/ready` still says ACTIVE/HEALTHY at frozen sequence 106984 at 13:04Z. Last `/version` check at 12:51Z showed Worker `ab2fa321-7f17-4d7d-893e-4c6a0e52a0de`. Do not infer world progress from readiness or process restarts. Earlier #984/#985 review-bypass and deployment instructions are not reused.
- **Approved configuration correction applied:** user said yes at 10:23:15Z. Production-only `ALTER ROLE service_role SET work_mem = '8192'` and PostgREST config reload returned HTTP 201 at 10:23:56Z. Role readback is `work_mem=8192`; PostgREST logs confirm reload, canonical-head GETs repeatedly return 200, and admin overview reads aligned revision 55841 with zero unsettled. The equivalent 8 MiB limit is unchanged. No acceptance, schema, grants, world-data, credential or engine changes.
- **Recovery remains blocked by engine storage size:** sequence remains 106984 through the post-correction polls. A sanitized 65-second production tail at 10:26:54Z captured five command responses and five `save TOOBIG; no safe compaction available` errors. Player observation attempts fail COMMAND_FAILED and some units cycle through automatic restart. Deployed `world-do.ts:1490-1518` preserves Players but returns false when its safe message-tail compaction cannot help, translated to COMMAND_FAILED at :1774-1779. Exact oversized field remains unmeasured. SQL state size 298343 bytes is not the DO structured-clone size. Evidence posted on Noema#986, issuecomment-7275652036. Do not delete Players, trades or replay receipts to recover. Any production engine deployment or live-state repair needs separate authorization. No restore or deployment attempted.
- **Production compute resized:** user approved Nano-to-Micro at 09:53:58Z. The single production-only PATCH returned HTTP 200 at 10:06:49Z. Organization API reported Micro and auth/db/rest ACTIVE_HEALTHY at 10:07:42Z and 10:08:02Z. All seven agents stopped gracefully in 0.15 to 0.39 s, no SIGKILL, and restarted at 10:08:06Z. By 10:11:40Z each had logged four turns with zero tracebacks. Acceptance remains Nano. At 10:11:09Z usable RAM was 933.17 MiB, available 549.10 MiB, pg_up 1, no swap-in/out since boot. The world remained ACTIVE/HEALTHY throughout sampled readiness checks, with no guarded restore. A final REST health probe was unhealthy at 10:11:12Z, then the independent recheck returned all three services ACTIVE_HEALTHY at about 10:12Z. Canonical sequence remained 106984 through 10:16Z. Read-only SQL confirmed the head still exists at revision 55841, sequence 106984, updated 10:06:33Z. Engine overview reports head_present false and a retained-log run found 24 labelled post-restart turns, all SETTLEMENT_RESYNC, plus 10 unknown. Supabase logs show canonical-head GETs returning HTTP 400 paired with `invalid value for parameter "work_mem": "8mb"`. The stored service_role setting is correctly cased `work_mem=8MB`, while the database default is 3500 kB. This matches PostgREST upstream issue #4955 (forced lowercase role settings), not a missing head or continuing Postgres stall. Proposed production configuration correction: preserve 8 MiB as unitless 8192 kB on service_role, then reload PostgREST configuration and verify head reads/committed progress. This separate configuration change was subsequently authorized and applied at 10:23:56Z, as recorded above. No world restore has been attempted. Private snapshots: `metrics_pre_micro.txt`, `metrics_post_micro.txt`, `metrics_micro_soak.txt` under Mac scratch.
- **Supabase access restored:** user handled the local macOS Keychain prompt. Management health HTTP 200 at 09:45Z and again 09:48Z: auth, db and rest all ACTIVE_HEALTHY. Metrics HTTP 200 at 09:48:43Z, pg_up 1, same node boot as 02:45:47Z. RAM 433.93 MiB total / 127.98 MiB available, swap 378.27 MiB used, oom_kill 0. Same-boot counters since the 03:28Z snapshot average 188.96 swap-in pages/s, 190.52 swap-out pages/s and 340.72 major faults/s; these are interval averages, not instantaneous rates. No resize, restart, token rotation or keychain ACL change performed. One-time Allow required another prompt for the separate metrics lookup; the successful retry batched health and metrics under one in-memory credential read. Private snapshot: `~/.jcode/scratch/metrics_login_recovered.txt`.
- **D-115 shipped:** Orin#288 merged `de46652e` at 09:44:07Z after exact-head 11 SUCCESS, issue #287 closed. Full Orin suite 529 OK, local dual-mode suite 529 OK (1 and 112 skips), agent-machine check passed. No runtime install or service restart.
- **Read-only report (Orin#287):** `python3 -m noema_orin.postdeploy`, documented in `docs/POSTDEPLOY-REPORT.md`, replaces scratch-only outcome counting. Reads all retained transition segments, joins by session/turn, keeps missing and ambiguous labels unknown, and emits only aggregate telemetry. Real Orin run over 08:31:33Z to 09:30Z: 347 turns, 308 labelled (287 accepted, 21 refused), 39 unknown; refusals were 17 STALE_HEAD, 3 SETTLEMENT_RETRY and 1 BUDGET_EXCEEDED. maint explicitly NO_LOGS. This bounded retained-log report is not a world-health or complete deployment acceptance claim. No fleet install or restart.
- **Public/fleet health at 09:38Z:** `/ready` ACTIVE/HEALTHY, ready true, unblocked, sequence 106788. All seven agent units active, dashboard HTTP 200, kiosk active. Public health at 09:46Z remained ACTIVE/HEALTHY, ready true, unblocked, sequence 106830.
- **Earlier credential blockage (resolved above):** at 09:21Z `/ready` ACTIVE/HEALTHY, ready true, unblocked, sequence 106671. The first metrics invocation had the wrong working directory (fixed), then Management API probes stalled inside macOS `security find-generic-password` for the stored Supabase CLI credential. The health probe timed out at 300 s; the corrected metrics probe was cancelled after confirming the same blocked lookup. This was a local approval prompt, not evidence of a database outage.
- **Residual resource signature (09:16Z):** rerunning the same classifier over the first 122 labelled post-deploy outcomes found one action-related refusal, m06 HARVEST at 08:44:08Z, after an accepted WAIT. Observed resources 8/64/5/1 (attention/compute/energy/free storage) reverted to 7/63/3/0 in the refusal observation, which said no free storage. Posted Noema#983 issuecomment-7274065986 with session/turn/sequence evidence. This is a residual observation signature, not a root-cause attribution or a failure-rate comparison.
- **Capacity growth defect:** Noema#1003 records two distinct MICRO_GENESIS_CAPACITY events in cycle 23925 and cache capacity reaching 1.5054914449556926e144 by cycle 23928. Deployed `world-actions.ts:521-554` multiplies on each eligible action, writes last_evo_cycle without checking it, and applies no finite cap in that block. Available stock was only about 5,934, not that capacity. Cadence/bound semantics and any live-state repair await separate work; no relation to database pressure is established.
- **D-112 live accounting verified:** replay of m06's actual 30-turn session containing HARVEST:SETTLEMENT_RETRY, HARVEST:STALE_HEAD and HARVEST:BUDGET_EXCEEDED yields world_failure_count 2, rejection_count 1, rejection_rate 0.0333, session fitness 0.6280. The promoted value 0.6106 is the mean of candidate samples 0.5887, 0.6150 and 0.6280, not a mismatching session score.
- **Post-deploy sample at 09:00Z:** since 08:31:33Z, 170 turns across the six logging members, 122 labelled: 113 accepted, 5 STALE_HEAD, 3 SETTLEMENT_RETRY, 1 BUDGET_EXCEEDED. The other 48 await outcome labels. Retry sends were m06 HARVEST at 08:33:54Z, m03 WAIT at 08:33:56Z and m03 REPAIR at 08:43:06Z; each has a subsequent in-world observation, and both members continue taking turns. No NOT_IN_WORLD among the labelled outcomes. World ACTIVE/HEALTHY, ready true, unblocked, sequence 106496. All seven units active with zero tracebacks in current-header tails. This does not identify the underlying store failure, prove non-recurrence or qualify compaction preservation.
- **Engine deployed:** source `c8fe41828ff119e484f440d5a638293dbf1e37cb`, Worker `ab2fa321-7f17-4d7d-893e-4c6a0e52a0de`, deployed 2026-11-30 08:31:31.582Z through dispatch-only run `46382287547`. User explicitly said deploy at 08:30Z. Workflow checks, canonical-settlement and email preflights passed. Live `/version` matches, `/ready` ACTIVE/HEALTHY, ready true, play_blocked false. Rollback reference is the prior Worker `0d3f69a5-fb18-4062-93ed-5661e9f50427` (source `c13d580`). No rollback performed.
- **World: ACTIVE since the INCIDENT 13 restore at 04:03:59Z on 11-30.** INCIDENT 12 (23:30Z to 02:55Z) was a stall of the engine's Supabase Postgres, which also took down Supabase Auth and so the admin login. I restarted the Supabase project at 02:42:17Z (Management API), then ran the guarded gate and `restore`. INCIDENT 13 (03:54Z to 04:04Z) began with a bare `HTTP_520` on the settle while the project's edge failed for about 4 minutes. The project was on `nano` compute (434 MiB RAM, swapping) during those incidents. The separately approved production Micro resize is recorded above. See the 03:55Z and 04:45Z entries and Noema#985.
- **Live code:** all seven units run `2a1271a` (D-114), canary m06 from 06:46:52Z, widen completed 07:22:41Z. Earlier rollout history: the other six units ran `bfcc96d` (D-113) since the widen, 04:21:44Z to 04:26:02Z (stops 0.16 to 0.35 s, no SIGKILL, 0 tracebacks, every unit took turns). m02 ran it as the canary from 00:04:46Z. The venv holds `2a1271a`, so a unit restarted for any reason picks up D-114. D-112 canary m06 from 20:05:41Z, widen 20:39:13Z to about 20:44Z (stops 0.21 to 0.43 s, m01 28.65 s while its WAIT was in flight, no SIGKILL, 0 tracebacks).
- **Private Worker:** `noema-orin-memory` version `1cfbaba3` (D-103), deployed from the Mac at 11-29 01:07Z.
- **Decisions live:** D-097 (convert_mode), D-098 (re-enter after NOT_IN_WORLD), D-099 (graceful stop), D-100 (no CONVERT the hold can't feed), D-101 (opening entry labelled, world-ended sessions unscored), D-102 (REFINE needs 2 SOUND units), D-103 (reflections without thinking), D-104 (leave a restricted exit alone for 4 cycles), D-105 (whole reflect payload, whole knob steps), D-106 (options list not cut at 40), D-107 (no RSI sample from a session that met a world stop), D-108 (misnamed knob key repaired, rejected reflections say why), D-109 (no power CONVERT without 3 cargo), D-110 (session line counts per session), D-111 (a role sees and changes only the knobs it reads), D-112 (a store failure on the settle counts as the world's, not the action's) and D-113 (of two HARVEST nodes that yield the same lot, offer only the deeper), plus D-114 (no RSI sample or reflection when the world refused every chosen action).
- **RSI at 08:13Z:** baselines m01 0.3971, m02 0.7710, m03 0.6392, m04 0.4592, m05 0.6147, m06 0.6027, maint 0.6442. Completed sessions since the D-114 start headers all ended duration_elapsed: m01, m02, m04 and m06 promoted; m03, m05 and maint are at CANARY_HOLD 2/3, and m06's next candidate is 1/3. m01 and m04 have fresh candidates with no samples. No new rollback in these completed post-rollout sessions. D-114's all-world-refused skip still awaits a qualifying live session.
- **World:** ACTIVE (above). Thirteen INCIDENTs since 11-27 plus three relapses, all 16 recovered with a guarded `restore` and clean gates; INCIDENT 12 also needed the Supabase project restart. Seven were on 11-29 before 23:30Z: 08:44Z; 12:11Z, relapse 12:27Z; 13:03Z; 16:32Z, relapse 16:41Z; 18:45Z; 19:21Z; and 20:31Z, relapse 20:42Z. See the 22:05Z entry and Noema#985. The production engine is now the 11-30 build above, including #984, #985, #991, #1001 and the #987 materials fix (#990).
- **Player removals (Noema#986):** 11-29 at 04:53Z, 06:31Z, 15:11Z, 15:21Z and 16:13Z, and on 11-30 five members saw "Enter the world first." between 00:05Z and 00:10Z, during INCIDENT 12 (m03 stayed). The 11-29 ones re-entered on their next turn (D-098) with default budgets and no lots. The 11-30 ones lost nothing: after the restore the engine answered "You are already in Perihelion Reach." and their lots were unchanged. #991 (the fix) merged at 12:58Z on 11-29 and is now deployed; observation of the post-deploy window is still limited.
- **Fleet report:** `scripts/fleet.sh [TURNS] [--save]`, with snapshots in `docs/metrics/fleet-*.json`. The kiosk on the Orin's monitor shows the dashboard (127.0.0.1:8787); dashboard 200 and kiosk unit active at 08:13Z on 11-30. All seven player units and the dashboard service active. Current-header turn counts m01 54, m02 49, m03 55, m04 55, m05 53, m06 85, maint 51, with zero tracebacks in those same log tails.

## Waiting on others
- **Agency source review and live identity:** Orin#297 is published with normal reviews requested from Badri-Rajendran and prabu-openclaw. CI does not replace independent review. Then resolve the missing canonical genesis evidence in the owning client/contract boundary. No live activation or migration is implied by green CI. See `docs/agency/OPERATIONS.md` and `DELIVERY.md`.
- **Lossless engine persistence:** Noema#1004 retains its normal review and separate production-deployment gates. Existing Buzz/#general monitors remain relevant. No new bypass, destructive compaction or world-state repair is authorized by the agency program.
- **Engine integration (08:25Z):** user authorized bypassing reviews on 11-30 at 08:15Z. #984 merged `fd4189a` at 08:21:28Z after both required checks passed on `38707a2`. #985 merged `c8fe418` at 08:25:28Z after both required checks passed on `b4dcce8`; combined local suite 3,194 passed / 22 skipped and typecheck clean. Integration ledger issuecomment-7272851949. Deployment was separately authorized at 08:30Z and completed as recorded above. No settings changes were made.
- **Engine live pin:** generated Noema#1002 merged at 08:35:32Z as `e02f49ef0700e9bb731f0e1cdc24d1ec424c9bbf`, changing only `spec-compat.json`. The earlier bypass was scoped to #984 and #985 and was not reused. Specs#480 passed its build check and merged normally as `d2e23e7b7ab8d094a87b91243000ab7e8ecab761`, reconciling current live provenance while leaving built Specs/client pins and historical promotions unchanged. No bypass was used for this reconciliation.
- **Engine deployed behavior:**
  - Noema#985: statement timeout, and since `d1f98b9` a bare gateway `HTTP_5xx`, become `SETTLEMENT_RETRY` instead of an INCIDENT. All eleven INCIDENTs and all three relapses began this way (INCIDENT 11 and its relapse posted 21:17Z, issuecomment-7262758216). INCIDENT 12, the Postgres stall and its root cause posted 03:50Z (issuecomment-7268240924); INCIDENT 13, a bare `HTTP_520`, posted 04:50Z (issuecomment-7269131787); the 03:50Z comment's restart time corrected the same minute.
- **Engine issues:**
  - Noema#983: no per-DO command mutex; WAIT and HARVEST gains revert, and so do MOVEs. On our fleet it is the largest single cause of refusals charged to a persona (see the 22:05Z entry).
  - Noema#986: save compaction deletes admin-minted agent Players. Fix #991 merged 12:58Z, deployed 11-30 08:31Z; three more removals posted 17:37Z (issuecomment-7259832180).
  - Noema#987: REFINE spends REFINED lots; affordances check materials loosely.
- **noema-client:**
  - #58: ok=false ACT_RESULT is masked as ok. Merged as `2dbe953`; our suite passes against it.
  - #59: turn results lost on a drop.
  - #60: `convert_mode` dropped.
  - #61: no mid-session re-entry.
  - #62: the opening ENTER_WORLD is a bare CommandResult in the report.
  - When #58 and #60 ship, bump the Orin venv and both CI pins together.

## Open decisions (user) — historical Nov 28 pre-realignment items RETIRED (Q9)
> **RETIRED / SUPERSEDED (2026-12-02, Strategic Realignment `OD-05` freeze + `PSR-1` gate):** All pre-realignment Nov 28 Orin Grill items below (Round 1 Q1–Q6, Round 2 alert channel / "cohort" naming, and the `D-094` second generator / storage bay question) are retired and must **not** be revived in future sessions.
- **Grill round 1 & queued Round 2 (Nov 28) — RETIRED / SUPERSEDED:**
  - Q1–Q2, Q4, Q6: retired/superseded by Strategic Realignment (`OD-05` Orin Expansion Freeze + `PSR-1` gate); Q1 had already been superseded by `D-117` (which stays gated behind `--agency-phase2`).
  - Q3 (archivist and speaker routing): **resolved** by `#355` + `Noema-Specs#492` (`USEFUL-OUTCOMES-ACCOUNTS-AND-NOTICES.md`) in the 2026-12-02 Post-Grill Cleanup Wave.
  - Q5: review bypass for `#984` and `#985` approved 11-30 08:15Z, merged green, and deployed 11-30 08:31Z (completed).
  - Round 2 (alert recipient/channel, "cohort" naming vs glossary): **RETIRED / SUPERSEDED** by Strategic Realignment (`OD-05` freeze + `PSR-1` independent-mode gate).
- **Supabase compute:** approved 11-30 at 09:53:58Z and applied to production only at 10:06:49Z. Production reports Micro, acceptance remains Nano. Closed.
- **D-094 (second generator or storage bay) — RETIRED / SUPERSEDED:** retired by `OD-05` Orin Expansion Freeze; existing `D-061`/`D-094` one-per-class behavior stands.
- **Historical idle members:** superseded by `#355` / `#358` / `Noema-Specs#492`. `--agency-phase2` founders remain explicitly out of scope (Q12; phase2 defaults off).
- **maint with a full hold** (operator-tier patrol, `ENTER`/`LOOK`/`INSPECT`/`WAIT`/`HARVEST` only): frozen under `OD-05` / `OPERATOR-MAINT-EVOLVE.md`; do not expand without explicit owner authorization.
- **Past decisions:** S9 (treasury CONSTRUCT) and S19 (custodian throughput) were approved on 11-25 and are done (D-061 onward).

## Next slices
- **Agency continuation:** source CI and independent review first. Then address identity evidence through its owning boundary, and obtain separate live charter/canary approval after the world progresses. Unsupported office/commitment/communication-benefit predicates, richer coordination and longitudinal cost/useful-outcome evaluation are not claimed complete. `docs/agency/DELIVERY.md` is the next work order.
- Noema#983 closed automatically when #984 merged. The retained-log reversion signatures are not a live acceptance result for either fix. Production now includes those fixes, but the retained pre-deployment sample does not show whether those symptoms have stopped.
- **Noema#983 recount posted 07:28Z:** issuecomment-7271778964. Retained-log sample 11-28 19:17Z to 11-30 07:21Z: 9,262 labelled turns, 203 action-related refusals, including 56 WAIT-resource and 35 room-reversion signatures. Separate classifiable accepted WAIT pairs: 76 kept, 5 lost. These are bounded observation signatures, not proven causes or a population failure rate. Production version unchanged and world ACTIVE at 07:28Z. No client workaround or engine deployment.
- **D-113 watch:** fleet-wide since 04:26Z. Watch the mean reported harvest amount (1.47 on the Fabricator before, 2.23 in replay), "not enough left" refusals (none on m02 since the restore) and the cache stock (about 6,407 at 03:53Z, about 71 hours at the replay's rate).
- **D-114 rollout complete (07:23Z):** m06 completed a full 30-turn session, duration_elapsed, zero tracebacks. Widen 07:18:14Z to 07:22:41Z, stops 0.17 to 0.39 s, no SIGKILL. All seven units took turns with zero tracebacks, world ACTIVE. All run `2a1271a`. No live all-world-refused session has occurred yet to exercise the new skip rule.
- **Watch D-111 live:** four reflections accepted on D-111 code so far, none needing `unread_knobs`. m05 (speaker) is still the one to watch: on the old code, all 8 of 8 live replays of its last full session asked `inspect_novelty_weight`. Its candidate is 2 of 3 sessions in.
- **Watch D-112 live:** verified on m06's post-deploy retry session as recorded in State. Continue watching future store-failure sessions for regressions.
- **Requests past a bound (12 of 43):** m01 asked `dwell_before_route` -1 seven times (it reached its minimum of 1 on the second) and m04 asked it six times at the minimum. m04's two quarantined candidates both carried it alongside small trait changes. Showing min and max (D-105) hasn't stopped it. Not worth a code slice for now: such a request already moves nothing (`knob_patch.changed` shows it), and the quarantine signature hashes the whole patch, lesson text included, so all 4 quarantined patches in the fleet have distinct signatures and none has ever blocked a registration. Dropping the dead request would change neither.
- **D-106 follow-up:** over a day, measure m02's CONVERT sends and energy, and m01's AGREEMENT_FORM sends, against the 11-29 sessions before the canary.
- **D-108 check:** `reflection_fix` has fired three times (maint 18:33Z, m02 19:58Z and 21:45Z, all `dropped: [knobs]`, all accepted); no rejected reflection has carried `reflection_detail` yet.
- **#991 deployed:** first postpublication sample at 08:33Z: six logging players each took two turns, all in-world; sequence 106300 to 106318, all seven units active. No outcome rows for those 12 turns yet, so zero NOT_IN_WORLD probe hits are not a no-refusal result or a compaction acceptance test. Recheck after sessions close and after compaction. Posted Noema#986 issuecomment-7273067751.
- **D-106 (old number, parked branch `d106-planner-only-idle` at `eaaca75`):** the empty-model-menu change. It moves the loop breaker (m05 loop-break MOVEs 2% to 16% in replay), so it waits on grill Q3. Renumber it when it ships. The 22:05Z entry measures what it would reach: every fallback turn of m01, m02, m05 and m06 in their last 3,000 log lines offered only planner-only role verbs.
- **RSI second round:** keep watching for `ROLLED_BACK` and `quarantine.jsonl`. Session noise is large, so a single low session isn't a trend.
- **D-104:** fired once and worked. Keep watching.
- **#194 Stage 2:** re-measured 11-29 (precision 0, recall 0 over 3,668 turns; issuecomment-7252297126). Stays gated; re-measure after the next shadow-model change.
- **INCIDENT watcher:** restarted at 04:04:05Z after the INCIDENT 13 restore (12 h timeout). If an INCIDENT comes with a dead admin login again, check the Supabase project first (`supa_mgmt.py health`, Postgres logs) and restart it if the database is stalled; see FACTS.
- **Credentials:** renew unit tokens around 12-17 (they expire 12-24). Mint a fresh admin JWT before any gate check.
- **Backup:** first private off-Orin snapshot verified at `~/noema-orin-backups/20261130T0706Z` on the Mac (400 SHA256 matches, 9 SQLite integrity checks). No credentials. Nightly automation is not installed.

## Cancelled
- S16 in-session recovery: the last 15 sessions per agent all ended `duration_elapsed`. The circuit_breaker and validation stops in the logs came from old builds.
- The fallback INSPECT budget pre-check: the observation was right; the engine reverted the WAIT (Noema#983).
- Clearing outage samples from the RSI baselines: both left on their own before a fix shipped (see the 19:50Z entry).
- "Treat `changed {}` as no candidate": all 242 accepted reflections in the logs changed traits or lessons, so none was a no-op.
- **The CONVERT-near-cap slice** (proposed at 22:05Z as "D-113"): not worth building. On m02's 366 CONVERT turns (last 6,000 log lines), free storage was 0 on 273, so the hold was full and cargo wasn't scarce. On 277 of them the only other role verbs on offer were SUPPLY and TRADE (both planner-only) or none, so hiding CONVERT would mostly have turned model turns into fallback turns. D-113 went to the HARVEST-node fix instead.

## 2026-11-28 11:05Z: INCIDENT 4, agent wipes (Noema#986), D-098

- **INCIDENT 4.** A statement timeout on Rivet-Custodian's MOVE at 10:20:43Z put the world into INCIDENT. The gate was clean (rev 47023 == head, 0 unsettled). A guarded recover restored ACTIVE/HEALTHY at 10:25:25Z, and all six agents were acting again by 10:26:48Z. The evidence is on Noema#983. It's the same class as INCIDENT 3, which #985 (unmerged) fixes. The watcher was restarted as `incident_watch.sh` (public status plus fleet probe).
- **D-097 widened.** `f4a2e53` rolled to m01, m03, m04, m05 and maint (10:07Z to 10:14Z). All 7 units were active. m02's two CONVERTs after the canary were refused BUDGET_EXCEEDED, which is honest: compute was at cap and there was no SILICA_CELL. No INVALID_REQUEST since then.
- **Agent wipes (Noema#986).** A TOOBIG save compaction deletes entered admin-minted agent Players. It happened 8 times in 18 h. The next turn shows exactly the default budgets, and lots are lost. Which agents survive depends on whether their last connection was a WS resume (`live`) or an AUTH (`system`). Reproduced with a throwaway vitest on engine main.
- **D-098.** The adapter re-enters on "Enter the world first.". Outside INCIDENTs, 311 of 4,895 turns (6.4%) were spent not in the world. Canary next.
- **Embedder.** `noema-embed-server.service` is active and :8082 `/health` is ok.

## 2026-11-28 20:10Z: D-098 at work, D-099 graceful stop live, D-100 m02 breaker loop

- **D-098 widened at 11:58Z to 12:06Z.** All seven units run it.
  - **11:47Z wipe.** m02 to m06 were reset, and m01 survived. The two canaries re-entered on their next turn. The three units still on old code took 8, 12 and 14 refused turns.
  - **18:58Z wipe.** m01 to m05 were reset, and m06 survived. All five re-entered on their next turn (18:59:34Z to 19:00:21Z).
  - The budget-reset detector now counts 33 resets in 10 events since 11-27 14:54Z.
  - Posted to Noema#986 (comments 7243922195 and 7244787446). Lost lots and budgets still need the engine fix.
- **D-099 (#244, `6a12d66`): SIGTERM ends a session at the next turn boundary.**
  - **Before:** all 10 journalled player stops ended in SIGKILL at 60 s, and 10 killed sessions went unlabelled.
  - **m06 canary at 18:40:53Z:** the stop took 0.3 s with no SIGKILL. The session line reads `user_interrupt`/`SIGTERM`, `rsi: null`, `reflection: skipped`, and all 4 of its turns are labelled. The first new turn came 50 s later.
  - **Widen, 18:42Z to 18:53Z:** the gate passed on new-process turns. The old code still SIGKILLed once on that stop.
  - **Dashboard:** restarted. 200 OK, the kiosk is active and the screenshot shows all units ACTIVE.
  - **Next restarts:** a restart should no longer wait out the 60 s stop timeout.
- **Rolling-restart gate fixed (same PR).** In the D-098 widen, the gate passed on old-process turns for three of four units. The next unit stopped 15 s after the previous start, but the new processes took their first turn 16 to 39 s after starting.
- **D-100 (#245): m02's breaker loop.**
  - **The loop:** from 14:43Z to 18:57Z, m02 tripped the client breaker in 108 sessions in a row. It sent CONVERT compute without silica, then a loop-break LOOK at attention 0.
  - **Size:** 340 of the fleet's 3,580 labelled turns since 09:07Z. This drove the kiosk alert "m02: 117/138 sessions ended early".
  - **Fix:** the menu drops a compute CONVERT without 2 SILICA_CELL, and a loop break WAITs when LOOK is unaffordable.
  - **Replay:** the 326 stuck observations give 326 WAITs, against 219 CONVERTs and 107 LOOKs from the old code.
  - **m02 escaped the loop on its own before the fix.** It still sent two compute CONVERTs without silica at 19:21Z (energy 33, 17 SALVAGE_COMPOSITE). Both were refused, and D-100 would have dropped both.
  - **Canary on m02 at 19:47:25Z:** the stop took 0.3 s with no SIGKILL, and all 19 turns of the cut session are labelled. The first new turn came 16 s after the restart. In its first 12 turns m02 sent no CONVERT and no unaffordable LOOK.
  - **Widen, 20:00:12Z to 20:04:30Z** (m06, m03, m05, m04, m01, maint): every stop took 0.2 to 0.4 s with no SIGKILL. Six units restarted in 4 min 17 s; before D-099 seven took about 9.5 min. All seven units are active on `0dbc78c`.
- **INSPECT refusals: an engine revert, not ours to fix.** 22 of 237 INSPECTs sent right after an accepted WAIT were refused BUDGET_EXCEEDED, against 0 of 239 other INSPECTs. In 21 of them the next observation shows the attention from before the WAIT, so the engine dropped the WAIT's +2. The world sequence never went backwards (0 in about 4,260 consecutive-turn pairs). WAIT is not ledgered, and this fits Noema#983's S1: a failure branch restores its `before` snapshot. Posted as #983 comment 7245740565. A client-side pre-check can't help, because the observation was right when it was taken.
- **D-101 (#247, `9b9ee64`) live on all units.** The opening ENTER_WORLD is now labelled `ENTER_WORLD:<code>` instead of `?:ACTION_REJECTED`. A session ended by `world_incident` or `world_paused` gives the RSI ratchet no sample (`rsi: null`, `reflection: "skipped"`).
  - **m03 canary at 20:40:19Z:** the stop took 0.4 s. The next full session scored BASELINE normally (32 actions, 0 tracebacks).
  - **Widen, 21:12:14Z to 21:16:16Z:** every stop took 0.2 to 0.3 s with no SIGKILL. All seven units are active on `9b9ee64`.
  - **Not verified live yet:** the INCIDENT path itself. It is covered by an end-to-end test against the real client. Check the first INCIDENT's session lines for `ENTER_WORLD:WORLD_INCIDENT` and `rsi: null`.

## 2026-11-28 23:15Z: D-102 REFINE material, engine REFINE issue (Noema#987), noema-client#61

- **D-102 (#249, `4d2b993`; amendment #251, `8311fd8`): REFINE only with 2 SOUND units of the material.**
  - **Finding:** the engine lists REFINE when the *listed* lots hold 2 SOUND-or-better units. The command first squares the lots with the occupied hold, then consumes SOUND-or-better, REFINED too. Over m03's retained history (278 REFINEs, 11-27 16:01Z to 11-28 21:44Z), 49 accepted REFINEs spent REFINED lots to make one REFINED lot, and 28 were refused BUDGET_EXCEEDED.
  - **Rule:** the menu keeps a REFINE only if 2 SOUND units survive the engine's squaring, simulated from `material_lots` and `16 - storage`. It drops all 49 and 27 of the 28, and keeps 117 of the 123 genuine upgrades. The other 6 were fed by a SUPPLY that landed after the observation. A model of the engine path reproduces 175 of 195 accepted REFINEs exactly, and the other 20 once that SUPPLY is applied.
  - **Canary on m03 at 21:44:14Z:** the stop took 0.11 s. 8 of 9 REFINEs had 2 SOUND units after squaring: 7 upgraded and 1 STALE_HEAD.
  - **Widen, 21:55:00Z to 21:59:02Z** (m06, m02, m05, m04, m01, maint): stops took 0.17 to 0.34 s with no SIGKILL, and there were 0 tracebacks. All 7 units are active.
  - **The 9th canary REFINE found a gap.** At 22:17:55Z it was sent on an empty lot list and spent 2 REFINED units. After a refused command the engine's observation (`failedAction`) carries no `material_lots`, `inventory`, `equipment` or `organizations`, and noema-client turns the missing keys into empty values. The amendment hides REFINE on an empty lot list. It also turns a generic-fallback REFINE into WAIT when the menu hid it, matching D-100's CONVERT guard. Both new tests fail on `4d2b993`.
  - **Amendment rollout:** m03 only, restarted 23:04:35Z (it is the only role that may REFINE). The stop took 0.38 s, with 0 tracebacks in 10 turns. Both REFINEs since had at least 2 SOUND units, and the rule hid 8 advertised REFINEs that the model says would each have spent REFINED lots. The other units have `8311fd8` on disk; their running code differs only in a REFINE path they never reach.
- **Engine issue Noema#987:** REFINE consumes REFINED lots despite RFC-0139's "2 SOUND", and its affordance reads unsquared lots. It asks for an exact-grade consume, or a refusal when the inputs would include REFINED, with the affordance computed from the same squared lots.
- **noema-client#61:** no mid-session re-entry after NOT_IN_WORLD. Under 0.2.0 the refusal also arrives with `ok` masked (#58), so the runner treats every refused turn as a success. D-098 is our workaround.
- **FACTS.md** (#250 and #251): the stop-path restart trap, segment naming and the dict-shaped `action`, the loose affordance material checks, and the stub observation after a refusal.
- **Not changed:** m03's RSI baseline is 0.6237 over samples 0.6738, 0.6105 and 0.5867, with no candidate in flight. Its role share in full sessions was 0.26 to 0.55 before D-102 (median 0.42), and 0.29 and 0.25 in the two sessions since. Turns that would have been bad REFINEs now go to HARVEST, which the dossier counts as supply, not role. The fitness function counted those harmful REFINEs as role work, so a lower score here doesn't mean worse play. Re-check over the next 3 full sessions.
- **Stale observations explain the colocation refusals.** The client decides on the observation from the previous command's result, and the pacing wait (about 56 s) sits between the two. Since 09:07Z, 9 of m02's 11 refused SUPPLYs were FORBIDDEN ("They are not here to receive supplies."). In all 9, the target's own log puts it in another room when the SUPPLY arrived. 40 SUPPLYs were accepted. The 13 HARVESTs refused "There is not enough left to take that much." are likely the same class: the observed stock covered the amount asked, and our three harvesters draw on the same node. Together that is about 1.5 refusals an hour fleet-wide. Refreshing the observation after the wait would fix it, but it costs an extra read per turn against the contended DO (Noema#983), so it's left for now.
- **World:** ACTIVE at 23:15Z, sequence 94840, cycle 23370. The INCIDENT watcher is still running.
- **Two more wipes (Noema#986 comment 7247525495):** 21:26Z (5 of 6 members) and 22:36Z (all 6). In each, one member was removed a second time about a minute after re-entering, which fits two compactions close together. D-098 re-entered everyone. The detector now counts 42 resets in 14 events.
- **noema-client#62:** `play()` puts the opening ENTER_WORLD in the report as a bare CommandResult. Noema#987 also got a comment on the CONVERT compute affordance, which ignores the hold.

## 2026-11-29 01:15Z: D-103 reflections restored, HARVEST races

- **D-103 (#255, `e4a9677`): no reflection had been accepted on any unit since 11-26.**
  - **Finding:** the reflect model (`@cf/google/gemma-4-26b-a4b-it`) thinks by default. On a full dossier its reasoning used the whole 1,024-token budget and returned empty text, so `reflect()` got nothing. Every session line still said `"reflection": "rejected"`, the word for a patch that fails validation. The last accepted reflections were m02 at 11-26 11:40Z and m05 at 11-27 09:52Z. Persona versions froze there, and the RSI ratchet only recorded baselines: no candidate, so no tuning for three days.
  - **Fix:** the Worker maps `"thinking": false` on `/reflect` to `enable_thinking: false`, and every AI reply names its `finish` reason. The Orin sends `"thinking": false`. The session line now says `accepted`, `skipped`, `not_due`, `no_patch` or `rejected`.
  - **Worker live:** deployed from the Mac at 01:07Z (version `1cfbaba3`). From the Orin, the real m03 payload with thinking off returned a grounded patch in 1.8 s (95 tokens). Without the field it took 19.7 s and came back empty (`finish: length`). `/usage` still answers, so the bearer and D1 are fine. `/chat` is unchanged: per-turn decisions use Granite and Scout, which don't think.
  - **Canary:** m04 restarted at 01:09:18Z. The stop took 0.21 s with no SIGKILL. Its first full session ended at 01:40Z with `"reflection": "accepted"`: persona v12 and RSI candidate `03935db3`, with a lesson grounded at seq 95566. 0 tracebacks.
  - **Widen** 01:40:54Z to about 01:45Z (m06, m02, m05, m01, m03, maint). Stops took 0.12 to 0.40 s with no SIGKILL. All 7 units are active with 0 tracebacks.
  - **Not our regression:** the pre-#130 payload (persona and actions only) also runs out of tokens 3 times in 3 with thinking on. D-015 verified a valid patch on 11-24 and the Worker was unchanged since 11-25, so the model's behavior on Workers AI changed around 11-26.
- **HARVEST "There is not enough left to take that much.":** 13 since 09:07Z. In 11, another of our members harvested the same node (the exchange-fabricator) between the observation and the send, and took what the observation showed. The other 2 aren't explained by our fleet. The engine refuses when the stock is below the amount asked. That's under one refusal an hour, and it costs a turn but no budget, so it's parked with the SUPPLY case above.
- **m03 after D-102:** 28 idle WAITs since the canary. All were beside other role work, and 26 burned cargo for energy (a refuel), so none were stalls on a hidden REFINE.
- **Upstream at 00:00Z:** Noema#984 and #985 still need code-owner review, and noema-client#58 has no reviewer. No change.

## 2026-11-29 04:56Z: D-104 restricted exits, first RSI promotions, two engine data points

- **D-104 (#258, `5458617`): leave an exit alone after "That route is restricted."**
  - **Finding:** from 01:09Z to 01:30Z m06 sent MOVE east out of relay-quarter 14 times, each refused. An access DENY covered the exit. The engine gates MOVE affordances on energy only, so the exit stayed `available: true`, and `route()` picked the same least recently seen neighbour every turn. The session's rejection rate was 0.438 against the RSI hard-fail limit of 0.15. With candidates live again (D-103), a session like that rolls back and quarantines whatever patch is in canary.
  - **Fix:** a same-room "route is restricted" refusal closes that exit for 4 cycles (`ACCESS_DURATION_CYCLES`). `decide()` hands every route, menu and fallback a copy of the observation without the closed exit. The transition log keeps the raw observation. The turn line carries `avoided_exits`, and a `restricted_exit` line marks each closure.
  - **Replay** over 3,901 MOVEs since 11-27 09:00Z: 14 of the 18 restricted refusals would not have been sent, and no accepted MOVE was blocked.
  - **Rollout:** canary m06 at 04:13:24Z (stop 0.37 s). Its first full session at 04:44Z had 0 tracebacks and 2 rejections. No exit was restricted, so the rule hasn't fired live yet. Widen 04:45:37Z to 04:49:15Z; stops 0.16 to 0.41 s with no SIGKILL; all 7 units are active.
- **RSI after D-103: every member's first candidate was promoted.** By 04:20Z all 7 had run a candidate through the 3-session canary to `PROMOTED`, with 0 rollbacks and 0 quarantines, and each then registered a second candidate. The gate promotes when the canary mean is within 0.08 of the baseline, and the promoted mean becomes the new baseline, so in principle each promotion could ratchet fitness down by up to 0.08. This round it didn't: every promoted baseline is at or above the old one (for example m03 0.5435 to 0.6345, m06 0.51 to 0.59, maint 0.6399 to 0.6399), and m04 has since promoted a second (0.4566 to 0.4725). Session-to-session noise is large, though: m03's three promoted samples were 0.5371, 0.7189 and 0.6476. Watch later rounds for a downward trend.
- **Noema#986, read caching (comment 7250591813):** LOOK, INSPECT and WAIT results are cached in `seen_idempotency` with their full observation, and reads go through the same trim and `save()` as mutations. 15% of the fleet's commands since 11-28 09:07Z were reads (876 INSPECT, 176 LOOK), mostly m05 and m01. Not caching read results would shrink the stored world. Owners' call.
- **Noema#983, position reverts (comment 7250692579):** in 51 of 1,617 accepted MOVEs (3.2%), the next result had the Player back in the origin room. 9 of the 10 "There is no exit" refusals since 11-28 follow one. Also noted: room.frontier-gate lists `north` twice (Transit Ring and Outer Works), and `move north` always takes the first.
- **No agent wipes** since 22:37:33Z on 11-28 (checked at 04:18Z). Corrected at 14:05Z: two more happened minutes later, see the next entry.

## 2026-11-29 14:05Z: D-105 live, D-106 option cap, INCIDENTs 5 to 7, wipes, RSI findings

- **D-105 (#260, `d3e4127`) live on all 7 units.** Canary m04 at 06:02:05Z (stop 0.19 s). Its first session at 06:32Z was accepted with `knob_patch` dwell [2, 1]. Widen 06:34:10Z to about 06:39Z: stops 0.26 to 0.39 s, 0 tracebacks. By 07:40Z every member had an accepted reflection that changed a knob.
- **D-104 fired live once.** m06 got "That route is restricted." leaving relay-quarter east. The `restricted_exit` line closed that exit until cycle 23532, and the next 7 turns carried `avoided_exits` with no repeat MOVE east.
- **D-106 (#261, `7e8d12f`): the options list is no longer cut at 40 in observation order.**
  - **Finding:** in a crowded Civic Exchange the 40 filled with one entry per Player present. m02's usable power CONVERT was past entry 40 on 341 of 346 capped turns (of its last 600), behind per-Player TRADE and SUPPLY entries. m01's AGREEMENT_FORM was past it on all 125 of its capped turns, behind 39 ORG_MEMBER_ADD entries that `refine` then drops.
  - **Fix:** `_options` keeps every entry that passes its checks, up to a 256 safety bound (most observed 148). The model menu is unchanged (24 at most).
  - **Replay** (same process, last 300 turns): m02 26 decisions change, 24 of them fallback turns that now send the power CONVERT; m01 5; the others 0.
  - **Rollout:** canary m02 restarted on `7e8d12f` at 14:05:59Z (stop 1.2 s, no SIGKILL, 0 tracebacks). Its first turns offer CONVERT among its role verbs. Widen after its first full session.
- **INCIDENTs 5, 6 and 7, all clean gates, all fixed with a guarded `restore`.**

  | INCIDENT | Onset (Z) | What came first | Restored (Z) |
  |---|---|---|---|
  | 5 | 08:44:11 | statement timeout, m06 MOVE 08:43:34 | 08:51:41 |
  | 6 | 12:11:54 | `HTTP_520` on m03's HARVEST settle 12:11:31 | 12:24:21 |
  | 6 relapse | 12:27:49 | `HTTP_520` on m06 RECHARGE and m01 WAIT 12:26:1x | 12:29:22 |
  | 7 | about 13:03 | statement timeout, m04 MOVE 13:02:56 | 13:05:31 |

  - `HTTP_520` is a Cloudflare gateway page in front of PostgREST. `rpcFailureCode` turns it into `HTTP_520`, which neither the contention nor the soft set covers, so the world goes to INCIDENT. The refused actions didn't commit (next observations show unchanged budgets).
  - I pushed `d1f98b9` to our PR Noema#985: a bare `HTTP_5xx` now takes the statement-timeout path (resync, stay ACTIVE, `SETTLEMENT_RETRY`), and 4xx, PostgREST error bodies and network throws still fail closed. Worker suite 3050 passed, `tsc` clean. Evidence comment 7256453281. Deploy stays the user's call.
  - Baseline: across 467 five-minute buckets outside incident windows, 0.4% contain a statement timeout.
- **Agent wipes continue (Noema#986, comment 7255318849).** 11-29 04:53:09Z to 04:55:04Z removed all 6, and 06:31:38Z to 06:34:13Z removed 5 of 6. Each time one Player was removed twice in a row right after re-entering. Since 11-28 09:07Z: 93 NOT_IN_WORLD refusals in 8 events. maint was never removed. None since 06:35Z (checked 14:05Z).
- **#194 shadow re-measure posted** (issuecomment-7252297126): since 11-28 20:05Z, 3,668 scored turns, precision 0 and recall 0 (6 false positives, 89 misses). Stage 2 stays gated.
- **noema-client#58 merged** (`2dbe953`); our suite passes against it. The venv stays on 0.2.0 until #60 ships too.
- **RSI findings (no code change yet).**
  - m03's candidate b33ac13c (inspect_novelty_weight -0.05) rolled back on fitness regression (0.5289 under 0.5401) and is quarantined. Working as designed, but the custodian never reads that knob.
  - Knob requests often touch a knob the role never reads (m05 moved inspect_novelty_weight 0.709 to 0.509; only the archivist reads it), or ask past a bound (m04 dwell_before_route -1 at its min, `changed {}`, promoted twice).
  - Rejected reflections: in 46 live probes, 4 (all m06 or m02) put the knob request under a misnamed top-level key (`knobs_deltas`, `knobs`), which `apply_reflection` rejects outright, and 3 more returned no patch.
  - Trait jumps above MAX_DRIFT (for example m01 sociability 0.63 to 0.9 at v53) are Deep Time epoch reversion (T7/#161): 2.8 days of 0.02-per-epoch steps toward the seed while no reflection wrote a version file.
  - Baselines at 13:37Z: m01 0.3923, m02 0.644, m03 0.5794, m04 0.5455, m05 0.6238, m06 0.5936, maint 0.6064.
- **Ops fixes.**
  - At 12:16Z the engine's own admin-login mail never arrived; its fallback sent Supabase's generic "Your sign-in link" mail, whose `token` consumes as `token_hash`. `admin_login.py` (Mac, `~/.config/noema-orin/`) now accepts both templates and tries each new link until one consumes (the newer of two was refused 401 at 12:17Z). Verified at 13:13Z.
  - The incident probe now ignores WORLD_INCIDENT refusals older than the fleet's newest accepted command. Before, a restore was re-reported for up to 3 minutes (false alarm at 13:06Z).

## 2026-11-29 15:10Z: D-106 and D-107 live fleet-wide, all 7 INCIDENTs began with a store refusal
- **D-106 (options list not cut at 40) worked on the m02 canary.** In its first full session on `7e8d12f`, m02 sent 8 power CONVERTs, all chosen by the model. 7 converted 3 cargo into +6 energy and 1 was refused STALE_HEAD. There were 0 `convert_mode` refusals, 0 tracebacks and 0 fallback turns, and energy was 22 at the end. In the 13 sessions before (#421 to #433 in its log), m02 sent 1 CONVERT. The 8 of those that ran their full length sent none and ended with energy 1 to 6. That session scored 0.7167 (CANARY_HOLD against 0.6374).
- **D-107 (#263, `922e8e0`): a session that met a world stop gives no RSI sample, however it ended.** D-101 skipped only sessions whose stop_reason was a world stop. 61 scored sessions in the retained logs had a WORLD_INCIDENT refusal and ended another way (the client's LOOK found the world ACTIVE, or the breaker tripped first). 12 of them were promotions and 5 canary holds. The large gaps are m02 (median 0.1458 against 0.4125 clean) and m05 (0.3027 against 0.5851). The others are within 0.02. Tests: 2, both red on `888490c`; Orin 452 OK.
- **Rollout.** m06 took `922e8e0` at 14:31:18Z (stop 0.17 s). The other six (m03, m04, m05, m01, maint, m02) followed from 15:05:01Z to 15:09:09Z (stops 0.17 to 0.41 s, no SIGKILL), with 0 tracebacks across all 7. All units now run D-106 and D-107.
- **Correction (m01).** The D-106 text said m01's AGREEMENT_FORM was past entry 40 on all its capped turns. Recount: 122 capped turns, all with some AGREEMENT_FORM past 40, and 85 with none in the first 40. Amended in DECISIONS.md.
- **Noema#985 correction posted** (issuecomment-7257792991). All 7 INCIDENTs, not 6, followed a store refusal on a player settle. INCIDENT 1 (11-27 19:45:02Z) followed 2 statement timeouts at 19:44:53Z and 19:44:54Z; we had put it down to #984's tempo race.
  - Lead times from refusal to first WORLD_INCIDENT were 9 to 43 s.
  - Two other timeouts (11-28 07:12:44Z and 20:10:33Z) caused no INCIDENT for our agents. Both had a STALE_HEAD within seconds, which fits #983's S2, where a concurrent lost race clears the INCIDENT.
  - On 11-29 the tempo alarm path was not in play: `player_tempo` was unpinned in the gates.
- **Reflection probe recount.** Across 46 live probes, 39 had the expected keys, 4 used a misnamed knob key (3 `knobs_deltas` on m06, 1 `knobs` on m02) and 3 returned no patch. The knob-key alias is still a candidate fix.
- **World.** ACTIVE since 13:05:31Z. Watcher `7133897ir9` running.

## 2026-11-29 16:10Z: D-108 and D-109 shipped, m02 canary; three RSI rollbacks explained
- **D-108 (#265, `c56fdb5`): a misnamed knob key no longer costs the whole reflection, and a rejected one says why.**
  - From the D-105 restarts to 15:46Z, 41 reflections were asked for: 34 accepted, 6 rejected (m06 5, m02 1) and 1 got no patch.
  - Replaying m06's 5 rejected sessions through the live `/reflect` and the same checks gave 79 accepted of 82, so the outcome varies by call. All 3 refusals used a top-level `knobs` key.
  - Over 136 probes on 11-29, the knob key was misnamed 7 times: `knobs_deltas` 3 and `knobs` 4.
  - Now `knobs_deltas` is renamed and `knobs` dropped, so the persona part survives. The session line carries `reflection_fix`, and on a rejection `reflection_detail` (the check and the key names, never values). Tests: 12, 11 red on `843b1cf`.
- **D-109 (#266, `62e7ad6`): no power CONVERT the hold can't feed.**
  - D-106 put power CONVERT on m02's menu at every generator turn. Of 35 sends from 14:06Z to 15:54Z, 11 were refused BUDGET_EXCEEDED with 0 to 2 cargo in the hold.
  - Six of them fell in one canary session, whose rejection rate of 0.2333 (limit 0.15) rolled back and quarantined m02's candidate at 15:13Z, although that session scored 0.6703 against a 0.6374 baseline.
  - The engine needs 2 SILICA_CELL or 3 occupied cargo. `_convert_has_material` now checks `16 - storage >= 3` when no equipment is worn.
  - Replayed over m02's 34 power CONVERTs with an outcome: main keeps all 34; the fix keeps the 23 that converted and drops all 11 refused for cargo. Tests: 5, 2 red on `c56fdb5`. Orin 469 OK.
- **Rollout.** Orin suite 469 OK on `62e7ad6`, install verified. Canary m02 at 16:05:00Z (stop 0.2 s, no SIGKILL, 0 tracebacks). Widen after its first full session.
- **m04's rollback (14:43Z) traces to the leak D-107 closes.** D-106 doesn't change m04's decisions (0 of 300 in replay).
  - Its candidate before INCIDENT 7 scored 0.5071 and 0.4677. Its third sample was a 4-turn circuit_breaker session during INCIDENT 7 (a WORLD_INCIDENT refusal) that scored 0.6625. That promoted it at a mean of 0.5458.
  - The next baseline, mean(0.4677, 0.6625, 0.5064) = 0.5455, set the regression bar at 0.4655. m04's next candidate averaged 0.457, within its usual 0.43 to 0.51, and was rolled back and quarantined.
  - Under D-107 the 0.6625 sample would not exist, so the bar would have been lower.
- **Kiosk.** The dashboard kiosk is a system unit (`systemctl is-active noema-dashboard-kiosk`, not `--user`). It is active and on screen. Its alert bar lists the m02 and m04 rollbacks above.

## 2026-11-29 18:05Z: INCIDENT 8, D-108 and D-109 fleet-wide, D-107 confirmed live, m04 rolled back again
- **INCIDENT 8 (onset 16:32:12Z) and its relapse (16:41:26Z).** Both were recovered with a guarded `restore` and clean gates.
  - **Onset:** three statement timeouts first, from Aphelia 16:31:38Z, Tallow 16:31:39Z and Vellum 16:31:47Z. That is a 34 s lead. The overview showed revision 52984 equal to the head, nothing unsettled, and settlement DEGRADED. `restore` at 16:35:29Z.
  - **Relapse:** a statement timeout from Perigee at 16:40:42Z, with Rivet's MOVE at 16:40:48Z still accepted; 44 s lead. The overview showed revision 53004 and settlement HEALTHY, which the settle-failure path never leaves behind (see the #985 comment). `restore` at 16:42:19Z. Public status was ACTIVE every 20 s from 16:42:30Z to 16:50:14Z.
  - **Posted** on Noema#985 (issuecomment-7259801796). All eight INCIDENTs since 11-27 began with a store refusal on a player settle.
  - **Production is still the 11-27 build** (`/version` `0d3f69a5`, deployed 11-27 14:25Z from `c13d580`), so neither #985 nor #991 is live.
  - **Watcher false alarm:** restarted right after the restore, the watcher fired at once, on the refusals sent before it (its probe reads 3 minutes back). Restart it with a 150 s delay after a restore.
- **D-107 confirmed live.** 14 world-stop sessions across the 7 units, none scored. Two of them (m02 `duration_elapsed`, maint `circuit_breaker`) would have been scored before D-107.
- **D-108 and D-109 fleet-wide.**
  - Canary m02 16:05Z, widen 16:57:10Z to 17:01:19Z: stops 0.2 to 0.4 s, no SIGKILL, 0 tracebacks, all 7 units active and taking turns.
  - In m02's canary process, power CONVERT reached the menu only with 5 or more cargo.
  - The one refusal (16:10:22Z, 8 cargo showing) followed a HARVEST the engine reverted (Noema#983).
  - In the hour before, on the old code, 7 of 9 power CONVERTs were refused on an empty hold.
  - D-108's fields haven't fired yet; no reflection has been asked for since the widen.
- **m04 rolled back again (18:04Z, `fitness_regression(0.4049<0.4531)`).** It is the same mechanism as at 14:43Z.
  - m04's baseline is mean(0.6625, 0.5064, 0.4303) = 0.5331. The 0.6625 is the third score of a promotion whose session was the 4-turn INCIDENT 7 breaker session. D-107 prevents new samples like it but did not remove this one.
  - Without it, the bar would have been mean(0.5064, 0.4303) - 0.08 = 0.3883, and the candidate (0.4032, 0.4083, 0.4032, mean 0.4049) would have been promoted.
  - Both of m04's rollbacks quarantined the same request, `dwell_before_route` -1 (with different lessons). That knob is already at its minimum of 1, so the request moves nothing.
  - Of the current baselines, only m04 and m02 hold such a sample. m02's 0.6054 is the third score of the promotion at log line 8991, a session with a WORLD_INCIDENT refusal. This is the D-110 slice.
- **Player removals (Noema#986).** Three events after #991 merged: 15:11Z, 15:21Z (the same 5 agents each time) and 16:13Z (all 6). 17 NOT_IN_WORLD refusals in all. Each re-entered on the next turn with default budgets and no lots. Posted on Noema#986 (issuecomment-7259832180).
- **RSI fixes re-scoped.**
  - Of 39 knob requests since D-105:
    - 20 moved a knob the role reads;
    - 13 asked a read knob past its bound and moved nothing;
    - 6 moved a knob the role never reads (m05's `inspect_novelty_weight`, which only the archivist reads, from 0.709 down to 0.259 and back to 0.409).
  - The "no-op candidate" idea is dropped. All 242 accepted reflections in the logs changed traits or lessons, so each candidate tested a real change.
- **Orin cleanup.** Removed 485 stale `/tmp/tmp*` test dirs (57 MB, each holding only `shared/`; no process had them open) and the analysis leftovers. Kept `incident_probe.py`, `ks.py` and the `rr_*` scripts.

## 2026-11-29 19:50Z: D-110 and D-111 fleet-wide, INCIDENTs 9 and 10, outage samples gone, test temp-dir leak fixed
- **Correction to the 18:05Z entry:** m04's second rollback was at 17:59:33Z (the `rsi_state.json` and quarantine mtimes), not 18:04Z.
- **INCIDENT 9 (onset 18:45Z) and INCIDENT 10 (19:21Z).** Both were recovered with a guarded `restore` and clean gates. Posted on Noema#985 (issuecomment-7261328176).
  - **9:** one statement timeout (Rivet WAIT 18:45:23Z), first WORLD_INCIDENT 18:45:53Z (30 s lead). Revision 53434 equal to the head, 0 unsettled, DEGRADED. `restore` at 18:49:03Z; public status ACTIVE on all 21 polls to 18:55:56Z.
  - **10,** 32 minutes after that restore: three statement timeouts in 21 s (Tallow HARVEST 19:21:06Z, Rivet WAIT 19:21:17Z, Perigee HARVEST 19:21:27Z), first WORLD_INCIDENT 19:21:37Z (31 s lead). Revision 53554 equal to the head, 0 unsettled, DEGRADED. `restore` at 19:24:38Z; ACTIVE on every poll after it.
  - All ten INCIDENTs since 11-27 began after a store refusal on a player settle (9 statement timeouts, 1 bare HTTP 520), 9 to 43 s ahead. Production is still `0d3f69a5`; Supabase reported all systems operational.
  - The watcher's floor fix (18:12Z) held: restarted right after each restore, it raised no false alarm.
- **D-110 (#269, `8d6c1ff`): session lines count one session.** Canary m06 from 18:31:22Z (stop 0.37 s). Its first two session lines on the new code: 32 decisions = 31 turn lines + 1 loop break with `memories_recalled` 155 = the turn lines' sum; then 22 = 21 + 1 with 105 = 105. Before, every session after the first in a process carried the running total.
- **D-111 (#270, `c465a3c`): a role sees, and can change, only the knobs it reads.**
  - **Live replay before the widen** (m05's latest full session, 31 turns, live `/reflect`, nothing written): on the old code all 8 of 8 patches asked `inspect_novelty_weight` (+0.1 to +0.15, or -0.1), a knob no speaker code reads, and would have moved it. On `c465a3c` all 8 asked `dwell_before_route` -1, a knob the speaker reads (2 to 1), and none was dropped.
  - Canary m02 from 19:27:35Z (stop 0.34 s), widen to m03, m04, m05, m01, maint and m06 from 19:41:07Z to 19:45:25Z (stops 0.14 to 0.40 s, no SIGKILL). All 7 units active and taking turns, 0 tracebacks.
- **Outage samples left the baselines on their own,** so the planned clean-up slice is cancelled.
  - m04's 0.6625 left its 3-sample window at 18:30:42Z, when a clean BASELINE session (0.4032) pushed it out. Its bar fell from 0.4531 to 0.3666.
  - m02's 0.6054 went at m02's promotion (candidate 0.8329, 0.7088, 0.7825, mean 0.7747).
  - `baseline_provenance.py` at 19:33Z: every baseline sample of every member comes from a session that met no world stop. D-107 keeps it that way.
- **Test temp-dir leak fixed (#271, `5304d5a`).** Three `tempfile.mkdtemp()` calls in `tests/test_offices.py` left a `shared/map.db` dir in `/tmp` on every run, 5 per full suite run. That is where the 485 dirs removed at 18:05Z came from. A full Orin suite run now leaves the count unchanged (38 before and after); the 28 older dirs were removed.
- **Player removals:** none since 16:16Z (0 NOT_IN_WORLD refusals from 16:40Z to 19:32Z).
- **Kiosk:** live at 19:32Z (dashboard 200, kiosk unit active), showing all 6 agents and the INCIDENT alerts.

## 2026-11-29 22:05Z: D-112 fleet-wide, INCIDENT 11 and a relapse, where the refusals charged to a persona come from
- **INCIDENT 11 (onset 20:31Z) and a relapse (20:42Z).** Both were recovered with a guarded `restore` and clean gates. Posted on Noema#985 (issuecomment-7262758216).
  - **11:** one statement timeout (Perigee RECHARGE 20:30:44Z), first WORLD_INCIDENT 20:31:34Z (50 s lead). Revision 53767 equal to the head, 0 unsettled, DEGRADED. `restore` at 20:32:31Z; ACTIVE on all 21 polls to 20:39:24Z.
  - **Relapse,** 10 minutes after that restore: two statement timeouts (Tallow MOVE 20:41:42Z, Aphelia WAIT 20:41:49Z), first WORLD_INCIDENT 20:42:30Z (48 s lead). Revision 53799 equal to the head, 0 unsettled, HEALTHY. `restore` at 20:43:27Z; ACTIVE on all 21 polls to 20:50:16Z.
  - **Correction to the 19:50Z entry:** its "9 to 43 s ahead" holds for the INCIDENTs (9 to 50 s with INCIDENT 11). The relapses led by 44 to 96 s (12:27Z: `HTTP_520` at 12:26:11Z, first WORLD_INCIDENT 12:27:47Z).
  - Supabase reported all systems operational at 21:17Z. The watcher was restarted after each restore and raised no false alarm.
- **D-112 fleet-wide** (canary m06 20:05:41Z, widen 20:39:13Z to about 20:44Z; see its amendment). Every session that carried a store failure since the canary also met a world stop or was cut short by the widen, so none has been scored yet.
- **Where the refusals charged to a persona come from.** Outcome rows of m01 to m06 from 11-28 12:37Z to 11-29 21:14Z, 9,441 turns (maint writes no transition log). 217 refusals had a code `world_code()` doesn't treat as the world's:
  - **58 (27%): the engine undid the previous WAIT** (Noema#983). The WAIT was accepted and its observation showed the refill, and the refused command's own observation has every field the WAIT changed back at its pre-WAIT value: INSPECT for attention 28, HARVEST for free storage 19, MOVE for energy 8, REPAIR 2, MOVE 1. Over WAIT-then-WAIT pairs, where every observation is fresh, 6 of 92 refills were undone.
  - **38 (18%): the engine undid the previous MOVE.** The refusal's own observation puts the agent back in the room it had left: 18 MOVEs refused "no exit" for an exit of the room it had reached, and 20 INSPECT, RECHARGE, HARVEST or REPAIR on a target there.
  - **45 (21%) came back without an observation,** so the engine's text is unknown: CONVERT 17, SUPPLY 14, others 14.
  - **41 (19%): HARVEST "not enough left" on Exchange Fabricator** (`entity.production-node-ewm`, stock 1 to 6). In 38 of them another fleet member's accepted HARVEST of the same node was sent in the 60 s between the agent's observation and its command, mostly m02 and m06 in turn.
  - **22 (10%): route restricted.** D-104 closes the exit after the first one.
  - **13 others.**
  - So 96 of the 217 (44%) are engine reverts no agent could have seen, and 38 more are our own harvesters sharing one small node. The reverts are an engine fix (Noema#983).
- **The model is asked only when a role verb it may pick is on the menu** (last 3,000 log lines per member, about 2,800 turns each). m01 fell back 1,010 times against 2 model turns, m05 2,013 against 15, m06 726 against 795 and m02 310 against 706. In every one of those fallback turns the only role verbs on offer were planner-only: MESSAGE for m01, MESSAGE and ORG_OFFICE_ACT for m05, TRADE for m06, SUPPLY and TRADE for m02. `focus()` hides the idle verbs because a role verb is on offer, then `_ask` hides the planner-only ones, so the model has no role verb to pick and the turn falls back. m03 and m04 never fell back. This is the parked empty-menu change, and it waits on grill Q3.
- **m02's power CONVERTs near the energy cap** (16:05Z to 21:44Z, since the D-109 canary): 74 sends. Below energy 75, 26 were accepted at +6 energy for 3 cargo each. From 75 to 79, 38 were accepted for +100 energy and 111 cargo (at 78, +2 each, 24 times) and 5 were refused. At 78 a CONVERT spends 3 cargo for +2 energy, while a WAIT gets the same +2 from 1 cargo, and the quartermaster's cargo is what it SUPPLYs. Next slice: D-113.
- **maint harvests one unit and burns it straight back.** In its last 400 turns it sent 196 HARVESTs (model) and 204 WAITs. An accepted HARVEST takes free storage from 1 to 0 and energy from 80 to 78, and the next WAIT burns that cargo for +2 energy, back to 80 and 1 free. Neither turn gains anything. maint's mission allows only ENTER, LOOK, INSPECT, WAIT and HARVEST, and it reads only `harvest_batch_target`, so what it should do with a full hold is a role question (open decisions).
- **D-111 live:** four reflections accepted on D-111 code (m02 19:58Z and 21:45Z, m06 21:38Z, maint 21:45Z), and none needed `unread_knobs`. m06 moved two knobs the surveyor reads: `energy_reserve_floor` 4 to 5 and `harvest_batch_target` 6 to 5. Both of m02's used the misnamed `knobs` key, which D-108 dropped (`reflection_fix` has now fired three times: maint 18:33Z and m02 twice). `reflection_detail` hasn't fired.
- **Dashboard:** the "world INCIDENT" alert keys on each member's latest session in `metrics.db`, so after a restore it stays up until each member's next session ends (up to 30 minutes). It had cleared by 21:24Z.
- **Player removals:** none since 16:13Z (0 NOT_IN_WORLD outcome rows from 16:20Z to 21:44Z).

## 2026-11-30 00:25Z: D-113 shipped, INCIDENT 12 during a Supabase Auth outage, five removals
- **D-113** (#275, `bfcc96d`): of two HARVEST nodes that yield the same lot, offer only the deeper. Civic Exchange offers the salvage cache (about 6,504 at 23:24Z) and the Exchange Fabricator (max_stock 9, mean 2.24). The engine credits either as the room's archetype at the node's grade, for the same cost, and the model sees only the labels. Over 9,350 logged observations, replayed through the new `_options`:
  - 562 of 888 pack HARVESTs named the shallower node, all model turns. 47 were refused "not enough left"; the cache drew none.
  - The 434 accepted ones took a mean of 1.47 units; on the kept node, `_harvest_amount` asks 2.23.
  - No menu lost its last HARVEST, and no other option changed.
  - 12 runs of 3 or more back-to-back pack HARVESTs alternated nodes (m02 7, m06 5); on one node each trips the loop breaker on its third turn, as one-node runs already do.
  - Tests: 12, of which 6 fail on `f6ad1d4` by assertion. Mac 507 OK (110 skipped), Orin 507 OK.
- **Canary m02** from 00:04:46Z (stop 0.38 s, no SIGKILL, 0 tracebacks). Its one model HARVEST named the cache. Its first session met INCIDENT 12 and then a removal, so nothing is measured yet. Widen when a canary session runs in an ACTIVE world.
- **INCIDENT 12, onset about 23:30Z, still open at 00:25Z.** The watcher fired at 23:32:56Z.
  - **A different trigger:** no statement timeout or `HTTP_5xx`. From 23:29:43Z to 23:32:22Z, five members' commands failed in the client's transport with no reply (`RETRYABLE_TRANSPORT`: m01 MOVE, m06 HARVEST, m02 SUPPLY, m03 REPAIR, m05 WAIT). m04's RECHARGE was the first `WORLD_INCIDENT`, at 23:30:19Z, 36 s after the first transport failure. No member started a turn between 23:32:22Z and 23:33:42Z.
  - **Supabase Auth on the project was down or slow.** Login attempts timed out from 23:33Z. `/auth/v1/verify` with a junk token timed out at 20 s, or answered 504 after 35 s, from 23:45Z to 00:04Z, then answered 303 in 4.9 s at 00:05:03Z. From 00:11Z to 00:22Z it stayed unreliable: of 12 probes, 4 timed out at 40 s, 2 answered 504 after 35 and 38 s, and 6 answered 303 in 1.7 to 28 s (only 1 under 3 s). The project's REST and storage gateways answered in under 0.3 s when probed at 23:51Z. status.supabase.com showed all systems operational at 23:33Z and 23:47Z.
  - **No admin JWT yet.** The engine's login request and its `/v1/admin/login/consume` both call Supabase Auth. Login attempts at 23:33:07Z and 23:33:51Z timed out at 30 s, and one at 23:40:09Z at 150 s. The one at 00:05:50Z returned ok (the engine always does), but no mail came. Logins are limited to 5 an hour per IP and per email and 4 are used, so the next one waits for 00:34Z, when the 23:33:07Z one leaves the window and a spare stays. Loop `6182083frj` makes that one attempt once Auth answers 303 in under 3 s three times running; then I run the guarded gate. No restore is possible before that.
- **Five more removals (Noema#986).** m01 between 00:05:28Z and 00:08:02Z, m05 and m06 between 00:08:11Z and 00:08:39Z, m02 and m04 between 00:08:49Z and 00:09:32Z (last observation in the world, first one out). Each now sees "Enter the world first." with default budgets (energy 80, storage 16, no lots). m06's hold was nearly full (free storage 2) and m02's held 13 units. m03 was still in the world at 00:21Z. Re-entry is refused while the world is in INCIDENT (m02: `ENTER_WORLD:WORLD_INCIDENT` 4 times). Production is still `0d3f69a5`, so #991's fix isn't live. Report on #986 after the restore, with whether re-entry then works.
- **Revert evidence recounted** for Noema#983 (11-28 12:37Z to 11-30 00:15Z, 9,463 turns, 224 persona refusals): WAIT reverted 57, the Fabricator's stock taken first 47 (the refusals D-113 removes), no refusal text 46, room reverted 37, route restricted 20. Not posted yet; recount the WAIT-pair rate with its denominator first.
- **RSI at 00:03Z:** baselines m01 0.4083, m02 0.7639, m03 0.5878, m04 0.4604, m05 0.605, m06 0.5922, maint 0.6432. Candidates with one session to go: m03 (0.6879, 0.6258) and m05 (0.6206, 0.6286) above their baselines, m01 (0.3915, 0.3915) and m04 (0.4538, 0.455) below. Sessions that meet the INCIDENT aren't scored (D-107).
- **m02's websocket keepalive** timed out once (`ConnectionClosedError` 1011) between the D-112 widen and the canary: one traceback, and the unit kept running.
- _Correction (03:55Z): the login loop that ran from 00:57Z was `273887zaa0` (one attempt every 15 minutes). `6182083frj`, named above, was cancelled before it made an attempt._

## 2026-11-30 03:55Z: INCIDENT 12 was a Supabase Postgres stall; project restarted, world restored, nothing lost
- **Root cause.** The engine's Supabase project (`Noema`, `dezykkherxlaysxyvgbs`) stopped serving database queries from 23:29Z to 02:46Z, and Auth and PostgREST failed with it. From its own logs (read-only through the Management API):
  - Postgres logged its first statement timeout at 23:29:52Z, 9 s after m01's first unanswered command. A checkpoint at 23:33:09Z took write 177.2 s and sync 2.236 s (median from 11-27 to 11-29: 28.4 s and 0.005 s). Two more checkpoints logged a start and none logged a completion until the restart.
  - From 23:29Z to 02:46Z: 510 Postgres statement timeouts; PostgREST 431 `57014`, 267 `PGRST003` (pool acquire timeout) and 999 world-head reads answering 500 or 504; all 17 Auth `generate_link` calls failed (14 with 504 after 10 to 55 s, 3 with 500).
  - The project record read `ACTIVE_HEALTHY` every time I checked (01:35Z to 02:32Z), while its health endpoint reported db, auth, realtime and storage UNHEALTHY and read-only SQL took 11 to 72 s or failed with 544. status.supabase.com showed no incident.
  - Load did not set it off: the gateway saw a steady 204 to 250 requests per 15 minutes from 21:00Z to 23:15Z. Disk was not the limit either: the database is 115 MB on a 2 GB disk with 1.6 GB free.
  - The instance is `nano` (`infra_compute_size`, node `MemTotal` 434 MiB). Fifteen minutes after the restart it had 508 MiB of swap in use, and it kept swapping (268 pages/s in, 444 major faults/s over the next 28 minutes). So memory is the likely limit. `noema-733-acceptance` is `nano` too.
- **Why it froze for 3 hours.** The admin login needs Supabase Auth (`generate_link`, then `verify`), so no admin JWT could be minted and the guarded `restore` could not run. The engine's login request answered `{ok: true}` to every attempt that got a reply. All 12 login requests from 23:33Z to 02:28Z failed (5 by hand, 7 from the retry loop `273887zaa0`), and Auth logged 17 failed `generate_link` calls in that time.
- **Fix.** At 02:42:17Z I restarted the project (`POST /v1/projects/{ref}/restart`, 200). The production database and Auth were down for about 4 minutes; play was already stopped. Postgres was up at 02:46:03Z. The first `generate_link` after it returned 200 in 0.3 s (02:47:36Z), and the login completed at 02:47:52Z. The gateway still answered 503 to world-head reads until 02:52Z, so the 02:47:59Z overview showed `head_present: false`. The gate at 02:55:02Z was clean (status INCIDENT, revision 54367 == head 54367, sequence 104001 == DO, `do_ne_head` false, `head_ne_state_json` false, 0 unsettled). `restore` at 02:55:08Z returned ACTIVE/HEALTHY, and all 21 polls to 03:02:05Z read ACTIVE (sequence 104004 to 104051). No statement timeout since the restart (checked 03:39Z).
- **The five members shown out of the world lost nothing.** After the restore, four `ENTER_WORLD` calls answered "You are already in Perihelion Reach.", and m06 was already in the world on its first post-restore observation. Every member's lots and free storage matched its last observation before 00:05Z (m02 13 lots, m06 98, m03 7). So these were not #986 compaction removals. All 7 units were active, and m01 to m06 had 0 tracebacks since their last start (checked 03:05Z).
- **The earlier INCIDENTs share the cause.** From the full Postgres log (11-27 18:00Z to 11-30 03:00Z), 13 of the 15 INCIDENT and relapse onsets had a Postgres statement timeout between 60 s before and 120 s after our first refused command was sent, 9 to 41 s after it. The other two, INCIDENT 6 and its relapse (11-29 12:11Z and 12:26Z), began with a bare `HTTP_520`; Postgres logged failed WAL archiving at 12:13Z to 12:15Z, between the two. Outside those windows and this stall the log has only 2 statement timeouts in 57 hours. Posted with the timeline on Noema#985 (issuecomment-7268240924).
- **D-113 canary, first ACTIVE stretch** (m02, 02:55Z to 03:33Z, 39 turns): 4 pack HARVESTs, all on the cache, 18 units; 3 treasury HARVESTs; 0 "not enough left"; 1 loop break. Over the same stretch m06, on old code, sent 6 of its 9 pack HARVESTs to the Fabricator. Four turns are too few to compare amounts with the replay (m06's hold is nearly full, so its amounts are storage-bound either way). m02's session that spanned the restore met `WORLD_INCIDENT`, so it isn't scored (D-107); its next one is the first clean session.
- **Open for you:** the Supabase compute size (Open decisions). The project restart is now a runbook step (FACTS).
- _Correction (04:45Z): the restart call went out at 02:42:17Z, not 02:41:19Z. The script printed its start time before a keychain lookup that took about a minute._

## 2026-11-30 04:45Z: INCIDENT 13 (a bare `HTTP_520`), D-113 fleet-wide, RSI decided by sessions in which nothing landed
- **INCIDENT 13, 03:54Z to 04:04Z.** m02's treasury SUPPLY at 03:54:07Z was refused `HTTP_520`; the project's edge log shows the settle RPC answering 520 at 03:54:08.9Z. The first `WORLD_INCIDENT` came 3 s later (m05 ORG_OFFICE_ACT, 03:54:10Z). Postgres logged no statement timeout, only `archive command failed` at 03:54:15Z and 03:54:22Z. Until about 03:58Z the edge answered 520 and 525 to world-head reads, `generate_link` and `/auth/v1/verify`, and from 04:00Z all answered normally. The Postgres node did not restart. This matches INCIDENT 6 and its relapse (bare `HTTP_520`, WAL archive failures), the case #985's `d1f98b9` turns into `SETTLEMENT_RETRY`.
  - The login at 03:56Z failed (`generate_link` 525); the one at 04:03:24Z worked. Gate at 04:03:52Z clean (revision 54565 == head, sequence 104395 == DO, 0 unsettled, settlement HEALTHY). `restore` at 04:03:59Z returned ACTIVE/HEALTHY; all 21 polls to 04:10:53Z read ACTIVE (sequence 104395 to 104446).
  - m01, m04, m05 and m06 again saw "Enter the world first." during it and lost nothing: after the restore the engine answered "You are already in Perihelion Reach." and every member's lots matched its last observation before 03:54Z.
  - D-112's first live case: m02's session that ended on the 03:54:07Z SUPPLY carried `SUPPLY:HTTP_520` and `CONVERT:STALE_HEAD` 2, met no world stop, and was scored 0.7408 (BASELINE).
- **D-113 fleet-wide.** Canary m02 from the INCIDENT 12 restore to 04:16Z: 13 pack HARVESTs, all on the cache, 57 units (mean 4.38), no "not enough left" refusal, 0 tracebacks. Over the same stretch m06, on old code, sent 16 of its 20 pack HARVESTs to the Fabricator. Widened with `rr_d109_widen.sh`, 04:21:44Z to 04:26:02Z: stops 0.16 to 0.35 s, no SIGKILL, 0 tracebacks, every unit took turns.
- **RSI decided by empty sessions (D-114 finding).** During INCIDENT 12, 15 scored sessions ended on the client's circuit breaker with `RETRYABLE_TRANSPORT` and no `WORLD_INCIDENT` refusal, so D-107 did not catch them. In 14 of them every action was refused with `RETRYABLE_TRANSPORT`. They decided:
  - three rollbacks, each patch quarantined: m02 (0.4625 three times against a 0.6839 bar), m06 (0.4625 three times against 0.5122) and maint (0.6392, 0.2625 and 0.2626 against 0.5632);
  - three promotions whose third session was empty: m03, m04 and m05;
  - five baseline samples that are still in the window: m02 1, m04 2, m05 2. m05's baseline is 0.5179 with two of its three samples empty; it was 0.605 before. They leave the window after three clean sessions.
- **Login count corrected:** 12 login requests from 23:33Z to 02:28Z all failed (5 by hand, 7 from the retry loop), as the 03:55Z entry now says.

## 2026-11-30 07:07Z: D-114 canary and first verified off-Orin backup
- D-114 #278 merged `2a1271a` with 11 successful checks. Full Orin suite: 517 OK. Five new tests fail by assertion on the previous code, including the real-client session test. Installed and verified from `/tmp`: `world_refused_all` present and used by players.
- **Rollout verified 07:23Z:** canary completed 30 turns normally, then widen 07:18:14Z to 07:22:41Z. Stops 0.17 to 0.39 s, no SIGKILL, all seven took turns, zero tracebacks. World ACTIVE. New skip rule still awaits a qualifying live outage session.
- m06 canary started 06:46:52Z, stop 0.259 s, no SIGKILL, 19 turns by 07:06Z. Full-session acceptance and widen were pending at the time of this entry.
- D-113 measure, 04:26Z to about 06:43Z: m02's 34 pack harvests and m06's 31 all targeted the salvage cache. Amounts visible in the next observation: m02 29 accepted, 103 units (mean 3.55); m06 28 accepted, 35 units (mean 1.25). m06 had only 1 or 2 free storage at every send, so its yield is storage-bound. Zero "not enough left" observations since the widen across all six transition logs, including m02's rotated segment. Cache stock about 6,131 at 06:43Z.
- First off-Orin backup: `~/noema-orin-backups/20261130T0706Z` on the Mac. Snapshot tool `~/.jcode/scratch/snapshot_minds.py`, also `/tmp/snapshot_minds.py` on Orin. Scope: all seven `mind/` directories, `shared/`, logs and roles.tsv, not member credentials or env files. Nine databases copied with SQLite online backup, not raw WAL files. Each database is consistent individually, not a fleet-wide atomic point. 400 manifest SHA256 hashes and all nine database integrity checks verified after transfer. Private copy only, not a training dataset. Nightly automation remains pending.
- Correction to the older RSI summary: all outage samples had aged out by 06:33Z, after clean promotions on m04, m02, m03 and m05. No state or quarantine was manually edited.

## 2026-11-30 12:12Z: persistent-agency foundation verified, live migration stays blocked

User's November 30 program became D-117 and Orin#292, with dependent implementation tickets #293 through #296. The coordinator and disjoint implementation lanes reproduced proposal-time goal/fact defects, implemented settlement reconciliation and durable identity-bound goals, prepared immutable six-role charters and an opt-in Civic Steward playbook, and added atomic local leases, grounded social evidence, redacted native dashboard and fixture evaluation. Internal founder/persona/Player identity and permission boundaries remain unchanged. The coordinator's standards/spec review and repaired integration findings are recorded in `docs/agency/DELIVERY.md`, not represented as independent code-owner approval.

Integrated implementation `b047d7074426f4fa2452b119c6af4e6b7020efe7`: Mac official-client suite 650 OK with one skip, no-client suite 650 OK with 139 explicit skips, physical Orin isolated-source suite 650 OK with zero skips. The actual-module six-role evaluator passed 48 cases. No fleet installation, restart, charter application or world mutation. Read-only resource sampling describes the currently faulted runtime and cannot establish healthy-fleet performance gains.

The pinned SDK lacks canonical genesis in observations. Public readiness exposes world/genesis but is not automatically an authenticated Player-observation binding. Activation stays BLOCKED rather than trusting local configuration. Public sequence was still 106984 at 12:08Z; Noema#1004 remained OPEN/REVIEW_REQUIRED with green build/regression and no human reviews. Source review, client identity integration, healthy world and explicitly approved canary/migration remain separate gates. Source schemas and tests do not prove live institutional usefulness.

## 2026-11-25 22:45Z: treasury construction live
- Specs#467 merged, then engine Noema#957 deployed as Worker b7ca6c7c (pin #958 merged), then Orin #117 (D-061) and #118 (D-062) live.
- Live: m02 sees "Build a generator for Reach Compact" with the vault at 36. The build hasn't happened yet: the generator costs the holder 8 energy and m02 runs at energy 1 to 3. With an empty hold WAIT rests only to 2, and cargo fuel gives +2 per cargo. This is the same energy ceiling as S19.
- Check after 24h with `fleet.sh 200`, together with the custodian. If no treasury build has happened, the S19 fallback (cargo fuel +3) or a lower holder fuel share is the user's call.

## 2026-11-26 00:22Z
- D-066 incident closed: 22 duplicate Notice offices retired by operator script; home org = 4 offices, all occupied. D-067 (#124) deployed: fallback no longer picks planner-only verbs.
- Next: watch m01 for zero creates; m02 first treasury build; 24h re-measure with `fleet.sh 200 --save` (custodian energy decision, fallback cargo fuel +3).

## 2026-11-26 04:05Z
- D-068 (#126) deployed to m01: the generic fallback's MESSAGE (183 sends since D-067) now becomes WAIT. Zero office creates since the 00:22Z deploy; home org still has 4 offices.
- m02: 2 treasury CONSTRUCTs landed (energy 9->1, `built` facts include generator and storage_bay). Vault is 29.
- Due ~2026-11-27 00:00Z: `fleet.sh 200 --save` custodian-energy re-measure. Fallback plan: cargo fuel +3.

## 2026-11-26 04:36Z
- D-068 verified live: 0 MESSAGE sends, 0 office creates since restart.
- D-069 (#128) deployed to m06: the surveyor now walks (MOVE east/east/south/east after restart). Before: 0/100 role actions, 67% WAIT at energy 80.
- fleet.sh 100 at 04:27Z: role 98/600. m01 has 0 role actions but is correctly idle (org settled). m05 shows MESSAGE 32, which is the speaker doing its role.
- Still due ~2026-11-27 00:00Z: `fleet.sh 200 --save` custodian-energy re-measure.

## 2026-11-26 11:48Z: #130 rolled fleet-wide
- #130 (RSI ratchet, Deep Time Atlas, RFC-0136 RECHARGE, new resident verbs) passed 201/201 on Orin. D-066..D-069 guards intact.
- Canary m03+m06 ran 7 min with no errors (m06 RECHARGE x3), then rolled m01/m02/m04/m05. All 6 active and taking turns.
- Watch (next 24h): SHOUT/BOARD/CONTRACT_POST/COMMEMORATE are model-choosable, not planner-gated. If any agent repeats one more than about 5 times per session, gate it like D-059 (one per fact).
- Watch: RSI autonomous rollback writes `quarantine.jsonl`; `metrics.py` raises `rsi_rollback` alerts.
- Due ~2026-11-27 00:00Z: `fleet.sh 200 --save` custodian-energy re-measure. RECHARGE may change the answer.

## 2026-11-26 12:30Z
- 20-min watch after #130: 0 SHOUT/BOARD/CONTRACT_POST/COMMEMORATE/ATTEST/GOVERNANCE across all 6 agents, so no spam. No quarantine.jsonl and no rsi_rollback alert yet.
- D-070 (#132) deployed to m04: supersede churn (15/30 turns, 103 canned relay-7 revisions) is now one per subject. Verified: 2 supersedes on 2 distinct subjects (relay-7, scar-conduit).
- m05 is mostly fallback MOVE (16/29) and m03 is mostly idle. Look at these next if the 24h numbers stay flat.
- Due ~2026-11-27 00:00Z: `fleet.sh 200 --save` custodian-energy re-measure.

## 2026-11-26 13:14Z
- D-071 (#134) rolled to all 6: the generic fallback is held to the role allow list. m05 had fallen back to ORG_MEMBER_REMOVE x4 and ORG_OFFICE_VACATE x2 on its own Notice office. Checked: still a member, and all 4 offices are OCCUPIED.
- m05's remaining weakness: 209/400 turns are fallback MOVE because notices are planner-gated (one per fact). That is expected, but the speaker wanders. Option: have it idle (WAIT) at civic-exchange instead. Low priority.
- Due ~2026-11-27 00:00Z: `fleet.sh 200 --save` custodian-energy re-measure.

## 2026-11-26 14:25Z: Wave 4 (#136, #137) rolled
- Orin noema-client upgraded 0.1.25 -> 0.2.0 (#136 needs ClientPolicy; 1 test failed on 0.1.25). 211 tests OK on 0.2.0, and live observe works.
- Canary m02+m06 ran 8 min with no tracebacks (m02 did a treasury CONSTRUCT), then rolled m01/m03/m04/m05.
- Watch: shop_planner (stall stocking/listing, equipment upkeep) and the RSI `unequipped_broken_tool_turns >= 12` rollback.
- Due ~2026-11-27 00:00Z: `fleet.sh 200 --save` custodian-energy re-measure.

## 2026-11-27 00:25Z: 24h re-measure
- `fleet.sh 200 --save`: role 211/1200 (was 98/600 at 100 turns). All 6 active, 0 tracebacks, no rsi_rollback.
- Custodian (m03): 82/200 role actions with REFINE 37, and energy <=1 on only 1% of turns. The energy shortage is resolved by RECHARGE and D-063..065, so the fallback plan (cargo fuel +3) is not needed. Closed.
- D-072 (#139) deployed to m01: AGREEMENT_FORM went from 46/200 (mostly NOT_COLOCATED) to 1 per party. Verified: 1 attempt after restart.
- m06: energy <=1 on 32% of turns, idle WAIT with an empty hold. That WAIT refuels it, so it is slow but working. Could RECHARGE-route it.
- m04: 8/200 role actions, mostly WAIT/INSPECT after D-070. Needs a new subject source.
- m02: TRADE 12 (shop) with 1 BUDGET_EXCEEDED. Shop is live.

## 2026-11-27 02:16Z
- D-073 (#141) + D-073b (#142) deployed to m04: published records no longer hold it in place, and evidence INSPECTs skip published subjects. After restart: 5 rooms in 21 turns, 4 role actions (RECONSTRUCT x2, PUBLISH, SUPERSEDE). Before: 1 room and 0 role actions.
- Next candidate: m06 RECHARGE-routing (energy <=1 on 32% of turns).

## 2026-11-27 03:13Z
- D-074 (#145) rolled fleet-wide: low energy with no RECHARGE in the room now walks to the generator room. 25 min after: 0 turns at energy <=1 fleet-wide (m06 was 32%), and m06 did HARVEST 14/20. All 6 active, 0 tracebacks.
- m04 is back to WAIT 12/MOVE 11 with no role actions in this window. Watch: it may have exhausted subjects within reach.
- **Needs user:** PR #144 (AGENTS.md state machine, by scrimshawlife-ctrl) asks to "confirm before we enforce direction" on the G-gate lifecycle order. CI is green and there are no runtime changes. Left open for you.

## 2026-11-27 03:17Z
- #144 merged (recommendation: states-only gate checks, enforce direction later once a G-gate actually moves). `machine.py check` and `docs.py check` OK on main.
- m04 idle is correct world state: all 13 inspectable subjects in reach are published, and its idle turns are planner WAIT/MOVE with no model calls, so they cost nothing. It resumes when new entities or structures appear (m02 builds, m03 repairs). A possible later slice is to allow a re-revision when an entity's condition changes. That needs a condition-change signal, so it is not urgent.
- Fleet healthy: 0 turns at energy <=1, 0 tracebacks, no open PRs.

## 2026-11-27 07:01Z
- New merged PRs #148-#150 (agents docs machine sync, gates D-009..011) are docs only, with no runtime impact and no roll needed.
- D-075 (#151) rolled fleet-wide: the "Ollama fallbacks 140%" alert was a metric bug, since scripted fallback turns were counted as local-model calls. First full sessions after: ollama_fallbacks = 0 on all 6 (Workers AI calls 0-22 per session). The 24h alert clears as old rows age out.
- fleet.sh 200 at 06:17Z: role 232/1200 (was 211). m06 63/200 (was 10) after D-074.
- idle_rate alerts (0.68-0.93) count WAIT/LOOK/MOVE as idle. That is expected given energy-limited roles, not a fault.

## 2026-11-27 08:36Z
- #153 (close SQLite connections in memory_sync/metrics) was merged at 07:29Z but not deployed. Now rolled fleet-wide: 220 tests OK on Orin, all 6 units restarted 08:27-08:34Z, 0 tracebacks.
- fleet.sh 30 right after: role 47/180. m03 REFINE 7 + REPAIR 6. m05 MESSAGE 15. m01/m04 idle, which is expected (org settled, subjects published).
- Watch: m06 shows energy <=1 on 40% of turns in this short window (it was 0% after D-074). The window spans the restart, so re-check with `fleet.sh 100`. If it stays above 20%, look at the D-074 generator-walk path.

## 2026-11-27 08:57Z: D-076 Phase 1 (#169) rolled fleet-wide
- 241 tests OK on Orin from new source. Canary m03+m06 ran 8 min with 0 tracebacks (m06 used FOCUS). Then rolled m01/m02/m04/m05.
- fleet.sh 20 after: role 40/120, energy <=1 on 7%, 0 tracebacks in the player logs. Note: `journalctl --user` has no journal on Orin. Grep `~/noema-players/logs/noema-player@mXX.log` instead.
- Open PRs: only Noema#937 (x402 plan, external author). Its review holds merge on an RFC-0120 conflict and the Noema-Specs `external_crypto_economy` DEFERRED status. Lifting that deferral is a product decision for the user, so it stays open.
- Next: watch the D-076 verbs (SELL_OFFER, CORE_SWAP, contracts, COMMEMORATE) for spam over 24h. Phase 2 (T8-T11) is ready-for-human until Phase 1 soaks.

## 2026-11-27 09:20Z: Phase 2+3 (#171, #172) rolled fleet-wide
- 255 tests OK on Orin. Canary m03+m06 ran 7 min with 0 tracebacks, then rolled m01/m02/m04/m05/maint. All 6 active, 0 tracebacks.
- Inference is still `cloud_first`: `NOEMA_INFERENCE_MODE` is unset and no llama-server unit is installed. The T10 local-first switch, T12 TRT embedder and T14 qualify run all need the physical board setup in `deploy/jetson/` (model download, unit install). That is the next hands-on slice.

## 2026-11-27 10:26Z: open-decision research + local S1 canary
- Noema#937 (x402): research posted on the PR. Noema-Specs COMPLEXITY-DOCTRINE has a "Future-economy hard deferral" that lists x402, USDC and wallets, the PSR campaign repeats it, and paying agents need `third_party_agent_compatibility_at_scale` (BLOCKED on PSR-1, Specs#363 open). It stays parked. Unblocking needs a superseding direction packet from the owner after PSR-1.
- T10 live as a canary: llama-server (CUDA) runs as `noema-llama-server` (enabled, 3.3 GB RAM still free). Only m06 is `local_first`, from 10:14Z. 0 tracebacks. Model calls are rare (most turns are planner), so the server has seen few requests.
- Next: after about 2h, compare m06 `local_s1_calls` and role% against cloud. If it's clean, add local_first to m03/m05 (m05 is the heaviest model user at 45%). Rollback is to restore `m06.env.bak-pre-local` and restart.

## 2026-11-27 11:29Z: local S1 on m03/m05/m06
- m06 ran local_first for 75 min: 0 tracebacks, local_s1_calls 13, and llama-server predicted 413 tokens in total. Model calls are rare because about 80% of turns are planner/idle_skip/fallback, so the cost saving is small but real.
- Added m03 and m05 at 11:06Z. After 20 min: 0 tracebacks, m05 role 20/20, m03 12/20, 3.2 GB RAM free.
- Next: if it's clean after about 6h, add m01/m02/m04 (backups are `mXX.env.bak-pre-local`). Phase 3 T12 (TRT embedder) and T14 (qualify, closes #5 / G-002) remain. T14 can run now that llama-server exists: `python -m noema_orin.qualify`.

## 2026-11-27 11:31Z: #5 qualification receipt (OBSERVED)
- Fix: `jetson_telemetry.py` hardcoded hwmon0/1 and an older GPU load path. On this board (Orin Nano Super, L4T R39.2.2) the INA3221 is hwmon4 and GPU load is at `bus@0/17000000.gpu/load`. With the fix, power reads VDD_IN 6.1 W and the receipt is OBSERVED.
- Receipt `docs/metrics/qualify-20261127T1130Z.json`: llama-server qwen2.5-3b Q4_K_M at 21.9 tok/s, prompt 290 ms, MAXN_SUPER, 3.1 GB available with 6 agents running.
- Still NOT_COMPUTABLE: model_load_s, embed_p95_ms (T12 TRT embedder not built), command_latency_ms. #5 stays open (HOLD, human closes it).

## 2026-11-27 11:46Z: T12 semantic memory canary (m06)
- `noema-embed-server` (bge-small f16 via llama.cpp, #178) is enabled. Qualify receipt now has embed_p95_ms 21.6.
- m06 has `NOEMA_TRT_EMBED_URL` since 11:35Z: 34 facts embedded and 0 tracebacks fleet-wide. fleet.sh 15: role 37/90.
- RAM: 2.5 GB available with both servers and 6 agents running. Don't add a bigger model. Widen the embedder and local_first to the other agents (each agent process is small) only if available RAM stays above 1.5 GB.
- Widening check is due about 17:30Z: m01/m02/m04 local_first, embedder on m03/m05.

## 2026-11-27 12:17Z: D-077 always-on dashboard merged (#186, ready to deploy on Orin)
- Merged on `main` (`bb6db3f`, PR #186, closes #180-#185): stdlib HTTP/SSE dashboard (`127.0.0.1:8787`, `MemoryMax=96M`, `?mode=ro` SQLite, audited controls in `logs/dashboard-audit.jsonl`, Hallmark `noema-ledger-dark` zero-build UI, Chromium kiosk unit `MemoryMax=512M`, `RsiRatchet.can_propose()` pause gate). 258 tests OK + 10/10 CI green; **not yet installed/enabled on the physical Orin**.
- Deploy to Orin (per `FACTS.md` venv `~/noema-players/.venv`): pull/rsync `main`, run `~/noema-players/.venv/bin/pip install --no-deps --force-reinstall .`, copy `deploy/systemd/noema-dashboard.service`, `deploy/systemd/noema-player@.service`, and `deploy/jetson/noema-dashboard-kiosk.service` to `~/.config/systemd/user/`, `systemctl --user daemon-reload`, `systemctl --user enable --now noema-dashboard.service noema-dashboard-kiosk.service`, then `deploy/rolling-restart.sh --apply` when ready to pick up the `noema-player@.service` override hook and `rsi.py` pause check.
- Watch on Orin: confirm `noema-dashboard.service` + `noema-dashboard-kiosk.service` (Chromium on `DISPLAY=:0`) keep free RAM above 1.5 GB alongside `noema-llama-server` + `noema-embed-server` (currently 2.5 GB free); verify `/usr/bin/chromium-browser` exists on L4T R39.2.2 (adjust `ExecStart` if binary is `chromium`).
- Heads-up on `runtime-overrides.env`: `noema-player@.service` loads `runtime-overrides.env` *after* `%i.env`. Leaving it absent preserves the per-agent `m03`/`m05`/`m06` `local_first` canary in `mXX.env`; clicking "Save Runtime Overrides" in the UI sets `NOEMA_INFERENCE_MODE` / `NOEMA_GROUNDED_VOICE` fleet-wide on next restart.
- Optional small follow-up: add `noema-embed-server` (#178) to `ALLOWED_UNITS` in `src/noema_orin/dashboard/controls.py` so the embed server appears in the dashboard's Infrastructure Units strip.

## 2026-11-27 12:45Z: D-077 dashboard installed on Orin
- `noema-dashboard` is enabled and serves 200 on :8787 with a live snapshot (world_seq 84400). The kiosk is skipped because the Orin is headless with no Chromium. Use an ssh tunnel (see FACTS).
- Fix: `test_dashboard` d1 read the real Orin sysfs (GPU 0.0 overrode the fixture's 38.0) after #177. The reader now takes `sysfs_probe` and the test is hermetic. `noema-embed-server` was added to ALLOWED_UNITS. 260 tests OK on Orin.
- New player unit (runtime-overrides.env hook, MemoryMax=160M, about 40-52 MB per agent observed) rolled fleet-wide.
- Merged Specs#477 (docs, watch D8 pass 4) under the merge grant.
- Soak 11:46-12:41Z: 0 tracebacks, m06 has 93 embedded facts, 2.4 GB available. Widening local_first/embedder is still due about 17:30Z.

## 2026-11-27 13:07Z: dashboard diagnosed and fixed on Orin
- Stream replayed history: the SSE feed started each log at byte 0, so viewers saw ORG_CREATE turn 1 from days ago. It now starts at EOF. Offsets were shared across viewers, so two tabs split events between them. Each connection now has its own offsets (test updated).
- MODE showed cloud_first while m03/m05/m06 run local_first. The snapshot now has per-agent `inference_mode` and `semantic_memory` read from mXX.env (only those keys, no token leak, checked). Cards show LOCAL/EMB badges and the header shows `local_first 3/6`.
- Layout: the header clipped PWR/RAM/S1/JWT and the brand text wrapped over 5 lines, and agent cards overlapped in a fixed 3-row grid. The header now wraps, the brand is one line with a humanized org name, and the grid is min-content and scrollable. LOCAL S1 shows "idle" instead of 0 t/s (llama.cpp's gauge is per interval). embed-server is in the infra strip.
- Verified in a browser over `ssh -L 8787` with live data. 260 tests OK on Orin.

## 2026-11-27 13:22Z: dashboard live on the Orin's monitor
- Cause: no graphical session (multi-user.target, gdm disabled) and the #186 kiosk unit needs Chromium, which is not installed. The kiosk was never installed, so the monitor showed nothing.
- Fix: a system unit runs xinit + `deploy/jetson/kiosk.py` (WebKit2GTK, already on the image) on vt1, enabled at boot. Verified from a capture of :0 that the full dashboard is live at 3840x2160.
- Embed server unit trimmed (`-b/-ub 512 -np 1`). RAM is about 1.5 GB available with all services up.
- Widening at about 17:30Z goes ahead regardless of RAM (shared servers): m01/m02/m04 local_first, embedder on m03/m05.

## 2026-11-27 13:43Z: local_first + semantic memory fleet-wide
- All 6 agents run local_first S1 (llama-server qwen2.5-3b) with the bge-small embedder. Done early because the shared servers add almost no RAM.
- 15 min after: 0 tracebacks, embeddings m01 38 / m02 48 / m03 32 / m04 38 / m05 18 / m06 132. fleet.sh 20: m02 11/20, m03 12/20, m05 20/20. m01 is idle as before (org settled). 1.2 GB available.
- Watch: RAM floor. If available stays under 1 GB, set `NOEMA_KIOSK_RELOAD_S` lower or stop the kiosk (`sudo systemctl stop noema-dashboard-kiosk`). Rollback per agent: restore `mXX.env.bak-pre-local`.

## 2026-11-27 14:28Z: dashboard efficiency + legibility pass
- Measured on the Orin. Before: kiosk WebKit 820->980 MB RSS growing, 479 s CPU per 10 min (about 80% of a core). Snapshot 52 KB built per viewer every 4 s, and full DOM teardown each tick.
- After: WebKit 236 MB steady, 3.1 s CPU per 2 min (about 2.6% of a core). Snapshot is cached (repeat GETs take 3-6 ms vs 300 ms). SSE frames are 13-19 KB without the map and 37 KB with it. The map hash ignores seen_seq. RAM available went from about 1.0 GB to 2.2 GB.
- The biggest single win: WebKitGTK paints in software at 4K, so the infinite halo animation and HW-compositing churn drove the CPU. The kiosk now uses HardwareAccelerationPolicy.NEVER and no infinite animations.
- Legibility: role share over the last 50 turns as a big number + sparkline + "last role action N turns ago"; feed collapses repeats (xN) with a ROLE ONLY toggle (kiosk default); alerts tiered crit/warn/expected (idle_rate muted); RAM bar warns under 1 GiB; S1/min and EMB/min chips; fanned agent pins on the map; kiosk hides operator controls.
- Known: "cost: Ollama fallbacks 1681/1525" is pre-D-075 history (last real fallback 06:19Z). It ages out of the 24h window at about 06:19Z on 11-28. No action needed.
- Merged #192 (D-078 opt-in transition log, off by default). It's your call whether to set `NOEMA_TRANSITION_LOG=1`.

## 2026-11-27 14:55Z: C3/C4 deployed, C5 canary on m06
- #204 (consequence model in shadow) and #205 (shadow accuracy in the digest/dashboard) are rolled fleet-wide: 308 tests OK, all 6 active. Both are inert unless the flags are set.
- C5 (#200) canary: m06 has `NOEMA_TRANSITION_LOG=1` + `NOEMA_CONSEQUENCE_SHADOW=1` (backup `m06.env.bak-pre-c5`). In the first 10 min: 3 rows (about 48 KB/row, because the full canonical observation is stored), 0 errors, m06 RSS 31 MB (ceiling 160M).
- Watch: bytes/row is high. At about 6 agents x 250 turns/h that is roughly 70 MB/h before gzip rotation. The rotation cap (16 MB x 32 segments) bounds it at about 512 MB per agent. Check after the 1h soak, then decide on fleet-wide enablement.

## 2026-11-27 15:05Z: approvals applied
- #5/#168 closed. G-002 is APPROVED (gate states allow only BLOCKED/NOT_COMPUTABLE/APPROVED). Receipt `docs/evidence/qualify-orin-20261127T1457Z.json`: 20.6 tok/s, embed p95 12 ms, 5.8 W. #207 and #208 merged, main CI green.
- #4: blocked on a human device-code approval at noema.guru/connect for the isolated world attach (details on #4). The client is now 0.2.0, so re-pin `official_client.py` first.
- #6: still blocked on a Noema-Specs canonical decision for spec 014 (G-001). Operator approval cannot substitute for that.
- Ship command: always `sleep 20 && gh pr checks --watch --fail-fast` and merge only on rc=0.

## 2026-11-27 15:17Z: all gated issues closed under operator approval
- #4 closed by #210 (D-081): `official_isolated.OfficialIsolatedClient` wraps noema-client 0.2.0. A real isolated-world LOOK from the Orin was ok and settled in 272 ms, receipt `docs/evidence/t4-isolated-20261127T1512Z.json`. It used the Admin-minted tester token instead of a device code.
- #6 closed by #211 (D-082) after Specs#479 (ADR-013) scoped spec 014 to a non-canonical `offline.spark.*` chamber. No Spark host is reachable, so there is no chamber run. The CLI `offline-spark` stays REFUSED until one exists.
- Parent #7 closed. Next: C5 soak result (m06), then fleet-wide enablement.

## 2026-11-27 16:02Z: C5 measured, fleet enabled (#200 closed)
- m06 1 h soak: 126 rows/h, 20.3 KB/row (2.56 MB/h per agent), RSS 43 MB, 0 errors. Shadow 31/31 correct, but every case was tn, so there is no rejection signal yet.
- `NOEMA_TRANSITION_LOG=1` and `NOEMA_CONSEQUENCE_SHADOW=1` are now in `~/.config/noema-orin/runtime-overrides.env` (backup `.bak-pre-c5`). All 6 are active.
- Next: once rejections accumulate, re-read the digest for tp/fp. Watch free RAM (1.7 GB).

## 2026-11-28 00:20Z: world-01 auto-INCIDENT recovered
- The hosted world entered INCIDENT on 2026-11-27 at about 19:30Z, right after STALE_HEAD rejections (a settlement commit failed). For about 4.7 h every mutation was blocked, and the fleet only showed "sessions ended early".
- Checked: durable head == DO (rev 45180, seq 86843, unsettled 0). Then ran `POST /v1/admin/lifecycle {"action":"recover"}`, which did a `restore` from the verified head and returned ACTIVE/HEALTHY. Revision advanced to 45195 within 4 min.
- Added a crit dashboard and digest alert: "world INCIDENT: latest session stopped on WORLD_INCIDENT". Root cause is filed upstream on Noema.

## 2026-11-28 01:47Z
- #215 (D-083: the consequence model ignores world-level failures) is deployed. Canary m03+m06 ran 4 min with 0 tracebacks, then rolled the rest. All 6 are active and the dashboard is active. 325 tests OK on the Orin.
- Root-cause fix for the 11-27 incident: Noema#984. A lost settlement race in the tempo alarm now resyncs and stays ACTIVE instead of going to INCIDENT. 3045 Worker tests pass and tsc is clean. It needs a code-owner review (BLOCKED, REVIEW_REQUIRED), and the production deploy is gated on the operator under the Noema grant.
- World ACTIVE/HEALTHY since recovery (rev 45180 to 45396+). The remaining STALE_HEAD rate is about 1 per session.

## 2026-11-28 02:57Z
- Noema#984: fixed the Codex P1 (after a lost race the tempo stayed in RESOLVE with no alarm). Contention now reopens a schedulable COLLECT that keeps the batch, and the retry commits. 5 targeted tests, 3046 suite pass, tsc clean, CI green. It still needs a code-owner review, then an operator yes for the prod deploy.
- World ACTIVE/HEALTHY at rev 45654. All 6 are running full sessions.

## 2026-11-28 03:08Z: upgrade and gap analysis
- `docs/analysis/upgrade-gaps-20261128.md`: 15 ranked gaps with live evidence. Top items: loop-break and planner oscillation (12–27% of turns, up to 33% MOVE reversals), m05 fallback MESSAGE spam (379 per 1000 turns), and m01/m04 with no role work (needs a product call). Also 3.2 GB of llama-server RAM for 0 player calls in 3 h, no push alert for crit, no log rotation, and the transition logs aren't backed up.
- Next: items 1–2 (canary m02 and m05), then 6–7.

## 2026-11-28 03:33Z: open-decisions research
- `docs/research/open-decisions-20261128.md` (engine, Specs and live evidence with file:line citations).
- **Founder idle is an Orin bug.** The engine shows the org treasury only to `OPERATE_RESOURCE_ACCOUNT` holders (`world-actions.ts:1236`). m01 holds none, so `plan_civic_contract` reads treasury 0 and never posts. Verified by replaying it on m01's live observation. Governance and COMMEMORATE wait for menu rows the engine never emits (no affordance row exists).
- Archivist: COMMEMORATE has the same dead check. New evidence appears from harvest scars (3 harvests), lore crystallization (about 20 cycles) and crime residues (12-cycle TTL).
- S19 option B is not needed: cargo fuel is still +2. m03's blocks are missing regional lots and the RECHARGE cap of 10.
- Consent (D-079 open item): strip other Players' message text and handles from transition rows at write time. Anything more needs a Specs ruling.
- Role rooms: close it (Specs reject new rooms, and the engine creates rooms only at genesis).
- Ops: llama `--ctx-size 4096 --parallel 1` (3.1 GB of its buffers are in swap), point `NOEMA_LLM_BASE` at llama-server, then disable Ollama, email crit alerts via AgentMail (the Signal container is unhealthy), re-mint tokens before about 12-24.

## 2026-11-28 04:55Z: second INCIDENT, client ok bug, D-085/D-086
- **Second world INCIDENT** from about 03:13:00Z to 03:46:50Z (34 min). Same signature as the first: `meta.status=INCIDENT` with `settlement_ok=true`, `unsettled_count=0`, and head == DO (rev 45724, seq 87829). It followed 9 STALE_HEAD rejections between 02:35Z and 02:55Z. Recovered with admin `recover` (`recover_mode: restore`), then ACTIVE and rev 45733 within 3 min. Evidence is on Noema#983. That makes two INCIDENTs in about 8 h, and **Noema#984 is still the fix, waiting on a code-owner review** (`partner-agents` or galadriel; admins don't bypass).
- **noema-client 0.2.0 reports world rejections as ok over WebSocket.** `protocol.py:285` sets ok=True whenever an observation is attached, and the Worker attaches one to every rejection (HTTP 200, body ok=false). Checked against the next observation, 144 of 386 mutating turns logged ok were refused. Client fix: **noema-client#58**, CI green and open for review. Until it ships, Orin reads the server's verdict from the frame itself (#221, `masked_rejection`).
- **m05 "MESSAGE spam" was refused, not delivered.** A MESSAGE affordance carries no text, so the engine refused every fallback MESSAGE (111 of 159 checked). D-085 (#222): scripted turns and the model never send a textless MESSAGE, SHOUT or BOARD. The gap analysis is corrected (#223).
- **D-086 (#224):** WORLD_INCIDENT, STALE_HEAD and NOT_IN_WORLD no longer count toward a persona's RSI rejection rate. Otherwise the newly visible rejections would roll back and quarantine any canary mutation during an outage.
- Deployed: m05+m06 canary at 04:31Z (m05 went from a MESSAGE every other turn to 0 in the next 10 turns), then fleet-wide at 04:53Z. 337 tests OK on the Orin.
- **Grill round 1 (Q1–Q6) is still waiting on the user:** founder menu-gap route, treasury sharing, archivist routing, consent scrub, #984 reviewer, token renewal. Round 2 is queued: alert recipient and channel, and the term "cohort" vs the glossary's "Controller group".

## 2026-11-28 05:40Z: ops slices D-087 to D-091
- **D-087 (#226):** a new CI job runs all 337 tests against the production client (noema-client 0.2.0 at `89a1fcac`; every module's SHA-256 matches the Orin venv). The job log shows `client-gated skips: 0`. The loopback proof is re-pinned to 0.2.0 (14/14 on the Orin). execplan/03 T14 is ticked.
- **D-088 (#227):** llama-server now runs one slot with `--ctx-size 4096 --parallel 1 --cache-ram 1024`. Measured: RSS 0.24 GB plus 0.44 GB swap, down from 0.74 GB plus 3.4 GB. System swap fell from 4.1 to 0.7 GB, and a probe answered in 437 ms. Backup: `~/.config/systemd/user/noema-llama-server.service.bak-pre-d088`.
- **D-089 (#227):** `noema-logrotate.timer` runs hourly. A log over 8 MB is gzipped to `.1.gz` (keep 5) and truncated in place, so open descriptors keep working. It is enabled, and the first run rotated nothing (all logs under 8 MB).
- **D-090 (#228):** Ollama is retired. The last-resort fallback uses llama-server's OpenAI route, and units order after `noema-llama-server`. `ollama.service` is disabled and stopped. The 1.93 GB blob is kept, because the GGUF is a symlink into it. Unit backups: `*.service.bak-pre-d090`.
- **D-091 (#229):** a treasury HARVEST asks only for the vault headroom. 24 of m02's 37 had been refused "vault is full": the pack-harvest sizing overrode the playbook's amount (8 at vault 61). Canary m02 since 05:35Z.
- **Another effect of the client bug:** after a refused turn, 0.2.0 hands the next decision the rejection's stripped observation (no organizations, players or services). That was 45% of m05's decisions and 15% of m02's. noema-client#58 fixes it at the source, so its review matters more than it first looked.
- Still open on the user: grill round 1 (Q1–Q6), the #984 reviewer, and a decision on noema-client#58 (or a reviewer for it).

## 2026-11-28 07:25Z: D-092, D-093 and a third INCIDENT
- **Loop-break, re-measured on labelled data.** HARVEST repeats were all vault refusals (fixed by D-091). The MOVE repeats, most INSPECT repeats and 16 of the WAIT repeats happened inside an INCIDENT window. What's left is m04 idling (29 WAIT repeats) and m05 reposting notices. So the planned HARVEST/REFINE exemption isn't supported and was dropped.
- **D-092 (#231): the storefront is where the Compact's stall stands.** m02 reversed 16 of 49 planner moves. A replay through the real playbook showed 18 of 18 inbound reversal moves came from RETURN_STOREFRONT. That rule pulled m02 to `room.civic-exchange`, which has no stall. The Compact's only stall is in `room.archive` (5 live BUY_ORDERs). The map never recorded it because the entity has a label but no `infra_type`. Changes: the map records stalls by label, `storefront_room()` locates the storefront, SUPPLY_PEER runs before the pull, and the pull to an empty storefront needs energy to list. Planner turn lines now carry `step`. Replayed: 7 of 10 reversal arrivals now SUPPLY the custodian.
- **D-093 (#232): one notice per room per world cycle.** The engine keeps one notice per room for one cycle, so 34 of m05's 130 notices only replaced the previous one.
- **Canary:** m02 and m05 run main `2b619de` (D-091 to D-093) since 07:22Z. The other members still run the code they loaded at the 05:23Z D-090 rollout (`ed76405`). D-091 changes only m02's behaviour, so they lose nothing in the meantime. Widen once the m02/m05 evidence looks clean.
- **INCIDENT 3, 07:05:43Z to 07:10:33Z.** The trigger was a settle RPC that failed on a Postgres statement timeout. The turn code was literally `canceling statement due to statement timeout`. This path, unlike #984's tempo race, goes straight to INCIDENT. The gate held (revision 46377 equal to the head, flags false, 0 unsettled), and a guarded `recover` restored the world. It advanced normally afterwards. Evidence and a proposed engine fix are on Noema#983 (comment 7235850321). Scripts: `~/.jcode/scratch/guarded_recover.py` and `overview_gate.py`.
- **Alerting:** a session-scoped watcher polls the Orin turn logs every minute for WORLD_INCIDENT and wakes the operating session. A durable push channel still waits on grill round 2 (recipient and channel).
- **Logs:** transition logs rotate into `transitions-00000N.jsonl.gz`. Analyses that read only `transitions.jsonl` undercount; m05's live segment held 1 of 130 notices.

## 2026-11-28 08:30Z: D-094, engine fix #985, and the 07:13Z transient explained
- **D-094 (#234, `5138d08`) and its amendment (#235, `eb13c57`): no fuel wait for a treasury build the menu hides.**
  - After D-092, 28 of m02's 39 planner turns were WAIT_TREASURY_BUILD_FUEL or COLLECT_BUILD_FUEL.
  - Its memory records all three build classes as built, so `prefer_builds` never offers those CONSTRUCTs and D-061 never fires.
  - The wait, the fuel run and the shared router's WAIT_BUILD_ENERGY now skip built classes.
  - Replay over m02's 49 turns since 07:22Z: those steps fall to 0.
  - On the m02 canary since 08:15:29Z, the first 10 turns were SEEK_CUSTODIAN, SUPPLY, TREASURY_HARVEST and RECHARGE, with no fuel waits and 0 refusals.
- **Open for the user:** the vault sits at 61 of 64, and the engine still offers Compact generator and storage-bay builds. Building a second one of a class is a policy call. D-061 as implemented builds each class once.
- **D-093 canary (m05 since 07:22Z):** 13 notices in 13 distinct (room, cycle) slots, so no repeats. Before the change, 34 of 130 were repeats.
- **m02's SUPPLY FORBIDDEN** was "They are not here to receive supplies" (`world-actions.ts:4910`): the custodian moved between the observation and the act. It isn't a bug (1 of 4 SUPPLYs).
- **Noema#985:**
  - A Postgres statement timeout on the player settle path now resyncs and stays ACTIVE, and the actor gets `SETTLEMENT_RETRY`. That was the INCIDENT 3 trigger.
  - Local result: 3046 tests pass and tsc is clean. CI is green.
  - Review is requested from galadriel-openclaw and partner-agents. Deploying it is the user's call.
- **The 07:13Z transient is explained** (#983 comment 7236596593).
  - Commands interleave inside the world DO across the settle `await`, because there is no mutex.
  - A late failure restores its stale pre-command snapshot over a concurrent commit, which leaves the DO sequence one behind the head.
  - A concurrent lost race's contention branch writes ACTIVE/HEALTHY and clears another command's INCIDENT with no operator recover.
  - Both reproduce on origin/main with the real DO harness. #985 removes the first one for statement timeouts.
  - Suggested to the engine owners: serialize mutating commands per DO, and don't clear an INCIDENT from the contention branch.
- **Unlabelled turns:** `client.play()` raises on a transport drop, so `record_outcomes` never runs for that session. m05 had 162 drops against 241 completed sessions, m01 81 against 311.
- **m05 idles 75% of its turns.** Once its notice slot is used, `focus` strips idle verbs and `_ask` strips the planner-only text verbs, so the model gets an empty menu. The generic fallback then INSPECTs the same entity (`relay-7`) again and again. The local model is healthy: three probes answered in about 2 s.
  - Where an idle speaker should go (a herald patrol) is the same kind of routing decision as grill Q3. It costs energy that an empty hold cannot regain without RECHARGE, so it waits for the user.
- **Rollout (verified):** a full rolling restart onto `eb13c57` (D-091 to D-094) ran from 08:27:39Z (m01) to 08:35:41Z (maint-patrol). All 7 units are active, and the dashboard was restarted (HTTP 200). A kiosk screenshot shows the live panel with UNITS 6/6 and SSE LIVE. The INCIDENT watcher stayed quiet.

## 2026-11-28 08:48Z: D-095, the kiosk banner shows only real alerts
- **D-095 (#237, `841a4fd`):** the per-agent "sessions ended early" alert now leaves out sessions stopped by a world INCIDENT.
  - Before, six of seven units carried it hours after recovery (m01 134/163). 133 of m01's 163 sessions in 24 h had stopped on WORLD_INCIDENT.
  - On the live `metrics.db` the alerts go from 8 to 2: `m01: idle_rate 1.0` and `m04: idle_rate 0.97`. The dashboard shows those muted by design (#203).
  - Deployed, and the dashboard was restarted. The kiosk banner, which showed "ALERTS (6)" at 08:38Z, is clear at 08:47Z.
  - A live INCIDENT still raises the crit banner line, so nothing about outage visibility changed.
- **Still waiting on the user:**
  - Grill round 1 (Q1 founder work route, Q2 treasury figure, Q3 archivist routing (also covers where an idle speaker goes), Q4 consent scrub, Q5 the #984/#985 reviewer, Q6 token renewal) and round 2 (alert channel, "cohort").
  - Deploying Noema#984 and #985.
  - Whether the quartermaster may build a second generator or storage bay (D-094 open item).

## 2026-11-28 09:00Z: D-096 live on m05, noema-client#59
- **D-096 (#239, `6e924ca`):** the speaker's trade digest now names the stall's room. It said "Exchange stall", but the Compact's only stall is in the Archive.
  - Live on m05 since 08:51:54Z. The first digest after the restart (seq 89774) reads "the Compact TRADE_NOTICE: Archive stall: BUY_ORDER(FERROUS_ORE), …". The last one before it read "Exchange stall".
  - Only m05 posts digests, so the other units need no restart. The venv on disk is `6e924ca` for every unit.
- **noema-client#59:** `play()` loses the session's turn results when the transport drops, so those turns stay unlabelled (32 sessions in the last 8 h).
  - Suggested fix: return a partial `PlayReport` with a `TRANSPORT_DROP` stop reason, like the existing `world_incident` and `circuit_breaker` stops.
  - Nothing to change on the Orin until the client exposes the partial report.

## 2026-11-28 09:10Z: D-097 canary, noema-client#60
- **D-097 (#241, `f4a2e53`): CONVERT carries its `convert_mode`.** noema-client 0.2.0 drops the field (it's not in `ARGUMENT_KEYS`), so the engine refused every CONVERT with INVALID_REQUEST. That was 11 CONVERTs fleet-wide, all chosen by the model, including 2 of m02's 3 refusals after the rollout.
  - Canary on m02 and m06 since 09:07Z and 09:08Z. The venv on disk is `f4a2e53` for every unit.
  - The other units keep running `eb13c57` (m05 `6e924ca`) until the canary is checked. Look for a CONVERT accepted, or at least none refused INVALID_REQUEST, then widen the rollout.
  - Upstream: noema-client#60 (add `convert_mode` to `ARGUMENT_KEYS`).
- **Post-rollout refusal check** (outcomes since 08:27:39Z, first closed sessions): m01 1/31 (STALE_HEAD), m02 2/31 (both the CONVERT bug), m03 1/31 (BUDGET_EXCEEDED), m04 0/31. Before D-091 to D-094, 27 of 32 m02 treasury harvests had been refused.
