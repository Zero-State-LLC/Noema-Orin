# Inference scheduler (T-2, #395; v1 SPEC R3; D-129)

The six residents are separate processes that share one llama-server slot (`--parallel 1`, :8081). Without
coordination they race for it, and a reflection can hold the slot while a turn waits. With
`NOEMA_INFERENCE_SCHEDULER=1`, every local model call a resident makes joins one host-wide queue first.

The flag defaults off. With it off, nothing changes: the adapter calls llama-server exactly as before, and no
database is created.

## What it does

- **One call at a time.** The queue is a SQLite database shared by all residents. One row is `RUNNING` at a time.
- **Classes.** A queued higher class always starts first. A running call is never cancelled.

  | Class | Used for | Deadline | Token cap |
  |---|---|---|---|
  | `survival` | A turn choice at or below the resident's energy reserve floor | 2 s | 60 |
  | `turn` | Any other turn choice | 2 s | 60 |
  | `goal` | GoalPlanner proposals (R6, T-7; [GOAL-PLANNER.md](GOAL-PLANNER.md)) | 6 s | 400 |
  | `speech` | Grounded speech drafts (R7, T-8; [GROUNDED-SPEECH.md](GROUNDED-SPEECH.md)) | 6 s | 200 |
  | `reflection` | Session-end reflection on the board (T-5, below) | 30 s | 240 |
  | `batch` | Offline evaluation on the board (no caller yet) | 120 s | 512 |

  Override any value with `NOEMA_SCHED_<CLASS>_DEADLINE_S` or `NOEMA_SCHED_<CLASS>_MAX_TOKENS`. A value that is
  not a positive number stops the resident at start-up rather than run with a guessed table.
- **Admission (R4).** The scheduler samples `admission_signals` at most once a second. RED admits only `survival`
  and `turn`; AMBER holds `reflection` and `batch`. An unreadable sample counts as AMBER. A held call waits for its
  turn until its deadline; it does not block calls behind it. A call held to its deadline has the reason
  `not_admitted`.
  - **Units (D-169).** Beside the host's signals it reads the cgroup memory of `noema-llama-server`,
    `noema-embed-server` and the resident's own unit, each only if it runs on that host. `NOEMA_ADMIT_UNITS`
    (comma-separated) names other units, and a named unit that is absent reads AMBER.
  - **Recording them.** The scheduler keeps no sample. For a receipt, `python3 -m noema_orin.admission_signals sample
    --duration-s N --unit noema-llama-server > FILE` writes one line a second, and `summary FILE` reduces them.
    `level` includes the units; `host_level` is the host's signals alone.
- **Deadlines.** The deadline starts when the call is queued. If it passes while the call waits, the call never
  runs. If the answer arrives after it, the answer is discarded. Either way the caller gets `SchedulerAbstain`:
  `_ask` returns no choice (the same path as an unusable model answer, so the planner fallback decides and the
  turn is not counted as a model turn), and reflection skips this session's drift. A deadline miss never falls
  through to the cloud or to the last-resort local call.
- **Embeddings** (`:8082`) never take the slot. Each one is recorded as an `embed` row with its duration (O-1).
- **Recovery.** A row whose process has died, or whose deadline plus 5 s has passed, becomes `ABANDONED`, so a
  crashed resident cannot hold the slot. Finished rows older than one day are deleted.

## Local reflection (T-5, #398; R5)

Session-end reflection (`reflect()`) asks hosted reflection first. When that is unavailable, which is always the case
in independent mode, the board reflects only if both of these hold:

- `NOEMA_REFLECT_LOCAL_FALLBACK=1` (the existing D-015 flag; default off).
- The scheduler is on.

The call runs in the `reflection` class. So it starts only on green admission and never ahead of a queued call of a
higher class, and it gives up after 30 s. With the flag on but the scheduler off, the board does not reflect: neither
guarantee could hold, and one 240-token reflection would hold the shared slot ahead of other residents' turns. The
RSI ratchet is unchanged.

