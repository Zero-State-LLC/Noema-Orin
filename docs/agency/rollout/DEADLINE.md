# Local inference deadline boundary

D-120 source-only implementation. Not activation permission.

## Production API and integration contract

`run_request(request: dict, *, timeout, stop=None, host_lock_fd=None)` launches
`sys.executable -m noema_orin.inference_worker` via `subprocess.Popen` with
`close_fds=True`, no `preexec_fn`, private stdin/stdout pipes and stderr to
`/dev/null`. This is the production route, including threaded parents on macOS
and Linux. No Python callable, adapter, scope, cognition, SQLite object or
client session crosses the exec boundary. Only the explicit owner-liveness pipe
and, in rollout composition, one duplicate of the held host flock are inherited.
The lock duplicate stays open until actual worker exit. It is not unlocked by the
worker or inherited into later execs. Nonsecret FD/PID/deadline control metadata
uses argv. Request and response content stays on the capped private pipes.

Exact request keys, all JSON primitives:

```python
{
    "base_url": "http://127.0.0.1:8081/v1",
    "model": "model-name",
    "timeout": 15.0,  # backend socket timeout, not the total parent deadline
    "system": "private request system text",
    "user": "private request user text",
    "num_predict": 400,
    "tier": None,  # or a string
    "response_format": None,  # or a JSON schema dict
    "breaker": {"consecutive_failures": 0, "open_until_ts": 0.0},
    "cloud": 0,  # optional prior stats_cloud, default 0
}
```

The returned envelope is:

```python
{"answer": {}, "flags": [False, False, False], "cloud": 0,
 "failures": 0, "open_until": 0.0}
```

Flags are ordered `_last_local_s1`, `_last_local`, `_last_remote`. The parent
integration owner applies these explicit state deltas only after successful
completion. The worker creates a bare `OrinAdapter.__new__` instance with only
inference fields, avoiding the SDK-dependent constructor, env factory, stores
and cognition. It calls the actual `_chat_unadmitted` once around its entire
sequential local/cloud/fallback chain. Standard backend selection and cloud
credential environment are inherited through an explicit allowlist of backend,
interpreter, proxy and TLS settings, never serialized into argv, logs or
response errors. World tokens, scope and arbitrary parent environment are
excluded. Backend connections are newly opened in the
fresh interpreter. Legacy backend prints are suppressed by redirecting stdout
inside the worker before invoking the adapter. A private duplicated descriptor
carries only the bounded protocol response.

Root integration must use `run_request` **once per entire Phase II request**
inside admission try/finally. Do not allocate a fresh deadline per backend.
Only release admission after it returns or raises. Legacy behavior remains
unchanged when Phase II is disabled. Caller-side stop must have a fast,
nonblocking `is_set()`. A broken stop source fails closed.

## Deadline, stop and cleanup

The parent monotonic deadline includes validation/encoding, interpreter launch,
request upload, all backend attempts, response transport and decoding. Pipes
are nonblocking in the parent, each direction capped at 1,048,576 bytes.
Upload/download and stop polling share one loop and one deadline. Parent stop
checks run at most 10 ms apart while waiting, subject to OS scheduling.
It reserves 10% of the requested budget, capped at 50 ms, for kill/reap.
Successful completion rechecks stop and total elapsed time after reaping.

All failures use fixed `DeadlineError` reasons, never backend messages, reprs,
prompts, credentials or response fragments. Input validation happens before
launch. Both worker and parent enforce wire bounds and response shape. JSON
is not pickle. The trusted backend can still allocate large HTTP responses
or work memory before serialization. This is not a hostile-code or memory
sandbox. Backend code must not detach subprocess descendants.

On every exit path after launch, including external exceptions, the parent
closes pipes, sends SIGKILL if necessary and waits/reaps before returning.
No background request thread remains. Reaping before caller return prevents
admission release while this local worker continues the request. An inherited
legacy stop handler cannot intercept SIGKILL.

Independent review of the initial source head found that parent kill bypassed
that cleanup. The revised worker therefore checks its owner before backend
access, monitors a dedicated EOF pipe and its own absolute monotonic deadline,
and exits the whole process when either expires. Linux additionally installs
`PR_SET_PDEATHSIG(SIGKILL)` and checks the parent PID after installation to cover
the registration race. The Controller cannot release the inherited flock by
merely dying. See [OWNER-DEATH.md](OWNER-DEATH.md) for actual-process RED/GREEN
qualification and the distinction between a terminated process and an unreaped
zombie. This repairs continuing local execution, not remote-server cancellation.

**Unavoidable limitation:** user-space code cannot simultaneously guarantee a
mathematical wall-clock bound and guaranteed reaping under arbitrary OS stalls,
uninterruptible kernel sleep, process suspension or external interference with
child reaping. Interpreter launch and `wait()` after SIGKILL can exceed the
reserved budget. The implementation prioritizes reaping before admission
release rather than returning with a still-running child. Operational
qualification must bound normal scheduling/kill latency and retain an
independent supervisor stop. Do not claim a real-time OS guarantee.

## Retained nonproduction callable utility

`run_bounded(callable, *, timeout, stop=None)` remains for its original nine
isolation tests, **not production rollout wiring**. Its main/single-Python-thread
fork gate cannot prove native thread absence. Root actual-adapter qualification
observed a native-thread fork warning despite `threading.active_count() == 1`.
That actionable portability defect motivated the standalone exec route above.
Do not weaken fork checks, disable macOS fork safety, or fall back from exec to
fork/in-process execution. Child mutations in this utility do not propagate.

## Remote work and activation

Killing a local HTTP client does **not** establish remote model cancellation,
GPU completion or released backend compute capacity. A server can continue
processing after disconnect. Host admission limits local Controller requests,
not independently proven physical GPU occupancy. Remote cancellation and
server-side accounting remain separate activation gates. Exact source,
installation and named activation approvals are also independent gates.

## Local receipts

2026-11-30: initial unbounded callable baseline produced three assertion REDs,
then nine macOS tests passed. Exec baseline produced two assertion REDs for
actual threaded-parent adapter success and oversized-input rejection. Exec
tests use subprocess-owned loopback HTTP servers, the real adapter chain,
slow headers/body, aggregate local/fallback latency, stop from another thread,
reaped child handles, fixed errors, oversized responses and FD stability.
No internet, production credentials, private stores or live actions are used.
Linux qualification uses a cached Python 3.12 Docker image, `--network none`,
read-only source mount and no image pull. Final targeted qualification:
20 tests passed on macOS Python 3.14 in 4.190 s and Linux Python 3.12 in
6.516 s, both with DeprecationWarning treated as an error. This includes all
nine unchanged original tests plus eleven exec cases, including stalled input
upload, external parent exception cleanup and environment/argv isolation.
Coordinator owns runtime wiring and whole-repository acceptance.
