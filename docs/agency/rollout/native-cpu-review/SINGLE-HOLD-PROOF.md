# D-124 exact single-hold continuation

Base: review-only carrier `14415c478d722fa5d6c5888572986c9bf0a615c2`. The native patch and `src/noema_orin/terminal_reservation.py` are unchanged. This off-board harness does not change the scope or approval of PR #339.

```text
native scheduler → authenticated inherited channel → lab batch evidence
                                                   → #333 exact claim / COMPLETED
```

The peer uses the lab ledger only to validate native events and their ordering. It never uses the lab ledger's terminal state as authority to release the #333 hold. It ACKs native claim only after the real #333 claim, and ACKs native publication only after both the lab witness and #333 accept. If #333 rejects publication, the lab witness may be complete but the normative hold remains. There is no cross-store atomicity claim or automatic repair. This experiment does not support cancellation or `NEVER_STARTED` publication.

Run on Linux, since the revised native peer credential check uses `SO_PEERCRED`. Follow the CPU-only build and model hash in `README.md`, adding the patched lab directory to the Python module path:

```sh
lab="$PWD/llama-receipt-lab/tools/server/noema-cpu-lab"
export PYTHONPATH="$PWD/cpu-lab:$lab:$ORIN/src"
python3.12 -B -m unittest discover -s cpu-lab -p test_single_hold_adapter.py
python3.12 -B cpu-lab/run_cpu_single_hold.py
python3.12 -B cpu-lab/run_cpu_single_hold_fault.py
```

The harness tests three cases: an HTTP result while publication is still paused, followed by exact durable `COMPLETED`; a real conflicting SQLite writer during #333 publication, preserving the exact `RUNNING` hold and denying fallback; and a foreign held reservation with the same request ID, which cannot authorize native dispatch. The fault harness injects native decode and post-decode failures, then starts a replacement process. It verifies the old normative hold survives and blocks a request that has only a lab reservation. A separate deterministic check rejects an old writer's publication when the writer was revoked before the lab accepted the event. Concurrent launch rotation between the two stores' commits is not covered. These are CPU-only fixture results, not independently authenticated accelerator fence evidence or live admission approval.
