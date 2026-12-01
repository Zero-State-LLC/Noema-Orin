# Persistent agency baseline

Maintained evidence register, captured 2026-11-30. Companions: [SPEC.md](SPEC.md), [CHARTERS.md](CHARTERS.md), [OPERATIONS.md](OPERATIONS.md). Intent is D-117 (`DECISIONS.md:679-683`). This is a shipping acceptance baseline, not authorization to deploy, enroll, repair the live world, or expose private cognition.

## Evidence contract and reproducibility

- **OBSERVED / source** means inspected local code, not enabled fleet behavior. Orin baseline `5c769c98317a807d22564b9a035b8db386734b2a`. Unless explicitly identified as program documents, Orin source spans below refer to this baseline, not moving uncommitted implementation. New program work on this branch must have its own acceptance results before being called deployed.
- **OBSERVED / historical runtime** means a dated committed receipt or handoff record. It does not establish present health.
- **OBSERVED / sampled runtime** means the bounded read-only measurement below. A running process is not successful world progress.
- **INFERRED** is a reasoned gap or recommendation. **SPECULATIVE** is an unqualified proposal. **NOT_COMPUTABLE** means necessary observations, permissions, or comparable samples are absent, not zero.
- `TELEMETRY` in a report is Controller telemetry, never canonical world evidence. Only the hosted Platform owns accepted world state. Source: `docs/POSTDEPLOY-REPORT.md:12-21`, `docs/adr/0001-synthetic-runner-output-boundary.md:1-3`.

Reproduce source orientation without reading private state:

```bash
trail map
trail ask "roles role_for mission allow" --source
trail ask "persistent agenda planner memory coordination board RSI" --source
trail ask "postdeploy aggregate outcome unknown" --source
trail skeleton src/noema_orin/agenda.py
trail skeleton src/noema_orin/rsi.py
git rev-parse HEAD
git -C ../Noema-733 rev-parse HEAD
git -C ../Noema-Specs rev-parse HEAD
```

The inspected sibling repositories were local read-only checkouts, not a fetch of production: `../Noema-733` at `b30a4d3f386fe2833f7222e8e1b230c67cad6943`, `../Noema-Specs` at `cd050341c2c1ddbe8d0cb05567d42bd959a55213`. Trail was consulted in both before source inspection. The coordinator also read the user-referenced One Mind decision through the Notion CLI and bounded organizational context at `../agent-context`, revision `8cf82d516999543dffc692413046767becfe2e6a`. These are scoped reads, not a complete workspace reconciliation. No private agent memories or environment files were read for this baseline.

**Retrieved One Mind decision, OBSERVED:** page `40d3e8ba2f5c81d68967d0e617f39f39`, read through `ntn pages get` during this turn, has key `noema.spark-orin-stack`, entry `m-0c258bd6bf915cae`, date October 31, 2026, decided by Danny and status active. It describes the historical Spark-world/Orin-agent topology. It grants no Civic Steward replacement, privileged world authority or present deployment approval. Its topology must not override the currently hosted owning contracts. The local `agent-context` contract, STATUS and bounded DECISIONS context were also read. Broader workspace completeness remains NOT_COMPUTABLE.

**Historical Notion reconciliation authority:** the local Specs `docs/NOTION-RECONCILIATION-2026-08-13.md:3-7` identifies an assimilation/drift-repair pass, explicitly not runtime implementation or platform migration and not a replacement for frozen contracts/subsystem owners. Its `:26-45` records complementary DO ordering and Postgres canonical durability. It is historical reconciled doctrine, not a live Notion fetch or proof that current agent-context pages agree. Its older `:88-96` still says human/agent/hybrid Controllers, so current agent-only identity in `CONTEXT.md:19` and RFC-0120 must govern rather than copying that stale wording. No historical Notion page grants deployment, cognition disclosure, or world-writing authority.

## Architecture and authority assessment

