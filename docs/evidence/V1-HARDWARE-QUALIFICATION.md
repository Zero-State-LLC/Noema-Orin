# v1 hardware qualification bundle (T-12, #405)

- **Bundle status:** `DRAFT`
- **As of** 2026-12-20 after D-185. The bundle remains a draft pending the memory and power budget.
- **Evidence class:** `PHYSICAL_HARDWARE_QUALIFICATION` (ADR-015).
- **Receipt:** [v1-hardware-qualification.json](v1-hardware-qualification.json). `tests/test_t12_qualification_bundle.py` keeps this table and the receipt in step.
- **Requirement:** v1 SPEC R13 and [work order §6](../handoff/V1-ARCHITECTURE-WORK-ORDER.md).

## The rules

- **Statuses.** Every item is one of four:
  - `OBSERVED`, with its evidence linked;
  - `NOT_COMPUTABLE`, with the cause;
  - `OWNER_GATED`, with the gate named;
  - `PENDING`, which a draft allows but a complete bundle does not.
- **No reuse or relabelling.** No figure is copied across runs or relabelled. A cited report keeps its own labels.
- **One ask.** The owner is asked once, for all the live steps together, when NEXT.md reaches step 5. The exact commands are in [NEXT.md](../handoff/NEXT.md) (the T-9 gate section).

## Items

