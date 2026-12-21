# Hermes handoff · Flag 3 interim evidence

**The window is still open.** This is a checkpoint for #393 under D-178 and D-188. The Orin runs the [version 4 package](../DEPLOY-794bf4f-2026-12-21.md) from `794bf4f` with client 0.3.7. The [isolated replay](../T9-GOAL-V4-2026-12-21.md) cleared the start gate. Its 88 valid proposals in 90 cases do not establish live acceptance or completion.

## Observed on December 21, 2026

The [aggregates](aggregate.json) are cumulative since the roll finished. Read each row independently. The first of ten readings was the opening check. The other nine were automatic. All ten showed six flagged residents, the original server process, zero resident restarts and no rollback.

| UTC | Goal misses / finished | Turn misses / finished | Survival misses / finished | MemAvailable |
|---|---:|---:|---:|---:|
| 02:37:47 | 26 / 31 | 0 / 5 | 1 / 6 | 2,021 MiB |
| 07:38:12 | 166 / 199 | 2 / 59 | 1 / 6 | 1,954 MiB |
| 10:38:32 | 252 / 303 | 2 / 89 | 1 / 6 | 1,977 MiB |

All 252 goal misses were late after starting. Of the two turn misses, one expired in the queue and one ran late. The turn miss share was 2.25%, above the 2% aspiration and below the D-178 stop rule of more than 10% after at least 20 finished turns. The survival sample remains small. At 11:25 UTC the reader and end timers were scheduled and the sampler was active.

At the first hour the 26 late goals had a median queue wait of 0.223 seconds and a median total of 6.008 seconds against a six-second budget. The scheduler releases timed-out calls, so their full generation time is unknown. It records no output token counts. At six hours a running goal overlapped all 5.004 seconds the queued turn waited. Another turn waited behind a goal for 3.584 seconds and finished. The late turn and the survival miss had no such queue overlap.

Timing arrays give count, median, p95 and maximum in seconds after the count. Overlap arrays omit the count, which is supplied separately. The read-only calculation groups finished calls from the roll through each cutoff. It intersects each queue interval, ending at start or expiry, with running goal intervals. All percentiles use nearest rank. No individual records are included.

## Synthetic contention check

The [offline fixture](budget.py) uses the pinned scheduler with one SQLite queue per pair, green admission and a virtual clock. One urgent call arrives 1, 3 or 5 seconds into a goal. Goal workloads take 5.197, 6.9935, 8.4632 or 11 seconds. These represent the live success median, isolated replay median and p95, and a stress case. Survival and turn workloads take 0.848 and 0.957 seconds with 2 and 5 second budgets respectively. Simulated timeouts overrun by 8 milliseconds.

| Goal budget | Goal successes / 24 | Survival successes / 12 | Turn successes / 12 |
|---|---:|---:|---:|
| 6 s | 6 | 4 | 8 |
| 8 s | 12 | 1 | 6 |
| 9 s | 18 | 1 | 6 |
| 12 s | 24 | 1 | 5 |

An independent run reproduced all 96 pairs. Longer goal budgets cost urgent completions in these forced overlaps. This grid cannot estimate live rates or the effect of shortening answers. Before proposing a live override, compare both approaches under matched demand and check validity as well as latency. No live override or second window is authorized by this handoff.

From the repository root on the tested source with Python 3.12, run

```bash
PYTHONPATH=src python3 -B docs/evidence/FLAG3-INTERIM-2026-12-21/budget.py
```

## Closing the window

1. Check [NEXT](../../handoff/NEXT.md) and the [runbook](../../handoff/V1-FLAG-WINDOWS.md). The start was December 21 at 01:37:39 UTC. The Orin owns the scheduled end on December 22 at 01:37:39 UTC and automatic rollback. Leave the fleet unchanged.
2. The Mac receipt task is scheduled about 30 minutes later. If interrupted, first check for a closing PR, the official `summary flag3`, existing replay output and a running replay unit. A missing end at receipt time, a start failure or any rollback requires **ACTION NEEDED** and owner review.
3. For a completed window, reuse the verified result or perform the single D-173 capped T-6 replay in the runbook. Keep only approved aggregates. Distinguish scheduler counts, session lines and retained proposal logs. Report valid answers over model answers, adopted and valid but unadopted counts, rejections and unanswered attempts separately. No answers means validity is unavailable. The retained logs cannot establish a window-only rate.
4. Record the decision and open the separate closing PR. Leave it unmerged pending check-in C. No Flag 4, model change or training follows from this interim PR.
