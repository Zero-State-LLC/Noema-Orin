---
title: "Token expiry is a visibility problem: check it live at session start and remind the owner on GitHub; keep each re-mint the owner's yes"
author: Daniel
date: 2026-12-24
branch: o4/token-expiry-check
id: l-o4d19300
scope: repo
status: active
src: agent
touches:
  - scripts/token_expiry.py
  - .github/workflows/token-expiry.yml
  - deploy/token-expiry.json
  - src/noema_orin/token_watch.py
  - docs/handoff/O4-TOKEN-REMINT-BRIEF.md
---

## Decided
- O4 (D-193). Run `python3 scripts/token_expiry.py` at every session start; it is read-only and never prints a token. A daily GitHub workflow opens an issue assigned to the owner from 7 days before the expiry in `deploy/token-expiry.json`. Each re-mint still needs the owner's yes (Admin path).
- After every re-mint, run `python3 scripts/token_expiry.py --write-record --decision D-NNN` and commit the record, or the reminder fires at the old date and the session-start check prints DRIFT.

## Tried and ruled out
- Reading `~/noema-players/logs/token-watch.log` as the source. Before D-193 its lines had no time, so the 08:00 UTC line on 2026-12-24 still read EXPIRED after the 09:49 re-mint, with nothing to show it was old. Read the tokens live instead: the Mac copies, or the installed watchdog run over ssh.
- `remint-tokens.py --days 90` as a longer lifetime: the engine caps Admin-issued Controller tokens at 30 days (`workers/noema/src/auth.ts:319-320` at Noema `e1fa9b26`), and no error says so.

## Watch out
- `test_t9_window` used to fail when the checkout's path had a space (shlex quoting). #656 made the test parse the value as systemd does, so a spaced path no longer turns the gate red.
- `cmd | tail` hides cmd's exit code in zsh without pipefail; read the exit code, not the tail.
- Another session can take the next D-NNN while you work. Fetch `main` before pushing, and renumber your entry if it was taken.

In the code: scripts/token_expiry.py (`read_orin`, `find_drift`, `write_record`); .github/workflows/token-expiry.yml; src/noema_orin/token_watch.py (`checked_utc`, `expires_utc`).
