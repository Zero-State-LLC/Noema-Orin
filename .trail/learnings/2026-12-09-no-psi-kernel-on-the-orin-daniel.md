---
title: "No PSI kernel on the Orin: stall is measured with named stock counters instead"
author: Daniel
date: 2026-12-09
branch: docs/stall-learning
id: l-c9018ab6
scope: repo
status: active
src: agent
touches:
  - src/noema_orin/stall_measures.py
  - tests/test_stall_measures.py
  - tests/test_t12_qualification_bundle.py
  - docs/evidence/V1-HARDWARE-QUALIFICATION.md
  - docs/evidence/v1-hardware-qualification.json
---

## Decided
- The residents' Orin never runs a PSI kernel. The stock L4T R39.2.2 kernel has no PSI, there is no spare board to qualify one on (owner, 2026-12-09), and the Orin cannot fall back to a good kernel if a new one fails to boot. Stall is measured instead with counters the stock kernel already exposes without root (D-144).
- Each measure keeps its own name. Nothing is named or labelled PSI or "pressure", and a test enforces this.

## Tried and ruled out
- Qualifying a PSI-enabled BSP kernel (#336). It needed a spare board that will not exist, and booting it untested on the residents' Orin risks the whole fleet with no fallback. Closed as not planned.
- Task delay accounting: the kernel is built without it.
- Tracepoint timing of direct reclaim: tracefs is not readable without root. It stays a separate owner decision, only for the case where the counters prove too coarse.

## Watch out
- The hardware-qualification bundle has two halves: the markdown table and the JSON receipt. They must change together. The T-12 test matches the table's rows to the receipt's items by id, and only that test failed on every CI leg when just the table was renamed.
- The work order requires a bundle item for #336. The replacement item kept issue 336.
- A stdlib-only, read-only module can be tried on the Orin before any deploy by piping its source to the venv's Python over ssh. Nothing is installed or written. Use this only for modules that read and print.

In the code:
- src/noema_orin/stall_measures.py, tests/test_stall_measures.py, tests/test_t12_qualification_bundle.py
- docs/evidence/V1-HARDWARE-QUALIFICATION.md and docs/evidence/v1-hardware-qualification.json (row and item `stall-measures`)
- To try it on the Orin: ssh -4 -o BatchMode=yes orin '~/noema-players/.venv/bin/python - sample --interval-s 3 --count 3' < src/noema_orin/stall_measures.py
