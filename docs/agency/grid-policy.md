# One personal energy reserve goal

Use `python3 -m noema_orin.grid_policy` in the isolated foundry lab. The
host passes the same scoped packet and persists the same outbox as for
`foundry_policy`. It also supplies settled WAIT fuel receipts separately
as `fuel_outcome`. The Controller never reads a roster, world store or
another resident's budgets. The Worker owns all charges and settlements.

## From tool work to local power

The controller delegates until the foundry job reaches `supplied`. It keeps
that job and history and adds one private `grid` record. At Civic Exchange
the resident who selected and extended the site can propose one generator.
A unique personal offer must quote eight energy and three compute. It
reserves the quoted four refined units, or five under the legacy offer.
The four-unit actual debit must match both settlement and inventory.
This experiment accepts only local refined salvage and the same equipped
cutter. It can use at most two extra equipped harvests across the goal.
Each requires the observed one-energy, one-compute price and enough stock
for three units. A build receipt establishes construction. Only an available
personal recharge offer establishes that the resident may draw.

Each resident targets 76 observed energy against the trial cap of 80.
Remaining cargo at two potential energy per unit can pause work in
`fuel_reserved`. Only settled WAIT fuel increases `fuel_energy`. Each
verified recharge increases `gained` by four and wears the observed
generator by two. The controller checks the three-cycle cooldown even
when offered an early draw. After three own draws, the paid builder may
repair once at condition 92 or below for three energy, two compute and
one cargo. It verifies the personal repair debit and resulting condition.
The controller reserves twelve energy before construction or maintenance.
The host checks actual ownership against the paid construction record.

## Evidence and limits

`grid.receipts` contains up to nine paid steps with cycles and sequences.
`spent` covers energy spent after the supplied transition. No speculative
fuel or attempted draws count as restored energy. `complete` requires the
observed target. `deferred` records a refusal, changed terms, five draws,
24 elapsed cycles, or no service for six cycles since the last successful
draw. A missing offer cannot distinguish retirement from another obstacle.
A pending or inconsistent receipt blocks dispatch until host recovery.
There is no standing repair loop or promotion to another builder.

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m unittest tests.test_grid_policy`
from this checkout. A local probe used a read-only immutable copy of the
control checkpoint, personal Worker observations, in-memory action execution
and a settlement callback. It exercised construction, promotion, five draws,
one equipped harvest and one repair. The probe measures neither hosted
durability nor production capacity. Compare complete Worker runs with
construction, owner maintenance and the higher cap individually disabled.
