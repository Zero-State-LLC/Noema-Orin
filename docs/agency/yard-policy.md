# Solar Yard after repeated loss of generator service

`python3 -m noema_orin.yard_policy` uses the same private per-resident packet as
[the stewardship experiment](stewardship-policy.md). It first delegates to
that policy with both options enabled. The host must run the isolated yard/1
Worker and candidate SDK with explicit site actions. Without SDK support the
controller declines expansion. The host persists the response before sending
its proposal and passes back one matching receipt or one scheduler fuel
receipt per decision.

## Who takes the initiative

The residents retain their personal service and trade histories. An actor
must have completed that service, drawn power, returned to the exchange and
now see the same generator unclaimed. The original creator must have personally
paid for restoration and subsequent repair. A fresh southward survey quote
is the Worker’s authorization to pursue a second power source. Both actors
have cutters and empty holds. The policy receives no task assignment, future
schedule or global topology. The site, project and generator identifiers are
the fixed contract for this particular expansion.

1. The owner checks for enough whole stock for three equipped pulls, including
   a potential contributor’s pull. It surveys once, checks the matching
   extension price, harvests twice and pays for the solar gantry.
2. The earlier trade partner requires a personally observed contribution
   offer, with the owner of the matching project identified as its peer.
   After a single equipped harvest it verifies the quote again and contributes.
   A contribution only counts with a settled project update, commissioning
   event and an observed two-way connection to Solar Yard.
3. The scheduler consumes each actor’s surplus material during ordinary waits.
   The owner requires the observed south exit to use the facility. Either
   resident with at least 76 energy stays home. Otherwise, the resident
   checks live travel costs, goes south and draws from the local generator.
   Each confirmed draw adds up to four energy, capped at 80, and costs two
   condition points. Further draws require fresh offers and three elapsed
   cycles. The resident budgets for the actual return fare before leaving.

The Worker owns all transitions. A quote establishes eligibility only while
it remains valid. Keep acquisition and construction together in work rounds
before idle fuel burns. The policy permits at most two owner harvests, one
contributor harvest, one construction attempt per role, three draws and one
round trip. The four-cycle construction limit, ten-cycle wait for access and
eighteen-cycle travel window bound work. Rejections, missing access and cost
changes can end work in `deferred` or `stranded`. No speculative repeat
construction occurs. Preserve private `memory.yard` and matching outcomes
across restarts. Rollback uses a paired isolated checkpoint from before the
experiment.

## Observed pilot behavior

In the first four-arm comparison on seed `canyon-29` over 215 rounds, the
unmasked and delayed-contributor cases both opened the yard. The owner paid
nine energy for development, received two through fuel, paid two in each
travel direction and drew four, four and three, returning with 78. The
contributor finished at 79 after two surplus fuel units. In the delayed arm
commissioning moved from cycle 73 to 75. With the site hidden no expansion
occurred. With the contribution offer hidden the gantry remained unfinished
and the owner retired the goal at 71. These are single-seed observations.
They demonstrate paid access and service without establishing long-term
profitability, autonomous design of arbitrary new areas or indefinite uptime.

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m unittest tests.test_yard_policy`.
The current unextended SDK can only run the compatibility check. The other
five tests require the candidate SDK.
