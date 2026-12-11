# Install receipt: the transition-log archive on the Orin's NVMe (D-157), 2026-12-11

This records the one-time copy of every rotated transition-log segment to `~/noema-archive/transitions/` and the install of the hourly timer that keeps copying them. Recorded in D-157; source merged as #490 (`69f3881`).

- **Evidence label.** `OBSERVED` file and unit facts: hashes, counts, modes and unit state. The archive's rows are `TELEMETRY`, as in `mind/`.
- **Authorization.** The owner's words: "Yes, archive them", then "yes should kep the archive on the orins nvme drive", then "Yes, go ahead" to merging #490 and installing the timer once CI was green.
- **Inside the step 3 soak.** Nothing here touches a Controller, an env file or anything the soak measures. The residents' start times are unchanged (below).
- **Captured.** 2026-12-11, 18:40 to 19:04Z, by an attended session over `ssh -o BatchMode=yes orin`, with stdin from `/dev/null`. No env file, token or row content was printed.

## Before

- Each Controller kept only its newest 32 segments (`NOEMA_TRANSITION_LOG_KEEP`, D-078). The oldest kept segment was number 50 for m01 (from 2026-12-06T14:09) and number 96 for m03 (from 2026-12-08T00:22). Segments 1 to 49 and 1 to 95 had already been pruned.
- No copy of the transition logs existed anywhere.

## Steps, in order (UTC)

1. **The one-time copy (18:40Z).** `cp -n -p` of every `transitions-NNNNNN.jsonl.gz` in `~/noema-players/*/mind/` into `~/noema-archive/transitions/<member>/`, under `umask 077`, at `nice -n 19 ionice -c3`.
   - 213 segments: 32 each for m01 to m06, and 21 for `maint`. 333 MB.
   - All 213 compared equal to their sources with `cmp` (0 differ), and all passed `gzip -t`.
   - Directories `700`, files `600`.
2. **A dry run of the script (18:53Z).** `deploy/jetson/archive-transitions.py` from the branch, run from `/tmp` with Python 3.12.3, then removed. It read all 213 as `already` and copied 0. No `.part` was left.
3. **#490 merged (19:03:42Z)** as `69f3881`, squash, pinned to head `62396db`. All 17 checks passed; the repository review gate was skipped, as on #489. No check is marked required.
4. **The install (19:04Z).** The three files were taken from `69f3881` with `git show` and copied:

   | File on the Orin | sha256 |
   |---|---|
   | `~/noema-orin-src/deploy/jetson/archive-transitions.py` (mode 755) | `4d01162f91aefec127f8303c84bdbde4b67785cca20a8face38038453b4da5aa` |
   | `~/noema-orin-src/deploy/systemd/noema-transition-archive.service` and `~/.config/systemd/user/noema-transition-archive.service` | `de553bb5d6ae5719025bb37a2dc5f6ff383a062a80fe5f4219a2166813b586b4` |
   | `~/noema-orin-src/deploy/systemd/noema-transition-archive.timer` and `~/.config/systemd/user/noema-transition-archive.timer` | `9c24f29b484acc2d32c4e37c5902dc0787d954e534a0371fd4e4b603e04040c2` |

   Each matches the file at `69f3881`. Only these three files changed in `~/noema-orin-src`; the next deploy's rsync brings the same bytes from `main`.
   Then `systemctl --user daemon-reload` and `systemctl --user enable --now noema-transition-archive.timer`.
5. **The first service run (19:04:16Z).** `systemctl --user start noema-transition-archive.service`: `Result=success`, `ExecMainStatus=0`.
   - The log line (`~/noema-players/logs/transition-archive.log`, mode 600): `status: ok`, `copied: 2`, `already: 211`, `kept_apart: 0`, `vanished: 0`, `skipped: 0`, `free_gb: 300.0`.
   - The 2 copies are the segments m03 and m04 rotated after the one-time copy. Their archives now hold 33 segments each, one more than `mind/` keeps.

## After

