---
title: Session-end receipts need their original goals after agenda refresh
author: Daniel
date: 2026-11-30
branch: feat/persistent-agency-foundation
id: l-429dc846
scope: repo
status: active
src: agent
touches:
  - docs/agency/SECURITY.md
  - docs/agency/SPEC.md
  - src/noema_orin/agenda.py
  - src/noema_orin/orin_adapter.py
  - src/noema_orin/rsi.py
---

## Decided
- Preserve journal-bound original goals outside the five runnable agenda slots because the official client's cumulative receipts arrive only after a whole session. Normal refresh and expiry can otherwise erase the original step before an accepted pre-expiry action is reconciled.
- Keep this bounded receipt history in the existing agenda file. Match its limit to the journal session limit, retain only successfully journaled final proposals, preserve original expiry and scope checks, and coalesce restored duplicate IDs so current and historical copies cannot diverge.
## Tried and ruled out
- Relying only on the tail of terminal goal history failed the refresh sequence 1, 50, 100: newer expired goals preceded older retained records in the list, so tail truncation selected the wrong age. Correct recency ordering alone cannot preserve every goal through a long session.
- Increasing runnable goal capacity or inventing a mid-session settlement callback would change scheduling or claim a client capability that does not exist. Receipt history must not make expired work actionable or infer settlement.
## In the code
- src/noema_orin/agenda.py: AgendaManager.retain_for_receipt, receipt_steps, mark_progress and refresh.
- src/noema_orin/orin_adapter.py: OrinAdapter.decide retains only after OutcomeJournal.note returns a receipt ID.
- src/noema_orin/rsi.py: save_agenda preserves bounded receipt_steps in agenda.json.
- tests/test_receipt_retention.py: assertion-red reproduction, persistence, boundedness, exact-once completion and scope/unknown controls.