| Item | Issue | Closes when | Status today | Evidence, cause or gate |
|---|---|---|---|---|
| `355-soak` | #355 | A 24 h multi-role closed-session `useful_outcomes` soak, with full denominators. Every role is at 1 or more, or each zero is explained by an observed cause | `OBSERVED` | **The soak** ran 24 h from 2026-12-11T03:54:51Z in 7 chained windows ([report](SOAK-355-2026-12-12.md), #511). **Five roles** read `AT_LEAST_ONE`. **The quartermaster** reads `ZERO` over 7 `EXACT` windows; its cause is observed from its own verbs and refusals ([role looks](SOAK-355-ROLE-LOOKS-2026-12-11.md)). **Two `LOWER_BOUND` cells,** both in reading 7, are for roles already at 1 or more. **Two restarts** came from a Wi-Fi band move, fixed by D-164 ([restarts](SOAK-355-RESTARTS-2026-12-11.md)); the owner counted the soak anyway (D-167). **Background.** [T-1 diagnosis](T1-IDLE-DIAGNOSIS-2026-12-08.md) |
| `stall-measures` | #336 | Named stall measures, qualified on the target (D-144). This replaces `336-psi`. | `OBSERVED` | **What.** Run-queue wait, direct-reclaim, compaction and refault rates, and NVMe busy share, each under its own name; none is PSI ([STALL-MEASURES.md](../agency/STALL-MEASURES.md)). **Why PSI is gone.** Stock R39.2.2 has no `CONFIG_PSI`, there is no spare board, and the residents' Orin has no boot fallback. #336 is closed as not planned. **Flag 1's half (D-171).** 401 chat calls measured over 24 h; every Spearman against latency is weak, at most 0.26 ([flag 1 receipt](V1-FLAG-1-2026-12-13.md)). **The T-9 half (D-172).** The sampler ran beside tegrastats in 5 of 6 runs while models loaded and served: run-queue wait under 0.25, and direct reclaim rare. The profile run has no samples ([T-9 receipt](T9-BAKEOFF-2026-12-18.md)) |
| `336-substitute-admission` | #336 | Substitute-signal admission, qualified under its real labels | `OBSERVED` | [Flag 2 receipt](V1-FLAG-2-2026-12-20.md) and [counts](v1-flag-2-2026-12-20.json), D-185. After [D-169](../agency/INFERENCE-SCHEDULER.md), local reflection was the first class eligible for a hold. All 19 finished with zero `not_admitted` reasons. No signal held a call. The [flag 1 signal capture](V1-FLAG-1-2026-12-13.md) supplies the earlier baseline. |
| `337-receipts` | #337 | A native run on the #333 single-hold fixture, with durable `COMPLETED` receipts and one ADVERSARY pass, plus Danny's explicit yes (D-124) | `OBSERVED` | **Closed 2026-12-19 on Danny's yes (D-183).** **Approved** (D-140, steps 1 and 6). T-13 is done in source (D-141), behind `NOEMA_SCHED_RECEIPTS`, which is off. The native run's limit is approved (D-142): 100,000 rows, no pruning, 24 h at most, after the scheduler flag. **The native run ended clean (D-181, [receipt](V1-337-NATIVE-RUN-2026-12-19.md)).** Receipts were on from 2026-12-18 06:20:36Z and the run ended on schedule at 2026-12-19 06:05:38Z, store kept. 324 receipts: 316 `COMPLETED`, 8 `FAILED`, none held, `used_pct` 0.324. No stop rule fired, and receipts are off in both files and all 7 processes. "No `COMPLETED` without a commit" is `NOT_COMPUTABLE` from aggregates. **The ADVERSARY pass (2026-12-19, [page](V1-337-ADVERSARY-2026-12-19.md)): MEETS D-124 WITH CAVEATS.** The store is the #333 fixture and `COMPLETED` is committed before any result returns (from source), and the numbers match the readings. But the run was on the GPU llama-server, not native CPU (reframed in D-140, not cited in D-124), the 8 `FAILED` have no known cause, and D-124's same-key retry rule is not built as written. **Danny's yes (D-183)** accepted these caveats with the closure. **Also.** [2026-12-06 §3](PHYSICAL-HARDWARE-QUALIFICATION-2026-12-06.md) holds the non-resident harness checks only |
| `194-stage1-and-packet` | #194 | The Stage 1 report (D-121) and the Stage 2 decision packet | `OBSERVED` | [Stage 1 report](CONSEQUENCE-STAGE1-2026-12-08.md) and [Stage 2 packet](CONSEQUENCE-STAGE2-PACKET-2026-12-08.md), both with the D-137 correction. They keep their own labels |
| `194-stage2-decision` | #194 | The Stage 2 decision | `OBSERVED` | **Decided** (D-140): the owner took the [packet](CONSEQUENCE-STAGE2-PACKET-2026-12-08.md)'s recommendation, no veto now. Training on the stripped export (R12) stays undecided |
| `310-canary` | #310 | One bounded single-resident canary (m03 recommended), with at least 3 eligible closed sessions reviewed | `OWNER_GATED` | **Owner-gated (D-180).** The gate is the owner's approval of the canary itself. Before it can be asked: an independent re-run of #339 and #340 (none exists, [single-hold proof](../agency/rollout/native-cpu-review/SINGLE-HOLD-PROOF.md)), the cancellation-contract review (no document yet), an inactive canary manifest pinned to the installed client (only the validator, `rollout_manifest.py`, exists), and the real preflight on the Orin. All five of #310's source items are in `main`, and the live command still refuses with exit 4 (`players.py`), as #310 asks. #310 stays open |
| `bakeoff-winner` | #402 | A bake-off winner receipt | `OBSERVED` | **Qwen3-1.7B is the finalist (D-172, [T-9 receipt](T9-BAKEOFF-2026-12-18.md)).** The window ran on 2026-12-18 from 04:44:25Z to 05:17:20Z, by [T9-BAKEOFF-WINDOW.md](../handoff/T9-BAKEOFF-WINDOW.md). It ties Qwen2.5-3B on GoalProposal validity (60 of 90 each), decodes 52% faster and kept 501 MiB more free RAM. Qwen3-4B-Instruct-2507 ties on validity (61 of 90) but is 20% slower with 715 MiB less. The goal replay is `INFERRED` (D-138; [EVALUATION.md](../agency/EVALUATION.md)). **Next.** The swap is its own 24 h window after flag 4 (D-140, D-153) |
| `nsight-profile` | #402 | An Nsight Systems profile | `OBSERVED` | **One 300 s profile** of Qwen2.5-3B with the resident flags, with `nsys` 2026.5.1, in the T-9 window on 2026-12-18 ([T-9 receipt](T9-BAKEOFF-2026-12-18.md); [CSVs](t9-bakeoff-2026-12-18/)). Q4_K matrix kernels took 70.9% of 2.55 s of GPU kernel time and Q6_K 16.8%; `cudaStreamSynchronize` took 86.2% of CUDA API time. Only the `nsys stats` CSVs left the Orin |
| `memory-power-budget` | #402 | A memory and power budget receipt | `PENDING` | **Approved** (D-140, step 6). The finalist, Qwen3-1.7B (D-172), moves onto the resident server in its own window with all six residents, with rollback to Qwen2.5-3B. That window is the budget. **Per model, residents stopped (T-9, 2026-12-18).** Min free RAM and peak VDD_IN with each goal replay: Qwen2.5-3B 2,321 MiB and 20.3 W, Qwen3-1.7B 2,822 MiB and 20.4 W, Qwen3-4B 1,606 MiB and 20.1 W ([T-9 receipt](T9-BAKEOFF-2026-12-18.md)). **Baseline.** MemAvailable about 1,902 MiB against the 1,536 MiB floor, with MAXN_SUPER ([2026-12-08](BOX-VERIFICATION-2026-12-08.md)); VDD_IN 8.76 W ([2026-12-06](PHYSICAL-HARDWARE-QUALIFICATION-2026-12-06.md)) |
| `scheduler-fairness` | #395 | A scheduler fairness receipt | `OBSERVED` | **Jain's index is 0.9996** over 5 members and 401 chat calls, in the 24 h to 2026-12-13T18:15Z ([flag 1 receipt](V1-FLAG-1-2026-12-13.md), D-171). **Its limit.** The load was light, about 17 calls an hour, so it does not show fairness under contention. **Not reused.** The 2026-12-03 benchmark's index is from a different run |

## Today's count

- **One `PENDING`** item remains. The finalist swap measures `memory-power-budget` under D-140 and D-178.
- **No `NOT_COMPUTABLE`.** PSI's row was replaced by `stall-measures` (D-144).
- **Nine `OBSERVED`:** the #355 soak (2026-12-12), the #194 reports, #194's Stage 2 decision, scheduler fairness (2026-12-13), the stall measures, the bake-off winner and the Nsight profile (2026-12-18), #337's receipts (closed 2026-12-19, D-183) and substitute-signal admission (2026-12-20, D-185).
- **One `OWNER_GATED`:** `310-canary` (D-180). The bundle completes without a live canary and does not claim one.

## The owner's asks

All seven asks were answered on 2026-12-09: "Yes, approve all seven" (D-140). What stays open is evidence, not approval:

- **#310's canary. Decided (D-180):** "Mark it OWNER_GATED". It is not in D-178's chain and waits for a separate owner approval, after its own open items.
- **PSI without a spare board. Decided (D-144):** "Yes, replace PSI". The row is now `stall-measures`, qualified on the target.
- **The receipts themselves.** Each arrives in NEXT.md's order: the soak, then the flags one at a time, then T-9 in a gap, then the finalist swap.
