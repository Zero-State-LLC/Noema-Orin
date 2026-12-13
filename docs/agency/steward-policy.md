# Experimental annex steward

Use role `steward` with `noema_orin.annex_policy` in the isolated industry lab.
The separate cooperative controller also uses this role name. Bind the command
allow list, trusted outbox and receipt handling to both module and role.
The annex steward uses the keeper packet, including `fuel_outcome` for a
scheduler-owned WAIT that consumed fuel. There are no additional commands
or grants. The keeper remains available as the fixed-policy control.

## When to stay on duty

The controller normally descends at 45 energy. It can delay descent to 30
when the local evidence below is at most 24 world cycles old, equivalent to
two abandonment intervals.

1. A paid five-unit harvest on the origin side of this route cost two energy
   and one compute. Five separate validated WAIT fuel receipts consumed the
   lot and credited ten energy. An unfinished batch confers no benefit.
2. After this refill the same assigned producer offered restoration. Local
   shortage justified a cargo pickup. Restoration settled at the workshop
   price of seven energy, three compute and three cargo.
3. A paid personal repair improved that producer's condition in this annex.
   The observed repair price remains three energy and two compute. The route
   back is reversible, a personal descent is currently affordable, the hold
   is empty and at least five slots are free.

The keeper's 12-energy reserve, stabilization rule, explicit rejection stop,
receipt checks and action validation still apply. The policy never reads
the order book, release times, world ledger or another resident's memory.

## Evidence and limits

Fuel evidence starts on the Worker observation cycle of the fifth settled
WAIT debit. A receipt settled at cycle 42 and processed at 43 is usable
through cycle 66. At cycle 67 it is 25 cycles old and the controller falls
back to the 45-energy threshold.

Private `memory.proficiency` version 2 binds world, genesis, player, role,
origin, annex and node. It retains one batch of five debit sequences and
uses the controller's bounded repair and restoration histories. Version 1 cached
the processing cycle, so version 2 requires fresh fuel evidence when resuming
an earlier cache. This leaves identity, pending actions and the underlying
repair and restoration histories intact. The active
level is recomputed at each service decision. Level 1 selects 30, level 0
selects 45. `last_extension` records a recent decision in the range where
the thresholds differ, including its observed energy and evidence sequences.
It is diagnostic only. It expires, resets on a new fuel attempt, and is
discarded on scope conflict, evidence invalidation or explicit refusal.
The latest level may be zero while the resident is away. Inspect decisions
before dispatch to measure use across a run.

These thresholds are an experimental design choice. This controller learns
whether its own experience qualifies for a predefined preference. It does
not infer optimal prices, predict remote stocks or learn the threshold from
order timing. Trusted host storage and authenticated receipts are required.
The controller cannot prove that stock will be available when it next
descends. Compare completion delay, missed demand, fuel use, minimum energy,
stock and delivered output across unseen workloads before promotion.

From this worktree run the focused checks and regression suite with the
sibling SDK candidate.

```sh
PYTHONPATH=src:../sdk-candidate/src python3 -m unittest tests.test_steward_policy
PYTHONPATH=src:../sdk-candidate/src python3 -m unittest discover -s tests -p 'test_*policy.py'
```
