---
title: "Goal targets failed at the request, not the rule: only the observation can ground a target"
author: Daniel
date: 2026-12-18
branch: fix/goal-target-grounding
id: l-b3e0afa8
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/agency/EVALUATION.md
  - docs/agency/GOAL-PLANNER.md
  - docs/handoff/NEXT.md
  - docs/handoff/V1-FLAG-WINDOWS.md
  - src/noema_orin/goal_planner.py
  - src/noema_orin/goal_replay.py
---

## Decided
The archivist's and custodian's goal proposals were rejected for their target under every T-9 model. Counts on the Orin showed every captured case of both roles has a target the live validator accepts, named by the observation, and that no fact names any world ID. So the fix went in the request (prompt version 2: target slots pinned to grounded world IDs, plus slot and observation-cite guidance), and the validator stayed as it was, keeping T-9's rates as the baseline.

## Tried and ruled out
Relaxing the validator so an observed target counts without the observation's cite. It would have changed what T-9 measured, and the cite is the rule's evidence trail. Re-running the goal replay against the residents' server to see the replies: the replay refuses :8081 (R10), and #337's native run was measuring the fleet.

## Watch out
Facts never carry world IDs in live data, though the test fixtures do, so fact grounding is exercised only in tests. The replay keeps no replies; `target_detail` now counts the cause of each target rejection instead. The validator accepts any observed world ID as a REPAIR_INFRA target, players and contracts included. `grounding_candidates` returns too many values on purpose (a trailing full stop included), so never offer its output to a model unfiltered.

In the code: `goal_planner.target_candidates`, `goal_schema(target_ids=, target_rooms=)`, `target_failure`, `PROMPT_VERSION`; the counts-only scripts are in docs/evidence/goal-target-grounding-2026-12-18/.
