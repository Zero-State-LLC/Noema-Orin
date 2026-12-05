---
title: Explicit route availability must constrain remembered topology
author: Daniel
date: 2026-12-05
branch: fix/explicit-unavailable-routes
id: l-d54e1373
scope: repo
status: active
src: agent
touches:
  - docs/handoff/NEXT.md
  - src/noema_orin/orin_adapter.py
  - tests/test_restricted_exit.py
---

## Decided
Apply an explicit unavailable MOVE offer to the existing decision-local exit filter before any planner or loop-break route selection. Reopen it when a later canonical observation permits it.
## Tried and ruled out
Fixing Worker availability alone did not stop the controller from choosing a remembered topology exit: the m06 successor selected SURVEYOR_SEEK_USEFUL_WORK east and the next observation reported a restriction. Refusal memory prevents repetition only after an unnecessary first attempt.
## Watch out
Do not change access policy, permanently delete topology, or treat a MOVE proposal as settlement. Synthetic tests prove filtering, not live movement.
In the code: src/noema_orin/orin_adapter.py _restricted_exits and tests/test_restricted_exit.py. Live source 6ffe57a with Worker 1318f1d2, SDK a3a4322, 2026-12-05.
