# Receipt pruning: a recommendation for the owner's decision (2026-12-09)

**Status: a proposal.** Nothing is decided, and no code is written. D-124 records pruning as undecided. This brief asks for one decision before `NOEMA_SCHED_RECEIPTS` can stay on. #337's native run does not need it: that run prunes nothing (D-142).

## Why a rule is needed

- **The store fills.** The #333 store (`TerminalReservationStore`) holds at most `NOEMA_SCHED_RECEIPTS_LIMIT` rows, and 100,000 is the code's maximum. When it is full it fails closed: every scheduled chat call abstains.
  - At one call a second, 100,000 rows last about 28 hours.
  - So a standing flag without pruning stops all local chat within about a day.
- **The ledger grows without bound** (`OBSERVED` in code). T-13's ledger table `sched_receipts_v1`, in the scheduler database, gets one row per call and is never deleted. At one call a second that is about 86,400 rows a day (`INFERRED`: roughly 15 MB a day). It does not fail closed, but it has no ceiling.

## The facts any rule must respect (`OBSERVED` in code and DECISIONS.md)

- **D-124's tombstone rule.** "`NEVER_STARTED` tombstones are kept at least as long as their matching reservations". A reservation can be claimed only by its own call, inside that call's deadline. The longest class deadline is `batch` at 120 s, plus the scheduler's 5 s grace.
- **D-124's crash rule.** A same-key retry after a durable `COMPLETED` must not rerun. Every key's `request_id` is a fresh `uuid4` per call (`inference_scheduler.py`), and T-13 never retries a key. So a pruned key never comes back.
- **D-124's global single hold.** At most one `RESERVED` or `RUNNING` row may exist. Pruning must never delete a held row.
- **The store has no timestamp.** Its columns are scope, backend, generation, `request_id` and state. The ledger does have times: `created`, and `resolved` once the receipt is terminal.
- **Telemetry retention.** The scheduler deletes finished `sched_v1` telemetry rows after 24 h.

## Recommendation: age-based pruning of terminal receipts, timed by the ledger

1. **What may be pruned.** Only a store row in a terminal state (`COMPLETED`, `CANCELLED_EXECUTION_ENDED`, `NEVER_STARTED`, `FAILED`) whose ledger row is `resolved` more than `KEEP` ago. The default `KEEP` is 24 h, the same as the telemetry rows, so every telemetry row still has its receipt.
   - **Held rows are never pruned.** The delete names the state: `DELETE ... WHERE request_id = ? AND state IN (<terminal>)`.
   - **A row with no ledger row is never pruned.** It stays, and the limit still bounds it.
2. **Evidence survives as counts.** Before deleting, add the rows' counts by hour and state to a new `sched_receipts_pruned` table in the scheduler database. Then delete the store rows and their ledger rows.
   - If the process dies between the two deletes, the next pass removes the orphaned ledger rows.
   - That batch's counts may then be short, and they are labelled as such.
3. **Where it runs.** In the existing reaper pass, which is already throttled to every 0.5 s. Batches are bounded at 500 rows, each in its own short `BEGIN IMMEDIATE`.
4. **When it runs.** Only when `NOEMA_SCHED_RECEIPTS_KEEP_S` is set, with a minimum of 3,600 s. Unset means no pruning, exactly as today. The native run keeps it unset.
5. **The native run's store is kept.** At the end of the run, copy it read-only to `~/backups/` before any pruning is turned on. It is #337's evidence.
6. **The limit stays a backstop.** Keep 100,000. With a 24 h `KEEP`, the store holds about one day of calls: about 86,400 rows at one call a second.
   - If `receipts-summary` shows `used_pct` at 90 or more, the call rate is above about 1.04 a second.
   - Then lower `KEEP`, for example to 12 h, rather than raise the limit.

**Why it is safe against D-124.**
- A tombstone outlives its reservation by about 700 times the longest possible claim window: 24 h against 125 s.
- No key is ever reused, so no same-key retry can lose its stored state.
- Held rows are outside the delete.

## Alternatives considered

| Option | Why not |
|---|---|
| Never prune; raise the limit | The code's maximum is 100,000 (`_MAX_BOUND`), about a day. Raising it only delays the fail-closed stop, and the store and ledger still grow without end. |
| Prune the oldest terminal rows by count, using SQLite's rowid order | There is no age guarantee: a burst could prune rows only minutes old. It also needs the same evidence and ledger handling, so it is no simpler. |
| Add an `ended_at` column to the store (schema 3) | It changes the normative #333 fixture a second time, when the ledger already records the time. |
| Rotate the store file when it is full | Reservations made in the old file could be claimed against the new one, because each call opens the store anew. Fail-closed abstains and unresolved ledger rows would follow. |

## The decision asked for

One yes: **"Allow pruning of terminal #333 receipts 24 h after they resolve, keeping per-hour counts, as in RECEIPT-PRUNING-BRIEF.md"**.

- **The record.** A yes amends D-124's "pruning is undecided" in a new D-entry; D-124's own text is never edited.
- **The build.** It is one source-only ticket: the store's delete method, the reaper step, the counts table and tests. It needs its own green gate.
- **Going live.** Setting `NOEMA_SCHED_RECEIPTS_KEEP_S` on the Orin, together with a standing `NOEMA_SCHED_RECEIPTS=1`, would remain a live step.
