# Next work — owner-death fixture qualification

Updated 2026-12-05. Historical snapshots are in [RECOVERY-HISTORY-2026-12-05.md](RECOVERY-HISTORY-2026-12-05.md); they are not current activation instructions.

## In progress: v1 architecture work order (updated 2026-12-08)

[V1-ARCHITECTURE-WORK-ORDER.md](V1-ARCHITECTURE-WORK-ORDER.md) is the current plan. D-127 adopts it and D-128 records its architecture. Nothing in it is live; every §8 gate still needs the owner.

**Open PRs awaiting the owner's merge** (no standing grant):
- #391: read-only box verification receipt, D-127 and two FACTS notes. Docs only.
- #392: slice 1 code hygiene. It fixes the TRT port collision (8082 → 8083), adds the `NOEMA_EMBED_URL` alias, and hardens the dashboard (security headers, `?token=` refused). Merging is not deploying; the live dashboard is unchanged until a deploy is approved.
- #406, slice 2 (stacked on #391): Orin ADR 0002, `docs/agency/v1/SPEC.md`, the `SPEC-DASHBOARD.md` v1 amendment, D-128 and this update.
- #416, T-4 (#397), stacked on #414: the turn choice is now `{choice, reason_code}` from one closed enum (`reason_codes.py`, version 1). `local_first` enforces it in the schema, `cloud_first` checks it after the call, and an invalid answer takes the existing `_role_fallback` chain. The session line counts `reason_codes` and `choice_rejected`. No flag (R2 has none).
- #417, T-7 (#400), stacked on #416: the GoalPlanner behind `NOEMA_GOAL_PLANNER=1` (default off).
  - At a goal boundary the model may propose `{goal_id, target, steps, cites, reason_code}`. The boundary is no active goal (at most once per 10 turns), or a goal that has just ended.
  - A validator with ten named rules is the authority. Any rejection leaves the deterministic refresh to decide, as before.
  - The catalog is derived from what `refresh()` already creates and the role allowlist; no charter is written.
  - `AgendaManager.adopt()` never evicts unfinished work. Completion is unchanged (D-117).
  - Proposals are logged privately (0600, bounded); the session line counts `goal_planner` decisions. Doc: `docs/agency/GOAL-PLANNER.md`.
- #407, T-1 (#394): diagnosis of m02 and m03 idle turns, plus the two Controller fixes the owner approved (D-130). m02: an S4 WAIT holds beside its blocked role work for up to `NOEMA_S4_HOLD_TURNS` turns in one room (default 6; 2 restores the old behaviour). m03: without a world map (independent mode), the loop break now explores by its own turn log instead of flipping between two rooms. Closes #394.
- #409, T-10 (#403), stacked on #392: the dashboard's OPERATOR HUB tab. It links out to the hosted `/admin`, `/admin#agent-watch`, `/connect` and `/watch` pages; nothing is framed and no Admin token reaches the Orin. It also adds a read-only hosted health strip, fetched server-side and labelled `TELEMETRY`, and fixes a SIGTERM deadlock that made every dashboard stop wait out systemd's 90 s timeout. Merging is not deploying.
- #410, T-6 (#399): the offline replay harness, `--mode offline-replay` in the benchmark script. It splits by a salted hash of the session and reports held-out schema validity and agreement with accepted outcomes, per-role outcome counts and model share, and journal useful outcomes. It adds the §4.3 additions as their own rubric block and leaves M3 unchanged. Reports hold aggregates only. No fleet rows exist yet because `NOEMA_TRANSITION_LOG` is off (D-080).
- #412, T-2 (#395), stacked on #408: the host-wide class scheduler behind `NOEMA_INFERENCE_SCHEDULER=1` (default off), built as option B (D-129).
  - Every local llama-server call joins one SQLite queue; one call runs at a time.
  - A higher class starts first, and a running call is never cancelled.
  - Each class has a deadline and token cap; a miss makes the caller abstain.
  - T-3's levels gate the classes. Embeddings are recorded, never queued.
  - There are no receipts and `TerminalReservationStore` is unchanged. Operator doc: `docs/agency/INFERENCE-SCHEDULER.md`.
