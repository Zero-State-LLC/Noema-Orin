---
title: "The engine's material lots have no id or quantity, so the outcome journal never credits a lot it gained"
author: Daniel
date: 2026-12-18
branch: test/quartermaster-isolation-355
id: l-14670095
scope: repo
status: active
src: agent
touches:
  - docs/handoff/NEXT.md
  - src/noema_orin/outcome_memory.py
---

## Decided
Left as a pinned gap, not fixed, on 2026-12-18 (#355 isolation test). Fixing it changes the useful_outcomes counting rule behind D-167's baseline, so it waits for the owner.

## Watch out
- The Noema engine sends a material lot as {material, grade, amount, origin_room_id} and merges lots by material and grade. It never sends lot_id or quantity (Noema main 239b5bd6: workers/noema/src/lots.ts, world-actions/observation.ts).
- The observation lists only open listings with fills left, so a sold-out listing disappears instead of showing 0 fills. A test fixture that keeps it at 0 fills earns credit the live world would not.
- TRADE credit is also not bound to the listing the proposal named: any listing's lost fill, new item, new lot or settled trade row in the room counts.

## In the code
- src/noema_orin/outcome_memory.py: _classify_useful_outcome's CRAFT and TRADE branches index lots by "lot_id" and read "quantity"; the _snapshot allowlist keeps neither "amount" nor "grade".
- tests/test_quartermaster_isolation_355.py pins both gaps (test_known_gap_*); flip them when fixing.
- docs/evidence/QUARTERMASTER-ISOLATION-355-2026-12-18.md has the details.