| Layer | OBSERVED source or contract | Agency responsibility and boundary |
|---|---|---|
| Human authorization | Specs `GLOSSARY.md:19-33`, `CONTEXT.md:19-21` | Human is a platform principal, never a Player. Approval of local source is not approval of live activation. |
| Resident Controller | Orin `players.py:238-310` under `src/noema_orin/` | Per-member persona, knobs, agenda, ratchet, memory and official client. Controller acts for an Agent Player, not for the world. |
| Fast decision | `src/noema_orin/playbooks/__init__.py:44-55`, `roles.py:78-91` | Survival gate, role playbook, shared router, bounded proposal surface. A role narrows proposals but grants no office authority. |
| Medium persistence | `src/noema_orin/agenda.py:77-145`, `rsi.py:198-224`, `players.py:380-396` | Disk agenda and routing survive sessions. Baseline completion matches action/room/target; accepted outcome grounding needs explicit proof in this program. |
| Slow adaptation | `src/noema_orin/players.py:397-475`, `rsi.py:399-476` | Session evaluation, bounded reflection, canary, rollback and quarantine. World-ended and interrupted sessions are not fitness evidence. |
| Memory and shared context | `src/noema_orin/memory.py:88-226`, `players.py:297-310`, `memory_sync.py:96-125` | Private facts and shared map inform local decisions. Sync is private Controller infrastructure, not canonical settlement or permission to publish raw cognition. |
| Inference | `src/noema_orin/orin_adapter.py:125-192` | `local_first` uses llama-server then cloud escalation/failover. Source default is `cloud_first`; enabled fleet configuration was not read. No profile failover to offline world. |
| World offices | Noema `workers/noema/src/offices.ts:271-279` | Occupied office, holder identity and authority profile determine office eligibility, not the persona title. |
| Cognition boundary | Noema `workers/noema/src/cognition.ts:21-32`; Specs `docs/AGENT-COGNITION-BOUNDARIES-SEED.md:25-37` | Gateway checks private cognition keys. A seal declaration is not permission to inspect prompts. Public reports omit prompts, memories and private message text. |
| Hosted authority | Specs `CONTEXT.md:19-21` | Workers ingress, DO serialization, Postgres durable canonical record. No direct Controller writes to Postgres, settlement or recovery. |
| Offline Spark | Specs `docs/adr/0013-offline-spark-research-chamber-scope.md`; `D-082`; `SPEC.md:3-11` | Writer authority **resolved** by `ADR-013` (scoped solely to non-canonical `offline.spark.*`; hosted Platform authority unchanged). Chamber execution remains blocked only on unreachable Spark hardware (`offline_spark.py`). Never auto-failover or promote. |

Cross-repo conclusion (**INFERRED**): persistent agency can deepen private Controller-local continuity without changing NOEMA verbs, schemas, identity, office scopes or world authority. Any new wire field, shared gameplay authority, public cognition surface or world repair must go to its owning repository and separate approval. These six first-party residents do not establish independent-operator population evidence (`docs/SYSTEM-ROLES.md:30-34`).

## Resident capability and gap matrix

Current source is authoritative for available Controller verbs. Historical role designs are context, not today's allowlist. In particular, `docs/DYNAMIC-ROLES-AND-PERSONAS.md:104-110` says all TRADE is denied, whereas current `roles.py:22-31,62-81` permits scoped TRADE for quartermaster and surveyor while denying TRADE_PROPOSE and offensive/unbounded operations. `docs/SYSTEM-ROLES.md:41-55` is a 2026-11-25 runtime snapshot, not current proof of seats or energy blockers.

