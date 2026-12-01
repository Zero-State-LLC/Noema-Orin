# Two-slot native ledger mapped to the #333 fixture (#337 F5)

The merged #333 fixture (`src/noema_orin/terminal_reservation.py`, `docs/agency/rollout/TERMINAL-RESERVATION-FIXTURE.md`) is the reservation model Orin has today. The native CPU lab carried in `llama-cpu-lab.patch` publishes into a different store, the two-slot ledger (`tools/server/noema-cpu-lab/two_slot_ownership.py`). This page says which #333 rules the two-slot ledger keeps, which it relaxes, and what it adds. `tools/server/noema-cpu-lab/test_333_mapping.py` runs each row against both stores side by side.

**Decision (D-124, 2026-12-01; owner decision, Danny, 2026-12-01 7:31 AM PT, confirmed in chat, see `DECISIONS.md`): #333 is normative for Orin and for #337. The two-slot ledger is lab-only.** Results against the two-slot ledger, including every harness in this carrier, do not satisfy #337 closure.

## States

| #333 fixture | Two-slot ledger | Notes |
|---|---|---|
| `RESERVED` | `RESERVED` | Same meaning: persisted before dispatch, competes with the tombstone. |
| `RUNNING` | `RUNNING` | Claimed by the trusted scheduler. Two-slot also binds the native task id, unique per backend generation. |
| (none) | `RETIRED` + `intent` | Added. The scheduler made the task unschedulable and recorded its intended outcome. Still a hold. |
| `COMPLETED` | `COMPLETED` | Two-slot reaches it only by publishing a `RETIRED` task whose every referencing batch is fenced, and only if the task entered at least one batch. |
| `CANCELLED_EXECUTION_ENDED` | `CANCELLED_EXECUTION_ENDED` | Exists in both stores. The carried native lab never sends it (no cancellation receipts in either lab path). |
| `NEVER_STARTED` | `NEVER_STARTED` | Same: only from `RESERVED`, blocks any later claim, replay-safe. |

## Invariants

| # | #333 rule | Two-slot ledger | Test |
|---|---|---|---|
| K1 | One held request; a second reservation is refused | Kept per owner: one hold per owner across all backends and generations | `test_kept_one_hold_per_owner_blocks_second_request` |
| K2 | Exact identity is scope, backend, generation, request id | Kept, with owner in place of scope; claim and terminal need the exact generation | `test_kept_exact_generation_required_for_claim_and_terminal` |
| K3 | A new generation does not revoke an earlier hold | Kept | `test_kept_new_generation_does_not_revoke_running_hold` |
| K4 | `NEVER_STARTED` only from `RESERVED`, atomic against claim, idempotent | Kept | `test_kept_never_started_only_from_reserved_and_blocks_claim` |
| K5 | Terminal only for started work; same-terminal replay idempotent; conflicting terminal refused | Kept | `test_kept_terminal_only_for_started_work_and_replay_is_idempotent` |
| K6 | Missing storage denies, never recreated | Kept in code: the ledger opens its file with `mode=rw` and never creates one outside `initialize` | no dedicated two-slot test (the single-slot store is covered by `run_cpu_scheduler_receipt.py`) |
| R1 | One hold **across all scope keys** | **Relaxed**: two holds in total, at most one per owner; a third owner is refused | `test_relaxed_two_owners_hold_at_once_where_333_allows_one` |
| A1 | (none) | **Added**: `RETIRED` keeps the hold until every batch that references the task is fenced and closed | `test_added_retired_still_holds_until_every_batch_is_fenced` |
| A2 | (none) | **Added**: `COMPLETED` requires at least one recorded batch for that task | `test_added_completion_requires_a_recorded_batch` |
| A3 | (none) | **Added**: batches, rows, slice attempts and a launch registry (writer authority per generation) | existing unit tests in `noema-cpu-lab` |

## What neither store proves

Both take fence testimony from the scheduler. #333 says the store "does not prove who called it, authenticate transport, observe GPU work". The lab now authenticates the scheduler-to-ledger channel with a per-launch HMAC key and a peer-credential check, but the fence verdict is still the scheduler's own claim, and nothing here observes accelerator work.

## Decision

D-124 (owner decision, see `DECISIONS.md`) keeps #333 normative. A CPU qualification of #337 would need the native bridge to publish into a single-hold store that follows #333 (or an explicit later decision that amends #333). Nothing in this carrier makes that claim.
