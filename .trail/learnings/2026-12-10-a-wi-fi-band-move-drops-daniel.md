---
title: A Wi-Fi band move drops connections without logging a disconnect
author: Daniel
date: 2026-12-10
branch: docs/band-moves
id: l-cf2883fe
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
The Orin's router moves it between 5 GHz and 2.4 GHz without a disconnect. Each move can time out the units' websocket keepalives, giving a `ConnectionClosedError` 1011 Traceback. Grepping only for disconnects called those a Controller raise. The owner agreed that a band move counts as a network drop and is an exclusion in a receipt (D-149, "Yes, keep it on").

## Tried and ruled out
Telling a network drop from a raise by `CTRL-EVENT-DISCONNECTED` and `activated -> failed` alone. Thirteen band moves in one day logged neither.

## Watch out
- Most band moves add no Traceback. Only those between 11:33Z and 14:33Z on 2026-12-10 matched new 1011s, so a move with no Traceback is normal.
- The router picks its own channels. Its 5 GHz went from 161 to 52 (DFS) around a drop at 05:05Z on 2026-12-10.
- In sed, chain a frequency-capturing substitution to the fallback with `;t;`, or the fallback re-matches and strips the frequency.

In the code: docs/handoff/V1-FLAG-WINDOWS.md "Telling a network drop from a raise", check (2) with `CTRL-EVENT-STARTED-CHANNEL-SWITCH`; docs/handoff/CW3-AND-DEPLOY-WINDOWS.md 1f lists the exclusion spans.