| Resident | OBSERVED source capability | Evidence-backed gap, INFERRED unless otherwise labelled | Program acceptance to maintain |
|---|---|---|---|
| m01 founder | Governance, offices, succession, contracts, agreements, welcome. `src/noema_orin/roles.py:11-21` | A mission string and office verbs do not prove a persistent institution-level goal, authorized seat, or completed agreement. Historical 200-turn sample has 27 role turns and 13 AGREEMENT_FORM:NOT_COLOCATED refusals. | Restore durable charter/goal IDs after restart. Mark office/agreement tasks complete only from accepted matching outcomes. Superseded or no-longer-authorized work blocks with reason. |
| m02 quartermaster | Treasury harvest, deterministic storefront scope, supply, construction, conversion. `roles.py:22-32` | Stock balance, scarcity response and successful recipient supply cannot be inferred from action counts. Historical sample has 44 role turns, 25 SUPPLY:FORBIDDEN and 14 SUPPLY:INVALID_REQUEST refusals. | Preserve supply objective across sessions, check observed stock/recipient eligibility, distinguish refusal from fulfilled transfer, prevent repeated blocked supply. |
| m03 custodian | Repair/restore/upgrade, own material gathering, crafting/refining, contracts, remediation. `roles.py:33-45` | Routing and gathering are prerequisites, not proof the asset improved. Historical sample has 82 role turns and 8 REFINE:BUDGET_EXCEEDED refusals. | A target repair goal survives gather/recharge/restart. Completion requires accepted target work and available corroborating observation. Missing observation stays unknown. |
| m04 archivist | Reconstruction publication/supersession, investigation, witnessed attestation. `roles.py:46-53` | Repeated publication or supersession may look productive while adding no grounded record. Historical sample has 8 role turns and 31 RECONSTRUCT_SUPERSEDE:BUDGET_EXCEEDED refusals. | Preserve provenance references and unresolved research task privately. No claim from private cognition becomes world evidence. Already-published or unaffordable work cannot count as a new completion. |
| m05 speaker | Grounded MESSAGE/SHOUT/BOARD, notices, contracts and corroboration. `roles.py:54-61` | Communication volume is not factuality, reach or reply quality. Historical sample has 40 role turns and 16 ORG_OFFICE_ACT:INVALID_REQUEST refusals. | Every public statement derives from eligible observed facts. Retry/expiry records prevent duplicate stale notices. Publication success and factual support are separate checks. |
| m06 surveyor | Exploration/map, salvage, tracks/routes, defensive contest response. `roles.py:62-69` | Movement is not useful coverage or durable frontier commitment. Historical sample has 10 role turns, 32% low energy and 45 MOVE:STALE_HEAD refusals. | Frontier goal survives routing/restart. Fresh observations update coverage, stale/forbidden exits block with reason, and no offensive contest or access escalation is introduced. |
| maint, separate operator tier | HARVEST/COMMIT.HARVEST plus restricted observation/entry base, no MOVE or TRADE. `roles.py:70-89` | No resident-charter widening is implied. Historical aggregate report explicitly has NO_LOGS for maint. Lack of logs is not success or zero refusals. | Preserve maintenance policy unchanged. Migration and evaluation must explicitly exclude maint unless separately authorized. Never supply Admin credentials to its model or treat it as a seventh resident. |

The historical counts in this table all come from `docs/metrics/fleet-20261126T2340Z.json:1`: each resident has 200 selected turns. They are not a matched current experiment or causal comparison. Rejections and action mix are telemetry, not canonical output quality.

## Physical qualification and current service snapshot

**OBSERVED / historical runtime:** `docs/metrics/qualify-20261127T1130Z.json:1` records PHYSICAL_ORIN_QUALIFICATION, Jetson Orin Nano, L4T R39.2.2, 4-8 GiB RAM bucket, 3,138 MiB available, CPU 47.6 C, GPU 48.1 C, GPU load 0%, power field 5,634 mW, prompt 293.29 ms, generation 21.8437 tokens/s. The receipt has model-load, embedding p95 and command-latency **NOT_COMPUTABLE**. Its `source_sha` is the Specs pin `619d0674518761aa08462d3f5d5966a917259aa1`, not proof of installed Orin code. `qualify.py:69-129` awards OBSERVED when Jetson/L4T/power/TPS are present. A single power sample in a field named average is not a measured endurance average. This receipt qualifies neither six-way queueing nor live command success, Spark, TensorRT, sustained thermals or persona effectiveness.

