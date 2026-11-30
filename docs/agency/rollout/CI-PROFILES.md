# Rollout CI profiles

These are separate source-qualification profiles, not SDK publication, installation,
activation or production migration. Production remains pinned to noema-client
0.2.0. Canonical identity is always observed, never filled from an expected scope.

## Coverage boundaries

| Profile | SDK source | Coverage |
| --- | --- | --- |
| Synthetic foundation | No SDK | Existing SDK-independent assertions, fork-only utility deadline tests, and unconditional rollout capability refusal. SDK-dependent tests explicitly skip. |
| Production compatibility | 0.2.0, `89a1fcac4c7c8ec9da7442e2392af85fac733fd8` | Existing legacy/identity refusal assertions remain unchanged. The real old SDK lacks `NoemaClient.observe_readonly`, so nine candidate composition tests explicitly skip. The new capability-refusal test runs against an uninitialized real old client and proves refusal before scoped/legacy stores or inference. |
| Readonly rollout candidate | 0.3.0 source, `91dc935b17bc4676c1383ec8840539f86ed10973` | The actual readonly capability enables all nine composition tests, including real loopback exec, total deadline and both gate-release assertions. This is additional qualification, not a replacement for production compatibility. |

The composition guard checks the installed/imported `NoemaClient.observe_readonly`
capability, not a version string. The existing positive authenticated-observation
test has its own candidate-capability guard. No inherited legacy assertion or
inference deadline assertion was removed, mocked or relaxed.

## Owned dashboard fixture lifetime

`FreshnessTests` starts a real threaded HTTP server. An SSE response close does
not synchronously terminate its request handler: the handler discovers disconnect
on a later heartbeat write. `shutdown()` stops the accept loop but does not reap
daemon request handlers. These fixtures now set `daemon_threads = False` before
starting the server, so `server_close()` joins their accepted handlers before the
fixture returns. They also join and assert termination of their serving thread.
No production server behavior or fork-safety guard changes are involved.

On 2026-11-30, the isolated Python 3.10 Linux ARM reproducer ran the SSE test and
then the unchanged nine `DeadlineTests` in the same interpreter. Before repair,
`threading.enumerate()` showed a daemon `process_request_thread` sleeping at
`dashboard/server.py:201`; deadline tests produced exactly three errors and three
failures with `inference_deadline_unsupported`. After repair, only `MainThread`
remained and all nine deadline tests passed. Scratch receipts:
`rollout-sse-deadline-red.log` and `rollout-sse-deadline-green.log`.

## Local execution and observed receipts

Local containers use readonly repository/SDK mounts and `--tmpfs /tmp:exec`, with
no SDK installation. Set `PYTHONPATH=/repo/src:/repo/tests` for no-SDK focused
checks, or append `/client/src` for the appropriate exact SDK source mount.

```sh
python -m unittest test_dashboard_rollout_freshness test_inference_deadline -v
python -m unittest test_rollout_runtime test_authenticated_observation -v
python -W error::DeprecationWarning -m unittest test_rollout_runtime test_inference_exec -q
python -m unittest discover -s tests -q
```

Final owned-test no-SDK Python 3.10 Linux ARM result:
`test_dashboard_rollout_freshness test_inference_deadline test_rollout_runtime`
ran **25 tests OK, nine explicit candidate-composition skips**. This includes
all six freshness assertions, all nine unchanged fork-only deadline tests and
the unconditional capability refusal in one interpreter (4.520 s).

Observed focused production 0.2.0 Python 3.12 Linux ARM result: **18 tests OK,
10 explicit skips** (nine composition tests and the existing positive identity
projection test). The new old-SDK capability-refusal test executed and passed.
Receipt: `rollout-ci-fixture-production-focused.log`.

Intermediate full Python 3.10 no-SDK run during concurrent owner-death production
work discovered **951 tests, 239 skips, two failures** outside these fixtures
(host descriptor duplication and owner death). Intermediate candidate focused
run discovered **27 tests, five failures and three errors**, all exec-worker
paths, while production source was changing. These are diagnostics, not green
full-suite evidence. Receipts: `rollout-ci-fixture-nosdk310.log` and
`rollout-ci-fixture-candidate-focused.log`. Final frozen-source full profile
counts belong in the delivery record after the production repair is complete.
