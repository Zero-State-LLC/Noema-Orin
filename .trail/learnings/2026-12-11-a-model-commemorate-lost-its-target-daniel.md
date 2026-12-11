---
title: "A model COMMEMORATE lost its target, because the client sends a COMMIT target as entity_id"
author: Daniel
date: 2026-12-11
branch: docs/learning-commit-target
cost: { minutes: 2, tokens: 19756 }
id: l-76d6aff9
scope: repo
status: active
src: agent
touches:
  - "src/noema_orin/orin_adapter.py#_with_memory_ref"
  - "src/noema_orin/outcome_memory.py#_names_memory"
  - src/noema_orin/engine_rules.py
  - tests/test_memory_ref.py
---

## Decided
A COMMEMORATE or REMEDIATE that has only a target gets it copied into `scar_id` in `decide()` (D-163). The pinned client sends a COMMIT `target_id` as `entity_id`, and the engine reads only `attractor_id`/`scar_id`. So m01's 27 model COMMEMORATEs checked the room's commemorated lore, not the chosen scar, and were refused.

## Tried and ruled out
- Taking "already commemorated here" as true of the target (D-162 as first merged). The scar was offered, so it was open; recording it would have hidden it from the archivist.
- Blaming the founder planner. `source` was `model` on all 27.

## Watch out
- Before treating a refusal as a fact about the target, check the command named it in the field the engine reads.
- Split a repeated refusal by `source` before reading the planner.

In the code: src/noema_orin/orin_adapter.py `_with_memory_ref`; src/noema_orin/outcome_memory.py `_names_memory`; tests/test_memory_ref.py.
