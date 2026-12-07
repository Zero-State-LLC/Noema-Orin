# Unified Offline & On-Device Qualification Plan (`#330` / Slice S29)

- **Document status:** Non-normative qualification plan consolidating `#330` hardware/runtime qualification artifacts (Slice S29).
- **Date:** 2026-12-06
- **Baseline commit (`Noema-Orin` `origin/main`):** `afa8486`
- **Authority & boundaries:** Preserves all `D-124` owner decisions in [`DECISIONS.md`](../../../DECISIONS.md) verbatim and does not modify runtime code, normative stores, or `--agency-phase2` fail-closed `exit 4` behavior.

---

## 1. Consolidated `#330` Artifact Map

This plan unifies the five existing qualification documents under `#330`:

| Artifact | Issue / Slice | Scope | Current Evidence Scope |
| --- | --- | --- | --- |
| [`PRESSURE-FIXTURE.md`](PRESSURE-FIXTURE.md) | `#331` | Same-boot PSI `some`/`full` interval reducer (`pressure_probe_fixture.reduce_stalls`) and 4 KiB / external-watchdog subprocess reader (`read_fixture_pressure`). | `SYNTHETIC_DETERMINISTIC` |
| [`TERMINAL-RESERVATION-FIXTURE.md`](TERMINAL-RESERVATION-FIXTURE.md) | `#332` / `#333` | Normative SQLite single-hold reservation store (`src/noema_orin/terminal_reservation.py`, `FixtureReservation`, `one_held_reservation` unique index). | `SYNTHETIC_DETERMINISTIC` |
| [`offline-gate/README.md`](offline-gate/README.md) | `#330` / `#344` | Two-prerequisite rehearsal gate (`BLOCKED_PRESSURE`, `BLOCKED_TERMINAL`, `ELIGIBLE_OFFLINE_ONLY`), lifecycle/rollback rehearsals, and Linux CPU stop/scorecard harnesses. | `SYNTHETIC_DETERMINISTIC` + Linux CPU lab (not independent) |
| [`native-cpu-review/SINGLE-HOLD-PROOF.md`](native-cpu-review/SINGLE-HOLD-PROOF.md) | `#337` / `D-124` | Off-board native `llama.cpp` CPU lab adapter mapping `C`/`W`/`T` frames to `#333` (`RUNNING`, `COMPLETED`, `NEVER_STARTED`), ACK-loss, fault, and SIGKILL cuts. | Linux CPU lab (self-run; independent re-run `NOT_COMPUTABLE`) |
| [`../../NVIDIA-TENSORRT-EDGE-LLM-GUIDE.md`](../../NVIDIA-TENSORRT-EDGE-LLM-GUIDE.md) | Milestone M3 | Jetson Orin Nano (`sm_87`, JetPack 7.2 / L4T R39.2.2, TensorRT 11.4) `INT4_AWQ` precision guardrails, Nsight/`tegrastats` A/B profiling, weighted rubric, and rollback to `llama-server`. | `SYNTHETIC_DETERMINISTIC` (on-device M3 metrics `NOT_COMPUTABLE`) |

---

## 2. Exact Qualification Receipt & Report Schemas

### 2.1 S32 (`#336`, merged `#384` at `afa8486`): Offline PSI Kernel Qualification Probe

Implemented in [`src/noema_orin/jetson_telemetry.py`](../../../src/noema_orin/jetson_telemetry.py) (`qualify_psi_kernel()` and CLI `python3 -m noema_orin.jetson_telemetry [--proc-root /proc] [--kernel-config PATH]`). All reads are read-only, non-identifying, bounded (`4096` bytes for `/proc/pressure/*`, `2 MiB` for raw/decompressed kernel config), and traverse paths with `O_NOFOLLOW` + `dir_fd` so symlinks and non-regular files fail closed.

#### Top-Level JSON Receipt Schema

