# Native CPU terminal receipt review (#337)

This is a review artifact, not an Orin runtime dependency. No release, service change, resident inference, or qualification for live admission is authorized by it.

- llama.cpp base: `69812f63c21001edf21382f892d5237330dfee65`
- Lab source tip: `4fc0793a9a3ae687999dfcbef5d829ed33d4c908`
- Native bridge implementation pin: `d2874e3b278bc42f01dd2c1f93070e0aafed5d30`
- `llama-cpu-lab.patch` SHA-256: `8138c0a5de5f25d9089b83afdf0a676cd8c6fdf805eb7e1ebc4c315c0d9de9d5`

## Review scope

In `llama-cpu-lab.patch`, start with `noema-native-ledger-lab.h`, `native_ledger_peer.py`, `server.cpp` and `server-context.cpp`. Trace the exact key from claim before enqueue through pin, attempt, CPU fence, batch close, slot retirement, then receipt publication. Check that losing an ACK, stale writer, or a disconnected client cannot release work without terminal evidence. The companion review for implementation standards returned no findings; the independent spec review remains incomplete. Cancellation receipts are intentionally not enabled in the shared durable path.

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
for case in peer_crash cancel_hold lost_ack native_tombstone rejected_event sqlite_busy; do
  python3.12 -B "$lab/run_cpu_$case.py" || exit
 done
```

Evidence: [shared hold and settlement](https://github.com/Zero-State-LLC/Noema-Orin/issues/337#issuecomment-7307535191), [process loss and replacement](https://github.com/Zero-State-LLC/Noema-Orin/issues/337#issuecomment-7307695579), [SQLite writer contention](https://github.com/Zero-State-LLC/Noema-Orin/issues/337#issuecomment-7309261295). CPU fences do not establish accelerator drain, and contention is not disk I/O failure. No hardware was accessed.
