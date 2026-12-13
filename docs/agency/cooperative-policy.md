# Workshop cooperative controller

The isolated `coop/1` experiment adds three private controllers to an
`annex/1` project. The architect and downstream operator keep their existing
policies. The Worker owns membership, office grants, inventory and commission.
There is no central planner sending commands to the residents.

Run `python3 -m noema_orin.cooperative_policy` with a single JSON packet.
Use the annex controller packet and add `peers`, a mapping from `founder`,
`steward` and `receiver` to three distinct Player IDs. The caller supplies
one of those roles and that Player's authenticated Worker observation.
The private memory binds world, genesis, player, roster, role, room, project
and project owner. Store each returned decision atomically with its outbox.
On restart replay an outstanding request with exactly its previous envelope.
Return the matching receipt and a fresh observation on the next call.

## Decisions and evidence

* The founder observes the outstanding gantry and checks the cost of forming
  and staffing the organization. A matching public name blocks duplicate
  formation. The Worker allocates the organization ID. The founder sends
  a proposal to the designated steward and waits for a matching delivered
  response before adding the steward as a member. Only the Works office
  with resource account authority is eligible. The founder ends in
  `assigned` after a paid assignment and observed occupancy.
* The steward compares the charter and gantry against the proposal from
  the roster's founder. Membership grants no spending permission by itself.
  The steward checks the grant, observed founder, membership, treasury and
  receiver request. Harvesting requires a matching organization and office
  on the affordance, and pays one unit into an empty treasury. Only a settled
  debit, matching transfer to the receiver and empty treasury earn
  `supplied`. This controller keeps the transfer ID.
* The receiver requests one unit from the designated steward when an occupied
  Works office displays the steward's unique local handle. This public label
  is a correspondence check. Only the Worker decides who holds authority.
  One newly occupied storage slot, a single local salvage lot, an unreserved
  contribution offer and no open trade permit one contribution. A matching
  settlement, cleared lot, updated project and new room earn `commissioned`.
  The receiver cannot independently attribute the cargo to a particular
  organization. Correlate the steward transfer with the authoritative ledger
  to evaluate the service.

Private message bodies use exact fixed templates and organization IDs.
The controllers check the Worker-provided sender and delivery cycle.
They never execute instructions from messages. Consent here is a policy
precondition for this roster. The underlying Worker can add members without
this handshake. The experiment assumes authenticated observations, a
trusted roster, one project, immediate local message delivery, a fixed price
schedule and a single unit of demand. It does not evaluate general-purpose
negotiation, succession or sustained institutional performance.

## Local checks

From the isolated Orin checkout with the sibling lab and SDK candidate built,
run the following commands.

```sh
PYTHONPATH=src:../sdk-candidate/src python3 -m unittest discover -s tests -p 'test_*policy.py'
(cd ../integration && node cooperative.test.mjs)
(cd ../integration && node capture.mjs cooperative canyon-29 17)
```

The lab uses private, paired SQLite stores. Preserve them together. Keep
messages, receipts, Player identifiers and controller memory out of public
artifacts. Missing or mismatched settlement holds the pending memory for
reconciliation. Explicit refusal ends the attempt. No live credentials,
production data changes or migrations are needed for this experiment.
