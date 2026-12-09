---
title: "A cycle's hold time in the cycle-rate reading starts when the fleet first saw it, not at the window start"
author: Daniel
date: 2026-12-09
branch: docs/cycle-wait-before
id: l-38788955
scope: repo
status: active
src: agent
touches:
  - src/noema_orin/cycle_rate.py
  - scripts/cycle_rate.py
---

## Decided
The M1 "longest hold" for a cycle that is still open counts from when the fleet's retained logs first show that cycle. That moment can come before the window starts, so the hold can be longer than the window itself. Report it that way rather than clipping it to the window.

## Watch out
- If M1 shows 0 cycles committed and M2 is NOT_COMPUTABLE, count verbs per member in the window before you blame the whole fleet. A single Controller that never WAITs (for example an INSPECT loop, #426) holds the cycle for everyone.
- `held_after_fleet_waited.reason` describes what would get a cycle listed. It is not a finding. `cycles: []` means no cycle qualified.

In the code: src/noema_orin/cycle_rate.py `_m1` (first_seen comes from all retained turns, not only rows inside the window); scripts/cycle_rate.py --window START END [--exclude START END].