While a reflection runs it is not cancelled. Turns that queue behind it wait, and those that pass their 2 s deadline
abstain (the planner decides those turns).

Each session line says how its reflection went, in `reflection_route`:

| Route | Meaning |
|---|---|
| `cloud` | Hosted reflection answered. |
| `no_cloud` | Hosted reflection gave nothing and the local flag is off (D-015). |
| `local_unscheduled` | The local flag is on but the scheduler is off, so the board did not reflect. |
| `local` / `local_empty` | The board answered / answered with nothing. |
| `local_abstain` | Not green in time, or still queued at the deadline. |
| `local_error` | The local call failed. |

The field is absent when reflection was not due. `reflection` keeps its existing labels.

## Terminal receipts (T-13, D-141)

D-129 deferred the #337 terminal receipts to T-13 (#411). The owner's 2026-12-09 approval (D-140) lifted D-125's
pause for them. They ship behind a second flag.

- **The flag.** `NOEMA_SCHED_RECEIPTS=1`, default off. It works only when `NOEMA_INFERENCE_SCHEDULER=1` is also
  set. With it off, the scheduler behaves exactly as T-2 shipped it: the call runs in-process, and nothing reads
  or creates the receipt store or the ledger table (tested). Turning it on for residents is a separate owner
  gate. Nothing in this change turns it on.
- **The store.** One `TerminalReservationStore` for the host, at `<players root>/shared/inference-receipts.db`
  or `NOEMA_SCHED_RECEIPTS_DB`. Opening it never creates it. Provision it once with
  `python3 -m noema_orin.inference_scheduler init-receipts`, which refuses to replace an existing file. It must
  be schema 2, the first schema that can hold `FAILED`. A missing store or a schema-1 store makes every
  scheduled chat call abstain without running. `python3 -m noema_orin.inference_scheduler receipts-summary`
  prints the store's state counts, `total`, `held`, `limit` and `used_pct`: aggregates only (D-142).
- **The key.**
  - scope: the member;
  - backend: `llama-server-resident`;
  - generation: `resident-v1`, or `NOEMA_SCHED_RECEIPTS_GENERATION`;
  - request id: the scheduler row's id.
- **The flow for one call.** The call takes its turn in the queue first, as before. Then:
  1. It reserves its key. If any hold exists anywhere, on any key (D-124 "Global single hold"), the caller
     abstains (`receipt_unavailable`) and the call never runs.
  2. It starts the standalone worker (`inference_deadline.run_llama_call`). This is the same supervised exec
     machinery as `run_request`: an owner EOF pipe, the owner's PID, and the call's absolute deadline.
  3. It records the worker's process start identity in the ledger.
  4. It claims the key (`RUNNING`).
  5. Only then does it write the request to the worker.
- **How a call ends.**

  | Receipt | When | The caller gets |
  |---|---|---|
  | `COMPLETED` | The whole HTTP 2xx answer arrived, and the commit is durable. Only then is the result returned. | The answer. |
  | (none) | The `COMPLETED` commit failed. An HTTP 200 never counts (D-124). | `SchedulerAbstain("receipt_commit_failed")` |
  | `CANCELLED_EXECUTION_ENDED` | llama-server answered with an explicit HTTP error status. | `None`, as before. |
  | `FAILED` | A deadline miss, or a transport or worker failure, once the worker process is confirmed gone (D-124 "Timeout hold release"). | `SchedulerAbstain("deadline_missed")` on a deadline miss, else `None`. |
  | (held) | The worker's exit cannot be confirmed. The hold stays `RUNNING`. | `SchedulerAbstain("receipt_unresolved")` |
  | `NEVER_STARTED` | The worker never got the request (it failed to start, or the claim was refused). | `SchedulerAbstain("never_started")` |

  `FAILED` describes local worker termination only. It never claims that remote GPU work was cancelled.
