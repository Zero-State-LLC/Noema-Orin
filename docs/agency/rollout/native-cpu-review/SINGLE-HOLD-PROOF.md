# D-124 exact single-hold continuation

Base: review-only carrier `14415c478d722fa5d6c5888572986c9bf0a615c2`. The native patch and `src/noema_orin/terminal_reservation.py` are unchanged. This off-board harness does not change the scope or approval of PR #339.

```text
native scheduler → authenticated inherited channel → lab batch evidence
                                                   → #333 exact claim / COMPLETED
```

The peer uses the lab ledger only to validate native events and their ordering. It never uses the lab ledger's terminal state as authority to release the #333 hold. It ACKs native claim only after the real #333 claim, and ACKs native publication only after both the lab witness and #333 accept. After the witness transaction ends, the peer revalidates its generation and holds the launch registry's SQLite write transaction through the #333 claim or publication. Rotation that wins before revalidation denies the write; rotation that arrives during the write cannot commit first. If #333 rejects publication, the lab witness may be complete but the normative hold remains. There is no cross-store atomicity claim or automatic repair. This experiment does not support cancellation or `NEVER_STARTED` publication.

Run on Linux, since the revised native peer credential check uses `SO_PEERCRED`. Follow the CPU-only build and model hash in `README.md`, adding the patched lab directory to the Python module path:

```sh
lab="$PWD/llama-receipt-lab/tools/server/noema-cpu-lab"
export PYTHONPATH="$PWD/cpu-lab:$lab:$ORIN/src"
python3.12 -B -m unittest discover -s cpu-lab -p test_single_hold_adapter.py
python3.12 -B cpu-lab/run_cpu_single_hold.py
python3.12 -B cpu-lab/run_cpu_single_hold_fault.py
python3.12 -B cpu-lab/run_cpu_single_hold_ack_loss.py
python3.12 -B cpu-lab/run_cpu_single_hold_sigkill.py
```

The harness tests three cases: an HTTP result while publication is still paused, followed by exact durable `COMPLETED`; a real conflicting SQLite writer during #333 publication, preserving the exact `RUNNING` hold and denying fallback; and a foreign held reservation with the same request ID, which cannot authorize native dispatch. The fault harness injects native decode and post-decode failures, then starts a replacement process. It verifies the old normative hold survives and blocks a request that has only a lab reservation. Deterministic tests reject a revoked writer both before witness acceptance and between witness acceptance and the normative write. A separate SQLite connection confirms that rotation cannot acquire its write transaction during normative publication. The ACK-loss harness severs the inherited stream just after the normative commit and before the ACK: committed claim without ACK stays held and never enters a batch; committed completion without ACK survives reopen and permits fresh work, but never permits reusing the old request ID, even in another scope. The SIGKILL harness kills the actual backend before the peer accepts progress or publication. In the progress cut, the attempt remains active and unfenced; in the publication cut, the client receives its result and all batches are fenced, but no receipt has been written. Both cases retain the exact #333 hold and block fresh work after replacement. These are CPU-only fixture results, not independently authenticated accelerator fence evidence or live admission approval.
