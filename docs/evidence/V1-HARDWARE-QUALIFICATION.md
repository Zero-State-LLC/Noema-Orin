# v1 hardware qualification bundle (T-12, #405)

- **Bundle status:** `DRAFT`
- **As of:** 2026-12-09, after D-140. This is the skeleton, with today's statuses; it is not the bundle. It becomes the bundle when no item is `PENDING`.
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
| `stall-measures` | #336 | Named stall measures, qualified on the target (D-144). This replaces `336-psi`. | `PENDING` | **What.** Run-queue wait, direct-reclaim, compaction and refault rates, and NVMe busy share, recorded per scheduled call and set against its latency (Spearman). Each keeps its own name, and none is PSI. **When.** Flag 1's 24 h window and the T-9 window ([STALL-MEASURES.md](../agency/STALL-MEASURES.md)). **Why PSI is gone.** Stock R39.2.2 has no `CONFIG_PSI`, there is no spare board, and the residents' Orin has no boot fallback. #336 is closed as not planned. **Checked.** The sampler ran on the Orin read-only on 2026-12-09: run-queue wait share 0.07 to 0.25. **Flag 1's half is done (D-170).** 401 chat calls measured over 24 h; every Spearman is weak, at most 0.26 ([flag 1 receipt](V1-FLAG-1-2026-12-13.md)). The T-9 window is still needed, so this stays `PENDING` |
| `336-substitute-admission` | #336 | Substitute-signal admission, qualified under its real labels | `PENDING` | **Approved** (D-140, step 3.1). The scheduler flag is the first v1 flag, after step 3's soak. T-3's signals (MemAvailable, cgroup memory, the `pswpin` rate, GPU load and temperature) read live under their real labels ([INFERENCE-SCHEDULER.md](../agency/INFERENCE-SCHEDULER.md)). **Closes with flag 2 (D-169).** Flag 1's classes are never held, so its window cannot test the gate. Flag 2's reflection is the first class admission can hold. **Signals so far.** Flag 1's 12 h capture read `GREEN` for 43,559 of 43,560 samples ([flag 1 receipt](V1-FLAG-1-2026-12-13.md)) |
| `337-receipts` | #337 | A native run on the #333 single-hold fixture, with durable `COMPLETED` receipts and one ADVERSARY pass, plus Danny's explicit yes (D-124) | `PENDING` | **Approved** (D-140, steps 1 and 6). T-13 is done in source (D-141), behind `NOEMA_SCHED_RECEIPTS`, which is off. The native run's limit is approved (D-142): 100,000 rows, no pruning, 24 h at most, after the scheduler flag. #337 closes after that run and one ADVERSARY pass. **Evidence so far.** [2026-12-06 §3](PHYSICAL-HARDWARE-QUALIFICATION-2026-12-06.md) holds the non-resident harness checks only |
| `194-stage1-and-packet` | #194 | The Stage 1 report (D-121) and the Stage 2 decision packet | `OBSERVED` | [Stage 1 report](CONSEQUENCE-STAGE1-2026-12-08.md) and [Stage 2 packet](CONSEQUENCE-STAGE2-PACKET-2026-12-08.md), both with the D-137 correction. They keep their own labels |
| `194-stage2-decision` | #194 | The Stage 2 decision | `OBSERVED` | **Decided** (D-140): the owner took the [packet](CONSEQUENCE-STAGE2-PACKET-2026-12-08.md)'s recommendation, no veto now. Training on the stripped export (R12) stays undecided |
| `310-canary` | #310 | One bounded single-resident canary (m03 recommended), with at least 3 eligible closed sessions reviewed | `PENDING` | **Authorized** (D-140), **not run.** It waits on its own open items: the 2026-12-01 disposition's independent reproduction and cancellation-contract review, and an inactive canary manifest |
| `bakeoff-winner` | #402 | A bake-off winner receipt | `PENDING` | **Approved** (D-140, step 4). Two Q4_K_M downloads (Qwen3-4B-Instruct-2507 and Qwen3-1.7B), then one 1 to 2 h window with residents paused, in a gap between flag windows. **Ready to run:** [T9-BAKEOFF-WINDOW.md](../handoff/T9-BAKEOFF-WINDOW.md) pins both files by commit, size and SHA-256, and lists every command. The harness is merged, including `--mode goal-replay` (D-138; [EVALUATION.md](../agency/EVALUATION.md)) |
| `nsight-profile` | #402 | An Nsight Systems profile | `PENDING` | **Approved** (D-140, step 4). It runs inside the T-9 window, as one profile of the current model; its command is [T9-BAKEOFF-WINDOW.md](../handoff/T9-BAKEOFF-WINDOW.md) step 5. **Installed.** `nsys` 2026.5.1 is on the Orin, with 2025.6.3 and 2026.3.1 also in `/opt/nvidia/nsight-systems` (`OBSERVED` 2026-12-09) |
| `memory-power-budget` | #402 | A memory and power budget receipt | `PENDING` | **Approved** (D-140, step 6). The finalist moves onto the resident server in its own window, with rollback to Qwen2.5-3B. **Baseline only, today.** MemAvailable is about 1,902 MiB against the 1,536 MiB floor, with MAXN_SUPER ([2026-12-08](BOX-VERIFICATION-2026-12-08.md)), and VDD_IN was 8.76 W ([2026-12-06](PHYSICAL-HARDWARE-QUALIFICATION-2026-12-06.md)) |
| `scheduler-fairness` | #395 | A scheduler fairness receipt | `OBSERVED` | **Jain's index is 0.9996** over 5 members and 401 chat calls, in the 24 h to 2026-12-13T18:15Z ([flag 1 receipt](V1-FLAG-1-2026-12-13.md), D-170). **Its limit.** The load was light, about 17 calls an hour, so it does not show fairness under contention. **Not reused.** The 2026-12-03 benchmark's index is from a different run |

## Today's count

- **Seven `PENDING`.** Six were approved by the owner on 2026-12-09 (D-140) and wait for their turn in NEXT.md's order. #310's canary is authorized but waits on its own open items.
- **No `NOT_COMPUTABLE`.** PSI's row was replaced by `stall-measures` (D-144).
- **Four `OBSERVED`:** the #355 soak (2026-12-12), the #194 reports, #194's Stage 2 decision, and scheduler fairness (2026-12-13).
- **No `OWNER_GATED`.**

## The owner's asks

All seven asks were answered on 2026-12-09: "Yes, approve all seven" (D-140). What stays open is evidence, not approval:

- **#310's prerequisites.**
- **PSI without a spare board. Decided (D-144):** "Yes, replace PSI". The row is now `stall-measures`, qualified on the target.
- **The receipts themselves.** Each arrives in NEXT.md's order: the soak, then the flags one at a time, then T-9 in a gap, then the finalist swap.
