---
title: "The turn deadline must outlast one goal call: the scheduler never cancels a running call"
author: Daniel
date: 2026-12-25
branch: docs/scheduler-queue-wait-note
id: l-f4d19500
scope: repo
status: active
src: agent
touches:
  - src/noema_orin/inference_scheduler.py
  - docs/agency/INFERENCE-SCHEDULER.md
  - docs/handoff/V1-FLAG-WINDOWS.md
---

## Decided
- The Orin's turn deadline is 12 s (D-196), longer than the 10 s goal deadline (D-192). The scheduler runs one call at a time and never cancels a running one, so a turn call that arrives during a goal call waits for it.

## Tried and ruled out
- A 5 s turn with a 10 s goal: Flag 4's first window rolled back on 3 of 20 turn misses. Two of them waited behind goal calls (D-195). All 13 speech calls finished, so grounded speech was not the cause.

## Watch out
- Before raising any class's deadline, check every shorter deadline that can wait behind it. `survival` stays at 2 s and missed 8 of 28 in that window for the same reason.
- Only `local_first` calls use the scheduler. Maint is `cloud_first`, so a class can be quiet for real: count `"source": "model"` per unit before calling it a gap.
- To attribute a miss, read `sched_v1` aggregates: each miss's queue wait, and which calls overlapped it. Read them within 24 h, because finished rows are deleted after a day.

In the code: src/noema_orin/inference_scheduler.py (`DEFAULT_LIMITS`, `class_limits`, `run`).