- **"Confirmed gone".** Either the call's own kill and `waitpid` reaped the worker, or a successful
  process-table read shows no process, a zombie, or a different start identity under the recorded PID
  (`process_identity.py`). An unreadable process table is never taken as death.
- **Owner death.** A small ledger table, `sched_receipts_v1` in the scheduler database, records each key's owner
  and worker identities. Any resident's `_reap` then finishes a dead owner's receipt:
  - `RESERVED` becomes `NEVER_STARTED`. The request is written only after the claim.
  - `RUNNING` becomes `FAILED`, but only once the worker is confirmed gone. The worker exits by itself on owner
    EOF or at its deadline.
- **Crash after receipt.** If `COMPLETED` is durable and the owner dies before returning, nothing reruns. The row
  stays `COMPLETED`, the same key can never be reserved again, and the next call is a new key. The store keeps no
  answer text, so a same-key retry gets the stored receipt, not the stored result.
- **Liveness cost of failing closed.** These cases keep the one host-wide hold `RUNNING`, and every resident's
  scheduled chat calls abstain until the hold is finished:
  - a live owner whose worker cannot be confirmed gone;
  - a lease past its deadline while the owner still lives (that row's queue entry still becomes `ABANDONED`, but
    its receipt is not touched);
  - an owner that dies between starting its worker and recording the worker's identity.

  The last case needs an operator, who must confirm by hand that the worker is gone before writing `FAILED`.
- **The store's limit.** The store holds at most `NOEMA_SCHED_RECEIPTS_LIMIT` rows (default 300, at most
  100,000). Once full, it fails closed: every scheduled chat call abstains. At one call a second across the host,
  300 rows last five minutes and 100,000 about 28 hours. **#337's native run (D-142):** limit 100,000, no pruning
  (`NOEMA_SCHED_RECEIPTS_KEEP_S` stays unset), 24 h at most, ended early at `used_pct` 90.
- **Embeddings** stay untimed and unreceipted (O-1). The D-124 hold covers chat calls only.

## Receipt pruning (D-143)

The owner agreed the rule on 2026-12-09 (D-143). Pruning is off unless `NOEMA_SCHED_RECEIPTS_KEEP_S` is set, and
it works only with `NOEMA_SCHED_RECEIPTS=1`. Unset, nothing is pruned and no table is added: behaviour is exactly
as before (tested). The native #337 run keeps it unset.

- **The setting.** `NOEMA_SCHED_RECEIPTS_KEEP_S`: a whole number of seconds, at least 3600. Anything smaller or
  malformed stops the resident at start-up (`ValueError`), as a bad `NOEMA_SCHED_RECEIPTS_LIMIT` does.
- **What is pruned.** Only a store row in a terminal state (`COMPLETED`, `CANCELLED_EXECUTION_ENDED`,
  `NEVER_STARTED`, `FAILED`) whose ledger row (`sched_receipts_v1`) is `resolved`, and was resolved more than KEEP
  seconds ago. `resolved` is wall-clock time (`time.time()`), and the cutoff uses the same clock.
  - Every store delete names the terminal states, so a held `RESERVED` or `RUNNING` row is never deleted, even when
    a ledger row claims it is resolved.
  - A store row with no ledger row is never pruned.
  - It works on schema-1 stores too (which never hold `FAILED`). The store schema is unchanged.
- **Counts first.** Under the store's write lock, and before anything is deleted, each terminal row is counted by
  the UTC hour of its `resolved` time and its state into `sched_receipts_pruned(hour, state, n)` in the scheduler
  database (`n += count`). In the same ledger transaction, its ledger row is marked `pruning`. Then the store rows
  are deleted, then their ledger rows. The counts come from the store's own states for the rows it then deletes.
