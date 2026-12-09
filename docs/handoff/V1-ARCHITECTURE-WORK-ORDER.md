# Work order: Noema-Orin v1 architecture maximization

> **Status:** owner-requested work order, written 2026-12-08 against `origin/main` `5787cfc`. It authorizes nothing by itself: every gate in §8, in `AGENTS.md` and in `DECISIONS.md` still applies, and its third-party performance figures are `INFERRED` until reproduced on this board.

You are the lead engineer for `Zero-State-LLC/Noema-Orin` (local checkout `~/Noema-Orin`). The goal is to get the most out of the Jetson Orin Nano 8GB and its model stack before v1 is finalized. The work covers four areas:

- the agency of the six resident Controllers (m01–m06)
- a single inference scheduler that every model call goes through
- an operator dashboard that reaches the hosted admin pages
- NVIDIA technology that earns its RAM

Then close the `PHYSICAL_HARDWARE_QUALIFICATION` evidence class honestly.

Work the way the owner works: keep going, decide and say why in one line, and stop only at the gates in §8.

## 0. Start here (do not skip)

1. **Do not touch the existing checkout's working tree.** `~/Noema-Orin` was 47 commits behind `origin/main` on 2026-12-08 and has an uncommitted edit to `docs/handoff/NEXT.md`.
   - `git fetch`, then create a fresh worktree from `origin/main` for each slice.
   - Never stash, reset or overwrite the owner's local edit.
2. Read these, in this order:
   - `FACTS.md`, `AGENTS.md` (the `.agents/machine.json` state machine: ORIENT → INTENT → SPEC → PLAN → IMPLEMENT → VERIFY → REVIEW)
   - `DECISIONS.md`: the G-001 to G-004 gates and D-117 to D-126
   - `docs/handoff/NEXT.md`, `docs/agency/BASELINE.md`, `docs/analysis/upgrade-gaps-20261128.md`
   - `docs/agency/rollout/ROLLOUT-READINESS-2026-12-06.md`
   - `docs/evidence/PHYSICAL-HARDWARE-QUALIFICATION-2026-12-06.md`
   - `SPEC-DASHBOARD.md`
3. Get code context from Trail before opening source: `trail map`, then `trail ask "<question>" --source`, `trail skeleton <file>` and `trail callers <symbol>`.
4. Your authority is Noema-Specs **ADR-015 / OD-10** (Accepted 2026-12-03). It permits bounded Orin work on:
   - inference optimization
   - NVIDIA acceleration evaluation
   - #355 useful outcomes, #336 resource monitoring, #337 terminal receipts and #194 the consequence model
   - persistent agency

   **OD-11** keeps the semantic freeze: no new Player verbs, event types or wire fields. Record your intent as a new `D-NNN` before SPEC. If a piece of work falls outside OD-10, it is a gate (§8), not a judgment call.
5. Label every claim `OBSERVED`, `INFERRED`, `SPECULATIVE` or `NOT_COMPUTABLE`.
   - Telemetry is never canonical world evidence.
   - HTTP 200 is never completion. Only a durable `COMPLETED` receipt counts (D-124).

## 1. Invariants (violating any of these fails the work)

- The Orin is a non-privileged Controller host. It has no world writes, no privileged verbs and no Admin JWT on the device (D-010). Gateway, Durable Objects and Postgres keep authority.
- The hosted and offline-spark profiles stay separate, with no failover. `G-001` stays as it is, and `G-003` (PSR-1) stays BLOCKED.
- The six system residents belong only to `PHYSICAL_HARDWARE_QUALIFICATION`. They are never counted as `live` Players or as Tier-3 operators (ADR-015 §2).
- Private cognition stays private (ADR-0002): no prompts, memories or private text in public `/watch`, receipts, issues or logs.
- `--agency-phase2` stays fail-closed (exit 4) except through a separately reviewed, bounded activation entrypoint that the owner approves.
- Tests come first. Every behaviour change starts with an assertion that fails. Never relax a deadline, timeout or assertion to get to green.
- Never print, log or commit a token or key. Read secrets only from the stores that `FACTS.md` names.

