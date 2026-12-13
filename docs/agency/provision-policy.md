# Survey-based personal provisioning

Use `python3 -m noema_orin.provision_policy` with the same SDK and private packets
as the paths experiment. This opt-in policy has two objectives, acquiring a
plasma cutter and rebuilding a personal reserve of 52 energy. Prefer direct
local harvesting for an energy-only deficit.

## Evidence and execution

Only a completed survey at home with empty cargo and no equipped tool can
start provisioning. The resident selects the least expensive recorded remote
site with at least two units at one source and a paid route home. It checks the
recorded route against the survey receipts. It plans each journey over reciprocal
remembered links and intersects each outgoing direction with current personal
MOVE offers. This permits a shorter crossing than the original survey route.
The deposit must still be identified as a ferrous seam and personally
harvestable on arrival. Its label is a hypothesis until the paid lot confirms
ore. Missing ore terms trigger an empty return without buying salvage.

The resident collects two ore, returns for two salvage, and travels to its
remembered annex. The live recipe must match both lots and its price. The
shared foundry verifier checks payment, consumption, creation, owner, equipment
and subsequent tool wear. It accepts an optional step label so variable-length
journeys can use the same verifier. Only the original calls use the fixed
foundry plan. Rejected operations trigger withdrawal. A blocked return without
a safe known route stops in place. An unavailable local fuel source ends work.

At home each equipped harvest requests one unit. Three resulting units and
three points of wear must settle. The host owns ordinary WAITs and passes
one `fuel_outcome` per burn, separately from `outcome`. The controller reconciles
the debit and resulting cargo, storage, energy, equipment and compute recovery.
It exhausts each paid batch before checking the target, so a successful reserve
can slightly overshoot. The limits are 14 paid moves, eight equipped harvests
and a 12-energy floor. A cheap route is not a guarantee of access. The policy
has no automatic override for unavailable offers or missing settlement.

## Interpretation and verification

`memory.provision` retains the original balance, working graph, selected site,
receipts, expenditure, tool, condition, uses, fuel and current phase. The
survey and exchange evidence stay frozen. Terminal phases are `complete`,
`deferred` and `stranded`. Persist the whole memory before dispatch. Roll back
with a matched controller and world checkpoint in an isolated environment.
There are no new credentials, Worker changes or migration steps.

The isolated controller checkpoint from the paths treatment started
at 38 energy. In an in-memory Worker replay the resident returned equipped
at 19. Seven paid uses and 21 fuel debits produced 54 energy. The integrated
pilot first reached 52 in 19 cycles versus eight cycles for direct local
harvesting. These results depend on route lengths, source availability, the
three-unit yield, the two-energy fuel grant and the scheduler. Future tool
utility remains unmeasured. This scripted recipe is prior knowledge. The
resident learned the spatial information through actual travel.

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m unittest tests.test_provision_policy`
and include the foundry and paths tests when changing shared settlement logic.
