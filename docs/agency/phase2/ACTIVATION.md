# Phase II activation and rollback packet

**Status: SOURCE-ONLY. Installation and activation are not authorized.** This packet is a future decision/checklist, not an executable deployment order. D-118 and spec #298 authorize source implementation and isolated-source qualification only. Root owns exact-head delivery results and overall review. No check listed here establishes live effectiveness.

## Present hard stop and owning-client dependency

The actual `--agency-phase2` path prints `AUTHENTICATED_SCOPE_CLIENT_CONTRACT_REQUIRED` with `claim_label=NOT_COMPUTABLE` and returns exit code **4**. This happens before reading `roles.tsv`, importing/constructing the official client, initializing an adapter or accessing legacy cognition: `src/noema_orin/players.py:238-255`. It is not an enrollment or live preflight command. Tests explicitly forbid client construction/play, preserve the historical persona sentinel and assert no cognition files are created: `tests/test_phase2_session.py:81-138`.

The blocker is real, not a missing configuration value. The inspected owning-client source snapshot at `/Users/appliedalchemylabs/.jcode/scratch/nc-check` has git HEAD `2dbe95394631b2eefb9a84fc10549f249d9a2ee3`. Its `src/noema_client/client.py:449-460` `observe()` automatically calls `ensure_in_world()` on `NOT_IN_WORLD`. `ensure_in_world()` at `:426-447` submits `ENTER_WORLD` before observing. Therefore calling today's `observe()` is not a guaranteed read-only authenticated identity probe. Its `types.py:42-78` Observation and `observations.py:108-140` canonical projection have no authenticated genesis field. `observations.py:37-41` also prefers a presentation `world_name` for `Observation.world`, so a display name is not adequate proof of immutable world identity. These are inspected source facts about that snapshot, not promises about a future release.

Do not work around this by calling a private/low-level Gateway, automating `/play`, reconstructing the SDK context from raw private responses, using Admin credentials, treating public READY as a Player observation, copying fixture/config genesis, or inferring identity from a handle. The current exit-4 gate stays until the owning contract is approved, implemented, released and independently qualified.

### Smallest owning-client contract proposal, not implemented here

Request a narrow change in the official client and, only if necessary, its owning authenticated observation contract:

1. **Read-only authenticated observation:** expose an explicit public method or explicit opt-in argument whose documented semantics are OBSERVE-only. `NOT_IN_WORLD`, missing scope and identity mismatch return typed failure/unknown without `ENTER_WORLD`, gameplay, retry into entry or credential export. Keep existing `observe()` compatibility semantics unless that owner separately approves a change. Do not name a private Gateway method as the public solution.
2. **Authoritative immutable identity:** expose server-authenticated immutable Player ID, world ID, genesis identifier and observation sequence together from the same authenticated Player observation. Preserve them through parsing and `prepare_context`, without replacing them with `world_name`, handle, config, charter or public readiness. Use the existing authoritative genesis representation if one is already supplied, rather than inventing a second token or a client-generated identity. If the server does not supply it, that owning contract needs a separately approved minimal addition, not an Orin patch that fabricates it.
3. **Fail-closed consumer semantics:** missing/malformed/conflicting identity is an explicit unsupported/not-computable result. Equal presentation names do not make different immutable IDs interchangeable. The caller's expected Player/world/genesis may compare, never fill missing authenticated data. Local Controller ID, deployment profile and protocol pin remain explicit local namespace inputs, not assertions of server authentication.
4. **No additional authority:** no new action, credential scope, world write, genesis substitution or automatic entry is part of this proposal. Credentials remain in the official client and outside model context, fixtures, telemetry and public issues.
5. **Owner acceptance tests:** on `NOT_IN_WORLD`, assert zero `ENTER_WORLD`/act calls, one bounded read-only observation attempt, typed failure and no canonical scope. On a valid response, assert exact immutable identities survive parsing and context projection. Cover missing genesis, renamed presentation world, same name/different genesis, changed Player ID, stubs, conflicting aliases and unsupported contract versions. Pin the reviewed owner release/source and its tests before changing the Orin gate.

