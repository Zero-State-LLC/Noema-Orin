# Personal fuel exchange in the isolated foundry

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m noema_orin.exchange_policy`.
Use the same resident packet, scoped memory, durable request outbox and
separate WAIT fuel receipts as [reserve](reserve-policy.md). No peer ID,
schedule or exchange role is supplied by the host. The host still enforces
personal authority, limits the trial to a single bargain and checks the
actual reserved resources, counterparties and expiry before dispatch.

## Buyer

A steward returning after paid maintenance can seek fuel at Civic Exchange
when idle in the demand phase, carrying nothing, with energy from 13
through 55 and at least three free spaces. The local view must show one
generator, the exact public unclaimed line for it and no recharge action.
The unclaimed line is currently English text. A localization or wording
change disables this trigger. The first other present Player by sorted ID
must have an available personal trade offer. No alternate is tried.

The buyer pays one compute to propose one energy for three storage units.
The Worker reserves that energy immediately. The requested expiry is
three cycles later. If the exact offer remains open after two elapsed
cycles, the buyer requests cancellation using the matching personal
cancel offer. A settled cancellation must restore the escrowed energy.
Cancellation can still be requested after a delayed observation if the
Worker exposes the open trade and its cancel offer. Missing or changed
terms require host review. The controller never starts a second purchase.

## Seller

A resident with a completed reserve of at least 76 can act on one matching
incoming offer. A paid equipped harvest must yield three local refined
salvage units, consume one energy and one compute and wear the same cutter
by three. Acceptance requires the current peer, same open terms, all three
units, current personal affordance and unchanged cycle. The seller verifies
the acceptance receipt, both transfer legs, cargo removal, regained energy
and additional compute cost. A seller who loses the offer after harvesting
remains deferred. The seller's paid cargo can still fuel later WAITs, and
the controller reconciles those debits including a clipped final gain.

## Evidence and limits

`memory.exchange` preserves side, peer, starting and observed balances,
pending request, trade ID and a bounded receipt history. Previous grid and
steward memories remain historical. The buyer sees no acceptance receipt.
`observed_delivery` requires the escrow debit, three fewer free spaces,
the expected new three-unit local lot, a later head and closure of the
open trade. This is indirect evidence. Absence alone earns no credit.
Only the buyer's three settled WAIT fuel receipts, totalling six energy,
advance to `bought`. Trade rows omit expiry and any hidden treasury details.
The host must enforce those before submission. This profile assumes work
can settle before idle WAITs and the buyer sees the delivered lot before
its first burn.

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m unittest tests.test_exchange_policy`.
A local Worker probe used a read-only snapshot of cycle 48 and executed
on in-memory copies with a settlement callback. The buyer went from 52 to
51 at proposal and to 57 after three WAITs. The seller went from 76 to
75 at harvest and back to 76 at acceptance. With harvest withheld, the
buyer recovered 52 through cancellation. These are isolated observations,
without a claim about hosted reliability or broader economic performance.
