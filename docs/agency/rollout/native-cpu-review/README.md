# Native CPU terminal receipt review (#337)

This is a review artifact, not an Orin runtime dependency. No release, service change, resident inference, or qualification for live admission is authorized by it.

**Decision D-124 (2026-12-01): the merged #333 single-hold fixture stays normative for Orin and #337. The two-slot ledger in this lab is lab-only. Nothing here, including every harness result below, satisfies #337 closure.**

- llama.cpp base: `69812f63c21001edf21382f892d5237330dfee65`
- Lab source tip: `4fc0793a9a3ae687999dfcbef5d829ed33d4c908`
- Native bridge implementation pin: `d2874e3b278bc42f01dd2c1f93070e0aafed5d30`
- `llama-cpu-lab.patch` SHA-256: `4019767a106fbea4fc6283fc4e142266f8411751abe310183f220461fa8e157a` (review revision 6: ACK bound to the frame contents (H5), key-pipe read deadline, HMAC key-buffer wipe, decode-fault log wait). Earlier: revision 5 (#341 first head 6022ff7, not merged) `9a427c03664fcd691912e9b0ad34c3b2a11446cba91f0b8a85a4c7e2a494f7c8`, revision 4 (a167828) `f0dadcca600e5f8ef7b87a493fbcfb30876956ec27537a09c4af6102b04b9e27`, revision 3 (c173170) `ac3a20c1cabb51003a5ffe697355b72f4617c1827a26a6462f0cb165c15a6850`, revision 2 (e843fa8) `5b5fd0ed32556a078af30bf040d93347437d12da26d6805d32a384c598543e4a`, revision 1 (ea9a29b) `8138c0a5de5f25d9089b83afdf0a676cd8c6fdf805eb7e1ebc4c315c0d9de9d5`.

## Review scope

In `llama-cpu-lab.patch`, start with `noema-native-ledger-lab.h`, `noema-lab-hmac.h`, `native_ledger_peer.py`, `server.cpp` and `server-context.cpp`. Trace the exact key from claim before enqueue through pin, attempt, fence, batch close, slot retirement, then receipt publication. Check that losing an ACK, a stale writer, a forged frame or a disconnected client cannot release work without terminal evidence. The independent spec review is ADVERSARY's pass on #337/#339 (2026-12-01); model "no findings" or timed-out runs are not review evidence.

What revision 4 changes (D-124):

- **Empty prompts are rejected before claim.** `""` and `[]` (or a list of only those) get HTTP 400 before any claim, and the exact reservation is tombstoned `NEVER_STARTED`: a `T` frame to the ledger on the native path, `retire_before_submit` on the single-slot path. The selector is consumed.
- **Server time limit is a local timeout (#330).** A llama.cpp `t_max_predict_ms` stop records no terminal intent, so neither lab path publishes `COMPLETED` and the hold stays RUNNING, even though HTTP returns 200 with `stop_type` `limit`.

What revision 3 changed (ADVERSARY findings F5 to F14 on #337):

- **No cancellation receipts in either path.** A cancel task records no terminal intent, so an HTTP disconnect, Controller loss or slot release leaves the exact hold RUNNING (#337 forbids them as evidence).
- **Batch-scoped publication.** A completion from a batch that did not reach a clean fence and close, or from no pinned batch at all, loses its completion intent without an R frame and stays held.
- **Draft fence (F6).** The receipt and publication fences synchronize the target context and, when present, the draft context, instead of relying only on the lab refusing drafts. The default refusal stays; the lab-only `NOEMA_CPU_LAB_DRAFT_FENCE_TEST=1` lets a CPU draft model load so the fence runs. CPU only: accelerator drain is still not shown.
- **Authenticated channel (F7, F14; hardened for H4, H5, H6, T4).** Native-to-ledger frames carry a sequence number and HMAC-SHA256. The launcher draws a fresh 32-byte root key and a 16-byte launch nonce per run and passes both over an inherited pipe (`NOEMA_CPU_NATIVE_LEDGER_KEY_FD`), not the environment; none is committed. The native process reads exactly the key line and then EOF within 2 s (a write end left open fails startup instead of hanging it), closes the pipe on every path, derives the session key HMAC-SHA256(root, "L " + nonce hex), and wipes its root-key buffers, including the HMAC routine's key copy, pads and hash state (best effort with volatile writes; registers and compiler spills are not controlled). Frame and ACK tags use the session key, so the launch nonce is bound into every tag: a stream recorded under one launch does not verify at another launch's peer, even if a launcher reuses the root key. An ACK is HMAC-SHA256(session, "A <seq> <frame tag> Y"), so it binds the sequence number, the exact frame contents and the launch nonce; the native process rejects an ACK for a frame with the same sequence number but different contents (H5). A key in `NOEMA_CPU_NATIVE_LEDGER_KEY` makes startup fail. Startup also checks an RFC 4231 HMAC self-test and `SO_PEERCRED` (same UID, peer PID is the launching parent). Limits: the session key stays in the backend's memory for the launch and is readable by same-UID or root debuggers (same-UID is already trusted by the peer-credential design); the launch generation is not in the MAC, so nonce freshness is the launcher's job (fresh by default). Fence testimony is still the scheduler's own claim, so "authenticated COMPLETED" in the #330 Lane B sense remains open.
- **#333 mapping (F5).** `MAPPING-333.md` and `test_333_mapping.py`. Per D-124, #333 is normative and the two-slot ledger is lab-only.
- **Nits.** F9 and F10 documented in `NATIVE.md` and `OWNERSHIP.md`; F11 lost-ACK after committed R and W and a stalled ACK past the 4 s deadline; F12 decode-fault case (open gates below); F13 this section; F14 peer-credential check. F8 is a rule below.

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
for case in peer_crash cancel_hold lost_ack native_tombstone rejected_event sqlite_busy \
            decode_fault forged_receipt edge_release draft_fence; do
  python3.12 -B "$lab/run_cpu_$case.py" || exit
 done
python3.12 -B cpu-lab/run_cpu_scheduler_receipt.py
```

- `run_cpu_decode_fault.py`: the lab-only one-shot `NOEMA_CPU_NATIVE_FAULT_PROBE` fails a native decode, then a post-decode step right after a completion; the faulted hold stays RUNNING and the next clean batch publishes only its own work.
- `run_cpu_forged_receipt.py`: wrong key, a reused root key under a new launch nonce, tampered frame, forged ACK, stale ACK (the valid ACK for the previous frame), an ACK for a frame with the same sequence number but altered contents (H5), missing key, a key in the environment, a key pipe without the nonce, a key pipe whose write end the launcher leaves open, and a socket pair created by a process other than the launcher all fail closed; a running backend has no key in its `/proc/<pid>/environ` block and has closed the key pipe.
- `run_cpu_edge_release.py`: `""` and `[]` are rejected before claim and tombstoned `NEVER_STARTED` (native and single-slot); a `t_max_predict_ms` stop keeps the hold RUNNING with no receipt (native and single-slot); a context-limit stop (`--ctx-size 512`) is decided inside a pinned batch and publishes after its fence. As a fail-safe only, probe `empty_prompt` forces llama.cpp's own empty-prompt branch (now unreachable over HTTP); that completion never entered a pinned batch and stays held.
- `run_cpu_draft_fence.py`: default refusal in both lab paths, then a CPU draft model with the opt-in; receipts are written only after the target and draft fence, and the replies show draft tokens were generated.
- `run_cpu_lost_ack.py`: lost ACK after committed C, F, R and W, and an ACK that arrives after the 4 s deadline.
- `run_cpu_scheduler_receipt.py`: single-slot path; completion receipt, disconnect and Controller SIGKILL leaving the hold RUNNING, failed completion receipt write retaining the hold.
- Unit tests now include `test_ledger_auth.py` (forged, tampered, replayed, skipped, unsigned, truncated-tag, uppercase-tag and oversize frames, a recorded stream replayed to a peer that reuses the root key under a new nonce, and ACKs bound to the frame contents and to the launch nonce) and `test_333_mapping.py`.

## Rules and open gates

- **HTTP is not completion (F8, D-124).** The final HTTP reply (200 and tokens) is queued before the batch fence and publication, so a reply can exist with no receipt (`run_cpu_rejected_event.py` W case, `run_cpu_lost_ack.py` R case, the time-limit case above). Rule: only a durable `COMPLETED` receipt counts as completion, never HTTP status or tokens. Per D-124 this stays a written rule; there is no `src/` change and no Orin-side check until an Orin consumer exists.
- **Still open (F12):** a real SQLite I/O failure, a real backend decode fault, and partial-decode or KV rollback (including rejected draft tokens). The decode-fault and empty-prompt cases above are injected. Writer contention is not disk I/O failure.
- **Still open (#337, #330):** accelerator or GPU drain (CPU fences only), authenticated fence evidence (the channel is authenticated; the fence verdict is not), and publication into a #333-conformant single-hold store, which #337 closure needs under D-124.

## Provenance of results

- The pass counts in the linked #337 comments were reported by the contributor from a build of native pin `d2874e3`. The carried patch is tied to lab tip `4fc0793a`. Neither commit is published, so equality between the `d2874e3` native sources and revision 1 of this patch is NOT_COMPUTABLE from this repository, and those counts are self-reports, not evidence for the carried patch.
- All runs below were on one x86_64 Debian 13 box (g++ 14.2.0, cmake 3.31.6, Python 3.12.14), built from the carried patch with the commands above plus `-DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF`:
  - Revision 1, 2026-12-01 3:38 AM PT: 30/30 unit tests and 8 harnesses passed (`libllama-server-impl.so` SHA-256 `c6f0b9a1249f90d821594decd21ee249dab8b1c2e4195371f70a033614ebdd5d`).
  - Revision 2, 3:42 AM PT: 30/30 unit tests and 9 harnesses passed (`992e27978b59dfd6cca76e9daddd80972f155ce1e7595d0a7e0b353deeca9be7`).
  - Revision 3, 4:05 AM PT: 45/45 unit tests and all 12 harness scripts above passed (`56dad4986f88c467c6fee31ee8168c1186cedc7f8381f3c5c3c7718d25e67a99`).
  - Revision 4, 4:13 AM PT: 45/45 unit tests and all 12 harness scripts above passed (`1a1de0860a28511f0c2dcc6c379a4322e5e369f6b13f20101495bc273b7f92fc`).
  - Revision 5 (auth hardening), 6:30 AM PT, clean build from a fresh apply of the patch: 51/51 unit tests and all 12 harness scripts above passed (`86587b32ed2f77c347c322d3419bd8bc38900c138dd058562adea55e4408963b`). Run by the agent that wrote revision 5, so not independent. Mutation checks on that run: a native build that also accepted the previous sequence number's ACK failed the stale-ACK case; a native build that accepted a key in the environment failed the environment-key case. Correction: this line first said that leaving the nonce out of the session key failed 2 unit tests. The exact mutation was not recorded, and ADVERSARY's reproduction (nonce dropped from `session_key` in `native_ledger_peer.py`) failed 1 of revision 5's tests, `test_reused_root_key_under_new_nonce_rejects_replay`; the count of 2 is withdrawn.
  - Revision 6 (H5 and #341 review follow-ups), 2026-12-01 6:56 AM PT, clean build from a fresh apply of the patch: 53/53 unit tests and all 12 harness scripts above passed (`libllama-server-impl.so` `60f17496151a3bf951debca31c6630339fb35eae3757543c864531782a5ae08b`), and the five #340 single-hold harnesses plus its 17 adapter tests passed against it. Run by the agent that wrote revision 6, so not independent. Mutation checks: with the ACK computed over the sequence number only on both sides, `test_ack_binds_frame_contents_not_only_sequence` failed and the altered-frame ACK case returned HTTP 200; with the key-pipe poll made blocking, the backend did not exit within 20 s with the write end open; with the nonce dropped from `session_key` in `native_ledger_peer.py`, 2 of revision 6's unit tests failed (`test_reused_root_key_under_new_nonce_rejects_replay`, `test_ack_is_bound_to_the_launch_nonce`). `run_cpu_decode_fault.py` now waits up to 10 s for each log line instead of reading the log once after the HTTP reply: with all 8 cores busy, the previous version failed 5 of 20 runs at those log assertions and this one failed 0 of 20; unloaded, this one passed 25 of 25 consecutive runs.
  - With revision 3's probes kept but revision 1's publication rule restored, the post-decode case of `run_cpu_decode_fault.py` and the empty-prompt case of `run_cpu_edge_release.py` both failed (next clean request HTTP 500 after the ledger rejected the stale publication), so those tests detect the defect.
- These hashes identify those builds only; they are not reproducible across toolchains. An independent re-run by someone other than the contributor, with logs and binary hashes, is still required before any result is cited as qualifying evidence.

Evidence threads: [shared hold and settlement](https://github.com/Zero-State-LLC/Noema-Orin/issues/337#issuecomment-7307535191), [process loss and replacement](https://github.com/Zero-State-LLC/Noema-Orin/issues/337#issuecomment-7307695579), [SQLite writer contention](https://github.com/Zero-State-LLC/Noema-Orin/issues/337#issuecomment-7309261295). No hardware was accessed.
