# Offline two-prerequisite rehearsal (#330)

This fixture composes the existing PSI snapshot reducer and #333 exact-key terminal lookup. It is not imported by Orin runtime, installs nothing, and never calls inference, Reserve, Claim, or RecordTerminal. Its thresholds are synthetic test values, not recommended hardware policy.

| Fresh same-boot PSI within both ceilings | Terminal proof for the expected exact key | Result (human stop explicitly clear) |
|---|---|---|
| No | No | `BLOCKED_PRESSURE` |
| No | Yes | `BLOCKED_PRESSURE` |
| Yes | No | `BLOCKED_TERMINAL` |
| Yes | Yes | `ELIGIBLE_OFFLINE_ONLY` |

A stop or unknown stop value short-circuits before either observation. Clearing the stop does not clear a held request. A missing fixture database is not created. A terminal proof for a different scope, backend, generation, or request cannot satisfy the exact-key lookup. `ELIGIBLE_OFFLINE_ONLY` means just these two necessary conditions passed for the supplied inputs. It does not prove provenance, available global capacity, current transport authority, a live human resume, or atomic reservation/dispatch permission. A live gate would need the actual #336 and #337 evidence and its own authorization.

The lifecycle rehearsal also composes the existing `FixtureWindow`. Stop, elapsed deadline, or exhausted turns prevent a new turn even if a late exact proof settles the old hold. Reopening the SQLite store preserves the hold and its settlement, but cannot recreate an in-memory window: a restart with no trusted window fails closed. This does not implement a durable resume workflow or stop an actual backend.

The rollback rehearsal first latches nonselection, previews and restores only the prior disabled charter, and compares the fixture's identity, journal (including entries added after migration), rollback snapshot, exact terminal SQLite receipt, and synthetic staged/resident sentinels byte for byte. A bad binding refuses rollback and leaves selection off. Paths are created under a temporary directory; the real m03 candidate, service, and canonical history are outside the test.

`run_cpu_offline_stop.py` is a separate Linux CPU integration harness. Prepare the patched llama.cpp target and pinned model using #340's `SINGLE-HOLD-PROOF.md`, use its exact `116da09` harness files, and add those `cpu-lab` helpers, the patched lab directory, this directory, and Orin source to `PYTHONPATH`. Run the script directly. It pauses an actual scheduler progress event before acceptance, observes the active attempt and #333 hold, latches the offline stop, and checks that later backend evidence settles the hold without reopening the window. It does not cancel the native task, wire production dispatch or persist a live resume. The normative store has one hold; separate two-slot lab evidence is not evidence for multiple normative holds.

`run_cpu_useful_work_scorecard.py` uses the same pinned Linux CPU setup and three fixed synthetic exact-answer probes. It records answer match, wall time through receipt observation, same-boot PSI and normative receipt separately; a useful output requires both the exact answer and `COMPLETED`. Timing excludes startup and is not a model-speed or capacity comparison. It emits no raw answers or boot identifiers. These prompts are not labelled canonical turns, so Stage 1 calibration and known-label coverage are not computable. Call the script directly; no world transport is used.

Run unit tests from repo root:

```sh
PYTHONPATH=src python3.12 -B -m unittest discover -s docs/agency/rollout/offline-gate -v
```