- #413, T-5 (#398), stacked on #412: local reflection runs only with `NOEMA_REFLECT_LOCAL_FALLBACK=1` and the scheduler on, in its `reflection` class (green only, never ahead of a turn). The flag alone no longer reflects on the board (the fleet runs neither). Session lines gain `reflection_route`.
- #414, T-8 (#401), stacked on #413: grounded speech behind `NOEMA_GROUNDED_SPEECH=1` (default off).
  - The model may redraft text a playbook already sends (the notice, the founder's welcome, BOARD) as cited sentences.
  - A validator keeps only sentences tied to fresh facts, naming no unseen Player, within 280 characters. If none survive, the template goes out.
  - Drafts are logged privately; `citation_survival()` is NOT_COMPUTABLE until a resident runs it. Doc: `docs/agency/GROUNDED-SPEECH.md`.
- #415, test hygiene against `main`, test-only. It fixes two flakes:
  - **Receipts** (`test_llama_terminal_receipt`, graceful SIGTERM): it failed CI twice. The child's SIGTERM handler raced a fixed 0.25 s timer.
  - **Reflection session helper** (`test_reflect_thinking`): it failed #414's CI. On a slow runner the first 1.5 s session ends `not_due`, and the helper expected one full session.

  Merging it first keeps the other PRs' CI from flaking. #417 carries the identical helper hunk.
- #408, T-3 (#396): `admission_signals.py`, a read-only sampler that admits by MemAvailable, swap-in rate, cgroup `memory.events`/`memory.current` and GPU load and temperature, with no PSI. Source only; nothing calls it until T-2. A read-only run on the Orin gave GREEN with 28 of 28 signals `OBSERVED`.

**Ticket graph:** Spec #393, tickets T-1 to T-12 (#394 to #405), with native blocking edges. T-1 (#407), T-2 (#412), T-3 (#408), T-5 (#413), T-6 (#410), T-8 (#414) and T-10 (#409) are in review. T-2 follows D-129 (option B: no receipts yet); the receipts, and joining the queue to `ScheduledInferenceExecutor`, are T-13 (#411). T-4 is in review as #416, and T-7 as #417. Next is T-9 (#402) preparation: a batch run plan with exact commands, for one owner approval. T-9's on-device runs themselves are live steps. T-9's on-device runs are live steps. T-11 is under D-125's pause on #194, and T-13 needs that pause lifted. T-12 comes last. A small follow-up once #410 and #414 merge: wire T-6's `speech_citation_survival` to `citation_survival()`.

**T-9 gate (#402), one owner approval for a batch:** every bake-off run disrupts residents. The box receipt (#391) shows MemAvailable at about 1,902 MiB with six residents and the kiosk, against the 1,536 MiB admission floor: roughly 370 MiB spare. The smallest candidate, Qwen3-1.7B Q4_K_M, is about 1.1 GB of weights alone (`INFERRED` from published file sizes), so no candidate server fits beside the residents.

Proposed batch (recommended): one window, candidates one at a time, residents paused for its length.

1. **Downloads** (each one needs approval). GGUFs go to `~/models/cand/`: Qwen3-4B-Instruct-2507, Qwen3-1.7B, Llama-3.2-3B and Phi-4-mini, all Q4_K_M. Qwen3.5-4B+MTP only if llama.cpp support has landed. TensorRT Edge-LLM needs an x86 export host, so it is out of this batch.
2. **Open the window:** `systemctl --user stop noema-player@m01 noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06 noema-llama-server`. Embeddings (:8082) and the dashboard stay up.
3. **Run each candidate.** Start the server inside the D-124 receipt wrapper:

   `~/noema-players/.venv/bin/python -m noema_orin.llama_terminal_receipt --candidate-slot cand-bake-<name> --timeout 2400 --receipt-out ~/noema-bakeoff/<name>.receipt.json -- ~/llama.cpp/build/bin/llama-server -m ~/models/cand/<file>.gguf --port 8091 -c 4096 -ngl 99`

   Then measure it against that server:

   `~/noema-players/.venv/bin/python ~/noema-orin-src/scripts/benchmark_inference_backends.py --mode live --llama-url http://127.0.0.1:8091/v1 --llama-model <name> --rounds 2 > ~/noema-bakeoff/<name>.json`

   Run the §4.2 setting experiments (`-fa on`, KV `q8_0`) the same way on the current Qwen2.5-3B.
4. **Close the window:** `systemctl --user start noema-llama-server noema-player@m01 noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06`.

Not in this batch:
- **Peak RAM under the full six-resident load.** It needs the finalist on the resident server, which is a production model swap and its own gate.
- **GoalProposal validity.** It needs a harness mode that replays goal boundaries (`proposal_validity()` is in #417), after #410 and #417 merge.
- **The Nsight Systems profile.** Whether `nsys` is installed on the Orin is unverified.

**T-1 result (#407):** m02 and m03 idle because the world offers them no affordable role work. Since the 2026-12-07 restart, no resident has recharged: the engine's 3-cycle RECHARGE cooldown meets a world clock that moved about 9 cycles in 3 days, so energy is pinned at 0 to 2 fleet-wide. Two Controller causes made it worse, and both are fixed with fixtures (D-130): the repeat guard walked m02 off S4 work, and m03's map-free loop break always took the alphabetically first exit. A correction: m03's WAITs are no-route WAITs, not S4 as first written. Effect on `useful_outcomes` is `NOT_COMPUTABLE` until a resident runs it.

**Observed 2026-12-08 (`TELEMETRY`, public `/version`):** the hosted Gateway now advertises `official_client: noema-client==0.3.7`, deployed 2026-12-08T08:51Z. The Orin venv runs 0.3.6, and `SUPPORTED_CLIENT_VERSIONS` in `official_client.py` and `official_isolated.py` stops at 0.3.6. The fleet was not changed. Qualifying 0.3.7 under D-126 is separate work.

**Owner decisions pending:**
- Merge #415 first (CI flake), then #391, #392, #406, #407, #408, #409, #410, #412, #413 and #414 (#391 before #406, #392 before #409, #408 → #412 → #413 → #414 → #416 → #417).
- Turning on `NOEMA_GROUNDED_SPEECH=1`, `NOEMA_REFLECT_LOCAL_FALLBACK=1` and `NOEMA_GOAL_PLANNER=1` for residents (after #414, #413 and #417). All three are live changes. The goal planner adds one `goal`-class call at each goal boundary.
- Turning on `NOEMA_INFERENCE_SCHEDULER=1` for the residents (after #412). Check the local turn latency first: the scheduler gives a `turn` call 2 s from queueing, where today it may take up to 15 s. Set `NOEMA_SCHED_TURN_DEADLINE_S` from the measurement.
- Open question O-1 in the v1 SPEC: whether D-124's global single hold covers the separate embed server.
- Noema (different repo, §8.7): is `RECHARGE_COOLDOWN_CYCLES = 3` intended at the current cycle rate, and why do HARVEST stock and the treasury stay empty?
- T-1: approved (D-130). Restarting residents on it after #407 merges is the owner's live step. Open: whether independent residents should get a private per-resident map so D-044 routing works for m03.
- **T-13 (#411):** before receipts are built, record whether D-125's pause on #337/D-124 is lifted (D-129 deferred this; it was option A of O-3).
- **T-9 (#402):** approve the bake-off batch above (downloads plus one paused-resident window), or name a different window.
- Whether to turn on `NOEMA_TRANSITION_LOG=1` for the fleet, so T-6 and T-11 have real D-078 rows (D-080 left it off).
- Live steps already identified, not yet requested: applying `jetson_clocks` or installing `noema-power-profile.service`, and deploying #392 and #409 (the dashboard).

## Verified production state

- m06 Perigee runs approved code `550450e0df1fbddb7506686806d80330ec1e1425` with SDK `a3a43227b983a6ff1dea86c26597741db13959d4`. PID 1148386; zero restarts at the last direct check. First completed session: 27 accepted outcomes, zero failures.
- m04 Vellum remains on approved route source `04f29a1`; no additional resident activation occurred.
- Perigee WAIT 126518 committed cycle 24656. Cantor MOVE 126523 reached Transit Ring; Perigee MOVE 126530 reached Relay Quarter. Head 126544 confirmed Perigee's room. A later read found six more MOVE events, head 126570, and no additional contest since 126188.
- Rivet's independent mode permits model-selected contests. The restrictions were new contest outcomes, not automatic renewal. They expired naturally at cycle 24656. No world access policy was changed.
- Exact paths, rollback, tests and canonical timestamps: [CLOSED-ROUTE-WAIT-QUALIFICATION.md](../CLOSED-ROUTE-WAIT-QUALIFICATION.md).

## Current review queue

The approved recovery stack #374 → #376 → #377 → #378 merged normally, without bypasses, to main `37b3d82`. Post-merge route qualification passed; foundation run 47580103171 passed on unchanged retry. No runtime changes accompanied the merges.

Current task: fix the test-only cleanup race observed in that run's ARM Python 3.12 job. A worker can exit between the identity check and cleanup SIGKILL, raising ProcessLookupError and potentially hiding the original assertion. The fixture now suppresses only that exit race. Regression tests cover preservation of the original assertion, matching-worker signalling, missing/changed identity, and propagation of other signal errors. Original host-exclusion, termination, gate-reopen assertions and deadlines remain unchanged. Four deterministic cleanup regressions passed (the injected exit test failed before the fix). Two full 1091-test attempts each failed at listener.accept before HTTP upload: SIGKILL in the first run (173.496s), SIGSTOP in the review-gate run (129.228s). The VERIFY → REVIEW gate correctly blocked. Logs: /private/tmp/noema-cleanup-check.log and /private/tmp/noema-cleanup-review.log. Earlier attempt stopped under the two-failures contract; user subsequently authorized diagnosis. no PR, merge, runtime change, or deadline relaxation. Full verification remains blocked; no claim that earlier independent deadline/pre-upload timing failures are fixed.

No further merge approval is implied. Current AGENTS.md says no standing grant; historical FACTS.md wording must not bypass it.

## Remaining boundaries

- Source review/merge is separate from runtime activation. Live source remains the approved commit despite later documentation commits.
- No expansion to m02/m03/m05, package publication, access-policy changes, or broad independent acceptance is authorized here.
- WATCH independent ratings, physical-device/assistive-technology evidence and rights evidence remain separate gates.
- Computer-use remains unavailable: Cua Driver did not answer its permission probe; Co-Agent has no local endpoint. Jev's unavailable-driver stop applies to that lane. SSH and Supabase are working.

## Pre-upload diagnosis — 2026-12-05

A focused six-test run reproduced the SIGSTOP pre-upload timeout even without concurrent suites (one real-process test failed; four cleanup regressions passed). Instrumented fixture-only workers localized a failed attempt: worker entry at +0.364s, worker imports at +0.407s, adapter imports finished at +0.741s, then no urlopen before the controller's +0.75s cleanup cutoff. Another attempt produced no worker-entry marker before termination. Successful attempts reached TCP in 0.2–0.7s. Imports alone varied 0.1–0.35s. Evidence: /private/tmp/noema-upload-stages.log and /private/tmp/noema-owner-focused.log. Instrumentation exists only in /private/tmp; no production files changed.

This is startup/scheduling exhausting the existing total request budget, not a listener timeout that should be extended. The five-second accept wait outlives the worker that was already killed at the deadline. Raising accept timeout cannot fix it; resetting the clock after import or retrying until green would weaken the qualification. Do not claim the fixture guarantees HTTP upload under arbitrary host scheduling delay. Preserve the 0.8s total deadline, +0.5s assertion allowance, and host-exclusion assertion.

A second environment attempt used local Docker's existing python:3.12-slim-bookworm image, network disabled, tracked source copied to /work (no bind mount), and exact SDK source on PYTHONPATH. Both real-process tests still failed before upload; all four cleanup regressions passed (6 tests, 11.324s). No timeout, assertion, or production source was changed. The temporary container was removed. The local Docker application was started for this qualification; no production host/services were modified. Stop after repeated failure. Next needed: an independently provisioned runner with adequate scheduling capacity, or an explicitly approved redesign of qualification that retains the original end-to-end deadline test. Do not bypass VERIFY to open a PR merely to obtain CI.

## Independent GitHub qualification authorized

The user explicitly requested GitHub Actions verification. Existing CI and route-candidate workflows now accept manual dispatch with a required exact SHA, rejected before checkout if malformed or stale. Existing push/PR triggers and assertions remain intact. A manual-only job runs the unchanged repository state-machine VERIFY → REVIEW gate with exact client a3a4322 and without the client. No production workflow, secret, deployment, or runtime is used. Branch qualification is pending; do not treat local timing failures as passes or infer merge approval.

## Hosted verification passed — 2026-12-05 23:39 UTC

Commit `ab59b1522acea6e49a2ca3e38c9c9abb34425218` passed both independent hosted workflows:
- Foundation matrix: https://github.com/Zero-State-LLC/Noema-Orin/actions/runs/47583426434
- Exact candidate x86/ARM plus unchanged repository review gate: https://github.com/Zero-State-LLC/Noema-Orin/actions/runs/47583429038
- Wrong-SHA negative dispatch rejected before checkout, all downstream jobs skipped: https://github.com/Zero-State-LLC/Noema-Orin/actions/runs/47583237456

The repository gate ran 1091 tests with the exact SDK source, then 1091 without it (287 expected SDK skips), validated the state machine, and transitioned VERIFY → REVIEW. Four cleanup regression tests include deterministic reproduction of the original masked assertion. AST comparison confirmed the entire owner-death exercise outside finally is unchanged; `git diff origin/main -- src` is empty.

The first hosted attempt caught a workflow placement mistake: adding a fourth, candidate-SDK checkout to the production workflow violated its existing pin-parity assertion. The review-gate job was moved to route-candidate.yml; that assertion was not changed. Local startup timeouts remain an environment qualification limitation, not a claimed production defect fix. Independent hosted qualification resolved the verification blocker without changing timing limits or retrying assertions. Next: review the test/CI-only PR; merge needs separate approval under current AGENTS.md. No runtime deployment is authorized.
