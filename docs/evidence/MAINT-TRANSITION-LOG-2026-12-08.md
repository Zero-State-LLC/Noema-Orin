# Receipt: transition log on for `maint`, 2026-12-08

CW-3 (#425), the step before the "before" window. `maint` now writes a transition log like the six residents, so CW-2's measures cover all seven fleet Controllers. Recorded in D-134. The cycle-wait rule stays off.

- **Evidence label:** `OBSERVED` deployment facts (unit file, process environment, files on disk). Turn lines and transition rows are `TELEMETRY`.
- **Authorization:** the owner's words, verbatim: "Yes, turn it on". The question was "Turn on maint's transition log on the Orin?". It is recorded in the repo state machine (`APPROVED`, 2026-12-08T20:30:16Z).
- **Captured:** 2026-12-08, 20:30 to 20:35Z, over `ssh -4 -o BatchMode=yes orin` (stdin from `/dev/null`). Env files were read for key names only, except the new file, which holds no secret.

## What changed

| Item | Before | After |
|---|---|---|
| Source (`~/noema-orin-src`) | `1114be6` | `1164267` (#430 and #431). `rsync -rc` changed 8 files: docs, the `maint` unit and one test. No file under `src/` changed, so the installed package was not reinstalled. |
| Installed `~/.config/systemd/user/noema-maint-patrol.service` | the version without `maint-overrides.env` | `deploy/systemd/noema-maint-patrol.service` at `1164267`, then `systemctl --user daemon-reload`. `systemctl --user cat` equals the repo file. |
| `maint`'s env files, in load order | `maint.env`, `memory-sync.env` (optional) | `maint.env`, `memory-sync.env` (optional), `maint-overrides.env` (optional) |
| `~/.config/noema-orin/maint-overrides.env` | absent | mode `0600`, one comment line and `NOEMA_TRANSITION_LOG=1` |
| `maint` process | PID 3432857, from 11:54:44 PST | PID 3453167, from 12:30:46 PST, 0 restarts |
| `NOEMA_*` flags in `maint`'s environment | none of `NOEMA_TRANSITION_LOG`, `NOEMA_CYCLE_WAIT`, `NOEMA_CONSEQUENCE_SHADOW` | `NOEMA_TRANSITION_LOG=1` only |
| `~/noema-players/maint/mind/transitions.jsonl` | absent | written. First row `ts` 1796761938 (20:32:18Z), cycle 24670, WAIT from `idle_skip`. |

Backups: `~/backups/noema-maint-patrol.service.pre-d134` (the old unit) and `~/backups/noema-orin-src.1114be6.20261208` (the source).

The restart was `UNITS="noema-maint-patrol" deploy/rolling-restart.sh --apply` under `nohup`. It logged a fresh turn, then `[rolling-restart] done`. Its log is `~/backups/rolling-restart.maint-d134.20261208T203045Z.log`.

## Checks (20:32 to 20:35Z)

- **Nothing else restarted.** m01 to m06 and the dashboard kept their PIDs from the 1114be6 deploy (3428682, 3429301, 3430333, 3431034, 3431571, 3432217 and 3428567). The model servers kept 3219861 and 2630693. Every unit shows 0 restarts.
- **`maint`'s first turn** after the restart was a WAIT from `idle_skip`, with 0 tracebacks.
- **CW-2 sees `maint`.** `scripts/cycle_rate.py` on the Orin now gives `members_without_logs: []`, and all seven Controllers under `members_seen`. In the open cycle 24670, six of seven have WAITed: m01, m02, m03, m05, m06 and `maint`. m04 has not (#426).
- **Retention.** A row carries the full observation. The residents' rows average 47 to 75 kB (m01, m04), and their 32 kept segments reach back 81 to 116 h (m01, m04, m06). `maint`'s first row is 92 kB, in the same range. So a 24 h window fits (`INFERRED` for `maint` until it has rotated).
- **MemAvailable:** 3,684,940 kB.

## The "before" window

From 2026-12-08T20:32Z to 2026-12-09T20:32Z, with every Controller on `1164267`'s code and the rule off. Read it with:

```bash
~/noema-players/.venv/bin/python ~/noema-orin-src/scripts/cycle_rate.py \
  --window 2026-12-08T20:32:00Z 2026-12-09T20:32:00Z
```

Any restart inside the window goes in `--exclude`.

## Rollback

```bash
# on the Orin
rm ~/.config/noema-orin/maint-overrides.env
UNITS="noema-maint-patrol" ~/noema-orin-src/deploy/rolling-restart.sh --apply
```

The unit line is optional (`EnvironmentFile=-`), so removing the file is enough. To restore the old unit too, copy `~/backups/noema-maint-patrol.service.pre-d134` back and run `daemon-reload`.
