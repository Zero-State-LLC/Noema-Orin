# NVIDIA TensorRT Edge-LLM Guide for Jetson Orin Nano 8GB (Milestone M3)

> **Evidence boundary (`ADR-015` / `OD-10`):** Physical Jetson Orin Nano (`linux.local`) was unreachable over SSH during Milestone M3 source qualification. All on-device performance numbers, INA3221 power readings, memory residency, and thermals remain **`NOT_COMPUTABLE`** until executed directly on the physical Jetson Orin Nano. Offline rehearsal outputs are explicitly labeled **`SYNTHETIC_DETERMINISTIC`**.

## 1. Target Hardware & Software Stack

| Component | Target Specification |
|---|---|
| Device | NVIDIA Jetson Orin Nano 8GB Developer Kit (Super / 8GB unified LPDDR5) |
| Compute Capability | CUDA **`sm_87`** (Ampere) |
| OS / BSP | **JetPack 7.2 / L4T R39.2.2** |
| TensorRT | **TensorRT 11.4** |
| Baseline Runtime | `llama-server` CUDA OpenAI-compatible server (`127.0.0.1:8081/v1`) |
| Candidate Runtime | **NVIDIA TensorRT Edge-LLM** (`127.0.0.1:8083/v1`) |
| Controller Authority | Strictly non-privileged Controller host — **never** a canonical world engine |

## 2. Jetson Orin Nano (`sm_87`) Precision Support Matrix

Per NVIDIA's TensorRT Edge-LLM Orin support matrix, `Noema-Orin` enforces a fail-closed precision guardrail in [`src/noema_orin/inference_backend.py`](../src/noema_orin/inference_backend.py):

| Precision | Supported on Orin Nano (`sm_87`)? | `TensorRTEdgeLLMBackend` Behavior |
|---|---|---|
| `INT4_AWQ` / `INT4` / `W4A16` | **YES (Recommended for 4B models on 8GB)** | Accepted |
| `INT8` | **YES** | Accepted |
| `FP16` | **YES** (small models only; watch 8GB unified RAM ceiling) | Accepted |
| `FP8` (`FP8_E4M3`, `FP8_E5M2`) | **NO** (`sm_87` lacks native FP8 Tensor Cores) | Raises `OrinPrecisionUnsupportedError` |
| `NVFP4` / `FP4` / `MXFP4` | **NO** (Blackwell/Thor only) | Raises `OrinPrecisionUnsupportedError` |

### Candidate Models (8 GiB Unified Memory Budget)

1. **`Qwen3-4B-Instruct-AWQ` (`INT4_AWQ`)** — primary TensorRT Edge-LLM candidate (~2.5–3.0 GiB weights + bounded KV cache, leaving >= 2.0 GiB headroom for OS + 6 Python resident processes + SQLite stores).
2. **`Llama-3.1-Nemotron-Nano-4B-v1.1-AWQ` / `Nemotron-Mini-4B-Instruct-AWQ` (`INT4_AWQ`)** — secondary NVIDIA Nemotron candidate.
3. **`qwen2.5-3b-instruct-q4_k_m`** on `llama-server` (`127.0.0.1:8081`) — current qualified baseline and rollback target.

## 3. Multi-Agent Architecture & `#337` Single-Hold Scheduling

All 6 living resident minds (`m01` Aphelia-Founder, `m02` Tallow-Quartermaster, `m03` Rivet-Custodian, `m04` Vellum-Archivist, `m05` Cantor-Speaker, `m06` Perigee-Surveyor) share **one** local model server's read-only weights while maintaining **strictly isolated per-agent context, memory, and identity**:

- **Zero shared prompt/history state:** Each `InferenceRequest` sends only that single resident's system + user messages (`stateless_context: true`).
- **Single-hold `#337` SQLite receipts (`TerminalReservationStore`):** `ScheduledInferenceExecutor` acquires an exclusive `RESERVED -> RUNNING -> COMPLETED / CANCELLED_EXECUTION_ENDED / NEVER_STARTED` receipt in a dedicated reservation DB (`PRAGMA synchronous=FULL`, `BEGIN IMMEDIATE`).
- **No unverified HTTP 200 accounting:** An HTTP 200 response from either `llama-server` or TensorRT Edge-LLM is **never** counted as completed unless `record_terminal(key, "COMPLETED")` commits durably.
- **Fair multi-agent scheduling:** `execute_batch_fair()` schedules across `m01`–`m06` in round-robin order with bounded priority tie-breaking and reports Jain's fairness index.
- **`#336` PSI Pressure-Aware Routing:** `collect_jetson_telemetry(include_psi=True)` reads `/proc/pressure/memory` over verified same-boot intervals (failing closed to `psi_status: "UNKNOWN"` on non-PSI kernels or macOS). When PSI is `HIGH` or `CRITICAL`, `RolloutRuntime` degrades `tier` to `"cheap"` (System-1 local tier) and clamps `num_predict` instead of timing out.

