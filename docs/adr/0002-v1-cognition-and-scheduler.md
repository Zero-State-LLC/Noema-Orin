# The model proposes at three cadences, code disposes, and one scheduler admits every call

Status: accepted for source work (D-128). This is an Orin ADR. It is not the Noema-Specs cognition-boundary ADR-0002, which still governs what counts as private cognition.

Since the 2026-12-07 restart, the model has decided about 15% of fleet turns, all of them m06's (`docs/evidence/BOX-VERIFICATION-2026-12-08.md`). The other residents run on the deterministic planner, or idle when it has nothing for them. The model's only job was to pick one index from at most 24 options on every turn, under a 2 s budget. That is where a 3B model has the least context to work with, and where deterministic playbooks already decide most turns.

v1 keeps that turn choice but types it as `{choice, reason_code}` with a closed reason enum, and moves the model to where judgment pays:
- At goal boundaries, a GoalPlanner proposes the next goal from the charter's catalog and decomposes it into playbook steps, citing the observations it relied on.
- When a playbook already needs text for MESSAGE, NOTICE or BOARD, the model drafts that text, and each sentence must cite an eligible observed fact.
- At session end, local reflection runs `reflect()` on the board, so independent-mode residents adapt again.

Each model output passes a code validator: the role allowlist, the charter catalog, fact freshness and eligibility, D-085, D-093 and the social cooldowns. Anything that fails abstains to WAIT or to the next deterministic playbook step; it never falls through to free activity.

All model calls, embeddings included, go through one scheduler built on `ScheduledInferenceExecutor`. It enforces #337 terminal receipts and the D-124 global single hold. It has priority classes, highest first: survival turn, turn choice, goal plan, speech, reflection, batch evaluation. Each class has a hard deadline and a token cap. Reflection and batch never pre-empt a turn; they run only when the queue is empty and the memory signals are green. Today production `_chat` reaches llama-server directly whenever `--agency-phase2` is off, so the single scheduler is what makes the receipts, the fairness report and the memory budget true for every call instead of only for the benchmark. Admission reads signals this kernel actually has: MemAvailable, cgroup v2 `memory.events` and `memory.current`, the swap-in rate and GPU load and temperature. Each is labelled by its real name, and PSI stays `NOT_COMPUTABLE` until a `CONFIG_PSI=y` kernel is qualified.

**Alternatives rejected:**
- Asking the model on every turn with richer prompts. It spends the 2 s budget where the model is weakest.
- A second runtime for planning. Two LLM runtimes cannot share 8 GB with six residents and a kiosk.
- Free-text speech. It breaks D-085's grounding and would need a new contract field.
- Leaving the non-phase-2 path unscheduled. #337 receipts and the memory budget would then describe only part of the load.

**Gates.** Every new loop ships off by default and is judged on offline replay over held-out D-078 transitions and on canonical `useful_outcomes`, not on fitness or token counts. Turning any of it on for residents is an owner gate.
