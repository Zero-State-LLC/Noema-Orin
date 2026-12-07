# Staged Living-Civilization Rollout Readiness (`#310` / Slice S27)

- **Document status:** Non-normative operational readiness reconciliation (Slice S27 / `#310`).
- **Date:** 2026-12-06
- **Baseline commit (`Noema-Orin` `origin/main`):** `afa8486`
- **Authority & boundaries:** This document reconciles merged and open work against [`docs/agency/rollout/SPEC.md`](SPEC.md) and `D-120`–`D-126` in [`DECISIONS.md`](../../../DECISIONS.md). It does **not** authorize production deployment, package installation, charter migration, resident activation, fleet widening, or any change to runtime or normative code. The live CLI gate `--agency-phase2` remains fail-closed (`exit 4`).

---

## 1. Prerequisite Reconciliation (`#310`)

### 1.1 Merged `Noema-Orin` Pull Requests (`#374`–`#384`)

All commits below are `OBSERVED` on `Noema-Orin` `origin/main` through `afa8486`:

| PR | Commit | Scope | Rollout Prerequisite Impact (`#310`) |
| --- | --- | --- | --- |
| `#374` | `67f5f9f` | `fix: avoid a refused route and qualify the client handoff` | Eliminates repeated refused-route loops and qualifies the client handoff boundary. |
| `#376` | `0e3e24e` | `fix: preserve navigation when planner-only offers exhaust the menu` | Keeps resident navigation live when planner-only menu offers are exhausted. |
| `#377` | `2fc8f31` | `fix: honor unavailable MOVE offers before route planning` | Respects explicit unavailable `MOVE` offers before entering route planning. |
| `#378` | `37b3d82` | `Yield WAIT after free inspections with all routes closed` | Prevents busy-spin loops when all routes are closed after free inspections. |
| `#379` | `7c35614` | `test: preserve owner-death failures and qualify on guarded hosted runners` | Preserves fail-closed owner-death assertions and qualifies cleanup on guarded hosted runners. |
| `#381` | `6d4dfac` | `chore: support noema-client 0.3.4/0.3.5 and pin CI to v0.3.5` | Unifies Orin CI and runtime compatibility on published `noema-client==0.3.5` (closing the `0.3.2`–`0.3.5` client-pin gap). |
| `#382` | `b137ce3` | `feat(dashboard): zero-scroll 4K kiosk UI, plain-English telemetry, auto-rotate & 30fps EKG heartbeats` | Updates the aggregate local kiosk dashboard without altering canonical world authority or leaking private state. |
| `#383` | `8b00cad` | `fix(playbooks): unblock non-custodian useful_outcomes traps (#355)` (Slice S24) | Fixes non-custodian (`m01`, `m02`, `m04`, `m05`, `m06`) playbook traps so settled canonical `useful_outcomes` are not artificially suppressed. |
| `#384` | `afa8486` | `feat(telemetry): add fail-closed offline PSI kernel qualification probe & CLI (#336)` (Slice S32) | Adds read-only, fail-closed `qualify_psi_kernel()` probe and CLI (`python3 -m noema_orin.jetson_telemetry`) for offline `#336` kernel qualification. |

### 1.2 Cross-Repository & Open Candidate Work

| Repo / Item | Ref / Commit | Status | Rollout Impact |
| --- | --- | --- | --- |
| `Noema` PR `#1149` | `ab02d53d` | **MERGED (source)** | Propagates `CommandResult.settled` for `RECONSTRUCT*` and `ORG_OFFICE_ACT`, required for accurate canonical `useful_outcomes` accounting in live play. Production Cloudflare Worker deployment remains **Owner-Gated / `NOT_COMPUTABLE`** (see §3). |
| `Noema-Orin` PR `#385` | Slice S30 / `#337` | **OPEN (not merged)** | Non-resident `llama.cpp` scheduler-owned terminal-receipt harness (`CLEAN_EXIT`, `NONZERO_EXIT`, `TIMEOUT`, `SIGTERM`, `OOM_KILL`, `SIGKILL_UNATTRIBUTED`, `SIGNAL_EXIT`, cgroup v2 `memory.events` corroboration, `D-124` hold preservation). Not yet merged into `origin/main` (`afa8486`) and not yet qualified on physical Orin hardware. |

