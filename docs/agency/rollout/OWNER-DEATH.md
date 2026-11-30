# Controller owner-death regression

## Scope

`tests/test_inference_owner_death.py` qualifies the local exec worker and real
`HostAdmission` gate after abrupt Controller death. It uses only synthetic
requests and a loopback socket, never a live world, installed service or secret.
It does not prove cancellation of work already accepted by an external backend.

The Controller acquires the host gate and invokes real `run_request` with its
original 0.8-second total deadline. The test waits until the actual exec worker
has uploaded the complete HTTP body. The loopback peer deliberately sends no
response, leaving the worker in actual HTTP I/O. Status stdout contains only
worker PID and monotonic start time, with stderr suppressed and an environment
allowlist. Worker request/response stdout remains the production private pipe.

The test briefly SIGSTOPs the worker before SIGKILLing its Controller. This
makes the alive-worker host-exclusion check deterministic rather than racing a
fast parent-liveness watcher. A second real gate must refuse admission while
the stopped worker exists, or may admit if Linux kernel parent-death signaling
has already terminated the worker. Admission must never overlap an actually
living worker. The test immediately resumes any surviving worker, requires
termination by the original deadline plus 0.5 seconds of scheduling allowance,
and then requires the host gate to reopen. The freeze is not a claim that a
stopped process can honor a wall-clock deadline before being resumed.

A separate control SIGSTOPs the Controller, not the worker. No parent-death
notification occurs and the Controller cannot enforce its own deadline. The
worker must nevertheless terminate within the unchanged 0.8 + 0.5-second
bound through its independent absolute-deadline watchdog. The Controller is
then killed and the host gate must reopen.

Linux identity checks use `/proc` process start ticks and state, not cmdline
which can become empty during exit before lock descriptors close.
Darwin uses `ps` start time and command. Linux checks task states when a leader
is zombie so another still-exiting thread is not misclassified as dead. Fully
terminated zombies do not count as active workers. Host-lock resource cleanup
is allowed only within the same original deadline plus 0.5-second bound, not a
new relative timeout after death. Cleanup checks identity before signaling,
rather than using numeric PID existence as proof of life. No process-name-wide
kill is used.

## RED evidence before source repair

Baseline source was `8991ef1`, November 30, 2026. No runtime source was edited
by the test owner. macOS actual-process execution failed the host exclusion
assertion, 1 test in 1.393 seconds. Linux Python 3.12 actual-process execution
failed with `(host_exclusion, worker_terminated) == (False, False)` instead of
`(True, True)`, 1 test in 1.546 seconds. Both original RED receipts were sent to the root
coordinator before the runtime repair. After repair, the final two-test fixture
was also run against an immutable `git archive 8991ef1 src` in a read-only
Linux container: death produced `(False, False)`, stopped-owner control produced
`(True, False)`, 2 failures in 3.279 seconds. This verifies the independent
absolute deadline control detects the old bug rather than only parent death.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests \
  -p test_inference_owner_death.py -v

docker run --rm --network none --read-only \
  --mount type=bind,src="$PWD",dst=/repo,readonly \
  --tmpfs /tmp:rw,exec,mode=1777 \
  -e PYTHONDONTWRITEBYTECODE=1 \
  python:3.12-slim-bookworm sh -c '
    cp -R /repo/src /tmp/src && mkdir /tmp/tests &&
    cp /repo/tests/test_inference_owner_death.py /tmp/tests/ &&
    PYTHONPATH=/tmp/src python -m unittest discover -s /tmp/tests \
      -p test_inference_owner_death.py -v'
```

The fixture feature-detects the proposed optional `host_lock_fd` argument only
to allow the unmodified baseline to reach behavioral RED. When present it
passes a public `HostAdmission.duplicate_for_worker` descriptor when available
(with a private-FD fallback solely for baseline reproduction). No mocked HTTP,
worker, deadline or host lock substitutes for the production path. Existing
tests are unchanged.

## GREEN qualification after root repair

Final exact-file acceptance on November 30, 2026: macOS 2/2 in 1.156 seconds,
Linux Python 3.12 2/2 in 1.724 seconds. macOS additionally passed five
consecutive two-test rounds. Linux passed ten consecutive two-test rounds
from tmpfs, 1.639 to 1.823 seconds per round, before the final setup-cleanup
identity capture addition and exact-file acceptance run above.

Qualification exposed and fixed a test-only Linux exit-window race: cmdline
can clear and a leader can become zombie before other threads finish. Identity
now retains start ticks and checks surviving task states. Final gate reopening
is polled only within the unchanged original 1.3-second external bound.
Direct Docker bind-source repetition also encountered a pre-HTTP startup
timeout after six successful rounds. The command above copies source and this
fixture into tmpfs, without installation, to avoid bind-mount import latency.
Neither the 0.8-second inference deadline nor its 0.5-second scheduling
allowance was increased. There were no runtime source changes by the test
owner, live requests, installs, commits or machine transitions.
