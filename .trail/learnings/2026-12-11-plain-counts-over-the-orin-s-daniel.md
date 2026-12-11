---
title: "Plain counts over the Orin's transition logs stream rows instead of loading turns"
author: Daniel
date: 2026-12-11
branch: docs/d137-recheck-2026-12-11
cost: { minutes: 11, tokens: 238562 }
id: l-96a94f64
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/handoff/NEXT.md
---

## Decided
A count that needs no model (which turns chose an offer marked unavailable, turns per day, outcome classes) streams each row and keeps only counters and the keys it flagged. Over every retained segment of all seven members it took 61 s at 13.5 MiB peak on 2026-12-11, under nice 19 and ionice idle, inside CW-3's window. The in-memory reader behind cycle_rate and the Stage 1 report holds about 1.9 GB per member, so it is the wrong tool for a plain count.

## Watch out
- Open the live file before the segments, and check the newest segment's mtime afterwards. A rotation during the read can make a segment a copy of the live file and double-count it. A streaming script has no equal-first-line guard unless you add one.
- Join outcome rows to flagged turns by (session, turn). Outcome rows come after their turns, at session end.
- The Orin has no /usr/bin/time. Report peak memory from the script with resource.getrusage, where ru_maxrss is in KiB on Linux and bytes on macOS.
- Send the script on stdin to `python3 -I -` over `ssh -4 -o BatchMode=yes orin`. Nothing is written on the Orin.

In the code: the matcher to copy is `consequence._affordance` (D-137, offer keys first). The 2026-12-11 recount is recorded under D-137 in DECISIONS.md.
