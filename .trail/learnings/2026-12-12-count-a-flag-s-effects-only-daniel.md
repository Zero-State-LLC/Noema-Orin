---
title: "Count a flag's effects only after each process logs its start line, not from the pre-roll log marks"
author: Daniel
date: 2026-12-12
branch: docs/flag1-plus1h
cost: { minutes: 87, tokens: 718757 }
id: l-a079d65d
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/evidence/DEPLOY-dfe1ba6-2026-12-12.md
  - docs/handoff/NEXT.md
  - docs/evidence/SOAK-355-2026-12-12.md
  - FACTS.md
  - docs/evidence/MAC-ORIN-CABLE-2026-12-12.md
  - docs/evidence/ORIN-MEMORY-2026-12-11.md
  - docs/evidence/SOAK-355-RESTARTS-2026-12-11.md
  - src/noema_orin/players.py
  - tests/test_transport_drop.py
---

## Decided
- A flag window's log marks are written before the rolling restart (V1-FLAG-WINDOWS.md step 2), so text "since the marks" includes the old processes' last turns. To ask whether the new code path is used, count only after each unit's own start line, e.g. model turns after `"inference_scheduler": "on"`. The flag-1 reading script on the Orin (`~/backups/flag1-readings/reading.sh`) does this as `model_after_on`.
- Readings for a flag window live on the Orin in one folder with the script that makes them, so scheduled tasks and later sessions read the same files; the Mac scratchpad is per session.

## Tried and ruled out
- Reading "m06 took 2 model turns but the scheduler DB has no `turn` rows" as a wiring defect: both turns ran in the old m06 process, before the roll reached it. After the restart, the `turn` rows matched the model turns one for one (2026-12-12, flag 1).
- Suspecting the phase-2 worker (`inference_worker.execute` builds a bare `OrinAdapter` with no `inference_scheduler`): only `official_client.py` prepares the rollout runtime; the fleet's `players.py` never does, so the fleet's model calls go through `_chat_unadmitted` and the queue.

## Watch out
- `inference_worker.execute` really does skip the scheduler. If the rollout runtime is ever used for fleet turns, flag 1's queue will not see them.
- Hard-coded epoch constants: compute them with `calendar.timegm`, never by hand. A wrong one silently widens a "since" window (one was 2 h early on 2026-12-12 and caught before a reading used it).
- Unit logs rotate at 8 MB and can rotate more than once in a 24 h window; pick the rotated files by mtime newer than the marks file, oldest first.
