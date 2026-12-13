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
