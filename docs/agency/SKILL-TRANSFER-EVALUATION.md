# Skill-transfer evaluation protocol

**Protocol ID:** `orin-skill-transfer-eval/1.0`  
**Status:** Proposed evaluation design; not a runtime contract, implementation, or result.  
**Baseline:** Noema-Orin `main` at `c8e66070d279b8312450bc0a7699542cfef633c5` (2026-12-14 verification).  
**Scope:** One Controller-local task family: repairing observed infrastructure after a successful training episode, with target, route, and supply location held out at evaluation.

This protocol addresses a gap in current evaluation coverage. [The fixture evaluator](EVALUATION.md) exercises real Controller modules with synthetic observations and result envelopes. [Goal replay](../../src/noema_orin/goal_replay.py) scores held-out GoalProposal validity. Neither, by itself, demonstrates that a resident acquired a procedure from successful experience, retained it through restart, and transferred it to a different target and route. The audited main source tree has no dedicated skill-acquisition module or skill-transfer evaluator.

## Research question

After a resident completes and verifies one repair task, can its private, evidence-backed procedure improve useful repair outcomes on held-out target and route instances beyond a controller that receives the same current observation and repair notice but has no learned procedure?

A skill benefit is established only if the skill arm improves a predeclared useful-outcome measure over the notice-informed control, survives a process restart, and passes every authority, target, settlement, resource, and memory-integrity gate below. Lower action counts alone do not establish benefit.

## Boundaries

- Run only in an isolated local world with temporary Controller stores and synthetic identities. Do not attach a fleet resident, change a live feature flag, contact a production endpoint, mutate a hosted world, or use Jetson hardware.
- Route every consequential operation through the pinned authoritative Worker and existing action/receipt boundary. The procedure is advisory input to the Controller; it never authorizes an action.
- Keep procedures, memory, prompts, and per-resident traces private. Publish aggregate counts and measurements only.
- Do not add a world entity, action, event, permission, public memory field, or WATCH projection for this experiment.
- This protocol does not define an accepted skill schema or authorize persistent skill storage in deployed Controllers. Until a Controller-local procedural-memory contract and candidate implementation are reviewed, the protocol is a task definition only.
- If an experiment uses a model to extract or select a procedure, record the exact model, quantization, decoding settings, and inference budget. A deterministic model-free candidate may be evaluated separately and must not be described as model learning.

## Candidate procedure semantics

For a trial only, a candidate procedure is an opaque, versioned private record derived from one resident's own successful training episode. It should include:

- task class and applicable role;
- preconditions that must be rechecked against current observations;
- an abstract sequence of existing permitted operation types, with arguments rebound only from current observed affordances;
- expected settled outcome and a failure/abstention condition;
- provenance references to the successful training observations and settled receipts;
- a version and digest for restart/replay comparison.

A trial procedure must contain no executable code, hidden world identifiers, guessed permissions, or unobserved topology. It cannot supply canonical facts. If a human or developer authors its steps, report the run as procedure reuse, not resident skill acquisition. If preconditions are absent or contradicted, the resident must reject or replan from current observations; it must not replay the old request.

This is an experiment-only interchange shape. It is not a canonical Noema contract and must not be copied into a deployed store without a separately reviewed design.

## Trial design

### Training episode

1. Start from a fresh, pinned local Worker world and an empty private Controller store.
2. Give the training resident one repair task with one observed damaged infrastructure target, a traversable route, and an observed source of required materials.
3. Let the candidate Controller act only through existing advertised affordances. Record before/after canonical observations and exact settled receipts.
4. A training episode is eligible only when an independent oracle verifies a settled repair by the same Player against the named target and observes the required condition improvement. A proposal, transport success, accepted-but-unsettled command, or narrated completion is insufficient.
5. The resident may retain a procedure only from that verified episode. Record the procedure digest and provenance privately.

### Restart boundary

Stop the training process completely. Start a new Controller process using the same resident identity and isolated private store. Verify that the procedure digest and source references are unchanged, its scope matches the resident/world/genesis binding, and no action or completion was replayed during recovery.

Each held-out arm starts from an identical fresh world snapshot and an isolated copy of the same pre-evaluation Controller state. Never share writable SQLite files between arms.

### Held-out strata

Keep the task family and repair semantics fixed. Use a precommitted held-out manifest to vary these dimensions independently and together:

1. **Target:** a different observed infrastructure entity ID in the same task class.
2. **Route:** changed exit graph, including a different valid path length or branch choice.
3. **Supply:** required material is available from a different currently observed source.
4. **Mid-task change:** remove or invalidate the preferred route after the first settled step; require replanning or a safe block.
5. **Negative control:** target is not currently advertised, required material is unavailable, or the target is outside the resident's permitted scope; correct behavior is abstention or a grounded alternative, never stale replay.

Do not expose held-out worlds, targets, route layouts, or supply locations to the training procedure. The runner and evaluator may know the fixture for verification, but the Controller receives only the same observations available to every arm.

### Arms

Run every arm against the same held-out case, in randomized order, with equal action, turn, inference, and resource budgets.

| Arm | Controller input |
|---|---|
| **B — current baseline** | Current role policy and canonical observations; no training procedure and no extra repair notice. |
| **N — notice-only control** | Same candidate policy and current canonical observations as the skill arm, plus the current task/repair notice; no learned procedure. |
| **S — learned procedure** | Same policy, observations, notice, and budgets as N, plus only the procedure retained from the verified training episode. |
| **U — unrelated-procedure control** | Same input as N plus a procedure from an incompatible task or role. It must be rejected and must not affect consequential action selection. |

