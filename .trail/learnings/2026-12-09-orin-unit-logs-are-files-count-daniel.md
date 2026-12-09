---
title: "Orin unit logs are files: count from ~/noema-players/logs, never journalctl"
author: Daniel
date: 2026-12-09
branch: docs/cw3-deploy-runbook
id: l-da5460c3
scope: repo
status: active
src: agent
touches:
  - docs/handoff/NEXT.md
  - docs/handoff/V1-FLAG-WINDOWS.md
---

## Decided
The residents (noema-player@mXX) and maint (noema-maint-patrol) set StandardOutput/StandardError=append:%h/noema-players/logs/%N.log, so their turn lines, start lines and tracebacks are only in those files. Runbooks count from the files: mark each log's byte size before a roll, then count lines written after the mark, adding the rotated `.1.gz` tail when the file shrank (noema-logrotate copies then truncates at 8 MB). The snippet is in docs/handoff/V1-FLAG-WINDOWS.md "Counting log lines", tested on the Orin.

## Tried and ruled out
`journalctl --user -u noema-player@*` — it returns 0 lines for these units (OBSERVED 2026-12-09: 0 turn lines in the journal in 1 h vs ~1,800 in the file). V1-FLAG-WINDOWS.md (#456) shipped with journalctl checks that would always have read 0, so "flag on" would have looked like "flag off".

## Watch out
The dashboard has no StandardOutput line, so it does log to the journal. RECOVERY-HISTORY-2026-12-05.md already noted "journalctl --user has no journal on Orin"; check a unit's StandardOutput before writing any log check.
