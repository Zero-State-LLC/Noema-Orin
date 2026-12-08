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
  | `goal` | GoalPlanner proposals (R6; no caller yet) | 6 s | 400 |
  | `speech` | Grounded speech drafts (R7; no caller yet) | 6 s | 200 |
  | `reflection` | The local fallback of session-end reflection | 30 s | 240 |
  | `batch` | Offline evaluation on the board (no caller yet) | 120 s | 512 |

  Override any value with `NOEMA_SCHED_<CLASS>_DEADLINE_S` or `NOEMA_SCHED_<CLASS>_MAX_TOKENS`. A value that is
  not a positive number stops the resident at start-up rather than run with a guessed table.
- **Admission (R4).** The scheduler samples `admission_signals` at most once a second. RED admits only `survival`
  and `turn`; AMBER holds `reflection` and `batch`. An unreadable sample counts as AMBER. A held call waits for its
  turn until its deadline; it does not block calls behind it.
- **Deadlines.** The deadline starts when the call is queued. If it passes while the call waits, the call never
  runs. If the answer arrives after it, the answer is discarded. Either way the caller gets `SchedulerAbstain`:
  `_ask` returns no choice (the same path as an unusable model answer, so the planner fallback decides and the
  turn is not counted as a model turn), and reflection skips this session's drift. A deadline miss never falls
  through to the cloud or to the last-resort local call.
- **Embeddings** (`:8082`) never take the slot. Each one is recorded as an `embed` row with its duration (O-1).
- **Recovery.** A row whose process has died, or whose deadline plus 5 s has passed, becomes `ABANDONED`, so a
  crashed resident cannot hold the slot. Finished rows older than one day are deleted.

## What it does not do

- **No receipts.** D-129 defers the #337 terminal receipts to T-13 (#411). The rows are TELEMETRY. Their states
  (`QUEUED`, `RUNNING`, `DONE`, `NO_RESULT`, `CALL_ERROR`, `DEADLINE_MISSED`, `ABANDONED`) are deliberately not the
  receipt words, and `TerminalReservationStore` is unchanged. Joining this queue to `ScheduledInferenceExecutor`,
  which needs that store, is part of T-13.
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
