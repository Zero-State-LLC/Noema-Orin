# Isolated annex project

Run `python3 -m noema_orin.annex_policy` with the candidate SDK supporting `SURVEY_SITE` and `EXTEND`. This private decision adapter uses one partial observation at a time. The trusted runner supplies the world and genesis IDs, role, observation, previous memory and the result of a pending request. It owns the durable outbox, authenticated transport and receipt origin. Pending work must survive restart unchanged. Do not reset memory to recover an uncertain submission.

## Decisions

* The architect counts the distinct local construction classes with a material cost other than the workshop itself. The estimate assumes one future build of each eligible class and one unit saved on each. At least six such classes, a visible site and affordable material supply justify surveying. The estimate measures potential, not realized demand. A settled survey of that exact site precedes gathering five whole material units and extending. The terminal phase extended confirms a project was started.
* The builder checks for a single visible annex gantry and a matching personal offer attributed to a different resident. It gathers one unit, then assists only the same observed project. The terminal phase commissioned requires the settled update, explicit room commissioning and an observed reversible link.
* The operator waits for a reversible Workshop Annex link and an ordinary production-node quote of four units at the origin. It gathers three, takes the up exit, checks the return route and requires a visible workshop and discounted quote. Only a settled three-unit charge and new production node permit a normal return. The terminal phase returned records both movement receipts through the phase sequence. A node being built does not prove output or ongoing production.

All identities and connections come from scoped observations. The operator checks both directions at the time of use. Request IDs bind actor, world, genesis, role, observed sequence, room and proposed command. Ambiguous offers, a changed target, absent supply or lost access can hold a goal. An explicit rejection quarantines the project. An incomplete receipt keeps the old pending memory. An operator with an invalidated workshop quote may need an independently authorized return plan. No participant has direct topology-writing authority.

## Reproduction and limits

From the generation workspace's Noema-Orin checkout run `PYTHONPATH=src:../sdk-candidate/src python3 -m unittest discover -s tests -p test_annex_policy.py -v`. A survey test skipped under the pre-expansion SDK is not evidence of compatibility. Test the complete candidate stack before promotion. Keep all proposals offline and isolated. This bounded adapter does not resolve overlapping design requests, negotiate reassignment or manage arbitrary layouts. Keep existing hosted authority and deployment settings unchanged.

## Candidate observations

A direct isolated EWM probe on seed foundry-1 used the candidate Worker and SDK, three synthetic principals, fresh Python processes per turn, a JSON world round trip after each action, and an in-memory settlement callback. Both normal and reversed round-robin order reached the three terminal phases at sequence 23. The architect saw eight possible savings. Aggregate material spending was five for the gantry, one for commissioning and three for the production node. The node remained under construction at return. The single fixed socket and a local callback do not establish deployment readiness, general spatial planning or durable hosted recovery.

## Workshop mechanic

In the isolated `industry/1` lab the `mechanic` role follows the operator's
construction path and stays in the annex. A settled creation receipt binds
the node ID. The controller waits for a later world cycle, checks the node,
and abstains while a contribution offer still identifies an unfinished build.
Use the Worker’s PROMOTE and PRODUCTION records to verify actual operation.
The controller has no privileged access to those records.

The mechanic services the node at condition 75 or below. A further five
points of wear at 75 would reduce the two-unit production bonus to one.
A local workshop usually removes the material cost. An explicit missing
cargo refusal and a one-unit price allow a trip down to gather one unit,
then back up to reassess the node. The mechanic reserves enough energy and
compute for both moves, the harvest and repair. Lost access, open trades,
unavailable stock or a changed price can hold the job. The mechanic never
gathers another unit while already carrying one.

Only settled improvements with matching identity, cost, condition event and
fresh node observation enter the last 16 maintenance records. The running
repair count survives restarts. At most one repair is issued per world cycle.
The role remains in `monitoring` after a successful repair. Rejection ends
the attempt and an uncertain receipt remains pending.

Run the following checks against the candidate SDK and built Worker.

```sh
PYTHONPATH=src:../sdk-candidate/src python3 -m unittest discover -s tests -p 'test_*policy.py'
(cd ../integration && node capture.mjs industry canyon-29 19)
```

In the isolated canyon-29 run the Worker promoted the node at sequence 29,
then settled repairs at 57 and 78. Both moved condition from 75 to 90 and
cost three energy and two compute. Round 19 ended at sequence 81 before
the second receipt was processed by the controller. Reopening the paired
stores for round 20 recorded both repairs exactly once. The workshop waived
cargo in this run. The paid cargo path was exercised with unit observations.

