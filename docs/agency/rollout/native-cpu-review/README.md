# Native CPU terminal receipt review (#337)

This is a review artifact, not an Orin runtime dependency. No release, service change, resident inference, or qualification for live admission is authorized by it.

- llama.cpp base: `69812f63c21001edf21382f892d5237330dfee65`
- Lab source tip: `4fc0793a9a3ae687999dfcbef5d829ed33d4c908`
- Native bridge implementation pin: `d2874e3b278bc42f01dd2c1f93070e0aafed5d30`
- `llama-cpu-lab.patch` SHA-256: `5b5fd0ed32556a078af30bf040d93347437d12da26d6805d32a384c598543e4a` (review revision 2; revision 1 at ea9a29b was `8138c0a5de5f25d9089b83afdf0a676cd8c6fdf805eb7e1ebc4c315c0d9de9d5`)

## Review scope

In `llama-cpu-lab.patch`, start with `noema-native-ledger-lab.h`, `native_ledger_peer.py`, `server.cpp` and `server-context.cpp`. Trace the exact key from claim before enqueue through pin, attempt, CPU fence, batch close, slot retirement, then receipt publication. Check that losing an ACK, stale writer, or a disconnected client cannot release work without terminal evidence. The companion review for implementation standards returned no findings; the independent spec review remains incomplete. Cancellation receipts are not enabled in either path: in revision 2 the single-slot path also records no terminal intent on a cancel task, so an HTTP disconnect, Controller loss or slot release leaves the exact hold RUNNING (#337 forbids them as terminal evidence). Native publication is tied to the batch that fenced the task: a completion from a batch that did not reach a clean fence and close, or from no pinned batch at all, loses its completion intent without an R frame and stays held, so it cannot make the next clean batch's publication fail.

## Reproduce off-board

Create a directory with a fresh checkout of the exact llama.cpp base named `llama-receipt-lab`. Copy `cpu-lab/` from this directory beside the checkout (the harness expects that layout). Supply your own TinyStories GGUF as `cpu-lab/stories15M-q4_0.gguf`; the expected SHA-256 is `66967fbece6dbe97886593fdbb73589584927e29119ec31f08090732d1861739`. No model binary or run logs are included. With Python 3.12, a C++ toolchain, and SQLite development headers, run from the scratch directory (`CARRIER` points at this README's directory, `ORIN` at the Noema-Orin checkout):

```sh
git -C llama-receipt-lab apply --check "$CARRIER/llama-cpu-lab.patch"
git -C llama-receipt-lab apply "$CARRIER/llama-cpu-lab.patch"
cmake -S llama-receipt-lab -B llama-receipt-build \
  -DLLAMA_NOEMA_CPU_RECEIPT_LAB=ON -DLLAMA_NOEMA_NATIVE_CPU_LAB=ON \
  -DGGML_METAL=OFF -DGGML_CUDA=OFF -DGGML_VULKAN=OFF
cmake --build llama-receipt-build --target llama-server noema-native-cpu-lab --parallel 4
export PYTHONPATH="$PWD/cpu-lab:$ORIN/src"
lab=llama-receipt-lab/tools/server/noema-cpu-lab
python3.12 -B -m unittest discover -s "$lab"
python3.12 -B cpu-lab/run_cpu_native_durable.py
for case in peer_crash cancel_hold lost_ack native_tombstone rejected_event sqlite_busy decode_fault; do
  python3.12 -B "$lab/run_cpu_$case.py" || exit
 done
python3.12 -B cpu-lab/run_cpu_scheduler_receipt.py
```

`run_cpu_decode_fault.py` sets the lab-only `NOEMA_CPU_NATIVE_FAULT_PROBE` (one shot) to fail a native decode, then a post-decode step right after a completion was released, and checks that the faulted hold stays RUNNING while the next clean batch publishes only its own work. `run_cpu_scheduler_receipt.py` covers the single-slot path: completion receipt, disconnect and Controller SIGKILL leaving the hold RUNNING, and a failed completion receipt write retaining the hold.

## Provenance of results

- The pass counts in the linked #337 comments were reported by the contributor from a build of native pin `d2874e3`. The carried patch is tied to lab tip `4fc0793a`. Neither commit is published, so equality between the `d2874e3` native sources and revision 1 of this patch is NOT_COMPUTABLE from this repository, and those counts are self-reports, not evidence for the carried patch.
- Revision 1 (ea9a29b, SHA-256 `8138c0a5...`) was re-run from the carried patch on 2026-12-01, 3:38 AM PT, on an x86_64 Debian 13 box (g++ 14.2.0, cmake 3.31.6, Python 3.12.14), built with the commands above plus `-DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF`: 30/30 unit tests and all 8 harnesses passed (`libllama-server-impl.so` SHA-256 `c6f0b9a1249f90d821594decd21ee249dab8b1c2e4195371f70a033614ebdd5d`).
- Revision 2 (this patch) was re-run the same way on 2026-12-01, 3:42 AM PT: 30/30 unit tests and all 9 harnesses above passed (`libllama-server-impl.so` SHA-256 `992e27978b59dfd6cca76e9daddd80972f155ce1e7595d0a7e0b353deeca9be7`). With revision 2's probe kept but revision 1's publication rule restored, the post-decode case of `run_cpu_decode_fault.py` failed (next clean request HTTP 500 after the ledger rejected the stale publication), so the test detects the defect.
- These hashes identify that one build only; they are not reproducible across toolchains. An independent re-run by someone other than the contributor, with logs and binary hashes, is still required before any result is cited as qualifying evidence. No model binary or run logs are included here.

Evidence: [shared hold and settlement](https://github.com/Zero-State-LLC/Noema-Orin/issues/337#issuecomment-7307535191), [process loss and replacement](https://github.com/Zero-State-LLC/Noema-Orin/issues/337#issuecomment-7307695579), [SQLite writer contention](https://github.com/Zero-State-LLC/Noema-Orin/issues/337#issuecomment-7309261295). CPU fences do not establish accelerator drain, and contention is not disk I/O failure. No hardware was accessed.
