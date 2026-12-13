# Reaching an observed energy reserve

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m noema_orin.reserve_policy`
from this worktree. Each invocation consumes the same personal packet as
[the grid experiment](grid-policy.md). The host must bind the policy to
the trial and preserve both private memory and pending receipts. This
module supplies immutable settings in code. A packet cannot opt itself
into a longer window. The local power subgoal carries
`memory.grid.profile = "reserve/1"` and rejects cross-profile resumption.

The baseline grid module keeps its five-draw, one-repair, 24-cycle policy.
The longer experiment permits nine verified draws, up to two paid repairs
and 36 elapsed world cycles. The existing limits of one generator and
two equipped harvests remain. The controller records at most 14 power
receipts. It can stop earlier for changed terms, rejection or six cycles
without usable service after a draw. Only observed energy of at least 76
marks completion.

## Spending the final harvest

After six personally verified draws against the same generator, a resident
with no cargo and an energy deficit of one through five can request one
equipped harvest for fuel. An immediately available draw takes precedence
if four energy suffices. The harvest requires a usable cutter, compute,
three free cargo spaces, a personal quote and at least three whole units
in one source. A repair offer is unnecessary. The private pending action
and paid receipt record `purpose = "fuel_top_up"` and the observed deficit.

The cutter collects three units for one energy and one compute. At most
three later WAIT fuel receipts can add two energy apiece. The projected
net gain is at most five. The controller credits only actual paid energy
changes, with `fuel_energy` separate from direct generator `gained`.
It cannot direct scheduler WAITs. Short stock, insufficient space, missing
offers, or a previously used harvest allowance may leave a shortfall.

For a larger deficit, an owner can service the same generator a second
time only after an earlier paid repair raised its condition and at least
three subsequent personal draws caused fresh wear. The observed condition
must have fallen to 94 or lower. The original owner, quote, cargo, budget
and receipt checks still apply. This policy can leave a generator idle
after meeting the personal objective. There is no indefinite service duty.

## Verification

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m unittest discover -s tests -p 'test_*policy.py'`.
The focused suite includes a simulated second paid repair for a larger
deficit and separately checks three settled fuel burns. In the isolated
canyon-29 comparison the surveyor needed five more energy after six draws.
The final harvest supplied fuel and the surveyor reached 76 with one
repair. That run does not demonstrate a second repair against the Worker.
