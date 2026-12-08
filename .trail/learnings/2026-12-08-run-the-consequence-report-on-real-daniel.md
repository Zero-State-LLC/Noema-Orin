---
title: "Run the consequence report on real rows with the observed-scope streaming reader, on the Orin itself"
author: Daniel
date: 2026-12-08
branch: t11-consequence-stage1
cost: { minutes: 25, tokens: 494046 }
id: l-a1cadbdf
scope: repo
status: active
src: agent
touches:
  - docs/agency/phase2/CONSEQUENCE.md
  - docs/agency/v1/TRAINING-EXPORT.md
  - scripts/consequence-stage1-report.py
  - scripts/export-training-transitions.py
  - src/noema_orin/consequence_eval.py
  - src/noema_orin/training_export.py
  - tests/test_t11_consequence_stage1.py
  - tests/test_t11_training_export.py
  - ".github/workflows/ci.yml"
  - docs/handoff/NEXT.md
---

## Decided
Production transition rows carry no scope metadata (only the Phase II writer adds it), so the strict D-121 reader abstains on every one of them. The report on real rows uses the observed-scope reader instead: world and self are taken from each row, and the other four scope parts are marked UNOBSERVED. It runs on the Orin over ssh, one member at a time, niced and idle-I/O, and prints aggregates only. Rows never leave the device.

## Tried and ruled out
Holding a lean per-turn view of each observation still peaked at 604 MiB RSS on m04 (about 4,200 turns), because each view kept roughly 100 matching affordances. Sharing identical affordance and entity lists between views brought it to 73 MiB, with the same report. The strict loader is also unusable on the Orin for a second reason: it caps input at 160 MB, while a resident keeps about 500 MB of uncompressed rows.

## Watch out
Free pre-flight labels can only change predictions for an action chosen while its affordance was advertised unavailable, because every model key includes the advertised flag. Do not expect them to raise recall on refusals of advertised-available actions. Running new evaluator code on the Orin without deploying works only while the installed consequence.py and transitions.py are hash-identical to the branch. Check that first.

In the code: src/noema_orin/consequence_eval.py (load_observed, model_view, free_labels), scripts/consequence-stage1-report.py.
