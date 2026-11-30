# Controller-local host admission

D-120 source-only implementation. No installation, migration, activation or live world access.

## APIs and composition

- `HostAdmission(host_root: Path)` uses one fixed `.controller-request.lock` file. `acquire(stop=None)` returns `HostAdmissionResult(granted, reason, lease)` without waiting. `release(lease)` accepts only the exact object returned by that gate in that process. Retain the gate for the entire request lifecycle and release in `finally`.
- Capacity is deliberately fixed at **one Controller request body per explicit host root**, across every world, genesis, player, profile and backend. There is no namespace parameter or environment fallback. Every cooperating Controller on a host must receive the same operator-provisioned root. Distinct roots cannot coordinate and are not an acceptable activation configuration.
- Preserve existing SQLite scoped fairness, pressure checks and authenticated identity. Acquire scoped admission and host admission before any backend call. On host denial, release the scoped lease. Recheck stop before the network body. Hold the host lease across all fallback attempts, deadline cancellation and worker reap. Only then release host and scoped admission.
- This bounds **local request-body concurrency**, not physical model kernels. A remote server can continue after local timeout, disconnect or Controller death. Kernel flock release is not evidence of remote GPU cancellation or world permission.

## Filesystem and process lifecycle

The explicit absolute root must already exist, be owned by the effective UID and have mode `0700`. Root components are walked with directory descriptors and `O_NOFOLLOW`, including intermediate components. `..`, missing roots and symlinks deny. On macOS, use the real `/private/var/...` path rather than symlinked `/var/...` fixture paths. Provisioning is not performed by this module.

The lock is opened with `O_CLOEXEC`, `O_NOFOLLOW`, mode `0600`, and validated as a regular current-UID file with exactly one hard link. Existing weak modes, symlinks, hardlinks and file-type mismatches deny. No content is written, truncated or used as a PID/authority token. Kernel `flock(LOCK_EX | LOCK_NB)` provides cross-process exclusion. Contention returns `busy`; unknown storage/flock errors return `host_storage_error`. Darwin's observed simultaneous-create `ENOENT` gets one immediate no-sleep retry with unchanged validation.

Descriptor and pathname inode/device are compared after acquiring the lock. Root identity and permissions are rechecked. The implementation **never deletes or recreates an existing lockfile**, including release. A trusted same-UID operator must not rename, unlink or replace the root or lock while any participant is active. POSIX advisory locking cannot defend against a hostile same-UID actor replacing a pathname after validation. Filesystem ACL administration and network filesystems are outside this local cooperating-process contract. Activation must provision a trusted local filesystem and parent path, not a shared mutable location.

The owner process retains the descriptor until exact release or death. `SIGKILL` and reboot remove kernel-held locks without lease timestamps, PID probes or detached daemons. At fork, the child closes inherited gate descriptors without `LOCK_UN`, preserving the parent's open-file-description lock. Exec does not inherit them. Stop is checked before opening and after lock acquisition; unknown stop callback state denies. A gate cannot reuse its held lease for a second body.

## Persisted SQLite monotonic epochs

`SQLiteAdmission` preserves its inherited constructor defaults, capacities and advisory semantics. New keyword inputs are:

```python
boot_domain: str | None = None
boot_domain_provider: Callable[[], str] | None = None
require_boot_domain: bool = False
```

Activation integration must explicitly set `require_boot_domain=True` and supply either the kernel provider or a validated explicit domain. `system_boot_domain` is exported by `noema_orin.host_admission`: Linux reads the kernel boot UUID, macOS reads kernel boot seconds and microseconds with bounded `sysctl`. No wall-clock subtraction or guessed epoch is accepted. Providers are checked inside every admission transaction, rather than cached forever. Provider failure, missing/invalid values and unsupported epochs deny.

The singleton `orin_admission_epoch_v1` binds the **whole advisory admission table** to exact version `1` and one boot domain. It is created with `BEGIN IMMEDIATE` only when the existing admission table is empty. Outstanding legacy rows have unknown epoch and are never adopted, expired or erased by strict activation. Once epoch metadata exists, legacy unqualified gates also deny, preventing mixed-mode rows. Unknown versions or malformed/missing metadata rows fail closed. Different domains return `boot_domain_mismatch` **before any timestamp interpretation or expiry deletion**. Release, cancellation and telemetry enforce the same domain boundary. Mismatched telemetry is `NOT_COMPUTABLE`, not zero workload.

This implementation deliberately chooses **fail-closed mismatch**, not automatic stale-row cleanup. Reboot of a participating host can therefore require a separately reviewed, quiescent advisory-only migration/reset before further activation. There is no cleanup command here, and no private/unrelated tables are modified. Opaque lease/domain strings never stand in for authenticated identity, world authority or activation approval.

## Qualification receipts, 2026-11-30 UTC

- Initial RED at `20:12:50`: focused discovery ran 35 tests, 5 errors (new epoch keywords and missing host module), 12 explicit SDK skips. Existing fairness tests remained green.
- Assertion RED at `20:18:28`: intermediate-root symlink was incorrectly admitted. Descriptor-based component walk repaired it.
- Native macOS concurrent startup fixture exposed a safe-denial Darwin `ENOENT` create race. The bounded retry preserved fail-closed validation and all processes remained capped at one.
- GREEN at `20:19:04`: `PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_*admission*.py' -v`: **44 tests OK, 12 explicit SDK-profile skips**, 0.649 seconds.
- GREEN at `20:19:10`: the same command with `PYTHONPATH=src:/Users/appliedalchemylabs/.jcode/scratch/noema-civilization-client/src`: **44 tests OK, zero skips**, 0.755 seconds. Existing tests were not edited. SDK actual adapter tests remain scoped-fairness compatibility evidence, not a claim that root integration has been implemented by this lane.
- `python3 -m py_compile` on both admission sources and both new test files passed. `git diff --check` passed.
- New fixtures cover actual three-process cross-world/profile contention with independent SQLite scopes, actual owner `SIGKILL`, actual fork ownership, persistent inode lifetime, bad permissions, symlink/hardlink denial, unavailable flock, stop/unknown stop, native kernel boot provider stability, on-disk SQLite close/reopen with injected reboot domains, forward/backward epoch controls, version rejection and unrelated table preservation.

Native Linux qualification, full repository dual profiles, adapter/deadline composition and physical-host qualification belong to coordinator integration. No reboot of any machine was performed. Kernel reboot release follows the process/kernel lock mechanism, while epoch transitions are fixture-injected. No commit, push or state-machine transition was performed by this lane.