- **Where it runs.** In the throttled reaper (`SchedulerReceipts.reap`), after the dead-owner pass, one batch of at
  most 500 rows per pass. Each batch is one short `BEGIN IMMEDIATE` on the store. An error in pruning is swallowed
  and never stops or changes the dead-owner pass; the next pass finishes the batch. While a batch holds the store's
  lock, another resident's reserve can time out, and that one call abstains.
  - While the store lock is held, the ledger wait is 0.2 s (`PRUNE_LEDGER_WAIT_S`), the store's own reservation
    wait, not the ledger's usual 5 s. A busy scheduler database rolls the batch back at once.
  - So a pass never holds the store long enough to make a finished call's `COMPLETED` commit fail.
- **After a crash.** A ledger row marked `pruning` is never counted again.
  - Crash after the counts, before the store delete: the next pass deletes the store rows and the ledger rows,
    without counting again.
  - Crash after the store delete, before the ledger delete: the next pass deletes the ledger rows whose store row
    is already absent, without counting them.

  No orphan is left after the next pass. A ledger row whose store row is absent is always deleted uncounted, so
  the counts can be short, never double.
- **Reading it.** `receipts-summary` (with `--db`, `NOEMA_INFERENCE_SCHEDULER_DB` or `--root`) adds `pruned`: totals by state (aggregates only). With no
  scheduler database or no counts table, the key is absent and the command still succeeds.

## What it does not do

- **No receipts with `NOEMA_SCHED_RECEIPTS` off.** The rows are TELEMETRY. Their states (`QUEUED`, `RUNNING`,
  `DONE`, `NO_RESULT`, `CALL_ERROR`, `DEADLINE_MISSED`, `ABANDONED`) are deliberately not the receipt words. The
  receipts above live only in the receipt store.
- **Cloud calls** (Workers AI `/chat` and `/reflect`) are not queued: they do not use the Orin's slot.
- **The phase-2 exec worker** (`--agency-phase2`, test-only today) is not covered. Phase 2 keeps its own admission.

## Where it lives

- Database: `<players root>/shared/inference-scheduler.db` (mode 0600), or `NOEMA_INFERENCE_SCHEDULER_DB`.
- Code: `src/noema_orin/inference_scheduler.py`; the adapter seam is in `OrinAdapter._chat_unadmitted`, the class
  is set by `inference_class_scope` in `_ask` and `reflect`, and `players.py` attaches it at start-up.

## Reading it

```bash
python3 -m noema_orin.inference_scheduler summary --root ~/noema-players --window-s 900
```

The summary (TELEMETRY) reports, per class: state counts, the current queue depth, p95 wait from queue to start,
and Jain's fairness index over each resident's share of calls that finished `DONE`. It also gives the overall
index, per-resident counts, and the call running now. An index needs at least one finished call; otherwise it is
NOT_COMPUTABLE.

## Turning it on (owner gate)

Enabling it on the Orin is a live change and needs the owner. Add `NOEMA_INFERENCE_SCHEDULER=1` to every
resident's environment and restart them; to roll back, remove it and restart.

Check the deadlines first. Without the scheduler a local turn call may take up to 15 s; with it, a `turn` call has
2 s from queueing to answer. If the measured p95 of a local turn call is above that, most turns will abstain, so
set `NOEMA_SCHED_TURN_DEADLINE_S` (and `SURVIVAL`) from the measurement. These are starting values, and R10's
bake-off re-derives them. After enabling, watch `DEADLINE_MISSED` in the summary.

Then check the deadlines against each other. A higher class starts first only among queued calls: a running call
is never cancelled, so a `turn` or `survival` call that arrives during a `goal` call waits for it to finish. A
deadline shorter than the longest call that can run ahead of it can miss on queue wait alone. On the Orin, with
`goal` at 10 s and `turn` at 5 s, 2 of 3 turn misses waited behind a goal call, and Flag 4's first window rolled
back (D-195). `turn` went to 12 s (D-196). `survival` stays at 2 s, and its misses rose the same way. FACTS.md
keeps the Orin's current values.

- Per-call stall measures (D-144): each finished row carries a `stall` column, and `summarize` reports it per class. See [STALL-MEASURES.md](STALL-MEASURES.md).
