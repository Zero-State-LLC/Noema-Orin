---
title: "Do not run the T-6 offline replay on the Orin until its loader streams, and time keepalive drops by turn order"
author: Daniel
date: 2026-12-13
branch: docs/v1-flag-1-receipt
id: l-26a8d945
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/evidence/V1-HARDWARE-QUALIFICATION.md
  - docs/evidence/v1-hardware-qualification.json
  - docs/handoff/NEXT.md
  - docs/handoff/V1-FLAG-WINDOWS.md
---

## Decided
- The T-6 replay (`--mode offline-replay`) must not run on the residents' Orin until `load_fleet` in `replay_eval.py` stops keeping every member's decoded turns in memory. On 2026-12-13 it reached 3.5 GB of RAM plus 6.0 GB of swap in 11.7 minutes and left the live units 134 MB. It was stopped by PID, and no unit restarted.
- A keepalive drop can be timed although unit logs carry no timestamps: count the `"turn":` lines before each Traceback since the log mark, then take that position in the member's transition-row `ts` list, aligned from the end. The counts matched to within one row on all seven units.

## Tried and ruled out
- A free-memory check before the replay (1.5 GB of MemAvailable). It passed at 2.1 GB and protected nothing, because the six residents' logs are 3.3 GB of raw JSON on a 7.6 GB board.
- Calling every 1011 in a window a Wi-Fi drop because the window holds some Wi-Fi events. Timed one by one, 20 of flag 1's 39 had none near them.

## Watch out
- The scheduler deletes rows after 24 h. A late closing reading loses the window's first hours, so take it on time or save a 24 h summary on the way.