```json
{
  "claim_label": "OBSERVED | NOT_COMPUTABLE",
  "config_psi": "y | n | NOT_COMPUTABLE",
  "config_reason": "ok | <fail_closed_reason>",
  "evidence_scope": "OFFLINE_PSI_KERNEL_QUALIFICATION",
  "procfs_status": "OBSERVED | NOT_COMPUTABLE",
  "psi_kernel_qualified": true,
  "resources": {
    "cpu": {
      "full": "NOT_COMPUTABLE | {\"avg10\": 0.0, \"avg60\": 0.0, \"avg300\": 0.0, \"total\": 0}",
      "reason": "ok | <fail_closed_reason>",
      "some": "NOT_COMPUTABLE | {\"avg10\": 0.0, \"avg60\": 0.0, \"avg300\": 0.0, \"total\": 0}",
      "status": "OBSERVED | NOT_COMPUTABLE"
    },
    "io": {
      "full": "NOT_COMPUTABLE | {\"avg10\": 0.0, \"avg60\": 0.0, \"avg300\": 0.0, \"total\": 0}",
      "reason": "ok | <fail_closed_reason>",
      "some": "NOT_COMPUTABLE | {\"avg10\": 0.0, \"avg60\": 0.0, \"avg300\": 0.0, \"total\": 0}",
      "status": "OBSERVED | NOT_COMPUTABLE"
    },
    "memory": {
      "full": "NOT_COMPUTABLE | {\"avg10\": 0.0, \"avg60\": 0.0, \"avg300\": 0.0, \"total\": 0}",
      "reason": "ok | <fail_closed_reason>",
      "some": "NOT_COMPUTABLE | {\"avg10\": 0.0, \"avg60\": 0.0, \"avg300\": 0.0, \"total\": 0}",
      "status": "OBSERVED | NOT_COMPUTABLE"
    }
  },
  "source_sha": "619d0674518761aa08462d3f5d5966a917259aa1"
}
```

#### Qualification Rule & Exact Fail-Closed Reason Codes

- `procfs_status == "OBSERVED"` iff `cpu`, `memory`, and `io` all have `status == "OBSERVED"`. (`full` is optional on `cpu` and required on `memory` and `io`; `parse_psi_lines` enforces `0 <= avg <= 100`, `0 <= total < 2**64`, and `full <= some` across `avg10`, `avg60`, `avg300`, and `total`.)
- `psi_kernel_qualified == True` and `claim_label == "OBSERVED"` iff `procfs_status == "OBSERVED"` **and** `config_psi == "y"`. Any other outcome fails closed to `psi_kernel_qualified: false` and `claim_label: "NOT_COMPUTABLE"`.
- Exact fail-closed reason codes emitted in `config_reason` and `resources.<name>.reason`:
  - `"missing"` — file not found or `CONFIG_PSI` symbol absent from kernel config.
  - `"permission_denied"` — `PermissionError` opening directory or file.
  - `"not_directory"` — non-symlink path component is not a directory.
  - `"not_regular_file"` — target is a directory (`EISDIR`) or non-regular file (FIFO, device, socket).
  - `"symlink_rejected"` — `O_NOFOLLOW` / `ELOOP` rejection on any ancestor directory or leaf file.
  - `"invalid_path"` — empty filename or `..` path traversal.
  - `"too_large"` — `/proc/pressure/*` exceeds `4096` bytes, or raw/decompressed kernel config exceeds `2 MiB` (`2_097_152` bytes).
  - `"malformed"` — corrupt/truncated/trailing-garbage gzip member, invalid UTF-8, NUL byte, malformed or conflicting `CONFIG_PSI` entries, or `parse_psi_lines` rejection (`full > some`, out-of-range/NaN/duplicate lines).
  - `"unreadable"` — any other `OSError` or probe exception.

#### Companion Opt-In Interval Telemetry (`collect_jetson_telemetry(include_psi=True)` / `PsiMonitor`)

When opt-in runtime PSI sampling is enabled, `jetson_telemetry.py` emits:
- `psi_status`: `"OBSERVED"` | `"UNKNOWN"`
- `psi_reason`: `"same_boot_interval"` (when observed) or fail-closed reason (`"psi_unavailable"`, `"awaiting_interval_sample"`, `"invalid_psi_percentage"`, or `reduce_stalls` reasons: `"boot_unverified"`, `"invalid_time"`, `"invalid_interval_or_freshness"`, `"invalid_stall_totals"`, `"invalid_stall_delta"`)
- `psi_level`: `"NORMAL"` | `"ELEVATED"` | `"HIGH"` | `"CRITICAL"` | `"UNKNOWN"`
- `psi_some_pct`, `psi_full_pct`: rounded `float` or `"NOT_COMPUTABLE"`

