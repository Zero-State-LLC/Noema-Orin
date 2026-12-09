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
---

## Decided
`process_identity.identity` (T-13, D-141) uses only the `ps` start time on Darwin, not the command. An unreadable process table raises `IdentityUnknown` and is never taken as death; only a successful read showing no process, a zombie or a different start identity confirms exit.

## Tried and ruled out
Copying the owner-death test helper (stat, lstart and command) into src: a framework Python (`sys.executable` is the stub that re-execs Python.app) shows a different command for the same live PID for a moment after `Popen` returns. A worker identity recorded at spawn then read as "gone" while the worker still ran, and the reaper wrote FAILED early (caught by the owner-death test with a SIGSTOPped worker).

## Watch out
Any identity that includes the command line can change across exec for the same live process. Exec never changes the start time, and Darwin PIDs wrap only after 99,999 spawns, so a same-second reuse is not a practical case.
