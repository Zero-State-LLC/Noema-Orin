# Owner decision brief, 2026-12-08 (after the D-131 deploy)

This brief covers every open owner decision in [NEXT.md](NEXT.md), researched the afternoon after `main` (`da8b032`) reached all eight units.

**Labels.** `OBSERVED` means seen in code, files or a live read. `TELEMETRY` means Controller or server counters. `INFERRED` means reasoning from those. `NOT_COMPUTABLE` means not measurable with what exists.

**Pins.** Engine source is cited at `Zero-State-LLC/Noema` `acfac76` and Specs at `e42851f`.

**How it was researched.** Everything was read-only: no unit, flag, file or world state was changed. The sources were:
- the repos;
- a one-second, read-only sampler of the llama-server's own counters on the Orin;
- the post-deploy outcome report;
- two unauthenticated reads of the public `/v1/watch/live`.

## Summary

| # | Decision | Recommendation | Needs from you |
|---|---|---|---|
| 1 | World clock and energy | **Highest leverage.** Spec a Controller rule: each resident WAITs at least once per cycle. Also ask the engine owners two questions. | Approve the spec. Approve posting the question to Noema. |
| 2 | v1 flags | Turn them on one at a time: scheduler, then local reflection, then the goal planner, then grounded speech. Raise the scheduler's turn deadline from 2 s to 5 s first: measured cold turn calls take 2.3–4.5 s. | Approve step 1, the scheduler with `NOEMA_SCHED_TURN_DEADLINE_S=5`. |
| 3 | D-125 pause on #337/D-124 (T-13) | Record it lifted **for #337/D-124 receipts only**. Its written condition is met. | Your yes, recorded as a D-entry. |
| 4 | O-1: embeddings under the single hold | Rule "chat only". Embeddings stay untimed and recorded, which is what the code does now. | Your yes, recorded as a D-124 clarification. |
| 5 | T-11 (#404) | Start now. No gate covers Stage 1, the packet or the export code. Stage 2 stays gated (D-080). | Nothing; it is agent work. |
| 6 | T-9 (#402) bake-off | Approve a **reduced, corrected** batch: two Qwen3 models, `-fa on`, a `jetson_clocks` A/B and an `nsys` profile, all in one window. | A window, and approval of two downloads. |
| 7 | `jetson_clocks` / power profile | Do not apply it standing. Measure it in the T-9 window. | Nothing now. |
| 8 | `noema-client` 0.3.7 | A source-only PR now, with no live effect. Install it live with the next deploy. | Nothing now; the live install comes later. |
| 9 | Private map for independent residents (m03) | Defer. The blocker is world-side. | Nothing now. |
| 10 | T-12 (#405) | Last. It needs T-9's receipts and a soak with the flags on. | Nothing now. |

## 1. World clock and energy: the binding constraint

**Findings** (`OBSERVED` in engine source unless marked):
- **What advances the clock.** `World.cycle` has one hosted writer, `commitCycleIfReady` (`workers/noema/src/world-time.ts`). It advances the cycle only when **every present Player** has `wait_until_cycle > cycle`. A WAIT sets that to `cycle + 1`. "Present" means seen within `PRESENCE_IDLE_MS` = 30 min (`ops.ts:58`). No timer, cron or alarm advances the cycle. This is RFC-0019's WAIT quorum, and Specs keep it as the hosted trigger until `player-tempo/1.0` (RFC-0128, status Review) is accepted and pinned.
- **RECHARGE.** It needs `RECHARGE_COOLDOWN_CYCLES = 3` cycles since the last recharge (`actions.ts:443`, enforced at `world-actions.ts:6558`, from RFC-0136).
- **HARVEST stock.** Stock regenerates only on a committed cycle: `NODE_REGEN_PER_CYCLE = 1`, up to `NODE_STOCK_CAPACITY = 24` (`resource-production.ts:9-10`). Each HARVEST also cuts the room's regen multiplier by ×0.95, down to a floor of 0.3 (`world-actions.ts:542-548`).
- **Treasury.** It is filled by a Quartermaster's HARVEST and drained by SUPPLY (RFC-0133). With no stock it can only drain (`INFERRED`).
- **No intended rate.** Specs treat cycles as event-driven ("Deep Time progress, not hours"). No intended cycles-per-day figure exists anywhere we read.

**What that means** (`INFERRED`):
- The world clock moves only as fast as the slowest present Player's next WAIT. The fleet's own non-WAIT turns hold it still.
- Every resident that runs MOVE or INSPECT streaks delays the cycle for all. Today's examples are m04 (6 INSPECTs in a row after its restart) and m01 (MOVE streaks).
- A stalled clock means no RECHARGE, no regen and an empty treasury. This is the energy starvation that T-1 diagnosed.
- Two `TELEMETRY` rates:
  - before this morning's restarts, about 9 cycles in 3 days (T-1);
  - after them, cycle 24665 at 16:27Z and 24670 at 17:21Z, about 5 an hour. The cycle was still 24670 at 17:24Z.

  The rate is bursty, and the change cannot yet be attributed: restarts, D-130's S4-hold WAITs and presence timing are all candidates.

**Options:**

| Option | Owner | Tradeoff |
|---|---|---|
| A. A Controller rule: each resident WAITs at least once per cycle, unless it is mid-errand or in survival. | Noema-Orin (this repo) | Within our control. Fits RFC-0019's design. Costs about one turn per resident per cycle, though a WAIT also gives +2 energy from cargo fuel or lockout rest. It has to be fleet-wide: one resident that never WAITs gates everyone. Measure it by time windows, not by a single-resident canary. |
| B. Pin `player-tempo/1.0` | Noema + Specs | The proper fix for slow time. It changes replay-sensitive admission, needs a cycle-boundary Admin action, and its hosted proof is unrun. High risk, and not ours. |
| C. Make RECHARGE's cooldown wall-time-aware, or shorter | Noema (RFC-0136 amendment) | A one-constant change, but it shifts economy balance. Not ours. |
| D. More regen, or an energy source that does not depend on cycles | Noema + Specs | Treats the symptom. |

**Recommend:**
1. **Approve a spec for option A** (`INTENT` → `SPEC` → tickets). Put it behind a flag, default off, with the cycle rate and RECHARGE count as its measures.
2. **Approve posting two questions to the Noema engine owners:**
   - What cycle rate is intended for the live world, and is a 3-cycle RECHARGE cooldown meant to match it?
   - When is RFC-0128 (`player-tempo/1.0`) expected to be pinned?

   Posting is outward-facing, so it needs your yes.
3. Do not change engine constants from this side.

Draft of the question (not posted). It would go to `Zero-State-LLC/Noema` as an issue:

> **Cycle rate vs RECHARGE cooldown under RFC-0019 quorum**
>
> On the hosted world, `World.cycle` advances only through `commitCycleIfReady`: every present Player must have WAITed this cycle (`world-time.ts`, at `acfac76`). RECHARGE needs 3 cycles (`RECHARGE_COOLDOWN_CYCLES`, RFC-0136), and node stock regenerates 1 per cycle.
>
> Observed from the Orin fleet:
> - about 9 cycles in 3 days before 2026-12-08;
> - about 5 cycles an hour after a fleet restart.
>
> At the slow rate, no resident recharged for days and HARVEST stayed out of stock.
>
> 1. What cycle rate is intended for the live world, and is a 3-cycle cooldown meant to match it?
> 2. Is `player-tempo/1.0` (RFC-0128) planned to replace the quorum trigger, and when?
> 3. Is it acceptable for Controllers to WAIT once per cycle to keep quorum moving? We plan to spec that behind a flag on the Orin side.

## 2. v1 flags, and the scheduler's turn deadline

**Dependencies** (`OBSERVED`):
- `NOEMA_REFLECT_LOCAL_FALLBACK` reflects only through the scheduler. Without it, the session records `local_unscheduled` and skips (`orin_adapter.py:2547-2560`).
- The goal planner and grounded speech work with or without the scheduler.
- m03 (`--independent-mode`) gets no cloud reflection, so it is the resident the local fallback helps.

**Capacity** (`TELEMETRY`, llama-server counters, about 10.5 days since 2026-11-27):

| Measure | Value |
|---|---|
| Prefill | 1.66M uncached prompt tokens in 2,861 s (about 580 tok/s) |
| Prompt-cache reuse | 93% (23.7M cached tokens) |
| Decode | 232k tokens in 11,254 s (about 20.6 tok/s) |
| Busy time | about 14,100 s in total, a **1.6% duty cycle** |

So compute is not the constraint for the extra goal and speech calls. Memory is. MemAvailable was about 2,000 MiB against the 1,536 MiB AMBER floor, and at AMBER reflection and batch do not start (`admission_signals.py:30-34`).

**The turn deadline** (`OBSERVED`, `inference_scheduler.py:189-233`): a class's deadline covers **queue wait plus the whole call**, and an answer after the deadline counts as `SchedulerAbstain`. The default turn deadline is 2.0 s.

**Turn-call latency** (`OBSERVED`, a synthetic probe on 2026-12-08, 17:59–18:01Z):
- 40 calls to the shared llama-server in the adapter's turn shape: a 4-option choice schema, `max_tokens` 60 and `cache_prompt`.
- About 22 tokens were generated per call.
- The probe used no world contact and no real prompts.

| Prompt | Uncached prompt tokens (median) | Median | p90 | Max |
|---|---|---|---|---|
| Short, cache warm | 72 | 1.63 s | 2.09 s | 2.09 s |
| Short, cache cold | 562 | 2.33 s | 2.61 s | 2.61 s |
| Long, cache warm | 72 | 1.60 s | 3.34 s | 3.34 s |
| Long, cache cold | 2,103 | 4.19 s | 4.51 s | 4.51 s |

Notes on the probe:
- The 3.34 s long-warm maximum is that set's first call, which filled the cache with 1,621 tokens.
- Each row is 10 calls, so treat the tails as rough.

**Why the probe was needed:** live traffic cannot give a distribution yet. Only 12 of 452 turns since the 16:27Z restart reached the model:

| Source | Turns |
|---|---|
| `planner` | 250 |
| `idle_skip` | 133 |
| `loop_break` | 39 |
| `pending_wait` | 17 |
| `model` | 12 |
| `claim_wait` | 1 |

The llama-server counters were flat across a 15-minute sample and a 45-second recheck.

**What this means** (`INFERRED`):
- **The default 2.0 s deadline abstains too often.** About 1 warm turn call in 10, and every cold one, would abstain. An abstaining turn is not lost: it takes the role-fallback chain (`orin_adapter.py:702-705`), the same as an unusable answer. But the model's choice is lost exactly when the prompt is new.
- **One call runs at a time, with no preemption** (`inference_scheduler.py:239-241`). Class order only picks who goes next. A turn queued behind a reflection call (up to 240 tokens, about 12 s at 20.6 tok/s) misses any deadline shorter than that. While reflection runs locally, expect some turn abstains however the deadline is set.
- **Goal and speech budgets may not fit their deadlines.** Goal is 400 tokens and speech 200 tokens, both with 6 s deadlines. At 20.6 tok/s, 6 s holds only about 100 generated tokens after a warm prefill, so a longer goal proposal or sentence always abstains. The caps of 400 and 200 cannot be reached inside their deadlines.

**Set `NOEMA_SCHED_TURN_DEADLINE_S=5`.**
- It covers the slowest cold call measured (4.5 s) with headroom.
- It is still a third of today's unscheduled turn timeout of 15 s (`orin_adapter.py:463`).
- The override exists (`NOEMA_SCHED_<CLASS>_DEADLINE_S`, `inference_scheduler.py:73-79`) and needs no code change.

**For goal and speech, decide when those flags go on.** Before steps 3 and 4 below, read their output lengths and `DEADLINE_MISSED` counts from `sched_v1`. If misses are common, raise `NOEMA_SCHED_GOAL_DEADLINE_S` or `NOEMA_SCHED_SPEECH_DEADLINE_S`, or lower the caps, rather than guess now.

**Recommend:**
1. Turn the flags on in this order, each its own approval, and wait for closed sessions between steps:
   1. `NOEMA_INFERENCE_SCHEDULER=1` fleet-wide, with `NOEMA_SCHED_TURN_DEADLINE_S=5`;
   2. `NOEMA_REFLECT_LOCAL_FALLBACK=1`;
   3. `NOEMA_GOAL_PLANNER=1`;
   4. `NOEMA_GROUNDED_SPEECH=1`.
2. Judge each step by its own measure:
   - the scheduler's `sched_v1` outcomes, and deadline misses by class;
   - reflection routes;
   - GoalProposal validity (#419);
   - citation survival (#419).

   Do not judge them by `useful_outcomes` while the clock (item 1) starves energy: none of these flags can create energy.

## 3. D-125's pause on #337 / D-124 (blocks T-13)

- **What D-125 paused** (`OBSERVED`, DECISIONS.md D-125): #336, #337/D-124 and #194 Stage 2. They stay paused "until a follow-up PR upgrades to `noema-client 0.3.2` and a single-resident canary proves non-zero canonical `useful_outcomes`".
- **The 0.3.2 condition is met** (`OBSERVED`): the 0.3.2 upgrade merged as #350 (D-126).
- **The outcome condition is met in substance.** At the 2026-12-01 21:10Z fleet check, canonical useful_outcomes were m03 21/62, all repairs (RECOVERY-HISTORY). The caveat: this came from a fleet check, not a formal single-resident canary.
- **Work has moved on regardless** (`INFERRED`): the #337 and #336 harnesses (#384, #385) merged after the pause.
- **Recommend:** record the pause as lifted for **#337/D-124 terminal receipts only**, which unblocks T-13. Keep #194 Stage 2 under D-080 and #336's kernel work under its own gates. Closing #337 still needs your explicit yes.

## 4. O-1: does D-124's single hold cover the embed server?

- **Code** (`OBSERVED`):
  - `inference_scheduler.py:28` sets `UNTIMED_CLASSES = ("embed",)`. Embeddings are recorded, never queued.
  - `ScheduledEmbedder` passes the call straight through.
  - `llama_terminal_receipt.py` covers chat candidates only.
- **Spec** (`OBSERVED`, `docs/agency/v1/SPEC.md` O-1): taken literally, a 25 ms embedding would wait behind a chat call of several seconds.
- **Why it can stay separate** (`INFERRED`): :8082 is a separate llama-server process. Its memory and GPU pressure is what T-3 admission measures, not the hold.
- **Recommend:** rule that the hold covers **chat calls only**, and record it as a D-124 clarification. Revisit if one CUDA context ever serves both chat and embeddings.

## 5. T-11 (#404): start now

- **Gated** (`OBSERVED`):
  - #194 Stage 2 veto and Stage 3 (D-080);
  - training on rows that hold other Players' content (O-2, D-079: Specs' call);
  - running any fine-tuned model.
- **Not gated:**
  - the D-121 Stage 1 report, on real rows; transition logging has been on since 2026-11-27;
  - the Stage 2 decision packet, as a document;
  - the stripped export, as code and tests.
- **Caveat** (`OBSERVED`): the last measurement (#194, 2026-11-29) was tp 0, fp 6, fn 89. The packet may well say "do not veto yet".
- **Recommend:** start T-11 as the next agent slice. Read rows read-only on the Orin and commit aggregates only. Take no Stage 2 decision.

## 6. T-9 (#402): approve a reduced, corrected batch

The plan in NEXT.md has gaps (`OBSERVED` in code; their effect on the Orin `INFERRED`):

1. **Stale experiment.** Production **already** runs a `q8_0` KV cache: the unit passes `-ctk q8_0 -ctv q8_0`, with `--parallel 1 --cache-ram 1024 --cache-reuse 256 -c 4096`. Drop the KV experiment, keep `-fa on`, and run every candidate with production's flags so only one thing varies.
2. **Wrapper lifetime.** The D-124 wrapper wraps a server that never exits by itself. Background it, stop it cleanly, and read its receipt as a log, not as "success".
3. **Thinking output.** `llm_client.py` and the benchmark send no `enable_thinking` setting. Qwen3-1.7B is a hybrid model, so check its `--jinja` output for think blocks before timing it. Qwen3-4B-Instruct-2507 is a non-thinking model.
4. **No memory ceiling.** Production's llama unit runs under `MemoryHigh` 3,200 MiB and `MemoryMax` 3,800 MiB (`OBSERVED`); the candidate command has no limit. Run each candidate under `systemd-run --user -p MemoryHigh=3200M -p MemoryMax=3800M`.
5. **Checked, and not a gap.** The wrapper strips `LD_LIBRARY_PATH`, but `ldd` resolves every CUDA library without it (0 not found).
6. **`nsys` is installed** at `/usr/local/bin/nsys` (NEXT.md had it as unverified), so a profile fits in the same window. So does a `jetson_clocks` on/off A/B.

**Recommend:**
- Run **Qwen3-4B-Instruct-2507** and **Qwen3-1.7B**, both at Q4_K_M. Llama-3.2-3B and Phi-4-mini are diversity checks; they can wait.
- Skip Qwen3.5-4B+MTP until llama.cpp supports it.
- Fix gaps 1 to 4 in NEXT.md first.
- Then I ask you once for each download, with its exact file, source and size, and you name a window. About 1 to 2 hours with residents paused; the cost is missed turns.

## 7. `jetson_clocks` / `noema-power-profile.service`

- **Observed:** the GPU idles at its 306 MHz floor and reached 1,020 MHz under load (sampled 2026-12-08). The llama-server's duty cycle is 1.6% (item 2).
- **Inferred:** pinning clocks would mostly buy faster ramp-up for the first tokens, at the cost of idle power around the clock.
- **Recommend:** no standing change. Measure time to first token with and without `jetson_clocks` in the T-9 window, and decide from that number.

## 8. `noema-client` 0.3.7

- **What changed** (`OBSERVED`, `gh api .../compare/v0.3.6...v0.3.7`): two commits, a Windows CI job and the release prep. The only runtime source change is two lines in `auth.py`, the device-enrollment deadline timer. Noema-Orin imports nothing from `auth`.
- **The Gateway:** `https://noema.guru/version` advertises `noema-client==0.3.7` with `protocol_version` `"1"`. No enforced minimum client version was found (`INFERRED`; a hidden check is not fully ruled out).
- **Recommend:**
  - **Now:** a source-only PR adding 0.3.7 to `SUPPORTED_CLIENT_VERSIONS` and repinning CI (the #389 pattern). It has no live effect.
  - **Later:** install it live with the next deploy, one unit first.
  - **Watch:** connect refusals, in case the Gateway starts enforcing a floor.

## 9. Private per-resident map for independent residents (m03)

- **Options:**
  - Do nothing.
  - Give each independent resident its own private `WorldMap` under `mind/`. This keeps PSR-1 isolation; it starts empty and learns slowly.
  - Re-enable the shared map. This breaks isolation.
- **Recommend:** defer. m03's blocker is world-side (item 1). Revisit after the clock change, once D-130's effect on m03 can be measured over closed sessions.

## 10. T-12 (#405)

Last. It needs T-9's receipts, a soak with the flags on, and memory and power numbers.

## Status at writing

- **Deploy and units:** `main` `da8b032` is on all eight units (D-131), every v1 flag is off, and `NOEMA_TRANSITION_LOG=1` is on.
- **Post-deploy outcome report since 16:27Z** (`TELEMETRY`): 313 turns, of which 226 were world-accepted, 5 refused and 82 unknown (sessions still open). These are transition rows, not canonical `useful_outcomes`.
- **D-130's effect:** `NOT_COMPUTABLE` until sessions close.
