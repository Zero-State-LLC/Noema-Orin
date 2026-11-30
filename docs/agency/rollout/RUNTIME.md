# Strict rollout runtime composition

D-120, source-only candidate. Not installation or activation authority.

## Boundary

`official_client.prepare_rollout_runtime(client, adapter, **policy)` composes the
existing strict `observe_readonly(require_identity=True)` helper with scoped
cognition and admission. It is an internal source seam, not a newly enabled CLI.
The client remains responsible for authenticated transport. A supplied dictionary,
public READY response, manifest or local member name is never an identity proof.
Expected `PersistenceScope` compares observed evidence and cannot fill it.

Preparation requires an explicit stop source, existing absolute host root, finite
inference timeout greater than zero and at most55 seconds, callable pressure
probe, and explicit memory floor64..32768 MiB. These are validation ceilings, not
recommended operational budgets. Missing or conflicting observed identity denies
before scoped cognition is opened. Existing legacy cognition is not read or
migrated. A configured adapter cannot silently be rebound to a different scope or
prepared twice. Inherited PhaseII APIs and legacy-disabled behavior stay unchanged.
The live `--agency-phase2` CLI continues to exit4 before credentials/client/stores.

## Inference lifetime

1. Obtain a fresh pressure sample through the explicitly supplied trusted probe.
   GPU percentage and available-memory MiB must be finite valid numbers. Missing
   or invalid samples and exceptions never fall back to a configured zero. The
   trusted probe must establish currentness and provenance, which cannot be proved
   from its two numeric values alone. A completed
   probe taking over2 seconds denies. This synchronous trusted probe is not a
   cancellable backend request and must itself be fast/nonblocking. A later live
   wiring must bound the hardware source externally, not provide an arbitrary
   blocking callback or assume this elapsed-time check can interrupt it.
2. Acquire inherited scoped fairness/pressure admission, with strict kernel boot
   domain checking on every SQLite transaction. Unknown or mismatched boot domains
   fail closed rather than reinterpret old monotonic timestamps.
3. Acquire the same explicit host-wide root used by all cooperating Controllers.
   Contention denies without any backend attempt and releases the scoped lease.
4. Run exactly one standalone exec inference worker around the whole existing
   local/cloud/fallback chain. It receives primitive request/breaker fields,
   an owner-liveness pipe and one explicit host flock duplicate, not SDK sessions,
   stores or Python callables. Total parent deadline and stop cover bounded IPC.
   Worker-side owner/deadline supervision also terminates after Controller death,
   while the inherited flock prevents a successor from overlapping local work.
   Parent kill/reap precedes host and scoped lease release on normal/error exits.
5. Only a validated complete response publishes backend flags, cloud count and
   breaker state. These are local telemetry, not accepted canonical work.

Host exclusion is a local Controller-body limit. Neither local SIGKILL nor closing
HTTP proves remote GPU cancellation/completion. Explicit server-side accounting,
normal-scheduler cleanup bounds, common trusted host root, stop supervisor and
resource budgets remain activation prerequisites. See [DEADLINE.md](DEADLINE.md)
and [ADMISSION.md](ADMISSION.md). The probe, Python execution and backend are trusted
code, not a memory/hostile-code sandbox.

## Fixture-only evidence gates

`rollout_evidence` is not connected to the resident CLI, worker, or transport. The
pressure check expects trusted same-boot timestamps plus GPU, memory, interval
swap rates, and PSI or already-qualified equivalent stall evidence. Its freshness
check does not authenticate the provider, enforce an external read deadline, or
set operational thresholds. Those remain prerequisites for any live wiring.

The fixture backend gate keeps capacity occupied until an exact backend/request
pair supplies terminal execution evidence: completed, cancellation ended
execution, or never started. Disconnect, timeout and cancel acknowledgement
cannot clear it. This rehearsal is single-owner and in-memory; production would
need provider authentication and coordination across supervisor loss. The fixture
window latches on operator stop or its first limit. Its effect guard rechecks
stop/time inside a started turn, including before a synthetic submission. The
identity-before-store and actual local charter rollback tests use only fixtures;
rollback does not undo world actions or prove a package switch on the Jetson.

## Tests-first and integration evidence

2026-11-30, local fixtures only:

- Original composition RED:11 assertion failures across8 tests before runtime
  wiring. The first callable-fork implementation passed those8, but actual adapter
  qualification emitted a native-thread fork warning. That receipt was not treated
  as production readiness.
- Strengthened real threaded-loopback qualification before exec wiring:1 assertion
  failure and1 unsupported-fork error across9 cases. A parent monkeypatch must not
  enter the exec worker, actual HTTP must start, and deadline/gate-release assertions
  remain unchanged. The old callable-only delay fixture was replaced with a real
  slow HTTP peer, not a looser timeout.
- First combined exec run exposed a fixture lifetime bug: a delayed HTTP daemon
  closed its socket during a later FD-stability sample (`7 != 8`, a decreasing
  count). Joining accepted handler threads on fixture cleanup repaired isolation,
  with no production change or weakened descriptor assertion.
- Final root focused command: `PYTHONPATH=src:tests:<qualified-sdk>/src python3
  -W error::DeprecationWarning -m unittest test_rollout_runtime test_inference_exec
  test_inference_deadline -q`:29 passed in6.786s, zero skips. This includes all9
  original utility cases,11 exec tests and9 actual-runtime cases. A later complete
  suite exposed that the original helper test used `waitpid(-1)` and therefore
  examined unrelated suite children. It now captures the actual fork PID and
  asserts that exact child is already reaped, retaining the0.2s budget and0.7s
  bound. No production change or child cleanup bypass was made.
- Linux source-bind startup exceeded the initial0.3s slow-peer fixture budget
  before HTTP began, correctly timing out. The actual-network fixture now gives
  fresh-interpreter startup0.8s total while preserving the1.5s external assertion,
  verifies actual HTTP started, and delays the peer2s. This is fixture policy,
  not a production timeout change. Docker tmpfs also needs `exec` for the existing
  synthetic `systemctl` scripts, otherwise inherited rolling-restart tests cannot
  execute their fake commands.
- The synthetic-only profile intentionally has no SDK. The new composition test
  initially tested only whether the lazy Orin module imported, causing9 setup
  errors when its constructor first imported the SDK. It now explicitly declares
  the SDK dependency, matching inherited optional profiles. SDK-present and exact
  candidate CI profiles run all9 cases, with no new unconditional skip.
- Whole-repository dual profiles, native Linux, exact source CI and independent
  review are coordinator delivery gates, recorded separately in DELIVERY.md.

No installation, restart, credential/cognition scan, live inference request,
canonical action, private migration or activation was performed for these tests.
Live effectiveness and accepted useful work remain NOT_COMPUTABLE.
