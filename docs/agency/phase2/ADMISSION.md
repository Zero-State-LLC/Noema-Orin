# Phase II advisory resource admission (#303)

## Boundary

D-118 and spec #298 authorize this source-only Controller-local candidate. `SQLiteAdmission` receives the **existing** `scopedWorldMap.db` connection and a caller-supplied verified shared-scope key. It never opens a database, reads ambient configuration, creates a service, calls a network, grants permission, reserves canonical resources or changes Player/world authority. Root owns runtime integration. Nothing here authorizes installation or activation.

The class treats the explicit scope string as an opaque key. The integration must obtain it from authenticated scope validation, not a public readiness response, fixture identity, environment fallback or historical unscoped records. Independent connections on the same host coordinate through SQLite. Do not share a connection concurrently between threads or call admission inside an application transaction.

## API and integration

```python
from noema_orin.admission import SQLiteAdmission

# Supply the existing connection. This constructor creates only its v1 table.
gate = SQLiteAdmission(scoped_world_map.db, scope=verified_shared_scope_key,
                       capacities={"inference": 1, "repair:observed-target": 1},
                       lease_seconds=90)

# Stable request ID across retries, stable real Controller owner identity.
result = gate.acquire("inference", owner_key, request_id,
                      priority=0, pressure=observed_normalized_pressure,
                      wait_seconds=0, stop=stop_event)
if not result.granted:
    return None  # Existing safe deterministic path. Never bypass admission.
try:
    if stop_event.is_set():
        return None
    return bounded_model_request()  # Caller retains existing stop/network limits.
finally:
    gate.release(result.lease)
```

The admission layer never starts or waits for a network request. The caller checks stop again immediately before starting one. Expiry is dead-owner recovery, not cancellation of in-flight external work. There is no lease renewal. The current adapter's 90-second lease exceeds its 55 seconds of nominal sequential socket timeout caps (15 local + 20 cloud + 20 fallback), but socket timeouts are **not** a hard total wall-clock deadline against a slow trickling peer. A slow or hung in-flight request can outlast the lease. Do not claim complete in-flight cancellation or strict physical concurrency beyond that expiry. This limitation remains a separate activation/qualification gate.

`AdmissionResult` exposes `granted`, fixed `reason`, and a private `Lease` only on success. `release(lease)` is fenced by scope, resource, owner, request ID and random token. A stale release cannot release a successor even when owner/request ID are reused. `cancel(resource, owner, request_id)` affects waiting rows only, never an active lease. Neither API is an authorization boundary against arbitrary SQL writers.

## Explicit bounded policy

| Parameter | Default | Valid bound |
| --- | --- | --- |
| resource capacities | `inference=1`, `repair=1` | 1 to 16 named resources, each capacity 1 to 16 |
| total stored requests | 128 | 1 to 512, hard maximum 512 across all scopes/resources |
| active lease duration | 30 s | 0.01 to 300 s |
| waiting request lifetime | 30 s | 0.01 to 300 s |
| priority | 0 | integer 0 to 3 |
| priority head-start unit | 1 s | 0.01 to 30 s |
| acquire wait | 0 s | 0 to 5 s, polling at most every 0.05 s |
| scope/owner/request ID | caller supplied | nonempty, maximum 256 characters |
| resource name | finite caller allowlist | maximum 128 characters |

An exact target resource such as `repair:observed-target` must be in the explicit capacity map. Unknown resources never get default capacity. Pressure is normalized `[0,1]`: 1 denies, intermediate values are caller-observed nonsaturated pressure, and `None`, nonnumeric values, NaN, infinity and out-of-range values deny. Admission capacity itself is measured transactionally from active rows. External pressure defaults to `None` (unknown), so callers must supply observed normalized pressure explicitly. Missing pressure is never silently interpreted as clear.

Policy mismatches for a scope/resource with outstanding rows fail closed. Numeric equivalents such as `30` and `30.0` compare identically. Hard bounds remain even when callers disagree about their configured lower row limit. Invalid construction policies raise `ValueError` before creating tables. Runtime storage and request failures return a denial, not a network fallback.

## Fairness and persistence

Only `orin_admission_v1` is created in the supplied database. This contains bounded advisory request rows, not canonical evidence or world ownership. No historical tables are migrated or relabelled. Every write uses `BEGIN IMMEDIATE`, so separate processes cannot both observe and consume the same last slot. Busy timeout is temporarily zero during the short admission transaction and restored afterward. Lock contention returns a fixed blocked reason immediately or retries within the bounded wait.

One owner gets at most one waiting or active request per scope/resource. Changing request IDs cannot flood that queue. Retrying the same ID never resets enqueue time, raises original priority or extends the waiting/active expiry. Queue ordering is deterministic by `created - priority * aging_seconds`, then insertion sequence. Priority is a bounded head start: a new highest-priority request cannot overtake live work older than three aging units. Releasing and requeuing places work back in the queue, rather than preserving an owner's old priority position. Fairness applies to nonexpired requests, not requests abandoned beyond their bounded queue lifetime.