---

## 2. Read-Only Physical Orin Baseline (`S22` / `S23` / `S25`)

The following baseline measurements were collected in read-only mode on the physical Jetson Orin Nano without modifying services, charters, or live world state:

| Signal | Value | Epistemic Label | Notes |
| --- | --- | --- | --- |
| World sequence | `world_seq=129725` | `OBSERVED` | Read-only baseline world observation snapshot. |
| Installed SDK | `noema-client==0.3.5` | `OBSERVED` | Matches `Noema-Orin` CI pin from PR `#381` (`6d4dfac`). |
| Free unified RAM | `1796 MiB` | `OBSERVED` | Point-in-time host telemetry; does not establish peak multi-resident or TensorRT Edge-LLM headroom. |
| Thermals (CPU / GPU) | `51.2°C` CPU / `50.3°C` GPU | `OBSERVED` | Point-in-time host telemetry under baseline load. |
| `#194` shadow model (`m02` `SUPPLY` rejections) | `0.706` precision / `0.571` recall | `INFERRED` | **Stage 2 gated** (per `D-125` / `#194`). Derived from offline shadow scoring on `m02` `SUPPLY` rejections; not causal proof of live improvement and not an activation signal. |

Telemetry above is host/shadow telemetry only, not canonical world evidence (`AGENTS.md`).

---

## 3. Remaining Owner-Gated & `NOT_COMPUTABLE` Items

Parent issue `#310` remains **OPEN**. Live Phase II effectiveness and on-device `#336`/`#337` qualification remain **`NOT_COMPUTABLE`** until each of the following owner-gated steps is explicitly approved and executed:

1. **Production Cloudflare Worker deployment of `Noema#1149` (`ab02d53d`):**
   - Source is merged in `Noema`, but live production Worker deployment is owner-gated. Until deployed and verified against the live Gateway, live `CommandResult.settled` propagation for `RECONSTRUCT*` and `ORG_OFFICE_ACT` is **`NOT_COMPUTABLE`**.
2. **Physical Jetson Orin `S21` sync & single-canary activation approval:**
   - Syncing the physical Orin checkout/environment (`S21`) and approving one bounded single-resident canary window (recommended resident: `m03` Rivet-Custodian per [`docs/agency/rollout/SPEC.md`](SPEC.md), subject to reviewed charter, migration preview, and human stop owner).
   - At least **`>= 3` eligible closed sessions** must complete and be reviewed before any fleet-widening decision.
3. **Separately reviewed bounded activation entrypoint:**
   - The default `--agency-phase2` CLI flag **must remain fail-closed (`exit 4`)**. Any live canary activation requires a separately reviewed, explicitly bounded activation entrypoint that preserves existing role permissions, identity, pending receipts, and fail-closed refusal on missing/invalid preflight.
4. **On-device `#336` / `#337` non-resident qualification (`S31`, `S33`) & 24-hour fleet soak:**
   - Executing the `#336` PSI kernel probe (`S31`) and `#337` non-resident `llama.cpp` terminal-receipt harness (`S33`) directly on the physical Jetson Orin Nano remains **`NOT_COMPUTABLE`** until owner-approved on-device runs produce `OBSERVED` receipts (see [`QUALIFICATION-PLAN-330.md`](QUALIFICATION-PLAN-330.md)).
   - The proposed 24-hour fleet soak is later operational evidence, not causal proof of improvement, and remains **`NOT_COMPUTABLE`**.

---

## 4. Guardrails Preserved

- **No bypass of `--agency-phase2` `exit 4`:** Existing live CLI refusal remains intact and tested.
- **No runtime or normative mutations:** This slice adds non-normative documentation only.
- **No authority shift:** Hosted Gateway, Durable Objects, and Postgres remain sole canonical world authority; Orin remains a non-privileged Controller host.
- **Reversibility boundary:** Local artifact/charter rollback restores Controller software and configuration cleanly, but cannot undo already-settled canonical world actions.
