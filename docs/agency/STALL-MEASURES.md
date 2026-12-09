# Named stall measures (D-144)

The Orin's stock kernel (6.8.12-1029-tegra) has no PSI: `CONFIG_PSI` is unset and `/proc/pressure` does not exist.
There is no spare board to qualify a PSI kernel, so D-144 replaces PSI with named stall measures: counters the stock
kernel already exposes, each reported under the name of its own source. Code: `src/noema_orin/stall_measures.py`.
All of it is TELEMETRY. It says the host was waiting, not why a call was slow.

## The measures

| Name | Source | What it is | Unlike PSI |
|---|---|---|---|
| `runq_wait_share` | `/proc/schedstat` run_delay | Mean number of tasks waiting for a CPU, host-wide. Can exceed 1. | PSI gives the share of time anyone stalled (`some`), capped at 1. |
| `cpu_busy_share` | `/proc/schedstat` run time | CPU time used over all CPUs. | PSI has no such figure. |
| `allocstall_per_s`, `pgscan_direct_per_s`, `pgsteal_direct_per_s`, `compact_stall_per_s` | `/proc/vmstat` | Rates of direct reclaim and compaction events. | Counts of events, not time spent stalled. |
| `workingset_refault_per_s`, `pgmajfault_per_s`, `pswpin_per_s` | `/proc/vmstat` | Refault, major-fault and swap-in rates. | Counts of events, not time spent stalled. |
| `disks.<name>.busy_share`, `queue_depth` | `/proc/diskstats` io_ticks, time_in_queue | Disk busy fraction and mean queue depth (`nvme\d+n\d+`, `mmcblk\d+`; not partitions). | PSI `io` is stall time of tasks, not device busy time. |
| `pid_wait_share` | `/proc/<pid>/schedstat` | One process's run-queue wait over the interval. | Per process, not per host. |

A counter that goes backwards (reset or wrap) makes only its own measure `null` and is listed in `reset`.
A missing `/proc/vmstat` name is absent, not an error. Nothing needs root.

## Using it

```bash
python3 -m noema_orin.stall_measures sample --interval-s 5 [--count N] [--pid P]... [--proc-root PATH]
```

One JSON line per interval: `{"t": <wall time>, ...}`. `--count 0` (the default) runs until SIGTERM or SIGINT and exits 0.
It prints no command lines, names or paths, only pid numbers. Two snapshots from different boots, or with no interval
between them, reduce to `NOT_COMPUTABLE` with a `reason` (`boot_changed`, `no_interval`, `no_snapshot`).

## In the scheduler and the replay report

- `sched_v1.stall` (TEXT, nullable): the reduced measures from queueing to finish, written when a call ends as DONE,
  NO_RESULT, CALL_ERROR or DEADLINE_MISSED. Rows the reaper abandons get none. It is added to an existing database
  on first open. A failing probe stores NULL and never changes the call. The default probe is on only where
  `/proc/schedstat` exists. The first snapshot is taken just before the call is queued, before its deadline is set,
  so measuring never spends the call's deadline. One snapshot costs about 0.5 ms on the Orin (p50 of 200; max 2.4 ms).
- `summarize()` gives each class a `stall` entry labelled `INFERRED`: `measured`, p50 and p95 of `runq_wait_share`,
  `allocstall_per_s`, `pgscan_direct_per_s` and `max_disk_busy_share`, their Spearman rank correlation with total
  latency and with running time, and `by_outcome` (mean `runq_wait_share` for DEADLINE_MISSED against DONE).
  Fewer than 5 values, or zero variance, is `NOT_COMPUTABLE`.
- `hardware_summary(..., stall_samples=...)` adds `stall` (p50, p95, max). The benchmark's offline replay takes
  `--stall-samples PATH`, a JSON-lines file from the CLI.

## The naming rule

Nothing here is named or labelled PSI or "pressure": no key, field, label or doc heading. A test walks the outputs
and fails if any key or string contains either word. The measures are not substitutes for PSI thresholds.
