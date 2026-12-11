# T-9 bake-off window (#402): the approved batch, ready to run

The owner approved this batch on 2026-12-09 (D-140, step 4): "Yes, approve all seven". It is one attended window.
- **When.** Right after flag 1's 24 h window and before #337's native run (D-153). Never inside a measurement window, and with no other live change in flight.
- **How long.** 1 to 2 h, with residents paused.
- **Abort rule.** If any step fails, or 2 h pass, go straight to step 6.

This page is the exact procedure. Nothing here has run yet.

## Checked beforehand (read-only, 2026-12-09, `OBSERVED`)

- **Disk.** 303 GB free on `/`. `~/models/cand` and `~/noema-bakeoff` do not exist yet.
- **Tools.**
  - `curl` and `sha256sum` are present. There is no `hf` CLI, and none is needed.
  - `tegrastats` and `jetson_clocks` are present, and `sudo -n` works for this user.
  - `nsys` 2026.5.1 is at `/usr/local/bin/nsys`, and takes every flag used below.
- **llama.cpp.** `llama-server` build `69812f6` takes `-fa on|off|auto`.
  - The resident server runs `-ctk q8_0 -ctv q8_0`, with `-fa` left at `auto`.
  - What `auto` resolved to is not in the journal (`NOT_COMPUTABLE`), so the A/B below sets it explicitly.
- **Power.** The power mode is `MAXN_SUPER`, with dynamic clocks: `schedutil`, GPU 306–1020 MHz, EMC up to 3199 MHz.
- **Receipt wrapper.** `noema_orin.llama_terminal_receipt` imports from the residents' venv.
  - A SIGTERM to it ends the candidate and still writes the receipt.
  - Its grace before SIGKILL is 2 s.

## The two approved files

| File | Source (repo at commit) | Bytes | SHA-256 | License |
|---|---|---|---|---|
| `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` | `unsloth/Qwen3-4B-Instruct-2507-GGUF` at `a06e946bb6b655725eafa393f4a9745d460374c9` | 2,497,281,120 | `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597` | Apache-2.0 |
| `Qwen3-1.7B-Q4_K_M.gguf` | `unsloth/Qwen3-1.7B-GGUF` at `d7f544eead698dbd1f15126ef60b45a1e1933222` | 1,107,409,472 | `b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897` | Apache-2.0 |

- **Read from.** Hugging Face's public API and file headers, on 2026-12-09.
- **Why unsloth.**
  - Qwen publishes no GGUF of the 2507 instruct model, and its own `Qwen/Qwen3-1.7B-GGUF` holds only Q8_0 (1.83 GB).
  - Unsloth's 1.7B file matches the approved "about 1.1 GB"; bartowski's Q4_K_M is 1.28 GB.
  - One quantizer for both keeps them comparable.
- **Not approved.** Llama-3.2-3B, Phi-4-mini and Qwen3.5-4B+MTP each need their own yes.

## Procedure (bash on the Orin)

**1. Download and verify, with residents still running.**

```bash
mkdir -p ~/models/cand ~/noema-bakeoff && cd ~/models/cand
curl -fL --retry 3 -o Qwen3-4B-Instruct-2507-Q4_K_M.gguf https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/a06e946bb6b655725eafa393f4a9745d460374c9/Qwen3-4B-Instruct-2507-Q4_K_M.gguf
curl -fL --retry 3 -o Qwen3-1.7B-Q4_K_M.gguf https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/resolve/d7f544eead698dbd1f15126ef60b45a1e1933222/Qwen3-1.7B-Q4_K_M.gguf
sha256sum -c - <<'EOF'
3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597  Qwen3-4B-Instruct-2507-Q4_K_M.gguf
b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897  Qwen3-1.7B-Q4_K_M.gguf
EOF
```

A file that fails `sha256sum -c` is deleted and never run.

**2. Open the window.**

```bash
systemctl --user stop noema-player@m01 noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06 noema-llama-server
sudo jetson_clocks --store ~/noema-bakeoff/clocks-before.conf
```

Embeddings (:8082) and the dashboard stay up.

**3. Define the run helper (paste once).**

- Each run starts a candidate server in the D-124 receipt wrapper on port 8091.
- It runs the live benchmark, which uses a synthetic workload. With `GOAL=yes` it also scores GoalProposal validity on the held-out goal boundaries (D-138).
- It logs `tegrastats`, then ends the server with SIGTERM.

