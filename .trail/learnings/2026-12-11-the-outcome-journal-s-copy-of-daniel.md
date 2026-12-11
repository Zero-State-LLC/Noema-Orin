---
title: "The outcome journal's copy of an observation dropped long lists, so repairs in busy rooms never counted"
author: Daniel
date: 2026-12-11
branch: fix/snapshot-keeps-target
id: l-b461f51a
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/handoff/NEXT.md
  - src/noema_orin/outcome_memory.py
  - tests/test_outcome_memory.py
---

## Decided
A journal snapshot keeps the action's own target when a room's entity list or a scar list is longer than 24 (D-154). Every other long list stays all-or-nothing.

## Tried and ruled out
- Filtering every long list to the target. Contract, listing, inventory and exit lists are read by set difference (new minus old, old minus new). A partial copy on one side and a full one on the other would invent fulfilled contracts, new listings or new items. Only entities and scars are read by target lookup or intersection.
- Reading the zero useful_outcomes as a world with no useful work. The raw observations showed 54 accepted REPAIRs whose target's condition rose. The counter, not the world, was zero.

## Watch out
- When a #355 count reads zero, compare the journal's count with a recount from the raw transition observations before blaming the world or the policy. Keep the recount on the Orin and print counts only.
- The same snapshots decide goal completion (agenda._consequence), so changing them changes behaviour. Deploy such a change outside a measurement window.
- Outcome rows in the transition log carry no ts: they are written when a session ends. Join them to turns by (session, turn), and expect turns of open sessions to have no outcome yet.

In the code: src/noema_orin/outcome_memory.py `_snapshot`, `_TARGET_LISTS`; tests/test_snapshot_long_lists_355.py.
