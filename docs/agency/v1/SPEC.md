# v1 agency: three cognition loops, one inference scheduler, the operator hub

Status: SPEC. Intent D-128, under the D-127 work order (`docs/handoff/V1-ARCHITECTURE-WORK-ORDER.md` §3 to §5). The decision record is `docs/adr/0002-v1-cognition-and-scheduler.md`. Baseline `4bb2dd6` (main, 2026-12-08). Spec issue: #393.

This is Controller-local work. It adds no world verb, contract field or authority (OD-11). The hosted Gateway, Durable Objects and Postgres keep theirs, and nothing here changes Noema or Noema-Specs.

## Starting state

Each item is `OBSERVED` on 2026-12-08 unless labelled otherwise. Sources are `docs/evidence/BOX-VERIFICATION-2026-12-08.md` and the cited code.

- **Model share.** Since the 2026-12-07 restart, the model decided about 15% of fleet turns (446 of 2,927), all of them m06's. m01, m04 and m05 run 99 to 100% on the deterministic planner, so the model is never asked.
- **m02.** Since the restart, m02 has no model turns and no fallbacks: planner 37%, idle_skip 35%, loop_break 26%. Its earlier fallbacks (4,936 in the current log) all predate the restart. Their cause is `NOT_COMPUTABLE` because that code no longer runs.
- **m03.** Since its last start, m03 (independent mode) spends every turn in `idle_skip` or `loop_break`, with no planner turns.
- **Independent-mode reflection.** Independent mode drops hosted reflection, and `NOEMA_REFLECT_LOCAL_FALLBACK` defaults to `0` (`orin_adapter.py`, `reflect()`). Independent residents therefore do not adapt.
- **Unscheduled model calls.** Outside `--agency-phase2`, production `_chat` calls llama-server directly through `_chat_unadmitted` (`orin_adapter.py`, `_chat`). `ScheduledInferenceExecutor` (`inference_backend.py`) serves only the benchmark harness. #337 receipts, fairness and the memory budget therefore cover only part of the load.
- **PSI.** `CONFIG_PSI` is not set. `psi_pressure_route` (`rollout_runtime.py`) correctly leaves routing alone when PSI is not `OBSERVED`, so on this kernel nothing gates on memory pressure except the phase-2 `mem_avail_mib` floor.
- **The turn choice.** The turn choice returns `{choice, why}`, where `why` is free text of at most 80 characters (`llm_client.py`, `build_choice_schema`).
- **Prompt cache.** `INFERRED` from llama-server metrics: the prompt cache already serves about 93% of prompt tokens.

## Behaviour contract

### R1. Diagnose before tuning (T-1)

Find why m02 and m03 get no role work on most turns. That means finding why the planner has no proposal and no role verb is on offer (`idle_skip`), and what trips `loop_break`. Use the logs, a fixture that reproduces each cause, and the code path. Fix it if the fix is source-only. Report each cause `OBSERVED` with the evidence, or `NOT_COMPUTABLE` with what is missing. m02's pre-restart fallbacks are history and stay `NOT_COMPUTABLE` unless the old code is recovered. The model-decided share is not compared across releases until this is done.

### R2. Typed turn choice (T-4)

- The turn call returns `{choice, reason_code}`. `reason_code` comes from one closed, versioned enum defined in one module. The initial set is `role_work`, `goal_step`, `need`, `social`, `explore`, `vary` and `wait`.
- In `local_first` the JSON schema enforces the enum. In `cloud_first` the result is validated after the call.
- An invalid choice or code goes to the existing `_role_fallback` chain, unchanged.
- Reason codes are counted per role and per resident. They are never sent to the world.

### R3. One scheduler for every model call (T-2)