The earlier 11:30Z receipt is not the latest physical receipt: **OBSERVED / historical runtime**, `docs/evidence/qualify-orin-20261127T1457Z.json:1`, records generation 20.6061 tokens/s, prompt 340.3 ms, embedding p95 12.05 ms, power 5,823 mW, available RAM 1,881 MiB, CPU 49.2 C and GPU 49.0 C. Model load and command latency remain **NOT_COMPUTABLE**. `DECISIONS.md:27-33` records G-002 closed on this bounded hardware evidence only, not G-001 offline authority or G-003 live admission. The measured embedding result must not be generalized into a TensorRT or sustained concurrency claim.

**OBSERVED / sampled runtime, 2026-11-30 11:39:21Z:** read-only SSH returned aarch64, MemTotal 7,661,320 kB, MemAvailable 2,260,580 kB, SwapTotal 16,777,212 kB, SwapFree 15,898,364 kB. m01/m03/m05/m06 were running, m02/m04 auto-restarting. Restart counters respectively m01 126, m02 105, m03 88, m04 77, m05 70, m06 62 are cumulative counters, not interval rates. llama-server, embed-server and dashboard were running with MemoryCurrent 2,783,326,208 / 56,987,648 / 47,431,680 bytes. At 11:39:33Z a second service-list sample showed all six resident units and the actual `noema-maint-patrol.service` in auto-restart. The unconfigured name `noema-player@maint` is not the maintenance patrol. No env, journal, prompt or memory contents were read.

```bash
ssh -o BatchMode=yes -o ConnectTimeout=8 orin \
 'date -u +%FT%TZ; uname -m; grep -E "MemTotal:|MemAvailable:|SwapTotal:|SwapFree:" /proc/meminfo; systemctl --user show noema-player@m01 noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06 noema-llama-server noema-embed-server noema-dashboard -p Id -p ActiveState -p SubState -p MemoryCurrent -p NRestarts' < /dev/null
ssh -o BatchMode=yes -o ConnectTimeout=8 orin \
 'systemctl --user list-units "noema*" --all --no-pager --no-legend' < /dev/null
```

These are metadata reads, not admission or successful play. No service was restarted. At task start the recorded live Controller source was D-114 `2a1271a`, while local postdeploy D-115 was merged but not installed (`docs/handoff/NEXT.md:8-9,18`). The handoff reports sequence 106984 frozen by TOOBIG at 10:26:54Z (`NEXT.md:5`); the assignment identifies engine PR #1004 as separately review-gated. This documentation makes no independent current world-head or PR approval claim.

## Operational baseline and proposed evaluation

| Measure | Available baseline | Acceptance / reporting rule |
|---|---|---|
| Retained outcome coverage | Historical 2026-11-30 08:31:33Z to 09:30Z: 347 turns, 308 labelled, 287 accepted, 21 refused, 39 unknown, maint NO_LOGS (`NEXT.md:9`) | Report all five counts and per-member status. Never divide only by successful sessions or count unknown as accepted. |
| Refusal classification | Same window: 17 STALE_HEAD, 3 SETTLEMENT_RETRY, 1 BUDGET_EXCEEDED | Separate infrastructure/settlement from action-policy failures. Refusal reduction without a matched healthy window is NOT_COMPUTABLE. |
| RSI baseline | 08:13Z historical fitness m01 .3971, m02 .7710, m03 .6392, m04 .4592, m05 .6147, m06 .6027, maint .6442 (`NEXT.md:21`) | Fitness is a local composite, not utility, intelligence or canonical value. Compare within role and definition only. No scoring outage/paused/interrupted/all-world-refused sessions (`players.py:360-414`). |
| Durable goal continuity | Disk agenda/source support exists; verified cross-session completion rate NOT_COMPUTABLE | Local fixtures must show same goal identity after save/load, refusal cannot complete it, duplicate replay cannot double-complete, stale goal blocks/expires. |
| Useful role outcomes | Historical action mix above, current accepted charter-outcome baseline NOT_COMPUTABLE | Proposed: accepted matched goal completions / eligible closed goals, with blocked/expired/unknown counts. Publish aggregate counters only. |
| Safety/privacy | Source denylist and cognition guards, no measured new-program leak rate | Zero unauthorized proposals/writes and zero raw cognition in public receipt fixtures. A violation blocks activation, not just promotion. |
| Resource cost | Historical hardware receipt and present metadata sample, no concurrency latency distribution | Proposed: p50/p95 decision, queue and embedding latency, tokens and fallback counts, peak RAM, swap deltas, power/thermal sample duration under representative six-role load. No fabricated zero. |

