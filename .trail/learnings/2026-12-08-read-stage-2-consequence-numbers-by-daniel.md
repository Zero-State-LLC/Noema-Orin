---
title: "Read Stage 2 consequence numbers by day: a veto trained across a refusal burst blocks good actions after it ends"
author: Daniel
date: 2026-12-08
branch: t11-stage1-report
cost: { minutes: 1, tokens: 2084 }
id: l-58b06b01
scope: repo
status: active
src: agent
touches:
  - scripts/consequence-stage1-report.py
---

## Decided
- Re-measure #194 Stage 1/2 with the per-member report plus a per-UTC-day refusal count. On 2026-12-08 the whole-log refusal share (12.1%) was one MOVE_REJECTED burst on 12-03 to 12-05 (4,254 of 4,451 refusals); from 12-06 it was 0.5%.
- The 2026-12-08 Stage 2 packet recommends "do not veto yet": at REJECT_AT 0.5 the newest-25% holdout gave tp 10, fp 59, fn 14; MOVE had no refusals but 52 false vetoes.

## Tried and ruled out
- Reading the whole-log refusal share against #194's "above about 5%" criterion. It reads "met" only because of an old burst; check the newest sessions and the per-day table.
- Expecting R12 free labels to help broadly. Model keys include the advertised flag, so free labels only inform actions chosen while advertised unavailable; on 2026-12-08 89% of refusals were on actions advertised available. Corrected 2026-12-09 (D-137): the "one verb on one member" change (SUPPLY on m02) was a matcher bug that keyed SUPPLY storage by the energy offer; with the fix, free labels change nothing.

## Watch out
- The engine lists several offers for one command and target (SUPPLY energy, then storage). Match a command to its offer by its arguments' resource, org and office, never by action and target alone, and keep those keys wherever a logged command is cut down (D-137).
- A count-table model trained across a burst keeps predicting refusals in those contexts after the world changes (m06 on 2026-12-08: 50 false vetoes, 0 true). Check the per-day table before trusting a holdout.
- By design, the report CLI's exit code reflects only the canonical holdout: it is 2 when that holdout is NOT_COMPUTABLE, and the printed JSON is still complete. Outcome rows are written at session end, so a session that is still open has no labels.

In the code: scripts/consequence-stage1-report.py (--sensitivity-holdout 0.5, --combine). The per-day pass was a throwaway script that dates turns by row ts and classifies with transitions.about_action, 8 s per member against 60 to 250 s for the report. Results: docs/evidence/CONSEQUENCE-STAGE1-2026-12-08.md and CONSEQUENCE-STAGE2-PACKET-2026-12-08.md.
