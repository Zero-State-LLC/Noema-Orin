# Construction assistance in the isolated Worker harness

Run `PYTHONPATH=src:../noema-client/src python3 -m noema_orin.construction_policy` with one JSON object on stdin, at most 1 MiB. Set the second path to the qualified SDK source. The adapter has no network client or credential. It does not activate a fleet role or change the goal catalog. Only the isolated harness calls this entrypoint.

A trusted caller provides world_id, genesis_id, role and a fresh Worker observation. The caller must scope private memory to its Controller, preserve the previous memory on invalid input and atomically save returned memory with its outbox before submission. One process owns each Controller. For a proposal, submit exactly the command and arguments under the returned request_id to the same world. Reuse that request_id when recovering an uncertain submission. Send the authoritative result as outcome together with returned memory and a fresh observation. Never source these inputs from generated text.

An explicit available BUILD_CONTRIBUTE for a unique visible entity admits one proposal through the official SDK. The Worker decides remaining cargo after item bulk and trade reservations. The policy accepts only the reviewed 2 energy, 1 compute, 1 storage schedule. A changed schedule requires review. No role, office or institutional grants are inferred.

A pending request blocks a second proposal until reconciled. A matching settled update proves assistance or completion. Only the last 32 target outcomes survive locally. Missing sites are avoided, and budget failures back off for two then four sequence increments before suspension on the third failure within retained history. A different eligible site may be chosen immediately. Unknown failures require the caller to stop and reconcile the existing receipt. A malformed, out-of-scope or stale input never gives permission to reset a mind. These local hints never replace world history, support multi-writer synchronization or prove live settlement.

Rollback by removing this harness entrypoint from the isolated run, retaining outstanding requests and private memory for reconciliation. No schema migration, host administration, flag change or live credential is involved.

## Workshop opportunity

The second entrypoint is `python3 -m noema_orin.workshop_policy`. Pass the same envelope with role `custodian` and a fresh observation, omitting memory and outcome. The caller executes at most one returned proposal and stops on any refusal, uncertain result or failed settlement. Request IDs are deterministic per scope, sequence, room and action. Resume from the exact outbox record only. Never poll this stateless maker on a rejected stale observation.

A workshop costs five material units under the reviewed base offer. One collaborator can contribute another unit. This policy checks whether at least six distinct other local builds could each save one material unit after completion. The returned potential_savings is a planning estimate in material units under one future build per other class. It proves neither actual demand nor realized savings. Validate realized discounts against Worker budgets and completed builds. Policy defers to ongoing work and never infers operational readiness from labels. Given insufficient cargo it selects the largest affordable harvest up to its deficit and verifies that current local supply and energy can cover the remaining trips and build. Fresh offers and settlement remain decisive when trade reservations or grade adjustments change affordability.

Run `PYTHONPATH=src:../noema-client/src python3 -m unittest discover -s tests -p 'test_*policy.py' -v`. The optional SDK must be present to exercise the wire boundary. These tests use no credential and do not qualify the live fleet.

## Gathering for a contribution

The helper prioritizes an affordable site. With no ready site, it can request one material only when the Worker explicitly identifies missing cargo for a visible BUILD_CONTRIBUTE offer, the observed material lot list is empty and an authorized local source has stock. The policy requires enough free space and enough fuel for both actions. A changed or translated shortage message disables this fallback until the Worker publishes a stable reason code. A new observation must authorize the contribution.

Correlate the helper harvest with the same memory and outcome fields as the contribution. The policy requires a matching request, settled success, Player provenance and exactly one matching budget charge before a one-unit material transfer from the chosen node. A contribution requires the matching charge before the target update. A missing or malformed receipt preserves the pending request. An unknown rejection stops the caller. Treat all returned decisions as private Controller data. No new endpoint or credential is needed.
