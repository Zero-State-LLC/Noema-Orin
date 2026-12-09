---
title: Darwin process identity must not include the command
author: Daniel
date: 2026-12-09
branch: feat/t13-d124-receipts
id: l-4da5785b
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/agency/INFERENCE-SCHEDULER.md
  - src/noema_orin/inference_deadline.py
  - src/noema_orin/inference_scheduler.py
  - src/noema_orin/inference_worker.py
  - src/noema_orin/llm_client.py
  - src/noema_orin/orin_adapter.py
  - src/noema_orin/terminal_reservation.py
  - docs/agency/rollout/offline-gate/rehearsal_gate.py
  - docs/agency/rollout/offline-gate/test_gate.py
---

## Decided
`process_identity.identity` (T-13, D-141) uses only the `ps` start time on Darwin, not the command. An unreadable process table raises `IdentityUnknown` and is never taken as death; only a successful read showing no process, a zombie or a different start identity confirms exit.
- T-13 (D-141) moved the #333 fixture to schema 2. `docs/agency/rollout/offline-gate/rehearsal_gate.py` now accepts schema 1 or 2 and counts FAILED as a terminal proof. Any other schema still fails closed.

## Tried and ruled out
Copying the owner-death test helper (stat, lstart and command) into src: a framework Python (`sys.executable` is the stub that re-execs Python.app) shows a different command for the same live PID for a moment after `Popen` returns. A worker identity recorded at spawn then read as "gone" while the worker still ran, and the reaper wrote FAILED early (caught by the owner-death test with a SIGSTOPped worker).
- Trusting `.agents/machine.py go REVIEW` plus route-candidate as the full gate. Neither runs `docs/agency/rollout/offline-gate`. Only ci.yml's "Synthetic foundation" job runs it, so the PR checks went red on all six matrix legs after both gates were green.

## Watch out
Any identity that includes the command line can change across exec for the same live process. Exec never changes the start time, and Darwin PIDs wrap only after 99,999 spawns, so a same-second reuse is not a practical case.
- Before pushing a change to `src/noema_orin/terminal_reservation.py`, its states or its schema version, run:
  `cd docs/agency/rollout/offline-gate && PYTHONPATH=../../../../src python3 -m unittest discover -s .`
- Also run ci.yml's CLI dry-run step: `PYTHONPATH=src python3 -m noema_orin --profile hosted --fixture fixtures/hosted-look.json --dry-run`.
