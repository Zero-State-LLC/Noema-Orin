# Brief: what a Noema model can be trained on now (2026-12-11)

> For the owner. It follows D-158: the owner said "go" to exporting stripped training rows and training on them, then "Keep them on Orin" for the goal planner's cases. Labels: `OBSERVED` (read on the Orin or in the repo today), `INFERRED`, `SPECULATIVE`.

**Owner's decision (2026-12-11): "Hold training"** (option B below). Recorded in D-158.

## Where training could help, and what each needs

| Model | Where the model decides today | Training data | Can it leave the Orin? |
|---|---|---|---|
| Turn choice (`_ask`) | 5.6% of turns: 2,275 of 40,409 retained, 2,170 of them m06's (`OBSERVED`) | Transition rows, 94% of them playbook decisions | Stripped, yes (T-11, R12) |
| Goal planner (flag 3) | Every goal boundary once the flag is on, about 1,000 a day (`OBSERVED`) | Goal-boundary cases, scored by the live validator | No (D-138, owner) |
| Grounded speech, reflection | Once flags 2 and 4 are on | Drafts and reflection inputs | No (R8) |

## Why a model trained on the stripped transition export is weak

1. **It learns to copy code.** 94% of its rows are playbook, idle-skip and loop-break decisions, so it learns what the playbooks already do for free.
2. **It can't see what the live prompt shows.** `_ask` (`orin_adapter.py`, `_ask`) gives the model:
   - each option's label
   - the agent's recent actions and its memories
   - the room's name
   - peer relations
   - deep-time, office and board lines

   The stripped export keeps none of these ([TRAINING-EXPORT.md](../agency/v1/TRAINING-EXPORT.md)). To serve the trained model, `_ask` would need a new stripped prompt behind a flag, with less to go on than today's.
3. **Its offline score measures copying.** Agreement with accepted actions on held-out sessions rises as it imitates the playbooks. It does not show better choices where the playbooks had nothing to say.

`INFERRED` from the three: low value for the cost. The cost is the base weights (`Qwen/Qwen3-1.7B`, 2.03 B parameters, about 4.1 GB, Apache-2.0), about a day of agent work, and a new serve path before it could run anywhere.

## Training on the Orin itself, so goal cases never leave

- **llama.cpp, which the Orin runs, has no merged LoRA training.** [ggml-org/llama.cpp#31258](https://github.com/ggml-org/llama.cpp/pull/31258), "add CPU LoRA fine-tuning", was an open draft on 2026-12-11 (last updated 2026-11-23) and is CPU only (`OBSERVED`).
- **No PyTorch.** The Orin has no torch (FACTS, the T12 embedder), the work order rejects PyTorch's footprint on 8 GB (§4.4), and that memory is shared with the residents.
- **So on-device training is `SPECULATIVE`.** At best it would run on six ARM cores in a residents-paused window, which is its own owner gate.

## Options

- **A. Build the transition model anyway, as a pipeline prototype.** The path is export, dataset, LoRA on the Mac, GGUF, then an offline score. The pipeline could be reused if goal cases or on-device training open later. The model itself would not be run. Needs the owner's yes to the 4.1 GB download.
- **B. Hold off-Orin training (recommended).** Keep archiving: every row is now kept (D-157, D-158). Use the T-9 window that is already approved (D-140): `goal_replay` scores the two downloaded candidates' goal-planner validity on the Orin, with no training. Revisit when one of these changes:
  - Noema-Specs rules on O-2 and the owner lifts D-138 for training;
  - llama.cpp's LoRA training lands and a spike shows it fits the Orin;
  - the v1 flags produce proposals and drafts worth learning from.
- **C. Spike on-device training now.** Not recommended: the tool is an unmerged CPU-only draft.