## 4. On-Device Qualification Steps (Run on Physical Orin `linux.local`)

Execute these steps **only** after SSH access to `linux.local` is restored and without disrupting live residents until isolated qualification passes:

1. **Confirm BSP, CUDA, TensorRT, and power mode:**
   ```bash
   cat /etc/nv_tegra_release
   nvpmodel -q
   trtexec --version || dpkg -l | grep -i tensorrt
   free -h
   ```
2. **Verify PSI kernel support (`#336`) and INA3221 sysfs sensors:**
   ```bash
   cat /proc/pressure/memory
   cat /sys/bus/i2c/drivers/ina3221/1-0040/hwmon/hwmon*/in1_input
   cat /sys/bus/i2c/drivers/ina3221/1-0040/hwmon/hwmon*/curr1_input
   ```
3. **Build INT4 AWQ engine for `sm_87` (never FP8/NVFP4) and start TensorRT Edge-LLM on `127.0.0.1:8083`:**
   - Export/quantize `Qwen3-4B-Instruct` (or Nemotron 4B candidate) to `INT4_AWQ` targeting `sm_87` with bounded `max_batch_size=1` and `max_seq_len=4096`.
   - Launch the TensorRT Edge-LLM server bound strictly to loopback `127.0.0.1:8083` alongside (or after pausing) `llama-server` on `127.0.0.1:8081` so unified 8GB RAM is not oversubscribed during A/B runs.
4. **Profile with Nsight Systems (`NOEMA_NVTX=1`) and `tegrastats`:**
   ```bash
   tegrastats --interval 1000 --logfile ~/m3-qual/tegrastats-trt.log &
   TEGRA_PID=$!
   NOEMA_NVTX=1 nsys profile -o ~/m3-qual/noema-trt-edge-llm --trace=cuda,nvtx,osrt \
     env PYTHONPATH=src ~/noema-players/.venv/bin/python scripts/benchmark_inference_backends.py \
       --mode live --rounds 5 \
       --llama-url http://127.0.0.1:8081/v1 \
       --trt-url http://127.0.0.1:8083/v1 \
       --trt-model Qwen3-4B-Instruct-AWQ \
       --trt-precision INT4_AWQ \
     > ~/m3-qual/benchmark-live.json
   kill $TEGRA_PID
   ```
5. **Evaluate M3 Weighted Qualification Rubric:**
   - `useful_outcomes` (0.25), `decision_quality` (0.15), `sustained_tok_s` (0.12), `ttft_ms` (0.10), `p95_latency_ms` (0.10), `memory_mib` (0.08), `ina3221_watts` (0.05), `thermals_c` (0.04), `energy_per_useful_outcome_j` (0.04), `multi_agent_fairness` (0.04), `recovery_behavior` (0.03).
   - Promotion requires `claim_label == "OBSERVED"`, zero OOM / PSI `CRITICAL` thrash, >= 1.5 GiB steady `MemAvailable`, zero `#337` held reservation leaks (`held == 0`), and net weighted score improvement over `llama-server` baseline without regressing `#355` canonical `useful_outcomes`.

## 5. Rollback Procedure to `llama-server`

If TensorRT Edge-LLM fails qualification, exceeds memory/thermal ceilings, or shows any decision-quality regression:

1. Stop the TensorRT Edge-LLM service (`systemctl --user stop noema-trt-edge-llm` if installed).
2. Confirm `NOEMA_LOCAL_LLM_BASE` points to `http://127.0.0.1:8081/v1` and `NOEMA_LOCAL_LLM_MODEL` points to the qualified GGUF model (`qwen2.5-3b-instruct-q4_k_m`).
3. Restart `llama-server` (`systemctl --user restart noema-llama-server` or existing unit) and confirm `curl -fsS http://127.0.0.1:8081/health`.
4. Verify all 6 residents (`m01`–`m06`), `noema-maint-patrol`, and `noema-dashboard` are active with zero tracebacks and zero automatic restarts.
5. Note: Rollback restores inference runtime cleanly; it cannot undo already-settled canonical world actions.
