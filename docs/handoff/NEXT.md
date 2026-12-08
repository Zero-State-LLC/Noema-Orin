# Next work — v1 work order and CW-3 rollout

Updated 2026-12-08. Historical snapshots are in [RECOVERY-HISTORY-2026-12-05.md](RECOVERY-HISTORY-2026-12-05.md); they are not current activation instructions.

## In progress: v1 architecture work order (updated 2026-12-08)

[V1-ARCHITECTURE-WORK-ORDER.md](V1-ARCHITECTURE-WORK-ORDER.md) is the current plan. D-127 adopts it and D-128 records its architecture. Nothing in it is live; every §8 gate still needs the owner.

**Merged to `main` on 2026-12-08.** The owner's words, verbatim: "Yes, merge in order". All were squash-merged in this order:

| PR | What | Commit |
|---|---|---|
| #415 | Two CI flake fixes (receipts SIGTERM, reflection session helper) | `2e90abd` |
| #391 | Read-only box verification receipt, D-127 | `62ee097` |
| #392 | Slice 1 hygiene: TRT embed port 8083, `NOEMA_EMBED_URL`, dashboard headers, `?token=` refused | `e450f6d` |
| #406 | Orin ADR 0002, `docs/agency/v1/SPEC.md`, D-128, D-129 | `6bd4539` |
| #407 | T-1: S4 hold and map-free loop break (D-130) | `36505cc` |
| #408 | T-3: admission on real kernel signals | `fd6d166` |
| #409 | T-10: operator hub tab and hosted health strip | `623776e` |
| #410 | T-6: offline replay harness | `871ea59` |
| #412 | T-2: host-wide class scheduler (`NOEMA_INFERENCE_SCHEDULER`, off) | `daa7c70` |
| #413 | T-5: local reflection only through the scheduler | `1cca6ec` |
| #414 | T-8: grounded speech (`NOEMA_GROUNDED_SPEECH`, off) | `62b22cc` |
| #416 | T-4: `{choice, reason_code}` turn choice | `fa1c1bc` |
| #417 | T-7: GoalPlanner (`NOEMA_GOAL_PLANNER`, off) | `795a3d5` |

How the merges were checked:
- **One integration gate first.** Before merging anything, every branch was merged in this order into one local tree, and the full gate ran on it: 1335 tests OK with `noema_client`, and OK without (315 skipped). Final `main` is byte-identical to that tree.
- **A cross-PR break it caught.** T-6's schema test checked the pre-T-4 `{choice, why}` shape. The fix is test-only and went in with #416.
- **Conflict resolutions.** These were only append-only `DECISIONS.md` entries and adjacent additions in `orin_adapter.py`, `players.py` and `docs/DASHBOARD.md`. Each resolved branch passed its tests before it was merged.

