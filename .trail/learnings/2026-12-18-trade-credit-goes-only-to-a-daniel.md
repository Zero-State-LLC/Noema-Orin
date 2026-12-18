---
title: "Trade credit goes only to a trade the Player is a party to, and lots are keyed by material and grade"
author: Daniel
date: 2026-12-18
branch: fix/trade-credit-and-lots-355
id: l-30cfc7fa
scope: repo
status: active
replaces: l-14670095
src: agent
touches:
  - DECISIONS.md
  - docs/evidence/QUARTERMASTER-ISOLATION-355-2026-12-18.md
  - docs/handoff/NEXT.md
  - src/noema_orin/outcome_memory.py
  - src/noema_orin/typed_memory_writers.py
  - tests/test_quartermaster_isolation_355.py
---

## Decided
Fixed on 2026-12-18 by the owner's call (D-179), replacing the earlier "left as a pinned gap" note. trade_completed counts a purchase from the listing the proposal named, a sale from a listing the Player owns, the trade it accepted, a settled trade row it is a party to, or its own new listing. Lots are keyed by material and grade and read by amount.

## Tried and ruled out
- Crediting any listing's lost fill, or any new item or lot, on a TRADE turn: it credited another Player's purchase to whoever happened to propose a trade.
- Counting a settled trade from its row's COMPLETED status alone: the engine projects only OPEN trades, so a settled trade leaves the observation instead.
- Counting a Player's own listing that leaves as a sale: it may have been unlisted.

## Watch out
- The engine sends a lot as {material, grade, amount}, merged by material and grade, with no lot_id or quantity. It lists only open listings with fills left (Noema main 239b5bd6: workers/noema/src/lots.ts, world-actions/observation.ts).
- A test fixture that keeps a sold-out listing at 0 fills, or a lot with a lot_id, does not look like the live world.
- Journal rows written before D-179 have no "trade" field and bind to their target alone.

## In the code
- src/noema_orin/outcome_memory.py: _trade_completed, _trade_ref, _lot_amounts; note() keeps "trade"; _FIELDS keeps owner_id, proposer_id, counterparty_id, amount, grade.
- tests/test_trade_credit_355.py and tests/test_quartermaster_isolation_355.py.