Orin already validates required observation identity separately from local namespace inputs at `src/noema_orin/scope.py (PersistenceScope.from_canonical)`. It checks immutable Player continuity and nonregressing sequence before opening scoped stores at `src/noema_orin/orin_adapter.py (OrinAdapter._bind_phase2)`. The minimal proposal supplies missing authenticated evidence and safe observation semantics, not broader authority.

## Explicit gates and staged work order

Every later stage requires the evidence of earlier stages. None is preapproved by this document.

| Gate/stage | Required evidence and action scope | Stop condition |
| --- | --- | --- |
| S0: source candidate | Root records exact source head/module digest, approved issue mapping, changed files, assertion RED/GREEN, full dual-profile suite, documented skips and independent review request/result. Source-only evaluators use temporary fixture directories. | Any invariant failure, source drift or unresolved review finding. No install. |
| S1: owning-client contract | Reviewed, pinned public owning-client API with authenticated immutable scope and no auto-entry on the read-only path. Run the owner tests and Orin contract integration tests against that exact artifact. | Missing authenticated genesis or possible autoENTER. Exit-4 gate remains. |
| S2: **installation/default correctness gate** | Separately approve an installation candidate only after exact default-path regression and packaging/import checks prove Phase II remains off by default, no implicit enrollment/store migration, no new default startup/read-only probe introduces entry beyond explicitly reviewed legacy gameplay, and legacy behavior changes are explicitly reviewed. Pin the actual installed baseline for rollback. Qualify the actual installation/interpreter/service configuration without substituting unit-test mocks. | Source success alone, an untested default path or a default changing live behavior is not enough to install. Do not replace an existing deployment merely because the new flag is blocked. |
| S3: isolated hardware qualification | D-118 already permits exact-source tests on the accessible physical Orin in an isolated temporary directory, reusing its existing interpreter without installation, private production stores or live world commands. That source-only run is not a canary or a fleet resource benchmark. Any broader hardware experiment needs separate permission. Record commands, interpreter, head/digest, skip counts and resource measurements with scope. Exercise host/process restart controls and unresolved lease clock-domain cases. | Any world contact, private store reuse, identity substitution, unsupported reboot-domain behavior or incorrect defaults. |
| S4: approved inactive canary installation | Only after explicit operator install approval, apply the exact qualified artifact to one designated Controller with Phase II disabled. Preserve previous package/config/unit and private historical stores. Confirm installed bytes, actual process/default state, stop response and no unintended migration or gameplay change. This stage is not activation approval. | Installed pin/defaults differ, units restart into unqualified behavior, historical data changes or no verified rollback artifact. |
| S5: separately approved activation canary | Requires healthy-world evidence, immutable existing Player binding, reviewed charter/config, qualified scope contract, resolved admission clock-domain operation and human stop/rollback readiness. Approve exactly one named Controller and bounded window. Fresh authenticated observations precede any scoped store access. A single advertised authorized action is the only world submission unit. | Any missing/changed identity, cross-scope access, stale evidence, ambiguous settlement, admission bypass, unsafe resource/default behavior, world outage or operator stop. Do not widen. |
| S6: evidence review, then optional widening | Root compares bounded actual receipts/benefit, unknowns, refusals, stop behavior and resources against a defined comparable baseline. Distinguish engine/world failures and observational confounding. Operator explicitly approves widening only after review. | Fixture success, quiet telemetry or readiness alone is not causal improvement. No automatic fleet promotion. |

**Present disposition:** implementation is source-only S0, with D-118 permitting the isolated-source physical checks described in S3. Those checks do not authorize an installation, broader hardware experiment or live stage. This packet does not certify S0 globally, satisfy S1 or permit S2. The production/default-correctness and owning-client gates are independent of how many synthetic tests pass. The monotonic admission reboot-domain limitation in `SECURITY.md` remains an explicit activation prerequisite, not a silently accepted edge case.

