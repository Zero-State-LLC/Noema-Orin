# Physical Hardware Qualification Receipt — 2026-12-06 (Slice S28)

- **ADR-015 Evidence Class:** `PHYSICAL_HARDWARE_QUALIFICATION`
- **Captured:** `2026-12-07T00:42Z–01:06Z` (2026-12-06 PST)
- **Host:** Physical Jetson Orin (`aarch64`, stock JetPack L4T kernel, 7,481 MiB RAM + 16,383 MiB swap)
- **Installed Software (`[OBSERVED]`):**
  - `Zero-State-LLC/Noema-Orin`: `9e9a811` (includes `#381`–`#387`: `0.3.5` pin, 4K kiosk dashboard, S24 `#355` playbook fixes, S32 `#336` PSI probe, S30 `#337` non-resident `llama_terminal_receipt` harness, S27/S29 docs, S34 dashboard health strip)
  - `noema-client`: `0.3.5` (installed in `~/noema-players/.venv`)
  - Live Production Worker (`https://noema.guru/version`): `20db0417-03ed-4b94-81fe-d73a8203a06d` (deployed `2026-12-07T01:00:52.25346Z` from `Zero-State-LLC/Noema` `d32a7a83`, including `#1149` `CommandResult.settled` fix)
- **Safety Boundaries Preserved (`[OBSERVED]`):**
  - `--agency-phase2` remained strictly disabled (fail-closed `exit 4` untouched).
  - Zero private memory contents, tokens, or host credentials included in this receipt or exported to public `/watch`.

---

## 1. Fleet & Kiosk Health After `S21` Sync (`[OBSERVED]`)

- **Systemd user services:** **10/10 `active (running)`** (`noema-dashboard.service`, `noema-embed-server.service`, `noema-llama-server.service`, `noema-maint-patrol.service`, `noema-player@m01`–`m06`).
- **Rollout sequence:**
  1. Installed `Noema-Orin` `9e9a811` into `~/noema-players/.venv` (`pip install --no-deps --force-reinstall`).
  2. Restarted `noema-dashboard.service` + `kiosk.py` (`WebKitWebProcess` RSS: **207.3 MiB** ≤ 260 MiB target; CPU: **21.6%**; available RAM: **1,854 MiB**).
  3. Canary-restarted `noema-player@m02.service` against live Worker `20db0417`; confirmed clean session startup, zero rejections/errors, and exit from the pre-`#383` `fallback -> INSPECT entity.salvage-cache` loop.
  4. Rolled remaining 5 standard residents (`m01`, `m03`–`m06`) cleanly.
- **Post-rollout thermal, power & memory telemetry (`collect_jetson_telemetry(include_psi=True)`):**
  - Available RAM: **2,071 MiB** (`mem_avail_mib: 2067`, ≥ 1,536 MiB floor)
  - CPU temperature: **52.7 °C** (51.3 °C pre-rollout)
  - GPU temperature: **51.1 °C** (50.8 °C pre-rollout)
  - Board power (`VDD_IN`): **8.76 W** (`8755 mW`; `6417 mW` steady-state pre-rollout)
  - `llama_tps` / `kv_cache_ratio`: `NOT_COMPUTABLE` (not scraped by passive thermal probe)

---

## 2. S33 (`#336`) — On-Device PSI Kernel Qualification (`[OBSERVED]` / `NOT_COMPUTABLE`)

Executed read-only `qualify_psi_kernel()` on physical Jetson Orin:

- **`config_psi`:** `"n"` (`config_reason: "ok"` — real `/proc/config.gz` parsed cleanly)
- **`procfs_status`:** `"NOT_COMPUTABLE"` (`resources.{cpu,memory,io}.reason: "missing"`)
- **`psi_kernel_qualified`:** `false`
- **`claim_label`:** `"NOT_COMPUTABLE"`

**Honest conclusion:** The stock JetPack L4T kernel currently running on `orin` is compiled with `CONFIG_PSI=n`. Per `QUALIFICATION-PLAN-330.md`, live PSI admission remains `NOT_COMPUTABLE` until a PSI-enabled BSP kernel (`CONFIG_PSI=y`) is qualified on authorized hardware.

---

## 3. S31 (`#337`) — Non-Resident Terminal-Receipt Qualification (`[OBSERVED]`)

Executed low-RAM (<100 MiB, zero resident disruption) non-resident checks via `python -m noema_orin.llama_terminal_receipt` in slot `cand-qual-s31` (isolated from `m01`–`m06`):

| Check | Command | `terminal_state` | `evidence_grade` | `returncode` | `wall_time_ms` | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Clean binary exit | `llama-server --version` (`1.1.0-dev`, `69812f6`, `aarch64`) | `CLEAN_EXIT` | `OBSERVED` | `0` | `286.18` | `oom_evidence.attribution: NOT_APPLICABLE`; written `0o600` to `~/noema-players/shared/terminal_receipt.json` |
| Timeout escalation | `/usr/bin/python3 -c "import time; time.sleep(10)"` (`--timeout 0.4 --grace 0.2`) | `TIMEOUT` | `OBSERVED` | `-15` | `402.67` | `termination_cause: scheduler_timeout_sigterm`, `escalation_sent_sigterm: true` |
| External `SIGTERM` | `/usr/bin/python3 -c "import os, signal; os.kill(os.getpid(), signal.SIGTERM)"` | `SIGTERM` | `OBSERVED` | `-15` | `34.71` | `termination_cause: external_sigterm` |
| Uncorroborated `SIGKILL` | `/usr/bin/python3 -c "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"` | `SIGKILL_UNATTRIBUTED` | `NOT_COMPUTABLE` | `-9` | `30.03` | `termination_cause: sigkill_oom_not_computable`, `probe_error: cgroup_path_unconfigured` (fail-closed) |
| Resident path guard | Venv path containing `noema-players` | Refused pre-spawn | `OBSERVED` | — | — | Raised `IsolationViolationError: resident_service_reference_forbidden:python` |

**Dashboard S34 live `/api/snapshot` verification (`[OBSERVED]`):**
- `qualification_health.psi`: `status: "NOT_COMPUTABLE"`, `reason_code: "procfs_missing"`, `psi_kernel_qualified: false`
- `qualification_health.terminal_receipt`: `evidence_grade: "OBSERVED"`, `terminal_state: "CLEAN_EXIT"`, `candidate_slot: "cand-qual-s31"`, `oom_attribution: "NOT_APPLICABLE"`, `reason_code: "ok"`

---

## 4. Open Observation Windows & Deferred Items

- **`#355` 24-hour multi-role `useful_outcomes` soak:** Both halves of the fix (`Noema#1149` in live Worker `20db0417` + `Noema-Orin#383` on `orin`) are now live across `m01`–`m06`; 24-hour closed-session outcome totals remain pending natural accumulation (`NOT_COMPUTABLE` at T+5 min).
- **`#194` shadow consequence model:** Remains read-only `INFERRED` (`0.706` precision / `0.571` recall on `m02` `SUPPLY` rejections); Stage 2 ranking/veto remains gated.
- **`#310` Phase 2 activation:** Remains owner-gated behind a separately reviewed bounded activation entrypoint and single-canary approval (`--agency-phase2` still fails closed with `exit 4`).
