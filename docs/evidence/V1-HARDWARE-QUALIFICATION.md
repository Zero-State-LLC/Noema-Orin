# v1 hardware qualification bundle (T-12, #405)

- **Bundle status:** `DRAFT`
- **As of:** 2026-12-09. This is the skeleton, with today's statuses; it is not the bundle. It becomes the bundle when no item is `PENDING` and every owner-gated item has either its receipt or the owner's recorded no.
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
| `355-soak` | #355 | A 24 h multi-role closed-session `useful_outcomes` soak, with full denominators. Every role is at 1 or more, or each zero is explained by an observed cause | `PENDING` | **When.** NEXT.md step 3, observation only, right after step 2's deploy (about 2026-12-10 21:00Z). **What changes.** D-136 makes refused SUPPLY messages readable, so m02's presence race can be `OBSERVED`. **Background.** [T-1 diagnosis](T1-IDLE-DIAGNOSIS-2026-12-08.md) |
| `336-psi` | #336 | PSI, only with a qualified `CONFIG_PSI=y` BSP kernel | `NOT_COMPUTABLE` | **Cause.** The stock L4T R39.2.2 kernel `6.8.12-1029-tegra` is built without `CONFIG_PSI`, and `/proc/pressure` is absent (`OBSERVED` [2026-12-06](PHYSICAL-HARDWARE-QUALIFICATION-2026-12-06.md) and [2026-12-08](BOX-VERIFICATION-2026-12-08.md)). **Gate.** A PSI kernel or reflash is the owner's call |
| `336-substitute-admission` | #336 | Substitute-signal admission, qualified under its real labels | `OWNER_GATED` | **The signals.** T-3 reads MemAvailable, cgroup memory, the `pswpin` rate, and GPU load and temperature. **Why gated.** They are merged, but only the scheduler reads them, and it is off ([INFERENCE-SCHEDULER.md](../agency/INFERENCE-SCHEDULER.md)). **Gate.** The scheduler flag is NEXT.md step 4's first flag: one owner yes |
| `337-receipts` | #337 | A native run on the #333 single-hold fixture, with durable `COMPLETED` receipts and one ADVERSARY pass, plus Danny's explicit yes (D-124) | `OWNER_GATED` | **Gate.** Lift D-125's pause for the #337/D-124 receipts, which unblocks T-13 (#411). Closure needs the owner's explicit yes. **Evidence so far.** [2026-12-06 §3](PHYSICAL-HARDWARE-QUALIFICATION-2026-12-06.md) holds the non-resident harness checks only |
| `194-stage1-and-packet` | #194 | The Stage 1 report (D-121) and the Stage 2 decision packet | `OBSERVED` | [Stage 1 report](CONSEQUENCE-STAGE1-2026-12-08.md) and [Stage 2 packet](CONSEQUENCE-STAGE2-PACKET-2026-12-08.md), both with the D-137 correction. They keep their own labels |
| `194-stage2-decision` | #194 | The Stage 2 decision | `OWNER_GATED` | **Gate.** The owner decides. **Recommendation.** The [packet](CONSEQUENCE-STAGE2-PACKET-2026-12-08.md) recommends not vetoing yet |
| `310-canary` | #310 | One bounded single-resident canary (m03 recommended), with at least 3 eligible closed sessions reviewed | `OWNER_GATED` | **Gate.** Owner approval. **Background.** Live admission has been NO-GO since the 2026-12-01 interim disposition on #310 |
| `bakeoff-winner` | #402 | A bake-off winner receipt | `OWNER_GATED` | **Gate.** One owner yes for each candidate download and one for the window (NEXT.md, T-9 gate). **Ready.** The harness is merged, including `--mode goal-replay` (D-138; [EVALUATION.md](../agency/EVALUATION.md)). **Not yet.** No candidate has been measured |
| `nsight-profile` | #402 | An Nsight Systems profile | `OWNER_GATED` | **Installed.** `nsys` is on the Orin: `/opt/nvidia/nsight-systems` holds 2025.6.3, 2026.3.1 and 2026.5.1, and `nsys --version` reports 2026.5.1 (`OBSERVED` 2026-12-09). **Gate.** The profile runs against a candidate server inside the T-9 window, so it shares that window's yes |
| `memory-power-budget` | #402 | A memory and power budget receipt | `OWNER_GATED` | **Gate.** The finalist must run on the resident server with six residents, a production model swap that has its own owner gate. **Baseline only, today.** MemAvailable is about 1,902 MiB against the 1,536 MiB floor, with MAXN_SUPER ([2026-12-08](BOX-VERIFICATION-2026-12-08.md)), and VDD_IN was 8.76 W ([2026-12-06](PHYSICAL-HARDWARE-QUALIFICATION-2026-12-06.md)) |
| `scheduler-fairness` | #395 | A scheduler fairness receipt | `OWNER_GATED` | **Where it comes from.** Jain's index is read from `python3 -m noema_orin.inference_scheduler summary`. That needs the scheduler flag on (step 4, one owner yes); until then no call goes through the scheduler and the index is `NOT_COMPUTABLE`. **Not reused.** The 2026-12-03 benchmark's index is from a different run |

## Today's count

- **One `PENDING`:** the #355 soak, which needs no one.
- **One `NOT_COMPUTABLE`:** PSI.
- **One `OBSERVED`:** the #194 reports.
- **Eight `OWNER_GATED`.**

## The owner's asks, bundled for step 5

1. **The scheduler flag** (step 4). This is the same yes that qualifies substitute admission and makes the fairness receipt computable.
2. **D-125's lift for the #337/D-124 receipts.** After T-13, #337's closure needs the owner's explicit yes as well.
3. **The T-9 batch:** each candidate download, and one window. The Nsight profile runs inside that window.
4. **The finalist swap** onto the resident server, for the memory and power budget.
5. **#310's canary** on m03.
6. **#194 Stage 2.**
7. **A PSI kernel or reflash, or a recorded no.** PSI then stays `NOT_COMPUTABLE` with its cause.