## 2. Verified starting state (2026-12-08; re-verify anything you act on)

**Hardware** (`OBSERVED` in the receipts):

- Jetson Orin Nano Super: JetPack 7.2 / L4T R39.2.2, CUDA 13.2, TensorRT 11.4.
- 7,481 MiB RAM plus 16 GiB swap.
- The stock kernel has `CONFIG_PSI=n`, so PSI admission is `NOT_COMPUTABLE`.
- `deploy/jetson/noema-power-profile.service` runs `nvpmodel -m 2` and `jetson_clocks`. Whether that mode is really MAXN_SUPER on this flash has not been verified (§4.1).

**Model stack:**

- One CUDA `llama-server` on :8081 serves Qwen2.5-3B-Instruct Q4_K_M.
  - Settings: `--ctx-size 4096 --parallel 1 -ctk/-ctv q8_0 --cache-ram 1024 --cache-reuse 256` (D-088).
  - Measured: about 20.6 tok/s, TTFT about 160 ms, 6-agent p95 about 1.95 s (`docs/evidence/live-orin-benchmark-20261203.json`).
- A second `llama-server --embedding` on :8082 serves bge-small-en-v1.5 f16 (384-dim, p95 12–22 ms).
- Each server holds its own CUDA context.

**Fleet:**

- `noema-player@m01..m06` plus `noema-maint-patrol`. Each player is capped at `MemoryMax=160M`.
- Dashboard: a stdlib HTTP/SSE server on 127.0.0.1:8787 (`MemoryMax=96M`).
- Kiosk: xinit plus GTK/WebKit2 on the 4K monitor, already without a display manager (WebKitWebProcess about 207 MiB).
- Steady-state MemAvailable is about 1.8–2.1 GiB, against the 1,536 MiB floor used in receipts.

**How decisions are actually made** (`orin_adapter.py`):

- `decide()` tries playbook/planner, then idle_skip, then `_ask`, then `_role_fallback`, then loop-break.
- The model's only per-turn job (`_ask`, about L578–643) is to choose an index from at most 24 menu options, with a "why" of six words.
- Social verbs never get model-written text (D-085).
- On 2026-11-28 the model decided about 9% of fleet turns. Re-measure this before you cite it.

**The slow loop:**

- `reflect()` calls Workers AI (Gemma 4 26B through the private `noema-orin-memory` Worker).
- In `--independent-mode`, `_independent_env` removes `MEMORY_SYNC_URL`.
- `NOEMA_REFLECT_LOCAL_FALLBACK` defaults to `0`.
- **So independent-mode residents get no cloud System-2 and no reflection at all.** RSI adaptation is effectively off for exactly the residents v1 depends on.

**Known defects to fix early:**

- `TensorRTEdgeLLMBackend` defaults `base_url` to `http://127.0.0.1:8082/v1` (`inference_backend.py` around L288), which collides with the embed server's port 8082.
- `NOEMA_TRT_EMBED_URL` and `HttpTrtEmbedder` are GGUF llama-server embeddings, not TensorRT. Keep the old names as aliases.
- The dashboard server sets no CSP or `X-Frame-Options`, and it accepts the control token as `?token=`, which leaks into history, logs and Referer.
- `ORIN_NANO_SPEC` hardcodes the JetPack, L4T and TensorRT versions. Read them from the device where possible.

**Evidence for v1:** Specs `docs/handoff/NEXT.md` records the packaged V1 RC deployed on 2026-12-06. `PHYSICAL_HARDWARE_QUALIFICATION` is **PARTIAL**, blocked on #355, #336, #337, #194 and #310. Open Orin issues are exactly those five plus #330.

## 3. Target architecture: three loops, one scheduler, one model budget

Write this up first as an Orin ADR (`docs/adr/0002-v1-cognition-and-scheduler.md`; it is not the Specs cognition-boundary ADR-0002) plus `docs/agency/v1/SPEC.md`. Then publish a ticket graph with blocking edges (state machine SPEC → PLAN). Build vertical slices.

