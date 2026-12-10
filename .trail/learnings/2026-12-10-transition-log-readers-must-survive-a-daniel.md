---
title: "Transition log readers must survive a rotation, and only one heavy reader runs on the Orin at a time"
author: Daniel
date: 2026-12-10
branch: fix/transition-reader-rotation-race
id: l-1ca1722e
scope: repo
status: active
src: agent
touches:
  - docs/handoff/CW3-AND-DEPLOY-WINDOWS.md
  - docs/handoff/NEXT.md
  - src/noema_orin/transitions.py
  - tests/test_transitions.py
---

## Decided
A reader of a resident's transition log runs in another process than the writer, so the log can rotate mid-read. The reader opens the live file first (a rotation after that cannot take its rows), then opens every chosen segment before reading any (a prune cannot remove one). If a rotation landed between the two, a segment is a copy of the open live file, detected by an equal first line; read again. If every attempt races, raise: never return a short count.

## Tried and ruled out
The old order (list segments, read them, then open the live file) lost the rows rotated in between with no error: on 2026-12-10 a CW-3 read gave 9,762 turns instead of 9,858, exactly the 96 rows m04 rotated at 20:39:45Z. Pruning between listing and opening raised FileNotFoundError.

## Watch out
`load_turns` (behind `cycle_rate`, the CW-3 readings and the late_waits snippet) holds about 1.9 GB on the Orin. Two at once took MemAvailable to 70 MB during CW-3. Run one at a time, with MemAvailable at 3 GB or more. Until the fix is deployed, read any receipt count twice.

In the code: src/noema_orin/transitions.py (`_rows`, `_open_snapshot`), tests/test_transitions.py (`ConcurrentReaderTests`), docs/handoff/CW3-AND-DEPLOY-WINDOWS.md 1d.
