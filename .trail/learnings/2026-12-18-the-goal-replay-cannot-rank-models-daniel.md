---
title: "The goal replay cannot rank models on the archivist or custodian: their proposals fail grounding for every model"
author: Daniel
date: 2026-12-18
branch: docs/t9-bakeoff-2026-12-18
id: l-4669a6bd
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/evidence/V1-HARDWARE-QUALIFICATION.md
  - docs/evidence/v1-hardware-qualification.json
  - docs/handoff/NEXT.md
  - docs/handoff/T9-BAKEOFF-WINDOW.md
  - docs/handoff/V1-FLAG-WINDOWS.md
---

## Decided
In the T-9 window (2026-12-18, D-172) Qwen2.5-3B, Qwen3-4B-Instruct-2507 and Qwen3-1.7B each scored 15 of 15 on the founder, quartermaster, speaker and surveyor goal cases, and 0 or 1 of 15 on the archivist and custodian. Every rejection was a target the cited observation or fact does not name (`unknown_target`, `missing_target`). Because all three models fail the same way, the cause is in the cases, the prompt or the grounding rule, not in a model. The finalist (Qwen3-1.7B) was chosen on decode speed and free RAM with validity tied.

## Watch out
- Do not read a 0 or 1 case difference in goal validity as a model win: 90 cases give about ±10 points.
- Before flag 3 turns the goal planner on, find why those two roles never ground a target; as things stand their proposals would all be rejected. Look read-only, with counts only (OPERATIONS.md §4).
- The T-9 watcher exits 4 after `window closed`: `systemctl --user is-active` on the collected transient unit, not a failed window. Read `window.log` and `close.json` instead.

In the code: `src/noema_orin/goal_planner.py` grounding checks (`missing_target`, `unknown_target`); `scripts/t9_window.py summary`; receipt `docs/evidence/T9-BAKEOFF-2026-12-18.md`.
