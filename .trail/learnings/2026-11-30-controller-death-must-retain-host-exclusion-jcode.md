---
title: Controller death must retain host exclusion until worker exit
author: Jcode
date: 2026-11-30
branch: feat/living-civilization-rollout
id: l-0070105b
scope: repo
status: active
src: agent
touches:
  - src/noema_orin/inference_deadline.py
  - src/noema_orin/inference_worker.py
  - src/noema_orin/host_admission.py
---

## Decided
The standalone inference worker must monitor a dedicated owner EOF pipe and its own absolute monotonic deadline, independent of Controller cleanup. RolloutRuntime passes one duplicate of the held host flock through exec. Closing Controller descriptors must not release exclusion while the local worker still executes. Linux parent-death signaling supplements the portable pipe and deadline, with a post-registration parent PID check.

## Tried and ruled out
Parent finally kill/reap bounded normal returns but failed actual Controller SIGKILL: independent real TCP tests found local worker execution continuing after host admission reopened. A stopped Controller also cannot enforce a parent-only deadline. Do not relabel this local orphan as residual remote GPU work or remove the host-lock assertion.

## Watch out
Actual-process qualification needs process start identity, not kill(pid,0). Linux cmdline can clear and a leader can become zombie while another exiting thread retains descriptors. Check remaining task states and do not require exclusion after actual termination. Keep the original total deadline, disclose Docker bind-mount import latency, and distinguish local termination from remote backend cancellation. SOURCE qualification does not authorize publication, installation, restart or activation.