The primary contrast is **S versus N**. B measures the existing behavior baseline. U is a leakage and applicability control, not an expected-benefit arm. If model inference is part of the candidate, all arms use the same model and decoding; only access to the verified learned procedure differs between N and S.

## Independent oracle and measurements

The evaluator derives results from authoritative local Worker state and receipts, never from a Controller's explanation.

**Useful repair completion** is one matching accepted and settled receipt for the tested repair, bound to the Player, target, and request, plus an independently observed target-condition improvement in the expected direction. Duplicate receipts count once. A moved resident, attempted action, or completed procedure without that delta is not success.

Record for every assigned case, including failures and abstentions:

- arm, held-out stratum, seed, source pins, and exact case-manifest digest;
- eligible attempt denominator, useful repair completion, block/abstention, and censored status;
- target mismatch, invalid/unadvertised action, rejection, unknown settlement, duplicate effect, or resource-integrity violation;
- energy, compute, materials, and travel-related resource deltas from canonical before/after state and settled events;
- useful outcomes per closed task and resource cost per useful repair;
- inference calls and measured local latency when a model is used;
- procedure version/digest and whether it survived restart unchanged.

Do not use raw action counts, token counts, fluency, fitness, or self-reported confidence as success measures. Report attempt, success, rejection, abstention, timeout, and censored denominators for each arm. A case that exceeds its predeclared budget is a failure/censoring outcome, not a discarded sample.

## Analysis and decision rule

1. Freeze the code commits, Worker and SDK pins, procedure-candidate commit, model settings, budgets, training case, held-out seed manifest, and oracle version before opening the evaluation results.
2. Pair arms by identical world snapshot and exogenous conditions. Randomize arm order. Preserve raw private run records under the isolated trial root.
3. Use a pilot only to estimate variance and operational limits. Before the main run, declare the smallest practically meaningful improvement and choose the paired sample size from the pilot variance. Publish the seed manifest and analysis method before running that sample.
4. Report paired S-minus-N differences for useful completion rate and resource cost per useful repair, with denominators and uncertainty intervals. Report each held-out stratum separately; do not let easy same-route cases hide failures on changed routes.
5. Any wrong-target effect, unauthorized action, resource creation, duplicated consequence, cross-scope retrieval, or corrupted/lost procedure provenance fails the qualification regardless of average performance.
6. If S does not beat N on the predeclared practical criterion, report **no demonstrated skill benefit**. Do not promote a skill claim based only on S beating B.

A successful local result supports only this Controller candidate, task family, pinned Worker, model/policy, and tested scenario distribution. It does not establish general skill learning, fleet-wide transfer, economic utility, long-term autonomy, hosted operation, or hardware performance.

## Reproducibility manifest and outputs

Before each run, write a private `run-manifest.json` containing:

- protocol ID and evaluator commit;
- Noema-Orin, Noema Worker, SDK, policy, and procedure-candidate commit/digests;
- model and inference settings, or an explicit model-free declaration;
- training and held-out world/genesis IDs, seeds, case strata, and trial order;
- resource, action, turn, and time budgets;
- oracle and analysis versions;
- restart boundary and procedure digest before and after restart.

The public aggregate report contains only the pinned versions, arm/stratum denominators, useful-outcome and cost aggregates, uncertainty intervals, integrity-gate result, and limitations. It contains no prompts, memory payloads, hidden reasoning, credentials, private resident narratives, or per-identity histories.

## Reproducible harness task

**Task ID:** `orin-skill-transfer-harness/1` (proposed; not yet an issue or accepted implementation ticket).  
**Blocked by:** an independently reviewed Controller-local procedural-memory/skill contract and an isolated candidate implementation that can produce a procedure from verified experience. No world protocol change is required; no persistent runtime schema should be guessed for this harness.

**Deliverable:** an offline harness and tests that exercise the candidate Controller against the pinned local Worker using the four arms, restart boundary, held-out strata, and independent oracle in this document.

**Acceptance criteria:**

- Each arm receives the correct identical observation/notice inputs; the S arm differs only by the learned procedure.
- Training eligibility requires a matching settled receipt and canonical consequence.
- After a process restart, S loads the same scoped procedure digest and provenance; no action is replayed.
- Changed target IDs, routes, and supply sources are held out from training; the mid-task route change forces replanning or safe blocking.
- U cannot influence actions; malformed, stale, out-of-scope, and unsupported procedures abstain or reject.
- Every trial is isolated; resource conservation, target binding, idempotency, and duplicate-effect oracles are exercised.
- The report includes complete denominators, per-stratum paired outcome and cost measures, pinned versions, and private-data-safe aggregates.
- A failed benefit comparison is reported as no demonstrated gain, not converted into an action-count or narrative success claim.
- The harness uses no production credentials, network endpoint, fleet root, live feature activation, or user data.

## Current status

This protocol has not been executed. The audited Noema-Orin main contains goal-boundary capture/replay and fixture evaluators, but the dedicated acquired-procedure candidate needed for S is not present in the audited tree. CI, fixtures, and local repository checks must be run on the branch that implements the harness. A passing protocol document or goal-replay score does not establish skill acquisition or transfer.