---

### 2.2 S30 (`#337`, Open PR `#385` — Candidate, Not Yet Merged): Scheduler-Owned Terminal-Receipt Harness

> **Status note:** PR `#385` is **OPEN** and not yet merged into `origin/main` (`afa8486`). The schema below documents the candidate S30 `#337` non-resident `llama.cpp` harness contract for qualification alignment.

The S30 non-resident harness records scheduler-owned process termination receipts without touching live resident units or auto-releasing `#333` holds:

| Terminal Receipt Class | Meaning | Corroboration / Fail-Closed Rule | `#333` / `D-124` Hold Effect |
| --- | --- | --- | --- |
| `CLEAN_EXIT` | Child exited cleanly (`returncode == 0`). | Process exit status only; **not** a `#333` `COMPLETED` proof. | Hold **preserved** unless a matching authenticated, fenced `COMPLETED` proof committed under current-writer guard. |
| `NONZERO_EXIT` | Child exited with non-zero exit code (`returncode > 0`). | Recorded with exact exit code; no automatic retry or release. | Hold **preserved** (`RUNNING`). |
| `TIMEOUT` | External monotonic deadline elapsed before exit/receipt. | Reaped before returning; aligns with `D-124` local timeout rule. | Hold **preserved** (`RUNNING`); no auto-release in `src/`. |
| `SIGTERM` | Child terminated by `SIGTERM`. | Signal observed via wait status. | Hold **preserved** (`RUNNING`); no cancel proof implied. |
| `OOM_KILL` | Child terminated by `SIGKILL` **with** cgroup v2 `memory.events` corroboration. | Requires verified cgroup v2 `memory.events` (`oom` / `oom_kill` delta > 0) for the child's cgroup. | Hold **preserved** (`RUNNING`). |
| `SIGKILL_UNATTRIBUTED` | Child terminated by `SIGKILL` **without** cgroup v2 `memory.events` corroboration (or cgroup v2 unavailable). | Fails closed: never guesses `OOM_KILL` from `-9` alone. | Hold **preserved** (`RUNNING`). |
| `SIGNAL_EXIT` | Child terminated by any other POSIX signal. | Recorded with exact signal number. | Hold **preserved** (`RUNNING`). |

Key S30 invariants:
- **Cgroup v2 `memory.events` corroboration:** Distinguishes `OOM_KILL` from `SIGKILL_UNATTRIBUTED` strictly via cgroup v2 `memory.events` counter deltas; missing/unreadable cgroup v2 stats fail closed to `SIGKILL_UNATTRIBUTED`.
- **D-124 hold preservation:** No process-exit receipt (`CLEAN_EXIT` through `SIGNAL_EXIT`) may write `COMPLETED` or release a `RESERVED`/`RUNNING` hold in `FixtureReservation` (`src/noema_orin/terminal_reservation.py`).

---

## 3. Offline vs. On-Device Qualification Evidence Matrix

