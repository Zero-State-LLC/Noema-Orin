---
title: "Date D-104 restricted-exit lines by world cycle, read from the unit log files"
author: Daniel
date: 2026-12-11
branch: docs/move-burst-recheck
cost: { minutes: 20, tokens: 257716 }
id: l-93bc4e85
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/evidence/CONSEQUENCE-STAGE2-PACKET-2026-12-08.md
  - docs/evidence/MOVE-REJECTED-BURST-2026-12-09.md
  - docs/handoff/NEXT.md
  - docs/evidence/CYCLE-WAIT-AFTER-2026-12-10.md
  - src/noema_orin/orin_adapter.py
---

## Decided
D-104's `restricted_exit` lines are in the unit log files, which carry no timestamps. Date each one by its `until_cycle` minus 4 (the access duration), matched to the per-day world-cycle range of the transition logs, which do carry `ts`. The world cycle is shared by every member, so any member's log gives the mapping.
## Tried and ruled out
Searching the journal for D-104 lines: the units log to files (`StandardOutput=append`), so the journal holds none of their lines. D-139 read the journal and reported "none since 12-06", which could not have found one. The files held 19 lines, 10 of them in the burst and 1 on 12-10.
## Watch out
A restricted-route offer is an unavailable MOVE offer whose `reason` reads "That route is restricted."; most unavailable MOVE offers say "You do not have enough energy." instead. Count them separately, or a recurrence hides among energy blocks.
In the code: src/noema_orin/orin_adapter.py `_restricted_exits` prints the line; logs at ~/noema-players/logs/<unit>.log plus rotated .gz; evidence in docs/evidence/MOVE-REJECTED-BURST-2026-12-09.md (D-151).
