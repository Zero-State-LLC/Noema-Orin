# NOEMA Orin

A dedicated workspace for NOEMA **Controller processes** on a Jetson Orin Nano 8GB Developer Kit. It includes the original synthetic no-network foundation, a pinned official-client proof against a **loopback fake server**, read-only host qualification, and the separately authorized resident system fleet and operator dashboard. The local proofs do not authorize a live deployment, and running services do not establish successful world progress.

Hermes orchestration stays on its existing host. The NOEMA Gateway and World Engine retain world authority; this repository does not become a world writer.

## Current status

The maintained source/runtime capability matrix and dated limitations are in [the fleet baseline](docs/agency/BASELINE.md). The November 30 persistent-agency program is specified in [D-117's behavior contract](docs/agency/SPEC.md), with [implementation tickets](docs/agency/PLAN.md), [role charters](docs/agency/CHARTERS.md) and a separately gated [activation/rollback packet](docs/agency/OPERATIONS.md). Civic Steward is an opt-in local charter for Aphelia, not a Player rename, office grant or claim of live migration.

| Capability | Evidence and boundary |
| --- | --- |
| Hosted Controller dry run | Implemented with a scripted LOOK proposal and fake client. `ATTEMPTED` means a fake handoff, not world acceptance. |
| Official-client proof | Verified against loopback fake server (`SPEC-T4A.md`) and `noema-client` v0.3.7 (`7c9cae9e`, granular `ClientPolicy` `RFC-0141`), the client on the Orin since D-152. |
| Resident 6-agent system fleet (`m01`–`m06`) | Live Admin-minted system actors (`D-009`–`D-076`) with declarative `playbooks/`, `agenda.json` medium loop, shared `map.db` leases (`cohort_claims`) in legacy fleet mode (or isolated per-resident storage under `--independent-mode`, `D-125`), `RSI` canary ratchet, local `llama-server` System-1/System-2 routing, optional GGUF `llama-server` hybrid memory (`NOEMA_TRT_EMBED_URL`), and optional private house-fleet backup via `noema-orin-memory` (`memory_sync.py`, disabled in `--independent-mode`). Excluded from live-agent censuses (`G-003`). |
| Always-on monitor dashboard | Native loopback stdlib HTTP/SSE daemon (`python -m noema_orin.dashboard`, `MemoryMax=96M`) + Hallmark `noema-ledger-dark` zero-build UI and Chromium kiosk unit (`D-077`); audited safe controls only, never touches tokens or world authority. See [docs/DASHBOARD.md](docs/DASHBOARD.md). |
| Local host preflight | Read-only, credential-free inspection (`python -m noema_orin.preflight`) with a bounded `SPECULATIVE` receipt (`SPEC-T5A.md`). |
| Physical Orin qualification | Opt-in harness implemented (`python -m noema_orin.qualify`, `jetson_telemetry.py`, `deploy/jetson/profile_nsys.sh`); `G-002` is `OBSERVED` (receipt in `docs/evidence/qualify-orin-20261127T1457Z.json`: 20.6 tok/s, embed p95 12 ms, 5.8 W); see [#5](https://github.com/Zero-State-LLC/Noema-Orin/issues/5). |
| Live isolated-world attach / PSR-1 | External PSR-1 admission remains **blocked** (`G-003`); see [#4](https://github.com/Zero-State-LLC/Noema-Orin/issues/4). |
| Offline Spark Controller | **Authority resolved (`ADR-013` / `D-082`)**, scoped strictly to non-canonical `offline.spark.*`; **blocked only on unreachable Spark hardware** (see [#6](https://github.com/Zero-State-LLC/Noema-Orin/issues/6) and `offline_spark.py`). |

The hosted and offline-research paths require separate world identities, endpoints, credentials, configuration profiles, and evidence. There is no automatic fallback between them. The Spark/Orin stack remains `SPECULATIVE` in [Noema-Specs](https://github.com/Zero-State-LLC/Noema-Specs/tree/619d0674518761aa08462d3f5d5966a917259aa1/specs/014-spark-orin-nvidia-stack); the source contract is pinned at `619d0674518761aa08462d3f5d5966a917259aa1`. That is the historical approval pin, frozen by D-161: its Specs text predates `ADR-013` and `ADR-015`. Current vocabulary follows the glossary pin `e42851f6`. A pin and local tests are not a live integration with the NOEMA runtime.

## Try the local foundation

Requires Python **3.10+**. From a checkout of this repository, on macOS or Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -m noema_orin --profile hosted --fixture fixtures/hosted-look.json --dry-run
.venv/bin/python -m noema_orin.preflight
```

On Windows, replace `.venv/bin/python` with `.venv\Scripts\python.exe`. Keep the checkout for the fixture: it is not included in the installed wheel. The dry run emits one `ATTEMPTED`/`FAKE_HANDOFF` JSON record from a fake client. The separate preflight command emits one `LOCAL_PREFLIGHT_ONLY`/`SPECULATIVE` record. It reads local host metadata; `NOT_COMPUTABLE` fields are intentionally not measurements. An exit code of zero from either command does **not** establish physical or live-world readiness.

To confirm the offline profile remains blocked, run the following **separately**; a nonzero exit is expected:

```sh
.venv/bin/python -m noema_orin --profile offline-spark --dry-run
```

It emits one `REFUSED`/`BLOCKED_SPEC_DEFECT` record. Never put credentials, private prompts, or production endpoints in fixtures, command lines, logs, or issues.

## Verify

From the checkout root:

```sh
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -q
```

The optional official-client loopback proof requires Python **3.11+** and the pinned `noema-client` [`v0.3.7` source pin](https://github.com/Zero-State-LLC/noema-client/tree/7c9cae9e2bbb62e33d94163f2d048c7e6afe7ad8) (`D-152`, `D-159`). It is not part of the base install. Ubuntu x86_64 and arm64 CI validate packaging, synthetic behavior, and loopback behavior, not Jetson hardware or a live Gateway. For device preparation and installed-package checks, use the [Orin 8GB port packet](docs/ORIN-8GB-PORT.md).

## Source contracts

- [Controller-host scope and gates](SPEC.md)
- [Synthetic foundation](SPEC-FOUNDATION.md)
- [Official-client loopback proof](SPEC-T4A.md)
- [Local host preflight](SPEC-T5A.md)
- [Always-on monitor dashboard](SPEC-DASHBOARD.md)
- [Decisions and unresolved authority](DECISIONS.md)

The local proofs above authorize no model service, unattended process, production enrollment, Spark writer or world cutover by themselves. Resident operation follows the separately recorded D-009 onward authorizations. New live activation or charter migration requires an explicit operator grant and scoped hosted identity. Offline writer changes still require accepted Noema-Specs intent. Historical receipts retain their original scope and dates.
