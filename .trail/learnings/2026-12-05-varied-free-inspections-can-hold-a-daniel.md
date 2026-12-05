---
title: Varied free inspections can hold a restricted world cycle without exhausting attention
author: Daniel
date: 2026-12-05
branch: fix/closed-route-wait
id: l-58af3b7e
scope: repo
status: active
src: agent
touches:
  - src/noema_orin/orin_adapter.py
  - tests/test_adapter_outcomes.py
---

## Decided
Treat repeated free observations in a fully closed room as a separate liveness case from navigation recovery. A candidate ordinary WAIT after five read-only turns is limited to the same room and cycle, unchanged known budgets, explicitly unavailable MOVE offers, and explicitly available/permitted WAIT. Preserve productive actions, changed-cycle investigations and open-route behavior. This is a proposed controller-selection change, not live activation authority.

## Tried and ruled out
Waiting for attention exhaustion did not explain Perigee: attention stayed6 over many successful INSPECT choices. Existing idle recovery preserves different subjects and requires a usable exit; the exact-action repetition safeguard is avoided by varying targets. Natural WAIT eventually committed24649 after approximately20minutes at24648, so the evidence supports unbounded delay, not a permanent freeze.

## Watch out
A selected or accepted WAIT does not prove a cycle commit, and a cycle commit does not prove MOVE. Preserve phase2/active-charter exclusions and do not change hosted access policies or independent-mode contest rights to manufacture movement. The five-turn fallback is locally testable but needs scoped approval before any m06 activation.

In the code: src/noema_orin/orin_adapter.py _idle_exit and turn_log; tests/test_adapter_outcomes.py. Canonical production WAIT126268 committed24649 at2026-12-05T21:45:02.704087Z. Full qualification is tracked in docs/CLOSED-ROUTE-WAIT-QUALIFICATION.md.