### 3.1 Agency: put the model where it adds judgment, not on every turn

| Loop | Cadence and budget | Owner of the decision | Model's role (new) |
|---|---|---|---|
| Fast (turn) | Every turn, ≤2 s p95 | Deterministic playbooks, survival gates, role allowlists. Unchanged authority. | Keep the constrained index choice, but return a typed `{choice, reason_code}` from a closed reason enum, instead of six free words. |
| Medium (goal) | At goal boundaries (completed, blocked or expired), ≤6 s | Agenda/charter validator | **New: the GoalPlanner.** The model picks the next goal from a charter-allowed goal catalog. It decomposes the goal into playbook steps, using a schema-constrained `GoalProposal` with cited observation and fact IDs. The validator rejects anything outside the role allowlist, or anything whose cited facts are stale or not eligible. |
| Medium (speech) | When a playbook needs text | Speech validator | **New: grounded drafting** for the existing MESSAGE, NOTICE and BOARD text arguments. Every sentence cites eligible observed fact IDs, and the validator drops uncited claims. Keep D-085, D-093 and the social cooldowns. No new verb or field (OD-11). |
| Slow (session) | Session end, scheduled off-peak | RSI ratchet: canary, rollback, quarantine | **Local reflection.** Run `reflect()` on-device through the scheduler at the lowest priority. Workers AI stays optional in hosted mode. Independent-mode residents adapt again. |

Rules:

