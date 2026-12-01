# D-124 exact single-hold continuation

Base: review-only carrier `14415c478d722fa5d6c5888572986c9bf0a615c2`. The native patch and `src/noema_orin/terminal_reservation.py` are unchanged. This off-board harness does not change the scope or approval of PR #339. It is a lab artifact: nothing here closes or advances #337 by itself.

D-124 authority: the terminal-proof rule (text verbatim from commit `9462493`) and the normative-model, HTTP, empty-prompt, server time-limit and boundary parts are owner decisions (Danny, 2026-12-01 7:31 AM PT, confirmed in chat, see `DECISIONS.md`). The Timeout hold release, Crash after receipt, NEVER_STARTED tombstones, #337 closure, Global single hold, and Enforcement timing parts are owner decisions (Danny, 2026-12-01 7:34 AM PT, confirmed in chat).

```text
native scheduler → HMAC-authenticated inherited channel → lab batch evidence
                                                        → #333 exact claim / NEVER_STARTED / COMPLETED
```

## Adapter rules

- The channel is authenticated by a per-launch HMAC key and an `SO_PEERCRED` uid and parent check. The fence verdict it carries is still the scheduler's own testimony, not independent fence evidence (same limit as `MAPPING-333.md`).
- The peer uses the lab ledger only to validate native events and their ordering. It never uses lab ledger state as authority for a #333 write.
- Mapping into #333, each under the launch registry's SQLite write transaction with the writer revalidated:
  - `C` maps to claim (`RESERVED` to `RUNNING`).
  - `W` maps to `COMPLETED` (from `RUNNING` only).
  - `T` (empty prompt, rejected before the claim) maps to `NEVER_STARTED` (from `RESERVED` only, so it can never follow a claim). This makes D-124's empty-prompt rule hold in the #333 path, not only in the lab ledger.
  - Nothing maps to `CANCELLED_EXECUTION_ENDED`. The native patch sends no cancel proof.
- The peer ACKs native claim only after the real #333 claim, and ACKs a tombstone or publication only after both the lab witness and #333 accept.
- The write lock covers launch rotation through `LaunchRegistry` on the same SQLite file only. Rotation that wins before revalidation denies the write, and rotation that arrives during the write cannot commit first. The #333 store has no writer or generation authority of its own, so any other trusted writer of the #333 file is outside this claim.
- The #333 scope is filled with the lab owner. This is the documented K2 substitution in `MAPPING-333.md`, not #333's authorized Controller scope.
- One request per launch. Only manifest row 0 exists; a `C` or `T` for any other row is refused before the lab ledger is touched, so a second concurrent request on the `n_parallel=2` target is refused cleanly instead of crashing the peer.
- Bounded retry (N3). A refused #333 write (for example `SQLITE_BUSY` past the store's 0.2 s timeout) is retried up to 4 times, 50 ms apart, while the peer is still handling the native frame that carries the proof. Each attempt takes a fresh writer check. A revoked writer or a registry failure ends the attempt without retry. The budget (about 1 s) stays under the native 4 s ACK deadline. All three writes are safe to retry: a refused claim changes nothing, and `COMPLETED` and `NEVER_STARTED` replays are idempotent in #333.
- Repair rule. If the retries run out, the lab witness may be `COMPLETED` while #333 stays `RUNNING`. There is no cross-store atomicity and no automatic repair. Any later repair must re-derive proof from native fence events, never from lab witness state. A restarted adapter has no path from witness `COMPLETED` to a #333 write (tested).

## Capacity under #333 single occupancy (N2)

#333 allows one held request across all scopes. Under this adapter, each of these events keeps that one hold `RUNNING` and so takes all capacity until manual intervention:

