---
title: Planner-only offers must not hide the remaining navigable exit
author: Daniel
date: 2026-12-05
branch: fix/route-candidate-qualification
id: l-d098b4dc
scope: repo
status: active
src: agent
touches:
  - src/noema_orin/orin_adapter.py
  - tests/test_reflection_fix.py
---

## Decided
Keep planner-only affordances available to the planner, but exclude them from the menu's decision to hide movement and idle options. Remove held focus options before deciding that selectable local work exists. Preserve actual local work priority and all refusal filtering.

## Tried and ruled out
Perigee's completed canary session had three different restricted MOVE attempts, followed by alternating fallback INSPECT and recovery WAIT. Read-only replay of saved turns with the remaining down exit and surveyor/explorer held tracks produced a TRADE-only menu and INSPECT fallback: TRADE hid MOVE, then was itself hidden from fallback. The current agenda supports the held-track assumption; it is not a historical per-turn receipt. Energy increased during the loop, so the stationary-energy recovery guard did not apply. Do not force movement or relax access policy to make qualification pass.

## Watch out
The regression proves menu behavior, not successful live movement or access to Archive. Canary qualification still requires settlement or a subsequent canonical room change. Raw private observations must remain on the device; the committed fixture is synthetic and credential-free.

In the code: src/noema_orin/orin_adapter.py _menu, _hidden_verbs, _role_fallback; tests/test_route_menu_recovery.py. Candidate Orin bf971173 with SDK a3a43227. Regression assertion failed before fix and passed after; genuine affordable REPAIR still hides MOVE.