- The model proposes and code disposes. Any model output that fails validation abstains (WAIT or the next playbook step). It never falls through to free activity.
- Every GoalProposal and speech draft is private cognition (ADR-0002). Store it under `mind/`, mode 0600, and keep it out of `memory_sync` and public receipts.
- #194 consequence model: finish Stage 1 shadow reporting (D-121, matched Brier scores per action). Add free labels from pre-flight `BUDGET_EXCEEDED` and `INVALID_PROPOSAL` blocks (gap item 15). Then write the **Stage 2 decision packet**: measured preventable share, precision and recall per verb. Stage 2 veto is an owner gate.
- Training flywheel (D-079 authorizes training on this fleet's own D-078 rows):
  1. Build an off-device pipeline: export accepted-outcome transitions, filter, then SFT or LoRA a small policy or GoalPlanner model, then GGUF, then bake-off (§4.3).
  2. **Strip other Players' message text and identities from the training rows until Noema-Specs rules on consent.** D-079 leaves that question open.
  3. Running a fine-tuned model on residents is an owner gate.
- **Success metric:** canonical `useful_outcomes` per closed session per role (`compute_useful_outcomes`, D-125). Report it with the full denominators (accepted, refused, unknown, blocked, expired) and the model-decided share. Do not use fitness, action counts or tokens.

### 3.2 One inference scheduler for the whole board

Every model call goes through `ScheduledInferenceExecutor` with #337 terminal receipts: turn choices, goal planning, speech, reflection and embeddings. That includes the global single hold (D-124) and the host admission in `host_admission.py`.

- Add priority classes, highest first: survival turn, then turn choice, then goal plan, then speech, then reflection, then batch eval.
- Each class gets a hard deadline and a token cap.
- Reflection and batch never pre-empt a turn. They only run when the queue is empty and the memory signals are green.
- Fairness: report Jain's index per agent (the benchmark harness already computes it).
- Admission signals (#336): PSI is unavailable on the stock kernel. Admit on signals that exist:
  - MemAvailable
  - cgroup v2 `memory.events` (`high`, `oom`, `oom_kill`) and `memory.current` per unit
  - the swap-in rate (`/proc/vmstat` `pswpin`)
  - GPU load and temperature from sysfs

  Label each signal by its real name. **Never label substitute signals as PSI.** PSI stays `NOT_COMPUTABLE` until a `CONFIG_PSI=y` exact-BSP kernel is qualified on a non-resident target (owner gate).

## 4. Inference and NVIDIA stack

### 4.1 Verify the box first (read-only, produces a receipt)

These are read-only reads over `ssh -o BatchMode=yes orin '...' < /dev/null`:

- `nvpmodel -q`
- the board config: is it the `-super` devkit config? NVIDIA forum reports say some JetPack 7.2 ISO flashes select the non-super config, which leaves only 7 W and 15 W modes.
- `jetson_clocks --show`
- `/proc/config.gz` PSI
- zram and swap layout
- per-unit `MemoryCurrent`
- llama-server `/metrics`

If the board is not in MAXN_SUPER, the fix is a reflash or a mode change. That is an owner gate; record the finding and continue.

### 4.2 Fix and tune (source plus a measured plan; live flag changes are gated)

- Fix the :8082 port collision. Add a `NOEMA_EMBED_URL` alias.
- llama.cpp settings experiments, each measured against the rubric in §4.3:
  - flash attention (`-fa on`)
  - `--parallel 2 --kv-unified`, once goal and speech calls make overlap real (D-088 found no overlap with the model at 9%)
  - stable per-role system prefixes, ordered for `--cache-reuse` prefix hits
  - `--slot-save-path` for per-resident prefix KV
  - KV q8_0 versus f16
- Speculative decoding: llama.cpp draft or MTP (for example a Qwen3.5-4B MTP GGUF). Reported gains on AGX Orin are about 1.9x, unmeasured on the Nano, so measure it.
- One CUDA context instead of two: try llama.cpp router mode (chat plus embeddings in one process). Otherwise keep two servers with tight `-c` and `-np`. Adopt only if MemAvailable improves and embed p95 stays at or below 25 ms.
- Memory hygiene:
  - zram plus NVMe swap
  - verify no GUI packages are left (`nvargus-daemon` off if there is no CSI camera)
  - kiosk WebKit stays at or below 260 MiB
  - per-unit `MemoryHigh` and `MemoryMax` re-derived from measured peaks
- Power: report joules per useful outcome (INA3221) for each configuration.

### 4.3 Model and runtime bake-off (one resident LLM in production)

Use the existing rubric in `live-orin-benchmark-20261203.json` (weights: useful_outcomes 0.25, decision quality 0.15, tok/s 0.12, p95 and TTFT 0.10 each, and so on). Add three things:

- **offline replay**: agreement with accepted outcomes on held-out D-078 transitions, and JSON-schema validity rate
- GoalProposal validity rate
- peak RAM under the full 6-agent load plus the kiosk

| Candidate | Why test it | Notes |
|---|---|---|
| Qwen2.5-3B Q4_K_M | Baseline | Current production |
| Qwen3-4B-Instruct-2507 Q4_K_M | Better JSON and tool use, about 19.5 tok/s (third-party, 25 W) | Non-thinking variant; a thinking budget is for reflection only |
| Qwen3-1.7B Q4_K_M | About 39 tok/s, frees about 0.8 GB | May be enough for turn choice; check GoalPlanner quality |
| Llama-3.2-3B / Phi-4-mini | About 25 / 19 tok/s | Diversity check |
| Qwen3.5-4B (+MTP) | Newer, and MTP speculative decoding | If GGUF and llama.cpp support land cleanly |
| TensorRT Edge-LLM, Qwen3-4B INT4 AWQ | NVIDIA's own Orin Nano tutorial path; system-prompt KV cache; EAGLE3/MTP | Export on an x86 host, `--externalize-weights int4_ffn` for the 8 GB engine build. The adapter already exists. Adopt only if it beats llama.cpp on the rubric and RAM, and produces #337 receipts. |

Decide on measurements, not on vendor claims. Never run two LLM runtimes side by side in production. Swapping the production model is an owner gate. Third-party numbers here are `INFERRED` until you reproduce them on this board.

### 4.4 NVIDIA technology decisions (already made; revisit only on new evidence)

- **Adopt:**
  - MAXN_SUPER verification and `jetson_clocks`
  - Nsight Systems plus the existing NVTX ranges (`nvtx_trace.py`, `deploy/jetson/profile_nsys.sh`): one profiled 6-agent window as a receipt
  - tegrastats and sysfs telemetry, already in `jetson_telemetry.py`
  - optionally, NVIDIA's `jetson-device-skills` (memory-optimization and benchmark skills for coding agents), vendored and pinned in `skills-lock.json` after review
- **Evaluate:** TensorRT Edge-LLM, and llama.cpp MTP/draft speculative decoding.
- **Reject for v1, with reasons:**
  - vLLM: PyTorch footprint is too large for 8 GB
  - TensorRT-LLM Python: not supported on Jetson
  - Ollama: slower than llama.cpp, retired by D-090
  - NemoClaw: a remote shell installer, and out of scope
  - Riva ASR/TTS: RAM, and no operator need
  - cuVS/CAGRA: corpus too small; SQLite FTS5 plus f16 cosine is enough. Revisit if retrieval p95 exceeds 20 ms.
  - Nemotron 1B embedders: 2048-dim and too big
  - DeepStream, Isaac ROS, Cosmos, GR00T: no video or robotics
  - DLA: the Orin Nano has none
  - MIG: Thor-only
- **Post-v1:** the DGX Spark offline chamber stays behind G-001 and hardware reachability.

## 5. Dashboard as the operator hub, including the admin pages

Facts (`OBSERVED` in Noema `workers/noema/src`):

- Every hosted HTML page, including `/admin`, `/connect` and `/watch`, is served with `X-Frame-Options: DENY` and CSP `frame-ancestors 'none'` (`index.ts` about L127 and L142).
- Production `/admin` sits behind Cloudflare Access with a same-origin `Origin` check. Its admin JWT (HS256, at most 1 h) lives in the operator browser's `sessionStorage`.
- CORS rejects localhost origins in production.

**Therefore: link out. No iframe, no proxy, no Admin token on the Orin.**

- Add an **Operator** panel to the Orin dashboard. Links use `target="_blank" rel="noopener noreferrer"` and point to:
  - `/admin`
  - `/admin#agent-watch`
  - `/connect`
  - `/watch`
  - `/admin/studies`, shown only if `/version` or config says it is enabled

  Build these from a configured hosted origin for the active profile. Never show links for the offline profile.
- **Kiosk** (non-interactive): show the operator links as text, plus an optional stdlib-generated QR code (SVG) so someone can open them on a phone. The interactive view runs on the Mac through `ssh -N -L 8787:127.0.0.1:8787 orin`.
- Add a read-only **hosted health strip**. The daemon fetches `/health`, `/ready`, `/version` and `/v1/watch/live` server-side, with a timeout, a cache, a byte limit and the `TELEMETRY` label. It must stay within `MemoryMax=96M`.
- Show the new architecture:
  - the scheduler queue and classes
  - #337 receipt states
  - GoalPlanner status and validator rejections (aggregate only)
  - the memory budget against the floor
  - joules per useful outcome
  - the model and runtime in use
- Harden the dashboard:
  - add a CSP, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and `nosniff`
  - stop accepting `?token=` (keep Bearer and cookie)
  - keep the audit log secret-free
- Spec work: amend `SPEC-DASHBOARD.md` and record a new `D-NNN`. Admin writes stay on the operator Mac (`admin_login.py`, `remint-tokens.py`). An Orin-originated admin call would need a new RFC (RFC-0152 provenance) and is out of scope.

## 6. Closing out v1: the `PHYSICAL_HARDWARE_QUALIFICATION` bundle

Produce `docs/evidence/V1-HARDWARE-QUALIFICATION.md` plus a JSON receipt. ADR-015 requires class 3 for hardware qualification and requires honest tracking where hardware cannot be reached.

| Item | What closes it | Gate |
|---|---|---|
| #355 | A 24 h multi-role closed-session `useful_outcomes` soak with full denominators, all six roles at least 1, or each zero explained by an observed cause | Observation only |
| #336 | An honest `NOT_COMPUTABLE`, plus substitute-signal admission qualified under its real labels. PSI only with a qualified `CONFIG_PSI=y` BSP kernel. | Kernel or reflash: owner |
| #337 | A native run on the #333 single-hold fixture with durable `COMPLETED` receipts, plus one ADVERSARY pass, plus Danny's explicit yes (D-124) | Owner yes |
| #194 | The Stage 1 report (D-121) and the Stage 2 decision packet | Stage 2: owner |
| #310 | One bounded single-resident canary (m03 recommended) with at least 3 eligible closed sessions reviewed | Owner approval |
| New | Bake-off winner receipt, Nsight profile, memory and power budget receipt, scheduler fairness receipt | Live config change: owner |

## 7. Order of work (each slice: worktree, then failing test, then fix, then `bash scripts/check.sh`, then PR)

1. The read-only box verification receipt (§4.1), the port and naming fixes, and the dashboard hardening.
2. The ADR, v1 SPEC and ticket graph for §3 to §5, with a `D-NNN` intent entry.
3. Scheduler priority classes and substitute admission signals, source-only, with fixtures.
4. Local reflection through the scheduler (independent mode included), then the GoalPlanner, then grounded speech. Each is source-only behind config defaults that are off, with replay evaluation on held-out transitions.
5. The bake-off harness extensions, offline replay, then on-device non-resident bake-off runs (no resident disruption, `cand-*` slots as in S31).
6. The Operator panel and the hosted health strip.
7. The #194 Stage 1 report and Stage 2 packet, and the training-data export with third-party content stripped.
8. Assemble the v1 hardware qualification bundle. Ask the owner, once, for the bundled live steps in §8.

While CI or a long on-device run is going, start the next independent slice. Check results yourself; never ask the owner to poll.

## 8. Gates: stop and ask the owner (one summary, one question)

1. Any live change on the Orin: install, restart, llama-server flags, a model or runtime swap, kiosk or unit changes. Deploys follow `FACTS.md` (rsync, `pip install --no-deps --force-reinstall .`, `rolling-restart.sh --apply`).
2. Any merge. AGENTS.md says Noema-Orin has **no standing grant**. Older wording in FACTS.md does not override it.

   *Superseded 2026-12-08 by D-135 for this repo:* AGENTS.md's "Standing grant" now pre-authorizes merging the agent's own green PRs, deploying merged `main` with every new flag off, and CW-3 (#425). Gates 3 to 8, and gate 1 for anything beyond a flags-off deploy, are unchanged.
3. `--agency-phase2` activation, the #310 canary, fleet widening, or #194 Stage 2.
4. A kernel rebuild, a reflash, or a power-mode change that needs one.
5. Training on rows that contain other Players' content, or running a fine-tuned model on residents.
6. #337 closure (needs Danny's explicit yes).
7. Anything in Noema (the hosted Worker) or Noema-Specs (RFCs, schemas). Those are different repos and different owners.
8. Anything outside ADR-015 OD-10, or anything OD-11 freezes.

At a gate: write the evidence and the exact proposed command, diff or approval wording into `docs/handoff/NEXT.md`. Ask once, then continue with work that does not depend on the answer.

## 9. Definition of done for this work order

- Every slice lands as a reviewed PR with hosted CI green on the final head, physical-Orin isolated-source tests (zero skips) where relevant, and a `DECISIONS.md` entry.
- `docs/agency/BASELINE.md` is updated with new dated rows. Historical rows are not rewritten.
- The v1 bundle exists, with every item `OBSERVED`, `NOT_COMPUTABLE` with a cause, or explicitly owner-gated. Nothing is fabricated, copied across runs or relabelled.
- `docs/handoff/NEXT.md` states what is live, what is merged but not deployed, what is waiting on which gate, and the next work order.
- Report "done", "passing", "merged" or "deployed" only with the command output or URL from that turn.