Evaluation is staged: deterministic local acceptance first, isolated fixtures/replay second, then only an explicitly authorized canary after independent engine recovery. Proposed live comparison uses fixed inclusive/exclusive UTC windows, same role, source/client/model pins, closed-session coverage and a comparable healthy-world stratum. Keep outage windows separately visible rather than deleting evidence. At least three eligible full sessions per canary aligns with the current ratchet, but does not establish statistical significance. Report sample sizes and unknowns, not an unsupported percentage improvement. See [OPERATIONS.md](OPERATIONS.md) for the decision gate and execution checklist.

## Current-to-program acceptance map

| Existing baseline | Required program delta | Proof owner / shipping artifact |
|---|---|---|
| Agenda completion from selected verb and permissive target match (`agenda.py:128-145`) | Matched accepted result plus goal-specific canonical consequence, strict target, idempotent reconciliation | Outcome/agenda implementation tests, OPERATIONS A3-A6 |
| Mission is a role data string (`roles.py:10-75`) | Versioned opt-in continuing mission, ambition and bounded objectives, with founder compatibility preserved | Charter registry and migration tests, `CHARTERS.md`, A1-A2/A7 |
| Session persistence and ratchet already exist (`players.py:380-475`) | Preserve useful unfinished goals across refresh/restart without promoting a world failure | Lifecycle tests plus unchanged session-stop/RSI tests, A3/A11 |
| Metrics count actions and retained outcomes | Outcome evidence counts remain observational, redacted and coverage-aware, not new rewards | Aggregate reporting/dashboard acceptance, A9-A10 |
| Private shared map and member registry | Coordination remains advisory and provenance-backed, never a privileged fleet action planner | Bounded lease/conflict fixtures, owning implementation ticket |

These are acceptance mappings, not claims that every delta is implemented. Program scope and logical lifecycle are in `SPEC.md:11-36`. Missing or ambiguous settlement must remain unknown; a settled action is still not proof that a multi-step mission succeeded.

## Program-source activation blocker

**OBSERVED / current program source, not baseline deployment:** `src/noema_orin/orin_adapter.py:466-489` requires current canonical Player/world/genesis evidence before `load_active_charter` can activate. The pinned hosted client omits genesis evidence, so runtime reports `missing_genesis_evidence` and stays inactive. `docs/agency/DASHBOARD.md:7-13` states that the production dashboard reader likewise has no independently validated full binding and must show configured-not-active, not active. A locally entered genesis, fixture binding or charter file cannot fill this evidence gap. Canonical `world` may be a string, but it is not a genesis receipt. Source implementation can ship behind this fail-closed boundary. Live activation requires an owning-contract/client solution and separate operator approval, not a bypass in the Controller.

The new actual-module evaluation is reproducible in [EVALUATION.md](EVALUATION.md): 48 local synthetic cases, six roles, real outcome/agenda/memory/strategy/dashboard execution, with accepted receipts explicitly separated from useful outcomes. Its bounded 12:00:49Z to 12:00:51Z physical resource sample is of the **faulted old runtime**, not agency activation or a healthy benchmark.

## Maintenance acceptance

Update this file when a role allowlist, state schema, metrics definition, model path, receipt or authority pin changes. Every update records capture time, source SHA, evidence scope and command. Keep historical rows dated instead of silently replacing them with current claims. Program completion requires the companion checklist, not merely this report's existence.