**A follow-up, merged after the stack.** The owner's words: "Yes, merge both" (#419 and this hand-off, once CI was green). #419 (`995255f`) feeds T-6's replay from the T-7 and T-8 private logs. Its gate ran 1338 OK, then 1338 OK (315 skipped), and its CI passed 17 checks with 1 skipped. T-4 (#397) and T-10 (#403) are closed, with evidence comments.

**Deployed 2026-12-08, every v1 flag off** ([receipt](../evidence/DEPLOY-MAIN-2026-12-08.md)). With the canary pins retired, all eight units run `main` (D-131).

**Ticket graph:** Spec #393, tickets T-1 to T-12 (#394 to #405), with native blocking edges. T-1 to T-8 and T-10 are merged. T-2 follows D-129 (option B: no receipts yet); the receipts, and joining the queue to `ScheduledInferenceExecutor`, are T-13 (#411). T-9's batch plan is below; its on-device runs are live steps. T-11's code is merged (#438, `9f4511b`), and its Stage 1 report and Stage 2 packet are in `docs/evidence/` (T-11 below). D-125 pauses #194 **Stage 2** only, not the Stage 1 report, the packet or the export code (decision brief §5). T-13 needs D-125's pause on #337/D-124 lifted. T-12 comes last. T-6's harness now reads `proposal_validity()` (T-7) and `citation_survival()` (T-8) from the fleet's private logs (#419, merged as `995255f`). Both rates stay `NOT_COMPUTABLE` until a flag is on for a resident.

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
- **GoalProposal validity for a candidate model.** `--mode offline-replay` reports the fleet's own rate once the planner is on (#419). Scoring a candidate needs a harness mode that replays goal boundaries.
- **The Nsight Systems profile.** Whether `nsys` is installed on the Orin is unverified.

**T-1 result (#407):** m02 and m03 idle because the world offers them no affordable role work. Since the 2026-12-07 restart, no resident has recharged: the engine's 3-cycle RECHARGE cooldown meets a world clock that moved about 9 cycles in 3 days, so energy is pinned at 0 to 2 fleet-wide. Two Controller causes made it worse, and both are fixed with fixtures (D-130): the repeat guard walked m02 off S4 work, and m03's map-free loop break always took the alphabetically first exit. A correction: m03's WAITs are no-route WAITs, not S4 as first written. Effect on `useful_outcomes` is `NOT_COMPUTABLE` until a resident runs it.

**Observed 2026-12-08 (`TELEMETRY`, public `/version`):** the hosted Gateway now advertises `official_client: noema-client==0.3.7`, deployed 2026-12-08T08:51Z. The Orin venv runs 0.3.6. Source support for 0.3.7 is in (#437; item 8 below); the fleet was not changed.

**Owner decisions pending:**
- **Done: `main` (`da8b032`) deployed to the Orin, 2026-12-08, every v1 flag off.** The owner's words: "Yes, deploy main". The receipt is [DEPLOY-MAIN-2026-12-08.md](../evidence/DEPLOY-MAIN-2026-12-08.md).
  - **Pins retired the same morning.** The owner's words: "Yes, retire the pins". All eight units now run `main` from the shared venv with `noema-client` 0.3.6 (D-131).
  - Every unit took a turn after its restart, with no tracebacks.
  - The canary drop-ins are backed up in `~/backups/canary-dropins.20261208/`.
- **Standing grant (D-135, 2026-12-08).** The owner said "yesses are granted". AGENTS.md's "Standing grant" section lists what is pre-authorized: merging my own green PRs, deploying merged `main` with flags off, and CW-3's rollout and stop rule. It also lists what still needs a yes each time: other runtime flags, posting outside the repo, and downloads.
- **Every open decision is researched, with a recommendation, in [DECISION-BRIEF-2026-12-08.md](DECISION-BRIEF-2026-12-08.md).** In brief:
  1. **World clock (highest leverage).** The cycle advances only when every present Player has WAITed (RFC-0019 quorum), so the fleet's own non-WAIT turns hold back RECHARGE and HARVEST regen. Spec written (D-132): #422, `docs/agency/cycle-wait/SPEC.md`. Tickets: #423 (CW-1) and #424 (CW-2), both startable; #425 (CW-3) is the owner-gated rollout. Today m04 alone holds cycle 24670 with an INSPECT loop (#426). CW-1 (#428, `abc96ff`) and CW-2 (#429, `1114be6`) are merged, and main CI is green on both. `1114be6` is deployed to the Orin with the rule off (D-133, [receipt](../evidence/DEPLOY-CYCLE-WAIT-2026-12-08.md)). CW-2's first reading (`TELEMETRY`): cycle 24665 was held 130,288 s with m06 the last to WAIT, and every accepted RECHARGE and HARVEST in the last 24 h came after 16:30Z. `maint` got its own `maint-overrides.env` (#431) and its transition log is on (D-134, [receipt](../evidence/MAINT-TRANSITION-LOG-2026-12-08.md)), so CW-2 now measures all seven Controllers. The 24 h "before" window runs 2026-12-08T20:32Z to 2026-12-09T20:32Z. After it:
     - A one-time scheduled task (`noema-cycle-wait-before-reading`, on this Mac, 2026-12-09 20:40Z) writes the before reading as a PR and does not merge it.
     - The next attended session merges that PR, then turns the rule on: `NOEMA_CYCLE_WAIT=1` in both `runtime-overrides.env` and `maint-overrides.env`, with one rolling restart of all seven. D-135 pre-authorizes both steps, but they are not done from a scheduled run, because the auto-mode classifier refused that.
     - Then the 24 h "after" window and its receipt.
     - Do not use the dashboard's inference-mode toggle until #434 (merged, `f943abe`) is deployed. Before that fix, the toggle drops the other overrides. Its deploy waits until the "after" window ends.
     - #426's fix also waits for that deploy. The archivist will INSPECT each target at most once per world cycle; the engine's `creditInspect` makes repeats add no evidence. Deploying it inside a window would change m04's behavior mid-measurement. Still open: posting the cycle-rate question to the engine owners.
     - #440 (merged, `181818a`) also waits for that deploy. The kiosk banner read `ALERTS (9)` on 2026-12-08, all `rsi_rollback`, all crit. Eight were `fitness_regression`: the ratchet's canary scored worse and the last good persona and knobs came back, as designed (8 rollbacks against 68 promotions that day). After the deploy those are muted and hard-limit rollbacks warn; no rollback is crit. Until then the kiosk keeps showing them as crit, and they are not a fault. Levels: `docs/DASHBOARD.md`.
     - The one hard-limit rollback (m02, `rejection_rate=0.2609`, 17:32Z) is a race, not a bug (`INFERRED` from m02's transition log, 16:00 to 23:00Z). m02, holding the Reach Compact Quartermaster office, offered `SUPPLY storage` to residents in its room. 13 of 24 were refused `FORBIDDEN`. Every refused recipient was gone by m02's next turn (65 to 133 s later); 10 of the 11 accepted ones were still there. The engine's only `FORBIDDEN` on that path that fits is "They are not here to receive supplies." (Noema `acfac76`, `world-actions.ts` SUPPLY handler); the Controller logs the code, not the message. A refused SUPPLY costs only the turn; fleet-wide on 2026-12-08 it was 21 `SUPPLY`/`HARVEST` `FORBIDDEN` in 8,629 turns. No code change. Revisit after CW-3, which changes how often residents move: preferring recipients seen in the room on two consecutive turns would cut these, as would logging the refusal message.
  2. **v1 flags.** One at a time: scheduler, then local reflection (it needs the scheduler), then the goal planner, then grounded speech. Set `NOEMA_SCHED_TURN_DEADLINE_S=5` first: the 2 s default covers queue wait plus the whole call, and measured cold turn calls take 2.3–4.5 s.
  3. **D-125.** Lift the pause for #337/D-124 receipts only (unblocks T-13).
  4. **O-1.** The hold covers chat calls only.
  5. **T-11. Done (#404).** The code is merged (#438, `9f4511b`). The [Stage 1 report](../evidence/CONSEQUENCE-STAGE1-2026-12-08.md) ran read-only on all seven Controllers. The [Stage 2 packet](../evidence/CONSEQUENCE-STAGE2-PACKET-2026-12-08.md) takes no decision and recommends "do not veto yet".
     - **What the numbers show.** Refusals were a `MOVE_REJECTED` burst on 12-03 to 12-05 (4,254 of 4,451). Since 12-06 they are 0.5% of labelled turns.
     - **A veto would do harm.** At `REJECT_AT` 0.5 on the newest 25% of sessions it would catch 10 refusals and block 59 accepted actions.
     - **Free labels change one thing:** SUPPLY on m02.
     - **Agent follow-ups, not gated by D-080.** Find why residents submit actions already advertised unavailable (498 refusals); this is a Controller fix, deployed under the normal rules. Diagnose the burst, read-only.
     - **Owner gates.** Stage 2 itself. Training on the stripped export, or running a model trained on it (R12).
     - **Left for a separate decision.** Running the export on live data, and moving its file off the Orin. This slice kept the export to code.
  6. **T-9.** A reduced, corrected batch. Production already runs a q8_0 KV cache, and `nsys` is installed.
  7. **`jetson_clocks`.** Measure it in the T-9 window, not as a standing change.
  8. **Client 0.3.7.** The source-only change is done (#437): 0.3.7 is in `SUPPORTED_CLIENT_VERSIONS`, and CI is pinned to `v0.3.7` (`7c9cae9e`). The Orin still runs 0.3.6. The live install waits for the next deploy, one unit first:
     - Not before CW-3's "after" window ends, and only after the deploy of the `main` that carries this change.
     - The deploy's own `pip install --no-deps --force-reinstall .` does not change the client. The install is its own step: `~/noema-players/.venv/bin/pip install --no-cache-dir noema-client==0.3.7`.
     - The venv is shared, so any unit that restarts after the install picks up 0.3.7. Restart one unit first. Check that it takes a turn with no tracebacks and no connect refusals, then roll the rest.
     - Rollback: install `noema-client==0.3.6` and restart the same units.
  9. **Private map for m03.** Defer.
  10. **T-12.** Last.

## Verified production state

- **2026-12-08 (OBSERVED, D-133 and D-134).** All eight units run `noema_orin` at `1114be6` from the shared venv, with `noema-client` 0.3.6. Every v1 flag is off and `NOEMA_CYCLE_WAIT` is unset. `NOEMA_TRANSITION_LOG=1` is on for the six residents (since 2026-11-27) and for `maint` (since 2026-12-08T20:30Z, through `maint-overrides.env`). Receipts: [DEPLOY-CYCLE-WAIT-2026-12-08.md](../evidence/DEPLOY-CYCLE-WAIT-2026-12-08.md) and [MAINT-TRANSITION-LOG-2026-12-08.md](../evidence/MAINT-TRANSITION-LOG-2026-12-08.md).
- `main` has moved past the deployed commit (#434, #436, #437, #438, #440, #443 and later docs). None of it is on the Orin; the next deploy waits until CW-3's "after" window ends.
- Earlier: `da8b032` on 2026-12-08 16:46Z (D-131, [receipt](../evidence/DEPLOY-MAIN-2026-12-08.md)); before that the m06 and m04 canary pins, now retired.

## Cross-repo check (2026-12-08 22:15Z)

- **Engine:** `Zero-State-LLC/Noema` `main` is `acfac76`, the commit the cycle-wait spec was checked against. No drift.
- **Client:** `noema-client` `main` is `v0.3.7` (`7c9cae9e`), CI's pin since #437. The Gateway's `/version` advertises `noema-client==0.3.7`. The Orin runs 0.3.6 until the held install (item 8).
- **Specs:** `main` is `e42851f6`, 123 commits past the `619d0674` source pin. The vocabulary links in AGENTS.md and GLOSSARY.md now point at `e42851f6` (#441): Tier-3 Operator, Steward and StudyAdmin are new, and the client path moved to `Zero-State-LLC`. The approved specs' source pins stay at `619d0674`. OD-05 is recorded in D-125, ADR-015 / OD-10 is the work order's authority, and the useful-outcomes definition (Specs #492) is in `outcome_memory.py`.
- **Stale on the Specs side:** Specs' `docs/handoff/NEXT.md` names Noema-Orin `5787cfc` as the pinned Orin. Updating it is a change to another repo, which needs the owner's yes.
- **A CI flake found on the way, fixed (#443, `aaefa32`).** The inference scheduler checked the deadline before admission, so a slow enqueue recorded `queued` for a call admission held. The scheduler is off in production. This Mac's local review gate could not pass during that work: only the real-process timing tests failed, at load averages of 71 to 187. The same gate passed on GitHub through the manual review-gate dispatch (run 48179468146).
- **Not adopted yet:** Specs drafted controller enrollment portability and RFC-0151/0152 (device redeem, CONNECT approver provenance). All are Draft; none names the Orin residents.

## Boundaries

- What may be done without asking, and what still needs the owner's yes each time, is in AGENTS.md's "Standing grant" section (D-135). Live Orin changes are attended only, one at a time, and none starts inside a CW-3 measurement window.
- The 2026-12-05 review queue, its pre-upload diagnosis and its hosted qualification are history: the cleanup-race fix merged as #379 (`7c35614`). They are in [RECOVERY-HISTORY-2026-12-05.md](RECOVERY-HISTORY-2026-12-05.md).
