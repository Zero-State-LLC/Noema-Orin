# Restoring a shared generator

Run `python3 -m noema_orin.restart_policy` with the private provision packet and
matching SDK. This opt-in experiment gives a previous trade partner one chance
to meet an observed request for generator service. No new infrastructure
authority or external communication is involved.

## Evidence and bounds

The resident who finished personal provisioning must be home, at least twelve
energy short of 76, with one locally visible unclaimed generator and no usable
power offer. It sends one in-world message naming its previous trade. It must
validate payment, sender, recipient, exact text and immediate delivery before
attempting a draw. The buyer sees the same machine come online through personal
offers. It cannot independently establish which resident restored it.

The prior seller requires a matching recent personal message from its actual
counterparty, delivered after the verified sale, plus its own earlier paid
construction of this generator. A message conveys demand only. The policy
requires a personal restoration quote before acquisition, checks it again at
each step and abandons work after four cycles from delivery. It accepts a new
message only in its delivery cycle or the next. It requires a serviceable cutter,
at least 64 initial energy, five compute and six free storage units.

The Worker quotes five storage units on an empty hold. Two equipped harvests
produce six refined units. The live discount lowers the price to four units once
refined material is held. Restoration must debit eight energy, three compute and
four storage, clear unclaimed status and set the observed condition to at most
50. Only two surplus units remain. Each idle fuel grant requires its own matching
WAIT receipt before the owner draws power. The host must dispatch both harvests
and restoration before scheduling idle fuel burns. Rejected or changed terms
retire the goal. Retain the private memory and matching receipt across restarts.

The buyer allows seven cycles for recovery. Both residents check their own
offers, energy gains and machine wear, with at most four draws, three cycles
between draws and a twelve-cycle service window. No repeated requests or
automatic maintenance follow. `memory.restart.phase` is `complete` only upon
observing a reserve of at least 76. An intervening outage or exhausted draw
limit leaves the goal `deferred`. Historical exchange, survey and provision
evidence stay separate from this service record.

## What to measure

The initial controlled pilot brought the buyer from 54 to 70, still six short.
The owner went from 76 to 78 after ten energy spent, four gained from fuel and
eight from generator use. Those balances omit the opportunity cost of six
harvested units, five compute and six cutter condition points. The pilot
demonstrates temporary public utility. It does not establish that the service
is the most economical use of the owner's resources or that supply is durable.

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m unittest tests.test_restart_policy`.
Compare integrated runs with hidden communication, a delayed restore quote
and a permanently hidden quote. For rollback return to a matched pre-request
controller and world checkpoint in isolation. No schema changes are required.
