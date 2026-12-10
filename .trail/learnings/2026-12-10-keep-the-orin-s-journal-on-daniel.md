---
title: "Keep the Orin's journal on the NVMe, not in RAM"
author: Daniel
date: 2026-12-10
branch: docs/orin-logs-nvme
id: l-73be822d
scope: repo
status: active
replaces: l-b3fa75de
src: agent
touches:
  - DECISIONS.md
  - docs/handoff/CW3-AND-DEPLOY-WINDOWS.md
  - docs/handoff/NEXT.md
  - docs/handoff/V1-FLAG-WINDOWS.md
---

## Decided
The Orin's system journal is persistent on the NVMe (`/var/log/journal`, capped at 4 G), by the owner's choice (D-148). In RAM (`/run/log/journal`) it took about 150 MB of the 7.5 GB the GPU shares, and llama-server's INFO flood wrapped it in about 3.5 h, so Wi-Fi drops vanished before a receipt could read them. llama-server's own output belongs in a rotated file under ~/noema-players/logs, not in the journal.

## Tried and ruled out
Reading a window's network events back from a RAM journal at the end of a 24 h window. It wraps silently, and a query past its start returns nothing, with no error. Drops before 2026-12-10 07:33Z exist only in the Mac's capture log (~/noema-release-evidence/cw3-after/wifi-events.log).

## Watch out
- `ForwardToSyslog=yes` copies the whole journal to `/var/log/syslog`, and the Orin has no logrotate, so that file grows without bound. Turn the forward off rather than install a second rotation.
- The llama-server unit is not in the repo (`~/.config/systemd/user`). Change it with a drop-in.

In the code: docs/handoff/CW3-AND-DEPLOY-WINDOWS.md 2d, "First, llama-server's output off the journal"; DECISIONS.md D-148.
