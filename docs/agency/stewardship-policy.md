# Generator service after observed use

This optional extension of [the restart experiment](restart-policy.md)
keeps the same personal packet and wire commands. Pass two independent
keyword-only booleans to `restart_policy.decide`. The default for both is
false. The host pins the settings for all invocations in an experiment.
Once a request begins, changing either flag causes the controller to hold
its current state. Flags in resident input cannot enable the experiment.

- `extend_draws=True` gives the buyer up to six draws over eighteen cycles
  from first observed service. Each still needs the same machine, an
  available personal offer, three elapsed cycles since the last draw and
  a reserve below 76. Loss of service retires the goal immediately.
- `preventive_repair=True` keeps the seller monitoring the same standing
  request after two paid draws and recovery of its own reserve.
  Monitoring ends after twelve cycles from restoration. It never creates
  another request or repeats the restoration.

## Decision evidence

A seller must have its own creation and restoration evidence, the previous
sale and its partner's matching request. After restoration the generator
loses two condition points per draw in this experiment. The seller compares
its two paid draw receipts with current condition. At condition 38 or lower,
at least eight further points of wear must remain after accounting for the
seller's two draws. The `restart.usage` record preserves this calculation and
the observation sequence and cycle. Additional wear is evidence of use under
these rules. It does not identify another resident or establish their current
reserve.

The seller only harvests if an otherwise valid personal repair offer reports
missing cargo. After the equipped harvest, the controller checks wear,
receiver inventory and the live repair offer again. One repair must debit one
cargo, three energy and two compute, and the same generator's condition must
increase. The prior harvest costs one energy and one compute. Two surplus
units can restore four energy through verified scheduler fuel burns. The
seller stops once those are reconciled or after sixteen cycles since
restoration. Changed terms, missing access or rejection cause deferral. The
controller can still reconcile paid fuel after deferral. One successful repair
cannot authorize another.

## Pilot interpretation

The first isolated four-way pilot used seed `canyon-29` and 170 rounds.
Each pair of flags was tried once. These are observations from one layout.

| Extended draws | Preventive repair | Buyer energy | Buyer phase | Seller energy |
|---|---|---|---|---|
| Off | Off | 70 | deferred | 78 |
| On | Off | 70 | deferred | 78 |
| Off | On | 70 | deferred | 78 |
| On | On | 78 | complete | 78 |

Both repair cases raised condition from 38 to 53. Only the combined case
permitted two further personal draws. In this
pilot the additional service consumed one equipped harvest, its associated
tool wear and compute. The unchanged seller energy balance alone cannot
establish profitability. Long-run availability and the effect of competing
users remain unmeasured.

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m unittest tests.test_restart_policy tests.test_stewardship_policy`.
Resume with the original flags and paired world and controller checkpoints.
For a control run use an isolated pre-request checkpoint and default flags.
No Worker, credential or storage migration is required.