| Item | State |
|---|---|
| Timer | `enabled`; last run 19:04:16Z; next run 20:03:08Z, then hourly |
| Archive | 215 segments, 336 MB: m01, m02, m05, m06 32 each; m03, m04 33 each; `maint` 21. No `.part` files |
| Free space on `/dev/nvme0n1p1` | 301 GB of 467 GB |
| Residents | All 7 units `active`. `ActiveEnterTimestamp` unchanged from the D-156 roll: m01 03:47:13Z, m02 03:47:53Z, m03 03:48:39Z, m04 03:49:15Z, m05 03:50:15Z, m06 03:51:26Z, `maint` 03:52:41Z |
| Capture, KEEP, env files | Unchanged |

## Update: the goal planner's capped logs (D-158), 19:16 to 19:21Z

The same timer now also archives `mind/goal_boundaries.jsonl` and `mind/goal_proposals.jsonl`. Each is capped (1 MB and 256 KB) and keeps only its newest half past the cap. Source merged as #492 (`b798d4a`).

- **Authorization.** The owner's "go" (D-158). The owner then answered "Keep them on Orin": these logs never leave the Orin, and the archive is on the Orin.

1. **A one-off run before the merge (19:16:27Z).** The branch's script (sha256 `5f8a933e…`, the same bytes that merged) ran from `/tmp`, under `umask 077` at `nice -n 19 ionice -c3`, then was removed. It wrote into the real archive, because m03's boundary log was 585 KB after 18 h and would start trimming within about a day.
   - `already: 213`, `copied: 0`, `lines: 818`.
   - Boundary lines: m01 99, m02 100, m03 322, m04 100, m05 99, m06 98, `maint` 0. Each equals the live file's line count.
2. **#492 merged (19:21:17Z)** as `b798d4a`, squash, pinned to head `221429c`. All 17 checks passed; the repository review gate was skipped. No check is marked required.
3. **The install (19:21Z).** Taken from `b798d4a` with `git show`:

   | File on the Orin | sha256 |
   |---|---|
   | `~/noema-orin-src/deploy/jetson/archive-transitions.py` (mode 755) | `5f8a933ef5954e58ec979f29c8652282a81418636870ac6422c6b433ddc6ec29` |
   | `~/noema-orin-src/deploy/systemd/noema-transition-archive.service` and `~/.config/systemd/user/noema-transition-archive.service` | `884e4749bfc85fb65e0053cfcf3b0a8fea134ff3c9dd69ee940a006fc23b2838` |
   | `noema-transition-archive.timer`, both places (unchanged) | `9c24f29b484acc2d32c4e37c5902dc0787d954e534a0371fd4e4b603e04040c2` |

   Then `systemctl --user daemon-reload`. The timer stayed enabled.
4. **One service run (19:21:36Z).** `Result=success`, `ExecMainStatus=0`. The log line: `status: ok`, `already: 213`, `copied: 0`, `lines: 2` (two new m03 boundary lines since 19:16Z).

| Item | State at 19:22Z |
|---|---|
| Archived boundary lines | m01 99, m02 100, m03 324, m04 100, m05 99, m06 98. Each equals the live file |
| Proposal logs | None, live or archived: no resident has written `goal_proposals.jsonl` |
| Timer | `enabled`; next run 20:00:11Z, then hourly |
| Free space | 301 GB of 467 GB |
| Residents | All 7 `active`, `ActiveEnterTimestamp` unchanged (as above) |

## Checking it later

```bash
ssh -o BatchMode=yes orin 'systemctl --user list-timers noema-transition-archive.timer --no-pager; tail -1 ~/noema-players/logs/transition-archive.log' < /dev/null
```

A healthy hourly line has `status: ok`, and `vanished` at 0. Its `lines` counts the goal-log lines appended that hour. `low_space` (exit 3) means under 20 GB free; nothing was written.

## Rollback

`systemctl --user disable --now noema-transition-archive.timer`. The archive stays. Deleting from it needs the owner.
