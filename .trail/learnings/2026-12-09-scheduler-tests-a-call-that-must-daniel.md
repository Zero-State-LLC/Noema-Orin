---
title: "Scheduler tests: a call that must succeed never gets a tight deadline on the real clock"
author: Daniel
date: 2026-12-09
branch: fix/stall-probe-off-deadline
id: l-06bb83cc
scope: repo
status: active
src: agent
touches:
  - src/noema_orin/inference_scheduler.py
  - tests/test_t2_inference_scheduler.py
---

## Decided
- Measuring a call never spends that call's deadline. The first stall snapshot is taken before the deadline is set.
- In scheduler tests, a call that is meant to succeed gets a generous deadline (FAST's 5 s). A call that is meant to miss can keep a tight one, or use a fake clock. Use a fake clock when the test is about timing.

## Tried and ruled out
- 50 to 200 ms deadlines on the real clock for calls that must succeed. They flaked twice on loaded CI runners. In 48175827065 the enqueue commit outlasted the deadline. In 48401343294 the Linux-only stall snapshot sat inside a 50 ms deadline.

## Watch out
- The stall probe is on by default only where /proc/schedstat exists. So Linux CI runs scheduler code that the Mac skips, and a timing flake may show on one CI leg only.

In the code: src/noema_orin/inference_scheduler.py run() (stall_first before `now`); tests/test_t2_inference_scheduler.py test_the_stall_probe_never_spends_the_calls_deadline and SummaryTests; one snapshot costs p50 0.5 ms, max 2.4 ms on the Orin.