```bash
V=~/noema-players/.venv/bin/python; B=~/noema-bakeoff; S=~/llama.cpp/build/bin/llama-server
BENCH=~/noema-orin-src/scripts/benchmark_inference_backends.py
BASE=~/models/Qwen2.5-3B-Instruct-Q4_K_M.gguf
RES="-ctk q8_0 -ctv q8_0 --cache-ram 1024 --cache-reuse 256"   # the resident server's flags
run_one() {   # run_one NAME GGUF GOAL(yes|no) [extra llama-server flags...]
  local name=$1 gguf=$2 goal=$3; shift 3
  $V -m noema_orin.llama_terminal_receipt --candidate-slot "cand-bake-$name" --timeout 1500 \
     --receipt-out $B/$name.receipt.json -- \
     $S -m "$gguf" --host 127.0.0.1 --port 8091 --n-gpu-layers 99 --ctx-size 4096 --parallel 1 --metrics "$@" \
     > $B/$name.wrapper.json 2>&1 &
  local W=$!
  for i in $(seq 180); do curl -sf http://127.0.0.1:8091/health >/dev/null && break; sleep 1; done
  tegrastats --interval 1000 --logfile $B/$name.tegrastats & local T=$!
  $V -m noema_orin.stall_measures sample --interval-s 5 --pid "$(pgrep -n -x llama-server)" > $B/$name.stall.jsonl & local Q=$!   # D-144, read-only
  $V $BENCH --mode live --llama-url http://127.0.0.1:8091/v1 --llama-model "$name" --rounds 2 > $B/$name.json
  if [ "$goal" = yes ]; then
    $V $BENCH --mode goal-replay --goal-policy endpoint --goal-url http://127.0.0.1:8091/v1 \
       --goal-model "$name" > $B/$name.goal.json
  fi
  kill $T $Q; kill -TERM $W; wait $W
}
```

**4. The runs, in this order.**

```bash
run_one base-fa-on      $BASE yes -fa on $RES   # the resident config, flash attention set explicitly
run_one base-fa-off     $BASE no  -fa off       # f16 KV: a quantized V cache needs flash attention
sudo jetson_clocks && sudo jetson_clocks --show > $B/clocks-max.txt
run_one base-clocks-max $BASE no  -fa on $RES   # the jetson_clocks A/B against base-fa-on
sudo jetson_clocks --restore $B/clocks-before.conf
run_one qwen3-4b   ~/models/cand/Qwen3-4B-Instruct-2507-Q4_K_M.gguf yes -fa on $RES
run_one qwen3-1.7b ~/models/cand/Qwen3-1.7B-Q4_K_M.gguf             yes -fa on $RES
```

Candidates run at default clocks with the resident's flags, as residents would run them.

**5. One Nsight Systems profile, of the current model with the resident's flags.**

`nsys --duration` ends the server and writes the report itself. The wrapper's 2 s grace is too short for a SIGTERM-ended profile to be written, so this run does not send one.

```bash
$V -m noema_orin.llama_terminal_receipt --candidate-slot cand-bake-nsys --timeout 900 \
   --receipt-out $B/nsys.receipt.json -- \
   nsys profile --trace=cuda,osrt --sample=none --cpuctxsw=none --duration=300 --output $B/base-nsys \
   $S -m $BASE --host 127.0.0.1 --port 8091 --n-gpu-layers 99 --ctx-size 4096 --parallel 1 -fa on $RES \
   > $B/nsys.wrapper.json 2>&1 &
W=$!; for i in $(seq 180); do curl -sf http://127.0.0.1:8091/health >/dev/null && break; sleep 1; done
$V $BENCH --mode live --llama-url http://127.0.0.1:8091/v1 --llama-model base-nsys --rounds 2 > $B/base-nsys.json
wait $W
nsys stats --report cuda_gpu_kern_sum,cuda_api_sum --format csv --output $B/base-nsys $B/base-nsys.nsys-rep
```

**6. Close the window, always, including after an abort.**

```bash
sudo jetson_clocks --restore ~/noema-bakeoff/clocks-before.conf; sudo jetson_clocks --show | grep -E "^(GPU|EMC|cpu0)"
systemctl --user start noema-llama-server noema-player@m01 noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06
```

Then confirm each resident takes a turn after its restart, as the deploy receipts do. Confirm the GPU is back to dynamic clocks, with a minimum of 306 MHz.

## What leaves the Orin (OPERATIONS.md §4: aggregates only)

- **Leaves:**
  - each receipt's `terminal_state`;
  - from each `<name>.json`, the `backends` and `hardware_telemetry_by_backend` sections (the workload is synthetic);
  - each `<name>.goal.json`, whole: rates, case counts and latency quantiles only;
  - the two `nsys stats` CSVs;
  - minimum free RAM and peak power from each `tegrastats` log.
  - the named stall measures from each `<name>.stall.jsonl`: p50, p95 and max, from `hardware_summary`'s `stall` section (the benchmark's `--stall-samples`). D-144.
- **Stays:** the raw logs, the `.nsys-rep` file and the GGUFs.
- **The write-up.** It goes in `docs/evidence/T9-BAKEOFF-<date>.md`, with a JSON receipt. It moves the T-12 bundle rows `bakeoff-winner`, `nsight-profile` and `memory-power-budget`.

## After the window

- **The finalist swap.** Swapping the finalist onto the resident server is approved (D-140), with rollback to Qwen2.5-3B.
  - It is its own attended step after this window, and never part of it.
  - **When.** After flag 4's window, as its own 24 h window with all four flags on (D-153).
  - It is the only way to measure peak RAM under the full six-resident load.
- **If neither candidate beats Qwen2.5-3B,** on GoalProposal validity, decode speed and free RAM together, nothing is swapped.
