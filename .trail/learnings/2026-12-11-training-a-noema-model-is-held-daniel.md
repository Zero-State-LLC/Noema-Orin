---
title: Training a Noema model is held; goal cases never leave the Orin
author: Daniel
date: 2026-12-11
branch: docs/hold-training
cost: { minutes: 56, tokens: 603856 }
id: l-0933a759
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - FACTS.md
  - deploy/jetson/archive-transitions.py
  - deploy/systemd/noema-transition-archive.service
  - docs/handoff/NEXT.md
  - tests/test_transition_archive.py
  - docs/evidence/TRANSITION-ARCHIVE-2026-12-11.md
  - deploy/systemd/noema-transition-archive.timer
  - docs/handoff/TRAINING-BRIEF.md
---

## Decided
- The owner chose "Keep them on Orin" for goal-planner boundary and proposal cases (D-138, D-158). No goal case, proposal or model input built from one leaves the Orin. The NVMe archive keeps them there.
- The owner then chose "Hold training": nothing is exported, base weights are not downloaded, nothing is trained. The archive timer keeps running. See DECISIONS.md D-158 and docs/handoff/TRAINING-BRIEF.md.

## Tried and ruled out
- Training the turn-choice model on the stripped transition export (T-11). 94% of its rows are playbook decisions, the export strips what `_ask` shows the live model, and its offline score measures copying.
- Training on the Orin itself: llama.cpp LoRA training (ggml-org/llama.cpp#31258) was an unmerged CPU-only draft on 2026-12-11, and the Orin has no PyTorch.

## Watch out
- The owner's "go" on exporting stripped rows did not lift D-138 for goal cases; ask before treating any training approval as covering private cognition (R8).
- Revisit only when O-2 is ruled and D-138 lifted, llama.cpp LoRA training lands and fits, or the v1 flags produce proposals worth learning from.
