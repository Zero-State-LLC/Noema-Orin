---
title: "The Orin's system journal only keeps about three and a half hours"
author: Daniel
date: 2026-12-10
branch: docs/journal-retention
id: l-b3fa75de
scope: repo
status: active
src: agent
touches:
  - docs/handoff/CW3-AND-DEPLOY-WINDOWS.md
  - docs/handoff/V1-FLAG-WINDOWS.md
---

## Decided
Network evidence (wpa_supplicant/NetworkManager events) is captured off the Orin at least every 3 h, into a log on the Mac. Counting on the journal at receipt time is not safe. For CW-3 the capture log is ~/noema-release-evidence/cw3-after/wifi-events.log, filled every 30 min.

## Tried and ruled out
Reading a whole day's Wi-Fi drops from `journalctl` at the end of a 24 h window. On 2026-12-10 at 06:45Z the earliest entry was already from about 03:10Z.

## Watch out
- The journal is volatile (`/run/log/journal`, about 150 MB, 10% of /run).
- llama-server writes about 1,750 lines a minute into it, so it wraps in about 3.5 h.
- A query outside that range returns nothing, with no error.
- Making it persistent or quieting llama-server is a live change, tracked in #470.

In the code: docs/handoff/V1-FLAG-WINDOWS.md, "Telling a network drop from a raise".