| Qualification Gate | Offline Scope (`SYNTHETIC_DETERMINISTIC` / CPU Lab) | On-Device Scope (`PHYSICAL_HARDWARE_QUALIFICATION`) | Current On-Device Status |
| --- | --- | --- | --- |
| `#331` PSI interval reducer & watchdog | `tests/test_pressure_probe_fixture.py`, `docs/agency/rollout/offline-gate/` (`test_gate.py`, `test_lifecycle.py`, `test_rollback.py`) | Live `/proc/pressure/memory` interval stability on Jetson Orin Nano under real load | `NOT_COMPUTABLE` (pending `S31`) |
| `#336` PSI kernel qualification (`S32`) | `tests/test_s32_psi_offline_probe.py` against fixture `/proc` trees and `config.gz` / plain config | `python3 -m noema_orin.jetson_telemetry` on physical Jetson Orin Nano (`CONFIG_PSI=y` + `/proc/pressure/{cpu,memory,io}`) | `NOT_COMPUTABLE` (pending owner-approved `S31`) |
| `#332`/`#333` Single-hold SQLite store | `tests/test_terminal_reservation.py` + `docs/agency/rollout/offline-gate/` | Shared non-resident qualification store on Orin (never resident state DB) | `NOT_COMPUTABLE` (pending `S33`) |
| `#337` Native scheduler terminal receipts (`S30` / PR `#385` + `native-cpu-review/`) | Linux CPU lab (`SINGLE-HOLD-PROOF.md`, self-run; independent re-run `NOT_COMPUTABLE`) + PR `#385` offline unit tests | Non-resident `llama.cpp` CUDA/Orin run (`S33`) + independent ADVERSARY pass + owner explicit yes | `NOT_COMPUTABLE` (PR `#385` open; `S33` owner-gated) |
| Milestone M3 TensorRT Edge-LLM (`sm_87`) | `tests/test_t12_t13_t14_trt_telemetry_qualify.py` (`INT4_AWQ` accepted, `FP8`/`NVFP4` rejected) | On-device `nsys` + `tegrastats` + INA3221 A/B benchmark (`llama-server` vs TensorRT Edge-LLM `INT4_AWQ`) | `NOT_COMPUTABLE` (owner-gated) |

---

## 4. Exact CI & Local Verification Commands

Run from repository root (`Noema-Orin`):

```sh
# 1. Full synthetic unit test suite (no SDK) — matches .github/workflows/ci.yml
PYTHONPATH=src python3 -m unittest discover -s tests -v

# 2. Offline-gate two-prerequisite, lifecycle, rollback & rubric suite (>= 21 tests)
PYTHONPATH=src python3 -B -m unittest discover -s docs/agency/rollout/offline-gate -v

# 3. Focused #330 / #336 / #337 / D-124 / spec-contract checks
PYTHONPATH=src python3 -m unittest \
  tests/test_s32_psi_offline_probe.py \
  tests/test_terminal_reservation.py \
  tests/test_decisions_d124_authority.py \
  tests/test_spec_contract.py \
  tests/test_rollout_fixture_evidence.py -v

# 4. Offline PSI kernel probe CLI (read-only; fails closed to NOT_COMPUTABLE on macOS / non-PSI hosts)
PYTHONPATH=src python3 -m noema_orin.jetson_telemetry

# 5. Dual-profile ship gate (with and without noema-client)
bash scripts/check.sh
```

Note: CI does **not** build `llama.cpp`, run `native-cpu-review/cpu-lab` scripts, or access physical Jetson Orin hardware. Green CI is necessary for source hygiene and offline determinism, never sufficient for `#336`, `#337`, or `#310` closure.

---

## 5. Preserved `D-124` Invariants (Non-Negotiable)

All qualification work under `#330` strictly preserves the owner-confirmed `D-124` boundaries (pinned by SHA-256 in `tests/test_decisions_d124_authority.py`):

1. **No live admission thresholds selected:** Every PSI percentage, timeout, age, or interval bound in offline fixtures is synthetic test policy, not an approved Orin operating threshold.
2. **No auto-repair from witness state:** A lab witness ledger (`COMPLETED` or otherwise) is never authority for a `#333` write. Any future repair must re-derive proof from native fence events, never from witness state.
3. **Process exit is not terminal proof:** `CLEAN_EXIT`, `TIMEOUT`, `SIGTERM`, `OOM_KILL`, `SIGKILL_UNATTRIBUTED`, `NONZERO_EXIT`, and `SIGNAL_EXIT` do not prove execution completion and do not release a `#333` hold. HTTP 200 and streamed tokens are likewise never completion.
4. **Global single hold (`#333` normative model):** `src/noema_orin/terminal_reservation.py` remains normative (`one_held_reservation` across all keys). Every gate and script checks every outstanding `RESERVED`/`RUNNING` hold, not only the named key (`#344`).
5. **Explicit closure bar for `#337`:** `#337` closes only with a native CPU run on the `#333` single-hold fixture producing durable `COMPLETED` receipts, plus one ADVERSARY pass on that evidence, plus Danny's explicit yes. CI alone never counts.
