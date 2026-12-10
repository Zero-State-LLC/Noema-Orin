---
title: "Linux shows a dying worker as running after its lock is gone, and a reaped zombie as X after Z"
author: Daniel
date: 2026-12-10
branch: claude/gracious-goldwasser-10ac55
cost: { minutes: 24, tokens: 371164 }
id: l-f62e4341
scope: repo
status: active
src: agent
touches:
  - tests/test_inference_owner_death.py
  - src/noema_orin/process_identity.py
---

## Decided
The owner-death test's Linux oracle reads every task's state and flags. Z and X (and old x) both mean exit is complete: while its reaper releases a zombie, /proc shows X *after* Z. "Could still execute" means some task is neither Z/X nor flagged PF_EXITING (0x4). The kernel drops a flock when the last thread closes the shared file table in do_exit, and that thread still shows R or D until it becomes a zombie. Every thread sets PF_EXITING on entering do_exit, before that table can close. Because PDEATHSIG kills the worker within moments of owner death, the Linux leg first proves from /proc/<pid>/fdinfo that the worker itself holds the flock.

## Tried and ruled out
The brief assumed a slow scheduler missing the .8 s deadline plus .5 s allowance. Both CI failures took 0.08 s and 0.19 s, nowhere near the 1.3 s bound. A longer bound would not have helped. Repro in a 4-CPU Linux arm64 container: the old test failed 4/100 idle and 17/400 under 8 CPU burners. A separate poller saw Z, then X, then gone in 183 of 3000 reaps.

## Watch out
Never re-read process state after the observation that ended a wait, and never take one unreadable task (ESRCH) for the whole process. The old helper did both, giving a flip and a false "terminated". The product's `process_identity.identity` also reads a leader in X as running, but that fails closed: it only delays `confirmed_gone`.

In the code: tests/test_inference_owner_death.py (`linux_tasks`, `linux_identity`, `linux_executing`, `linux_holds_flock`, `LinuxProcOracleTests`); src/noema_orin/process_identity.py.
