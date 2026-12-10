---
title: "A Traceback in every unit's log at once is usually the Orin's Wi-Fi dropping, not a Controller raising"
author: Daniel
date: 2026-12-10
branch: docs/traceback-shape-check
id: l-ee69bb3b
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/handoff/CW3-AND-DEPLOY-WINDOWS.md
  - docs/handoff/NEXT.md
  - docs/handoff/V1-FLAG-WINDOWS.md
---

## Decided
Steps 2 and 3 treat a `Traceback` as a network drop, not a raise, only when both hold: every one is `websockets` `ConnectionClosedError` 1011 "keepalive ping timeout", and the NetworkManager/wpa_supplicant journal shows a Wi-Fi disconnect in the same window (D-146). Anything else is a raise. `NRestarts` climbing is always a failure. CW-3's own stop rule is the owner's call (#425). On 2026-12-10 its literal trigger fired on 28 of these, from two Wi-Fi drops at 03:15Z and 05:05Z.

## Tried and ruled out
- Reading drop times from the unit logs. Their lines carry no timestamps. Correlate through the journal, or through each member's turn gaps (`noema_orin.cycle_rate.load_turns`, timestamps only): during the 05:05Z drop, every unit stopped for 336–546 s at the same minute.
- `journalctl --since "<UTC time>"` with no TZ. The Orin's clock is America/Los_Angeles, so a UTC time is read as local and the result comes back silently empty.

## Watch out
The Orin is on Wi-Fi, so a drop hits all seven units at once, and each logs 2–5 keepalive Tracebacks as it retries. The same 1011 shape is already in older logs, 7–27 per unit. A rule of "Traceback is 0" will trip on Wi-Fi alone.

In the code: the checks are in docs/handoff/V1-FLAG-WINDOWS.md, "Telling a network drop from a raise". Run `TZ=UTC journalctl ... -t wpa_supplicant -t NetworkManager`.
