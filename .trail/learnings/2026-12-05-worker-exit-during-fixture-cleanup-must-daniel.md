---
title: Worker exit during fixture cleanup must not hide the original failure
author: Daniel
date: 2026-12-05
branch: fix/owner-death-cleanup-race
id: l-b7483d3b
scope: repo
status: active
src: agent
touches:
  - docs/handoff/NEXT.md
  - tests/test_inference_owner_death.py
---

## Decided
Catch only ProcessLookupError when signalling the identity-matched worker during test cleanup. Worker exit can occur after the identity check; that expected race must neither replace a safety assertion failure nor interrupt remaining cleanup. Keep other signal errors visible.

## Tried and ruled out
An unchanged main CI retry passed, but did not fix the race. A deterministic injected exit reproduced an original AssertionError being replaced by ProcessLookupError. Do not relax termination deadlines or host-exclusion assertions to address cleanup.

## Watch out
A cleanup traceback can mask an earlier assertion, so the first CI attempt cannot establish that its safety assertions passed. This test-only fix does not resolve earlier pre-upload timeouts or termination timing failures and does not authorize runtime changes.

In the code: tests/test_inference_owner_death.py cleanup_worker and WorkerCleanupTests; main CI run 47580103171 attempt 1, ARM Python 3.12.