- **Routing.** Turn, goal, speech and reflection calls, and the embedding calls, go through one scheduler seam built on `ScheduledInferenceExecutor`. This holds with `--agency-phase2` on or off.
  - *As built by T-2 (D-129).* `ScheduledInferenceExecutor` needs `TerminalReservationStore`, which D-129 leaves unchanged. So T-2 ships a host-wide SQLite class queue in front of the local llama-server calls, and joining it to the executor is part of T-13 (#411). Cloud calls are not queued, and the test-only phase-2 exec worker is not covered.
- **Flag.** The seam sits behind `NOEMA_INFERENCE_SCHEDULER=1`, which defaults off. With it off, behaviour is unchanged.
- **Classes.** These are the priority classes, highest first. The numbers are starting values that the bake-off (R10) re-derives.

| Class | When | Deadline | Token cap |
|---|---|---|---|
| `survival` | A turn choice made while one of the resident's survival gates is active (today the energy reserve floor, `rsi.py`, `plan_equipment_step`) | 2 s | 60 |
| `turn` | Any other turn choice | 2 s | 60 |
| `goal` | A GoalPlanner proposal (R6) | 6 s | 400 |
| `speech` | A grounded speech draft (R7) | 6 s | 200 |
| `reflection` | Session-end reflection (R5) | 30 s | 240 |
| `batch` | Offline evaluation run on the board | 120 s | 512 |

- **Ordering.** A queued higher class always starts before a lower one. A running call is never cancelled to make room, because llama.cpp runs one slot. `reflection` and `batch` start only when the queue is empty and admission (R4) is green.
- **Deadlines.** A call that misses its deadline ends and its caller abstains. A deadline miss is never a free action.
- **Receipts (T-13, #411; D-129).** Every call ends in a #337 terminal receipt, and an HTTP 200 without a committed `COMPLETED` does not count. A deadline miss writes a durable `FAILED` receipt under D-124. This is deferred: T-2 ships without it and leaves `TerminalReservationStore` unchanged.
- **Fairness.** Jain's index is reported per resident and per class over a rolling window.
- **Embeddings.** See open question O-1 on how they interact with the single hold.

### R4. Admission on real signals (T-3, #336)

- **Signals.** Admission reads signals the stock kernel has, without root:
  - `MemAvailable`
  - cgroup v2 `memory.events` (`high`, `oom`, `oom_kill`) and `memory.current` for each unit
  - the swap-in rate from `/proc/vmstat` `pswpin`
  - GPU load and temperature from sysfs

  Each signal is reported as `{name, value, unit, status, read_at}` under its real name.
- **States.** The thresholds for green, amber and red are configurable.
  - Amber stops `reflection` and `batch`.
  - Red admits only `survival` and `turn`.
  - A signal that cannot be read is `NOT_COMPUTABLE` and counts as amber, never green.
- **PSI.** Substitute signals never fill `psi_*` fields. PSI stays `NOT_COMPUTABLE` until a `CONFIG_PSI=y` kernel built from the exact BSP is qualified on a non-resident target, which is an owner gate.

### R5. Local reflection (T-5)

- **Routing.** When hosted reflection is unavailable, which is always the case in independent mode, `reflect()` runs on the board in the `reflection` class. It runs only at session end and only on green admission.
- **Flag.** It stays behind the existing `NOEMA_REFLECT_LOCAL_FALLBACK=1`; there is no new flag.
- **Ratchet.** The RSI ratchet is unchanged: role knob admission, canary, rollback and quarantine.

### R6. GoalPlanner (T-7)

- **Trigger.** The GoalPlanner runs at goal boundaries: a goal completes, is blocked or expires, or the agenda is empty.
- **Input.** It sees:
  - the role's goal catalog
  - the current agenda
  - the eligible facts, each with its ID and age
  - the recent settled outcomes
- **Goal catalog.** The catalog is derived from the existing charter objectives and agenda goal kinds. If a charter needs an explicit catalog, that is a versioned charter config change through `charter_migration`, and the migration defaults to a dry run.
- **Output.** A schema-constrained `GoalProposal` with these fields:
  - `goal_id`, from the catalog
  - `target`, where the goal requires one
  - `steps`, a list of known playbook step IDs for the role
  - `cites`, a list of observation or fact IDs
  - `reason_code`
- **Validation.** The validator rejects any of these:
  - a goal outside the catalog or the role allowlist
  - a missing target the goal requires
  - an unknown step
  - a cite that does not exist, is not eligible, or is older than its freshness limit
  - a duplicate of a pending one-shot

  A rejected proposal falls back to today's deterministic `AgendaManager` selection.
- **Flag.** `NOEMA_GOAL_PLANNER=1`, default off.
- **Completion.** Completion rules are unchanged (D-117). A planned goal completes only on its matching settled outcome plus canonical evidence.

### R7. Grounded speech (T-8)

- **Scope.** Drafting applies only where a playbook already sends text for MESSAGE, NOTICE or BOARD.
- **Input.** The model sees the playbook's intent, its existing template text and the eligible facts with their IDs.
- **Output.** `{sentences: [{text, cites}]}`.
- **Validation.** The validator drops any sentence that:
  - has no cite
  - cites a fact that is stale or not eligible
  - names a Player who is not in a cited fact
  - goes past the verb's existing length limit

  If no sentence survives, the playbook sends its existing template text unchanged.
- **Existing rules kept.** D-085 still holds: the model never picks a textless social verb. D-093 still holds: one notice per room per cycle. The social cooldowns are unchanged.
- **Flag.** `NOEMA_GROUNDED_SPEECH=1`, default off.

### R8. Private cognition

GoalProposals, speech drafts, reason codes paired with prompts, and reflection inputs are private cognition (Noema-Specs ADR-0002).
- They are stored under the resident's `mind/` directory with mode `0600` and a size bound.
- They are kept out of `memory_sync`, public receipts and telemetry. Only aggregate counts appear there.
- The dashboard shows aggregates only: acceptance and rejection counts by rule, and validity rates. It never shows a prompt, a draft, a reason text or a memory.

### R9. Evaluation (T-6)

- **Offline replay.** An offline replay harness runs over held-out D-078 transitions. The held-out split is fixed by a hash of the session ID and recorded with each run. It reports:
  - agreement with accepted outcomes
  - JSON schema validity
  - GoalProposal validity
  - speech citation survival
- **Success metric.** The success metric is canonical `useful_outcomes` per closed session per role (`compute_useful_outcomes`, D-125). It is reported with the full denominators (accepted, refused, unknown, blocked, expired) and the model-decided share.
- **Resources.** Each run also reports peak RAM under six residents plus the kiosk, and joules per useful outcome where the INA3221 rails can be read.
- **Not success.** Fitness, action counts and token counts never count as success.
- **Rubric.** The harness extends the rubric in `live-orin-benchmark-20261203.json` with the three §4.3 additions.

### R10. Bake-off and profiling (T-9)

- **Candidates.** The candidate list and rules are the work order's §4.3, and the llama.cpp setting experiments are §4.2. Each is measured on the R9 rubric.
- **Profiling.** One Nsight Systems profile of a six-resident window is captured as a receipt.
- **Where runs happen.** Runs use non-resident `cand-*` slots only, so residents are not disrupted. Every on-device run is a live step under the work order's §8.1, unless the owner approves a batch.
- **Third-party figures.** They stay `INFERRED` until reproduced on this board.

### R11. Operator hub (T-10)

See the v1 amendment in `SPEC-DASHBOARD.md`. In short:
- **Operator panel.** It links out to the hosted admin pages. There is no iframe, no proxy and no Admin token on the Orin.
- **Kiosk.** The kiosk shows the links as text, with an optional QR code.
- **Health strip.** A read-only hosted health strip is fetched server-side.
- **Architecture views.** Each loop's own ticket adds its aggregate view: the scheduler queue and classes, receipt states, GoalPlanner rejections, the memory budget, joules per outcome, and the model and runtime in use.

### R12. #194 and the training export (T-11)

- **#194.** Finish the Stage 1 shadow report (D-121: matched Brier scores per action). Add free labels from pre-flight `BUDGET_EXCEEDED` and `INVALID_PROPOSAL` blocks. Then write the Stage 2 decision packet with the measured preventable share and the precision and recall per verb. Stage 2 itself is an owner gate.
- **Training export.** An off-device export of accepted-outcome transitions, with other Players' message text and identities stripped until Noema-Specs rules on consent (D-079). Training on, or running, a fine-tuned model is an owner gate.

### R13. v1 hardware qualification bundle (T-12)

Assemble `docs/evidence/V1-HARDWARE-QUALIFICATION.md` and a JSON receipt per work order §6. Every item is one of three things: `OBSERVED`, `NOT_COMPUTABLE` with a cause, or explicitly owner-gated. The owner is asked once for the bundled live steps.

## Ticket graph

| Ticket | Issue | Blocked by |
|---|---|---|
| T-1 Diagnose why m02 and m03 get no role work | #394 | none |
| T-2 One scheduler seam for every model call | #395 | none |
| T-3 Admission on real signals (#336) | #396 | none |
| T-4 Typed turn choice with closed reason codes | #397 | T-1 |
| T-5 Local reflection through the scheduler | #398 | T-2, T-3 |
| T-6 Offline replay and evaluation harness | #399 | none |
| T-7 GoalPlanner | #400 | T-2, T-4, T-6 |
| T-8 Grounded speech | #401 | T-2, T-6 |
| T-9 Non-resident bake-off and profiling | #402 | T-6 |
| T-10 Operator panel and hosted health strip | #403 | none |
| T-11 #194 Stage 1 report, Stage 2 packet and stripped training export | #404 | T-6 |
| T-12 v1 hardware qualification bundle | #405 | T-1 to T-11 |
| T-13 D-124 terminal receipts for the scheduler (D-129) | #411 | T-2 |

T-1, T-2, T-3, T-6 and T-10 can start in parallel.

## Validation and delivery

- **Tests.** Tests are written first, through public seams. The fixtures cover:
  - every validator rule, each with a rejecting case
  - deadline misses and receipt states
  - class ordering under a full queue
  - admission states with unreadable signals
  - that private files keep mode `0600` and stay out of `memory_sync`
- **Flags off.** With every flag off, behaviour must be unchanged. The existing suites prove this.
- **CI and the board.** `bash scripts/check.sh` is the gate. Changes that touch the runtime path also need physical-Orin isolated-source tests with zero skips.
- **Each ticket ships as its own PR**, with a `DECISIONS.md` entry where it decides something.
- **Not authorized here.** A green suite does not authorize activation. Live installs, flag changes on residents, model swaps, merges, the #310 canary, #194 Stage 2, kernel work and #337 closure stay owner gates (work order §8).

## Open questions for the owner

- **O-1. Embeddings under the single hold.** D-124 allows at most one `RESERVED` or `RUNNING` hold across all keys. Taken literally for the separate embed server, a 25 ms embedding would wait behind a chat call of several seconds. Until the owner rules, the scheduler counts and times embedding calls in an `embed` class but does not take the global hold for them. Chat calls keep the hold exactly as D-124 says.
- **O-2. Consent for training rows.** D-079 leaves open whether rows containing other Players' content may be used for training. That is Noema-Specs' call. Until it rules, R12 strips that content.
- **O-3. T-2's receipts against D-124 and D-125.** Resolved by D-129: the owner chose option B. T-2 builds the scheduler without receipts, and the receipts move to T-13 (#411). T-13 still needs the owner to record that D-125's pause on #337/D-124 is lifted.
