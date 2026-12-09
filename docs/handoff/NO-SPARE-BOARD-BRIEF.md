# No spare board: how to replace PSI and qualify target pressure (2026-12-09)

**Status: a proposal for the owner's decision. No code is written.**

The owner's words, 2026-12-09: "we wont have a spare board. workaround for those issues?"

## What assumed a spare board

| Item | What it waits on today |
|---|---|
| #336 | A `CONFIG_PSI=y` exact-BSP kernel, qualified on "a spare matching Orin Nano with recovery and exact rollback artifacts". It is also deferred under D-125, which D-140 lifted for #337 only. |
| #330 | The parent plan. It is PSI-first: a host-sample parser and a same-boot interval reducer for `some` and `full`. |
| #310 | Its off-board disposition: "target pressure is unqualified. A spare and a separate authorization are required before any target work." Live admission stays NO-GO in part for this reason. |
| T-12 bundle row `336-psi` | `NOT_COMPUTABLE`. The owner asks still list "A spare board for a PSI kernel". |

## What the residents' Orin already has (`OBSERVED` 2026-12-09, read-only)

**The kernel** is `6.8.12-1029-tegra` on L4T R39.2.2.

| Set | Not set |
|---|---|
| `CONFIG_SCHED_INFO`, `CONFIG_SCHEDSTATS`, `CONFIG_TASKSTATS` | `CONFIG_PSI`: `/proc/pressure` is absent |
| `CONFIG_VM_EVENT_COUNTERS`, `CONFIG_MEMCG`, `CONFIG_BLK_CGROUP`, `CONFIG_CFS_BANDWIDTH` | `CONFIG_TASK_DELAY_ACCT`: no per-task reclaim or thrashing delay |
| `CONFIG_TRACEPOINTS`, `CONFIG_FTRACE`, `CONFIG_BPF_SYSCALL`, `CONFIG_BPF_EVENTS`, `CONFIG_KPROBES` | |

**Run-queue wait works without root.**
- **Per CPU.** `/proc/schedstat` (version 15) counts each CPU's run-queue wait. A 5 s sample gave wait shares of 0.077, 0.056, 0.008, 0.002, 0.001 and 0.000 across the six CPUs.
- **Per process.** `/proc/<pid>/schedstat` gives each process's own wait. m01's resident had waited 39.1 s on a run queue against 164.4 s running (`INFERRED`: real CPU contention).

**The memory counters** (`/proc/vmstat`):
- `allocstall_{dma,normal,movable,device}`;
- `pgscan_direct`, `pgsteal_direct`, `compact_stall`;
- `workingset_refault_{anon,file}`, `pgmajfault`, `pswpin`.

**The disk.** `/proc/diskstats` gives `nvme0n1`'s `io_ticks` and `time_in_queue`.

**cgroup v2.** `user.slice` has `cpu.stat`, `io.stat`, `memory.events` and `memory.stat`, and no `*.pressure` files.

**Tracing needs root.** Tracefs, which holds `vmscan`'s direct-reclaim tracepoints, is not readable as the service user.

**The boot has no fallback.** `extlinux.conf` has one entry (`DEFAULT primary`, `TIMEOUT 30`), and `nvbootctrl` reports "RootFS A/B is not enabled".

## Recommendation: named stall measures on the stock kernel, qualified on the residents' Orin

**A. Measure stall with what the kernel already counts, under each measure's own name, never "PSI".**

| PSI resource | Measure | Source | Root | How it differs from PSI |
|---|---|---|---|---|
| CPU | `runq_wait_share`: Δ(Σ CPU run-queue wait) / Δt, plus each process's Δwait / Δt. The processes are the llama server and each resident. | `/proc/schedstat`, `/proc/<pid>/schedstat` | No | It is the average number of waiting tasks, not the share of time when at least one task waits. It can exceed 1. |
| Memory | Rates of `allocstall_*`, `pgscan_direct`, `pgsteal_direct`, `compact_stall`, `workingset_refault_*`, `pgmajfault` and `pswpin`, plus cgroup `memory.events` | `/proc/vmstat`, cgroup v2 | No | These are stall events, not stall time. |
| I/O | `nvme0n1` busy share (Δ`io_ticks` / Δt) and mean queue depth (Δ`time_in_queue` / Δt) | `/proc/diskstats` | No | The busy share is device-wide, not per-task stall. |

**How it is built: source-only, under D-135.**
- **A read-only sampler module.** It reuses #330's reducer design:
  - Δ over `CLOCK_MONOTONIC`, within one boot (`/proc/sys/kernel/random/boot_id`);
  - reject a negative delta or a counter wrap;
  - fail to `NOT_COMPUTABLE` on a missing or malformed file.
- **Where its output goes.** Into the scheduler `summary` and the T-6 replay inputs, as `TELEMETRY`.
- **Not an admission input yet.** That waits until a window shows it tracks call latency.
- **When it reaches the Orin.** With the next deploy (step 2), whose receipt names it.

**Qualification on the target itself, read-only.**
- **Data.** In flag 1's 24 h window and in the T-9 window, record the measures beside each call's wait, its running time and `DEADLINE_MISSED`.
- **The result.** The receipt states how well each measure tracks latency.
- **What this answers.** #310's "target pressure is unqualified", measured on the target and with each measure under its real name.

**What changes when the owner says yes:**
- **The bundle.** Row `336-psi` becomes `stall-measures`: `PENDING`, then `OBSERVED` after flag 1's window. It notes that PSI is unavailable on stock R39.2.2 and is not pursued (no spare board).
- **#336** closes as not planned.
- **#330** is re-scoped from PSI to these measures.
- **#310's** disposition is updated for target pressure only. Its other prerequisites (reproduction, cancellation contract review) are unchanged.
- **The owner ask** "A spare board for a PSI kernel" is removed.

**B. Later, and only if A's memory counts prove too coarse: time spent in direct reclaim.**
- **What it measures.** `vmscan:mm_vmscan_direct_reclaim_begin/end` and the compaction begin and end tracepoints, through tracefs or a small BPF program, give the time tasks spend stalled in reclaim. On this kernel, that is the nearest thing to PSI's memory `some`.
- **Its cost.** It needs root and a runtime tracing change: reversible, with no reboot. So it would need its own yes and a bounded window. It is not proposed now.

**C. Not recommended: a PSI kernel on the residents' Orin.**
- **The risk.** With one boot entry and no A/B, a kernel that fails to boot leaves the fleet down until someone recovers the board in person.
- **The rule it breaks.** It also breaks "never reflash the residents' Orin".
- **Building it off-board** without booting it gives an artifact that cannot be qualified.

## The decision asked for

One yes: **"Replace PSI with named stall measures on the stock kernel, as in NO-SPARE-BOARD-BRIEF.md"**.

A yes leads to:
- **A D-NNN** recording it.
- **One source-only ticket.** It covers the sampler, its tests, and the summary and replay fields.
- **The bundle, issue and owner-ask changes** listed above.

No live change comes from the yes itself. The sampler reaches the Orin with the next deploy.
