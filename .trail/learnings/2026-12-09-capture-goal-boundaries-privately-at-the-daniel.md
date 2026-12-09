---
title: "Capture goal boundaries privately at the planner, not from transition rows"
author: Daniel
date: 2026-12-09
branch: feat/goal-boundary-replay
id: l-1752286c
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/agency/EVALUATION.md
  - docs/agency/GOAL-PLANNER.md
  - docs/agency/OPERATIONS.md
  - docs/handoff/NEXT.md
  - scripts/benchmark_inference_backends.py
  - src/noema_orin/goal_planner.py
  - src/noema_orin/orin_adapter.py
  - src/noema_orin/players.py
  - tests/test_t7_goal_planner.py
---

## Decided
- T-9 scores a candidate's GoalProposal validity on boundaries captured by the GoalPlanner itself (mind/goal_boundaries.jsonl, D-138), with the planner flag on or off. A capture-only planner (ask=False) never calls a model and never adopts a goal.
- The journal is not kept in a case, so the case resolves the journal's pending one-shots at capture time for each entity goal and each ID a proposal could ground (goal_planner.grounding_candidates).

## Tried and ruled out
- Replaying goal validity from D-078 transition rows. They hold the observation, but not the agenda, the eligible facts or the journal, which the planner and its validator read.

## Watch out
- The capture-only planner calls AgendaManager.active_step, which mutates (expiry, suspension). It is safe only because it runs right before needs_refresh polls at the same sequence and budgets, and active_step polling is pure. Moving the planner call elsewhere in _plan breaks that. test_capturing_leaves_the_agenda_exactly_as_it_would_have_been checks it.
- Grounded IDs can end in ':' or '.' (for example 'x.y:'), because the validator's lookahead forbids only some following characters. Enumerate candidates from runs of ID characters, never by splitting on punctuation.