## Reproducible source-only checks

Run from an isolated source checkout with no production credentials or live store paths. These commands run local source tests/fixtures. They are a reproducibility checklist, not a claim that this documentation pass ran root's full suite. Record exact head and dirty diff first; root owns delivery receipts for the final integrated bytes.

```sh
git rev-parse HEAD
git status --short
git diff --check
python3 .agents/machine.py status
python3 .agents/machine.py check
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_phase2_session.py' -v
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_phase2_runtime.py' -v
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_scope_isolation.py' -v
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_dependency_plans.py' -v
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_admission_fairness.py' -v
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_relationship_evolution.py' -v
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_institutional_depth.py' -v
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_consequence_evaluation.py' -v
PYTHONPATH=src python3 scripts/evaluate-agency-phase2.py --measure
```

Repeat the suite with the approved official-client source or artifact import path explicitly added to `PYTHONPATH`, then run the repository's `bash scripts/check.sh` per its workflow in the isolated checkout. A missing optional SDK test must be reported as a skip, not acceptance. A mocked fail-closed client test does not prove a released SDK never auto-enters. The current flag's zero-state tests and the inspected SDK auto-entry are different evidence types.

The local longitudinal evaluator labels its output `OBSERVED_LOCAL_FIXTURE`, explicitly says `live_effectiveness` and `causal_improvement` are `NOT_COMPUTABLE`, and defines its session counts as scripted observation stages, not live sessions: `scripts/evaluate-agency-phase2.py (evaluate)`. Its `--measure` reports evaluator-process elapsed time and Python allocation peak, not fleet RSS/GPU latency: `main(argv)`. Real-data Stage 1 evaluation, if separately run by the data owner, is local-only and aggregates-only. Insufficient legacy identity metadata must remain `NOT_COMPUTABLE`, never repaired from configuration: `src/noema_orin/consequence_eval.py:204-209`.

## Future rollback decision packet, not an action authorization

Before any separately approved installation, capture a verified rollback manifest locally: currently installed package/artifact identity and hash, client version/source pin, unit/config file identities and disabled-by-default flag state, Controller ID and immutable Player binding, last verified observation scope, pending/unknown receipt status, and encrypted/access-controlled backups. Do not put credentials, prompts, private note text or session material in a public manifest. A source branch name or PR #297 is not proof of what is actually installed.

If a stop trigger occurs during a later approved canary:

1. Honor the human stop and prevent new Controller submissions. Do not retry an ambiguous world action, auto-enter a replacement Player, or route around a lease failure. Preserve the original report-owner journal and unknown receipts.
2. Record only bounded redacted diagnostic evidence. Keep the Player identity and world authority unchanged. A local rollback cannot undo already accepted canonical actions.
3. Under the specific rollback approval, restore the previously verified artifact/client/config/unit state to the named Controller with Phase II disabled. Do not simply remove `--agency-phase2` from an unqualified installation and call that safe, because absence of the flag selects the legacy live path.
4. Preserve scoped directories and historical unscoped stores separately. Do not copy scoped cognition back into a legacy namespace, relabel old memories into a new world/genesis, delete unsettled receipt history or restore an old world snapshot. Reconcile only exact accepted receipts in their original owner/scope if the existing contract permits.
5. Verify actual installed/process pins and disabled/default behavior, stop responsiveness and absence of unintended scope access. Re-establish operational evidence before resuming even baseline gameplay. Root records the outcome and operator decides whether to retry; no automatic widening/fallback.

Source code lifecycle detaches prior memory, agenda, outcome journal, transition logger, consequence state, admission state, charter and cached role/route material before rebinding: `src/noema_orin/orin_adapter.py (OrinAdapter._detach_phase2 and _bind_phase2)`. This is not a production migration/rollback transaction and must not be represented as one.
