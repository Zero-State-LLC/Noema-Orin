# Local selection of annex work

Use `python3 -m noema_orin.initiative_policy` with role `resident` for each
controller in the isolated industry lab. Supply world and genesis IDs, the
actor's own Worker observation, previous private memory and any matching
action or WAIT fuel receipt. The host authenticates observations, preserves
the durable outbox and binds each response to the submitting actor. No
roster, schedule, failure flag or role assignment is required.

## Work selection

Each observer sorts the unique public Player IDs in `players_here` together
with its own ID. Handles and messages do not affect eligibility. With at
least three present, the first ID considers the visible survey site when
whole harvestable local stock is below five units per present resident but
at least nine. Nine covers the gantry, commissioning and a discounted
producer. Five per person is a policy assumption about desired stock,
not a claim about individual requests. The existing architect policy also
checks visible savings, personal offers and budgets.

For a single open gantry, the first present non-owner can gather one
material and contribute. Before dispatch the controller checks the current
group, project and owner again. If the first builder leaves, a remaining
observer can take over even when only two residents remain. Any lot paid
for by the departed builder remains theirs. A settled room commissioning
receipt starts the contributing actor's own steward goal, using a fresh
annex subplan and the same actor, origin and commissioned destination.

An unassigned observer or the finished architect can emit `workshop_ready`
when a unique two-way upward exit to Workshop Annex is visible at the
original site. This is a handoff signal. Any downstream controller must
validate its own offers and receipts. Call this controller again on return
to the origin with its preserved memory. A changed or missing link yields
no handoff. Do not forward another controller's receipts.

## Recovery and evidence

Outer memory version 1 records scope, cycle, sequence, origin, phase, goal,
plan, selection evidence and at most 16 history entries. A selected role's
normal annex controller memory lives in `active`, including its pending
request. Access observation and paid commissioning are separate events.
Explicit refusal ends this attempt. Missing or inconsistent receipts block
dispatch. Do not clear scoped memory to bypass an unresolved result.

### Backup selection for a stalled gantry

With two or more eligible non-owners the controller records one optional
`relay` observation in version 1 memory. It binds the first two ranked IDs
to the same visible project ID, owner and disclosed condition at the
original site, with `first_seen` and `last_seen` world cycles. Older version 1
selections bind their first freshly observed condition on a matching project
and owner. No earlier elapsed cycles are credited to a backup.

The second resident becomes eligible after seeing that unchanged opportunity
in cycles N, N+1 and N+2. Repeated polls in one cycle cannot advance the
deadline. Missing an intermediate cycle, leaving the site, losing a valid
offer, seeing a different candidate pair, or a changed gantry resets the
backup's observation period. A departure still immediately promotes the
first currently visible non-owner. With unchanged ranks, no third candidate
ages into the job. The normal SDK, resources and receipt checks still apply.

After a paid harvest, the primary yields at the same two-cycle deadline
even if its own receipt was delayed across the intermediate cycle. Current
rank and original project evidence are checked again before contribution.
Any unused paid lot remains with its holder. No reimbursement or disposal
is proposed. Only the actual commissioning receipt opens the steward goal.

Local ranking is deterministic when observers see the same residents.
It provides no distributed lock or fairness guarantee. The timeout indicates no observed
project transition. It cannot diagnose a failure or see another actor's
pending request. If both candidates stall, the project can remain open.
Different first observations or changing membership can lead to overlapping
harvests or competing proposals. The Worker remains responsible for authority,
exclusive project transitions and durable settlement.

From the isolated Orin checkout run

```sh
PYTHONPATH=src:../sdk-candidate/src python3 -m unittest tests.test_initiative_policy
PYTHONPATH=src:../sdk-candidate/src python3 -m unittest discover -s tests -p 'test_*policy.py'
```

A separate in-memory Worker probe used seed canyon-29, initial stock 11
and fresh CLI processes. In Atlas, Cinder, Lumen order, Atlas surveyed
and extended, then Cinder commissioned and started the producer. With
reverse order and Cinder leaving after harvest, Lumen commissioned and
started the producer. Each run settled one contribution. The probe ended
before cycle advancement and used an in-memory settlement callback.
It does not establish production promotion or hosted durability.
