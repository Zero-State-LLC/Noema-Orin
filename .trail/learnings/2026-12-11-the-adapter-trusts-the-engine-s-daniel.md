---
title: "The adapter trusts the engine's available flag for REFINE and CONVERT; copied engine rules live in engine_rules.py"
author: Daniel
date: 2026-12-11
branch: docs/freeze-specs-pin
cost: { minutes: 23, tokens: 215755 }
id: l-4413f9b0
scope: repo
status: active
src: agent
touches:
  - README.md
  - SPEC.md
  - src/noema_orin/receipts.py
  - tests/test_spec_contract.py
  - ".github/workflows/route-candidate.yml"
  - DECISIONS.md
  - FACTS.md
  - docs/handoff/CROSS-REPO-DRIFT-2026-12-11.md
  - docs/handoff/NEXT.md
  - tests/test_ci_workflow.py
---

## Decided
- Copied engine rules live in `src/noema_orin/engine_rules.py`, pinned to one Noema commit (`ENGINE_PIN`, `acfac76f`), each value with its engine file:line (D-160). Change a value and the pin together, with a D-entry.
- REFINE and CONVERT follow the engine's `available` like every other verb. Since Noema #990 the engine checks the reconciled lots and the hold, so `_convert_has_material` and `_refine_has_sound` were retired.
- The Noema-Specs source pin `619d0674` is frozen as the historical approval pin (D-161); the current vocabulary pin is `e42851f6`.

## Tried and ruled out
- Correcting the D-100/D-102 filters to model item bulk and the cargo rig. The engine already does it exactly, and a second copy is what drifted.
- Bumping `SOURCE_SHA` to current Specs: it would claim alignment with 124 unreviewed Specs commits and change every receipt.

## Watch out
- `cargo_aboard()` and the hold rules ignore item bulk and the cargo rig (+6, so 22). No resident carried either on 2026-12-11; if one starts, model it in `engine_rules.py`.
- A PR body that puts a closing keyword right before an issue reference closes that issue on merge. The nine keywords are close, closes, closed, fix, fixes, fixed, resolve, resolves and resolved, in any case and with or without a colon, so past tense counts. #337 was closed this way twice, against D-124: by #456's "close" and by #497's "closed". Grep a PR body before creating it, and check `closingIssuesReferences` after (D-159).
