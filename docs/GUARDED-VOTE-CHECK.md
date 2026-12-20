# Recover a vote after two lost replies

This opt-in test exercises the [draft cycle guard](https://github.com/Zero-State-LLC/Noema-Specs/blob/main/specify/generation/current-vote.md) and [draft recovery study](https://github.com/Zero-State-LLC/Noema-Specs/blob/main/specify/generation/wait-outbox.md). It has no deployment step. Keep both resident switches off outside the disposable child processes. The released SDK should refuse this mode.

## Run on the operator Mac

Use Python 3.12 and Node 24 with three trusted, full sibling clones. Fetch all three before testing. Review the selected commits, including their test setup, since this runs their code locally. Install the Worker dependencies with `npm ci` in the sibling Noema checkout under `workers/noema`. Its lock must match the candidate. From the Noema-Orin root, reproduce the reviewed experiment with these Git objects.

```sh
python3 scripts/check_guarded_vote.py .. \
  --baseline 8f466bcaad9483435a1b762db164d732c286c98f \
  --worker 7dfe88d4ed0984d2321f8551de47bce7672f96be \
  --sdk da2695d4fa3776de5ad49ebdc291375ce5e1e5ce \
  --resident 12cb784f7ab0ecae789363fd458013fc7664ba35
```

The baseline is the runtime review snapshot. The other inputs are Noema pull 1201, noema-client pull 105 and Noema-Orin pull 586. The runner takes the released SDK from the runtime manifest. A changed world, Genesis or SDK baseline stops the comparison. It prints a temporary manifest with source and fixture hashes before running the Worker tests. Recheck dependencies and rerun after any parent change. Never use this manifest to publish or pin a release.

## What counts

A synthetic custodian receives the Worker's observation. The Orin policy and official Runner turn a one-step WAIT into a cycle-bound request. A loopback adapter forwards the SDK body to the isolated Worker under a fixture identity. It kills the Python process after the handler returns and before delivering each of the first two replies. The test discards the in-memory Durable Object instance between attempts and retains its fixture storage.

* A partial vote and a quorum-closing vote each consume one unit. The recovered receipt and envelope must match. The last retry leaves the cycle, sequence, horizon, budgets and material lots unchanged.
* A participant advances the world while the resident is away. Its stale request consumes nothing and remains blocked on restart.
* A different credential, an unsupported SDK and an attempt to disable recovery with a pending record must produce no network request. No adapter decision is permitted during recovery.

The fixture substitutes local authentication and storage. This proves neither production profile admission nor database durability, receipt retention, physical device recovery or public WATCH parity. The study does not authorize an upgrade. When withdrawing a candidate, stop originating guarded requests, preserve each private journal, reconcile the original receipt in its original scope and retain unresolved work for review. Retire the journal only after a verified disposition. Never replay an unguarded substitute.