- client cancel or disconnect,
- llama.cpp server time limit (`t_max_predict_ms`, a local timeout under #330 per D-124),
- an injected decode or post-decode fault,
- backend death before a fully arrived `W`,
- a #333 write that still fails after the bounded retry.

This is fail-closed and consistent with #330 and D-124. It means this CPU work exercises safety, not recovery. Only an empty prompt (`NEVER_STARTED`) and a published `COMPLETED` free the hold.

Open #337 work, not done here:

- a native cancel proof and its `CANCELLED_EXECUTION_ENDED` mapping into #333,
- a separate decision and evidence for any future process-exit recovery path; exit alone is not proof under D-124,
- an operational repair procedure that re-derives proof from native fence events.

## SIGKILL outcome (N1)

The SIGKILL harness runs each cut two ways.

- **Withhold:** the peer withholds acceptance at the cutoff. Backend death and replacement do not release the hold, but the retention there is caused by the peer, not by the kill.
- **Process:** the peer handles the already-received frame only after the backend is dead.
  - Death before `W` (the `A` cut): progress is recorded, but `F`, `R` and `W` never arrive, so the hold stays `RUNNING` and blocks a fresh request id after replacement.
  - A fully arrived, authenticated `W` after fence and close (the `W` cut): this harness commits `COMPLETED`, the lost ACK changes nothing (the same outcome as the ACK-loss `W` case), and fresh work is admitted. The operator confirmed this rule under D-124/#330: the entire frame must have arrived before death, match the exact request and fenced batch, and be committed under the current-writer guard. Process exit is not proof. If arrival, authentication, fence, exact identity, or writer authority is uncertain, retain the hold.

## Run

Run on Linux, since the native peer credential check uses `SO_PEERCRED`. Follow the CPU-only build and model hash in `README.md`, adding the patched lab directory to the Python module path:

```sh
lab="$PWD/llama-receipt-lab/tools/server/noema-cpu-lab"
export PYTHONPATH="$PWD/cpu-lab:$lab:$ORIN/src"
python3.12 -B -m unittest discover -s cpu-lab -p test_single_hold_adapter.py
python3.12 -B cpu-lab/run_cpu_single_hold.py
python3.12 -B cpu-lab/run_cpu_single_hold_fault.py
python3.12 -B cpu-lab/run_cpu_single_hold_ack_loss.py
python3.12 -B cpu-lab/run_cpu_single_hold_sigkill.py
python3.12 -B cpu-lab/run_cpu_single_hold_edges.py
```

## What each harness checks

- `run_cpu_single_hold.py`: an HTTP result while publication is paused, then exact durable `COMPLETED`; a conflicting SQLite writer held through the whole retry budget, which keeps the exact `RUNNING` hold and denies fallback; a conflicting writer released after 0.3 s, which the bounded retry turns into `COMPLETED`; a foreign held reservation with the same request id, which cannot authorize native dispatch.
- `run_cpu_single_hold_fault.py`: injected native decode and post-decode failures, then a replacement process. The old hold stays `RUNNING` and refuses a reservation with a **fresh** request id (B1), so the refusal comes from the single-hold index, not a primary-key collision. A positive control on a scratch copy shows the same fresh reservation succeeds once the old hold is terminal.
- `run_cpu_single_hold_ack_loss.py`: the inherited stream is severed after the event is accepted and before the ACK, at `C`, `P`, `S`, `A`, `F`, `R` and `W`. Every cut before `W` keeps the claim `RUNNING` and blocks fresh work. The `W` cut keeps a `COMPLETED` receipt that survives reopen and admits fresh work. The old request id is never reusable, even in another scope.
- `run_cpu_single_hold_sigkill.py`: real backend SIGKILL at the progress (`A`) and publication (`W`) cuts, in the withhold and process variants above.
- `run_cpu_single_hold_edges.py`: an empty prompt is tombstoned `NEVER_STARTED` in #333 before any claim and frees the hold; a server time limit returns HTTP 200 but keeps the hold `RUNNING`; a client disconnect mid-stream cancels the native task and keeps the hold `RUNNING`.
- `test_single_hold_adapter.py` (deterministic, no model or native executable): revoked writer before witness acceptance and between witness acceptance and the #333 write; the registry write lock held during #333 publication; bounded retry for claim and publication under transient contention; no retry after rotation between attempts; `T` mapped to `NEVER_STARTED` and refused after a claim or from a revoked writer; unknown manifest rows refused; #333 store missing at claim and at publication; a real adapter process killed with SIGKILL between the witness commit and the #333 write, then a restarted adapter that cannot repair from witness state.

## Real and injected (N7)

- **Real:** the native backend process; SIGKILL (return code -9) of the backend and, in the unit test, of an adapter process; socket shutdown before the ACK; a competing `BEGIN IMMEDIATE` on the #333 file; a client socket shutdown mid-stream; the llama.cpp server time limit; the #333 file renamed away; reopen of both SQLite stores; HMAC-signed frames.
- **Injected or deterministic:** writer rotation timing through `patch.object`; the adapter's #333 write replaced by a self-SIGKILL in the crash test; decode and post-decode faults through the lab-only `NOEMA_CPU_NATIVE_FAULT_PROBE`.
- **Still open (not covered):** a real disk I/O failure on either store; ACK loss after a `T`; accelerator or GPU fence evidence.

## Provenance (N8, N11)

- **Contributor runs reported in the PR body** ("twelve rounds each", "seven adapter tests passed", a network-disabled local ARM64 Linux container): no binary or library hash, patch hash, run date or log was published for them. Their binary identity and results are NOT_COMPUTABLE and are self-reports.
- **Re-run after the ADVERSARY #340 fixes:** see the block below. It was run by the agent that wrote the fixes, so it is not an independent re-run.
- **Independent re-run** (someone other than the contributor, with logs and binary hashes): NOT_COMPUTABLE. None exists, and it is still required before any result here is cited as qualifying evidence.
- **CI:** the repository workflow does not build llama.cpp or run any `cpu-lab` script or test, so green CI is not evidence for any claim on this page.

Re-run after the fixes (not independent):

- Date: 2026-12-01, 5:42 to 5:45 AM PT.
- Harness code: commit `793f6a2` (script SHA-256 values were recorded in the run log and match that commit).
- Host: one x86_64 Debian 13 box, g++ 14.2.0, cmake 3.31.6, Python 3.12.14. Not ARM64, and no hardware was accessed.
- Native build: upstream `69812f63` plus `llama-cpu-lab.patch` SHA-256 `f0dadcca600e5f8ef7b87a493fbcfb30876956ec27537a09c4af6102b04b9e27`. The applied tree was compared file by file against a clean apply of the patch, with no differences. Built with the `README.md` commands, Release, `LLAMA_CURL=OFF`.
  - `libllama-server-impl.so` SHA-256 `1a1de0860a28511f0c2dcc6c379a4322e5e369f6b13f20101495bc273b7f92fc` (the revision 4 hash in `README.md`).
  - `noema-native-cpu-lab` SHA-256 `1c3db9e7de8453cfe80b42b87cf8c3a2654e29c100062aa21c47487485d899b0`.
- Result: 12 rounds, each running the 17 unit tests and the 5 harness scripts above. All 72 runs exited 0.
- Mutation checks:
  - The 49e455a adapter, run against the new tests, failed 7 of the 17 unit tests, `run_cpu_single_hold.py` and `run_cpu_single_hold_edges.py`.
  - A fault harness edited to release the old hold before replacement still passed at 49e455a. With the B1 fix it failed at the fresh-id block check.
- These hashes identify this build only; they are not reproducible across toolchains.

These are CPU-only fixture results, not independently authenticated accelerator fence evidence or live admission approval.