## Caretaker recall under renewed demand

The optional `caretaker` role uses the mechanic's initial build and repair
decisions, then considers one restoration of its own abandoned production
node. The Worker supplies the node ID on construction. A unique personal
RESTORE offer for that ID, a recognized price and an explicit lack of cargo
allow a single trip down to inspect stocks. There is no demand or abandonment
signal from the scheduler to this controller.

* In `demand`, the caretaker stays downstairs when whole harvestable material
  stock exceeds eight units. It floors each source independently. At most
  eight is a conservative experiment trigger for a single local producer.
  It measures scarcity, not known order volume. At least the quoted three or
  four units must be obtainable from personal offers before gathering starts.
  The controller reserves the return and restoration budget. Additional
  harvests can only fill the unpaid remainder of that lot.
* In `restoring`, the caretaker compares a fresh personal offer for the same
  node with its saved price. A missing offer, changed price, open trade or
  mismatched inventory suspends spending. The Worker must settle the debit,
  clear the cargo and remove the unclaimed flag. The new condition must agree
  with both the observed entity and the Worker cap of 50. Explicit refusal
  ends the attempt. Unresolved receipts block any second request.
* After one confirmed restoration the controller returns to `monitoring`.
  It will not buy another restoration in this assignment. The rolling repair
  history remains bounded at 16 entries.

During upkeep the caretaker leaves 12 energy uncommitted. Two travel legs
at up to two energy each, one two-energy harvest and two three-energy repairs
motivate the floor. This is a policy allowance, not a guarantee of available
supplies or a new Worker reservation. The price check includes the entire
known trip and the floor. The mechanic's budget policy remains unchanged.

Use the candidate Worker with matching RESTORE quotes and debits and the
candidate SDK's existing BUILD mapping. From the isolated Orin worktree run

```sh
PYTHONPATH=src:../sdk-candidate/src python3 -m unittest discover -s tests -p 'test_*policy.py'
(cd ../integration && node recall.test.mjs)
```

In a local 72-cycle run of the recall harness on seed `canyon-29`, the
caretaker descended at cycle 39. It harvested three units and restored at
cycle 45. The host reopened the paired stores and replayed that same request
without a second charge. The four delayed residents received 60 material
units by cycle 55 and held 48 at cycle 72. The caretaker retained 12 energy.
These observations cover one deterministic scenario and one restoration.

## Repeat stewardship

The optional `keeper` uses the same Worker authority and scoped production
node as the mechanic. It reserves 12 energy for the whole assignment, including
initial construction. At 45 energy or less it descends while the node can
still produce. Each personal fuel harvest costs two energy. The controller
harvests a five-unit lot only with at least 16 whole harvestable units locally
visible, five available on one personal offer, no outstanding trade and
an empty hold. Waits can convert that lot to ten energy. A 67-energy target
leaves room for a full restoration, several repairs and the next trip.

The scheduler still owns WAIT. On a fuel burn it supplies `fuel_outcome` in
the next keeper packet, separate from the ordinary action receipt. It must
persist this result with the outbox before advancing and never overwrite an
unreconciled action. A burn requires a settled receipt, the same player and
room, an ordered WAIT and personal WAIT_FUEL debit, one less cargo, one more
free storage slot and two more energy up to the Worker cap. A quorum WAIT
may also carry ordered scheduled world changes. Additional personal changes
or receipt replay hold the controller for reconciliation. Observing an idle
turn by itself earns no fuel credit. Confirmed partial burns update the
remaining load before any new proposal.

On renewed scarcity the keeper can interrupt charging at 40 energy or above.
A fall from ten or more whole units to eight or fewer permits one inspection
after twelve cycles without personal service. Once the keeper has inspected
an abandoned plant, returning with materials takes priority over charging.
With condition below 60 after a restoration it can pay for additional
workshop repairs while reserving three energy for descent and harvest
above contingency. Payment requires a fresh offer
for the same node, a subsequent low-stock observation, a paid harvest and
a matching second offer back upstairs. The host independently checks the
latest abandonment transition and ownership. The controller retains the
latest eight restoration records, 16 repair records, aggregate counts and
the last fuel receipt ID. Only the `keeper` repeats restorations.

Run `node upkeep.mjs upkeep canyon-29 180` in the sibling integration lab.
The experimental release schedule belongs to the host. The controller does
not receive order release times. Compare service, material consumption,
residual energy and missed restoration opportunities at equal cycle horizons.
Orders delivered and cargo retained are separate measures because the
recipients may also spend cargo during WAIT.