A zero-wait `queued` result retains position for explicit retries. A positive wait times out and cancels its exact waiting request. Stop can be a callable or `threading.Event`; unknown/erroring stop state denies. Stop is checked before acquisition and again after a grant. Cancellation failures are still safe denials, and leftover rows expire. A fixed iteration budget bounds tests even when an injected fake clock stalls.

Durations use a monotonic clock shared by processes on one OS boot. Clock regression fails closed. Persisted monotonic timestamps are not a portable cross-machine or reboot clock: a reboot/clock-domain change may require an explicitly reviewed clearing of this advisory-only table before activation. Do not infer permission to delete other tables or weaken scope validation. No automatic clock-domain migration is implemented.

Caller transactions are never committed or rolled back by admission. Admission's own failed writes roll back. If SQLite itself denies rollback, no grant is returned and the still-open transaction makes subsequent acquisitions fail closed until the caller repairs/rolls back that connection. Raw SQL errors and IDs are not surfaced in public telemetry.

## Actual adapter wiring

The root-owned source integration wraps `OrinAdapter._chat` around one `_chat_unadmitted` body. `_bind_phase2` constructs `SQLiteAdmission` on the existing scoped `WorldMap.db`, with inference capacity 1 and lease 90 seconds. Pressure starts unknown (`None`) at configuration/binding and must be supplied explicitly. Missing verified scope, missing gate, invalid/unknown/saturated pressure, a set stop flag or failed SQLite admission raises `RuntimeError` before any model backend starts. The existing callers can then abstain or take their safe deterministic path, never an ungated local/cloud inference retry.

One nonblocking per-adapter instance lock rejects reentrant/concurrent use of the same adapter. A stable queued request UUID is retained across that adapter's denied retries until success. Every admitted body releases its exact fenced lease in `finally`, including a backend exception. Local-first, cloud and local fallback all execute inside that single admitted body. Stop is checked before admission and between backend attempts. The Phase II-disabled legacy path still calls `_chat_unadmitted` directly. These source APIs do not unblock the separately gated Phase II CLI or authorize a live run.

Admission capacity is scoped by world, genesis, profile and protocol, with physically separate map namespaces. Controllers within that scope contend, while different worlds/profiles are deliberately independent. This is **not global physical GPU arbitration** across namespaces, profiles, inference and other GPU users. It does not establish fleet headroom. The caller's observed pressure and separate hardware qualification remain necessary. Do not infer a global GPU limit from a passing per-scope capacity test.

## Telemetry and qualification

`telemetry()` returns scoped active/queued/row counts, process-instance result-reason counts and total acquire latency. It never emits scopes, resource targets, owner/request IDs, lease tokens or SQL exception text. Result counts include admissions as well as blocked reasons. Unavailable database counts are `None` with `NOT_COMPUTABLE`, not invented zero load. These are aggregate local observations, not canonical evidence or a whole-fleet effectiveness claim.

TDD receipt on 2026-11-30: initial missing-implementation assertion RED, nine behavioral setup assertions RED, then GREEN. A subsequent equivalent-policy regression produced the concrete assertion RED `policy_conflict != queued`, followed by normalized-policy GREEN. A subsequent missing-pressure regression produced assertion RED `admitted != unknown_pressure`, then the default was hardened to unknown. Qualification command:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p test_admission_fairness.py -v
```

Observed 17 tests passing in 0.426 seconds at 13:36:48Z. Tests use temporary existing-style SQLite files with multiple actual connections, eight thread contenders and four spawned OS processes. Coverage includes capacity, FIFO retries, bounded priority aging, queue full/expiry, dead-owner expiry, exact fenced release, no owner flooding/renewal, scope separation, configured repair targets, unknown pressure, invalid policy, real Event stop, fake clock deadlines/regression/stall, lock timeout restoration, caller-transaction isolation and actual SQLite trigger/COMMIT/ROLLBACK denial.

Root runtime integration was separately qualified after the concrete boundary assertion RED at 13:43:14Z. On 2026-11-30 at 13:47:02Z, `test_inference_admission_runtime.py` passed all **13** tests with the existing official-client interpreter `/Users/appliedalchemylabs/.jcode/scratch/nc-check/.venv/bin/python` in 0.356 seconds. The SDK-absent profile passed its boundary test and explicitly skipped 12 SDK integration cases in 0.035 seconds. Real two-adapter connections contend on one scoped map. Tests cover no denied backend bypass, stable retries, one active lease across all backend fallbacks, exception/success release, same-adapter reentrancy, pre-start and between-backend stop, unknown pressure, caller-transaction denial, independent world/profile namespaces and legacy compatibility. Fixture `urlopen` is blocked. These tests do not qualify slow-peer hard deadlines or interruption of an already-running socket. Full-suite qualification belongs to the coordinator. No live operations, commits or pushes were performed by this lane.
