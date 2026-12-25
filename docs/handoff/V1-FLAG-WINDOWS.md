# v1 flag windows (step 4, #393) and #337's native run

The owner approved these on 2026-12-09: D-140 step 3 for the flags, and D-142 for the native run's store limit. The owner's words were "Yes, approve all seven" and "Yes, 100,000 limit for the native run".

This page is the exact procedure. Flag 1 has been on since 2026-12-12T04:44Z (D-167). Its window is closed and it stays on (D-171, [receipt](../evidence/V1-FLAG-1-2026-12-13.md)). The native run ended cleanly (D-181). [Flag 2](../evidence/V1-FLAG-2-2026-12-20.md) stayed on (D-185). [Check-in B](../evidence/T9-BAKEOFF-2026-12-21.md) missed the Archivist threshold. The [version 4 repeat](../evidence/T9-GOAL-V4-2026-12-21.md) cleared both conditions (D-187). The [Flag 3 window](../evidence/DEPLOY-794bf4f-2026-12-21.md) opened under D-188, and Flag 3 [stayed on](../evidence/V1-FLAG-3-2026-12-22.md) (D-190). The goal deadline went to 10 s (D-192). Flag 4's window opened on 2026-12-24 at 13:41:27 UTC (D-194) and rolled back on turn misses (D-195, [receipt](../evidence/V1-FLAG-4-2026-12-25.md)). The turn deadline went to 12 s, and the second run opened on 2026-12-25 at 04:20:45 UTC (D-196).

- **When.** Step 4 starts after steps 1 to 3: CW-3's after window, the deploy of `main` with client 0.3.7, and the 24 h #355 soak. That deploy carries T-13 and `receipts-summary` (#453, #454).
  - **Flag 1 starts when the soak's 24 h end,** if health is clean: every unit active with `NRestarts` unchanged, and every Traceback a network drop, told apart as in "Telling a network drop from a raise" below.
  - **The soak's verdict does not gate it.** An unexplained `ZERO` gets its own #355 investigation.
  - **It does not wait for the owner.** An agent session starts it and watches its stop rules (D-153).
- **One change at a time.** Each flag gets its own 24 h window. No window overlaps another, and nothing else changes during one.
- **Order** (D-178 sets what runs without asking; NEXT.md has the chain):
  1. flag 1, the scheduler;
  2. the T-9 window ([T9-BAKEOFF-WINDOW.md](T9-BAKEOFF-WINDOW.md)): done 2026-12-18 (D-172, [receipt](../evidence/T9-BAKEOFF-2026-12-18.md));
  3. #337's native run, so its 24 h run unbroken (D-153 swapped these two; neither depends on the other);
  4. the deploy of `main` with D-175 and D-177, so goal boundary cases record `goal_targets` from flag 2 on;
  5. flag 2, local reflection;
  6. the goal re-measure, `base-fa-on` alone (D-175), which must clear the bar in "Flag 3" below;
  7. flag 3, the goal planner;
  8. flag 4, grounded speech;
  9. the finalist's goal check, then the finalist swap if it clears the same bar: its own 24 h window with all four flags on (D-153). Never between flags, where a model change would confound their windows.
- **A rollback stops the chain (D-178).** If any window rolls its change back, the next live step goes back to the owner with the cause. The re-measure still runs.
- **The router's channel (D-153).** Flag 1 does not wait for the owner to pin it. A pin during a window is a router change, not an Orin change: record its time.
- **Judge each flag by its own measure,** not by `useful_outcomes`: none of these flags can create energy (DECISION-BRIEF-2026-12-08 §2).

## Where flags live

- **Residents.** `noema-player@m01`…`m06` read `~/.config/noema-orin/runtime-overrides.env`. The dashboard reads it too.
- **maint.** `noema-maint-patrol` reads `~/.config/noema-orin/maint-overrides.env`.
- **Applying a change.** One `deploy/rolling-restart.sh --apply`, run from `~/noema-orin-src`, restarts the seven units one at a time. Each unit must log a fresh turn before the next one goes.
- **Which files.** The scheduler and receipt flags go in both files: maint runs the same `players.py`, and a local call that skips the queue would break the host-wide single slot and the single receipt hold. Flags 2 to 4 are for residents, so they go in `runtime-overrides.env` only.
- **Rollback,** per D-140: the flag to `0`, then one rolling restart. Earlier flags stay as they are.

## The common steps (bash on the Orin)

**1. Pre-check (read-only).**
- All seven units are active, and the previous window's receipt is merged.
- Each key this step adds is absent from its file. Check with `grep -c '^KEY=' FILE`, which should print `0`. Never print a file's values.
- Each file ends in a newline, or an appended line would join its last line: `[ -z "$(tail -c1 FILE)" ] || echo >> FILE`.

**2. Back up, then append.** For example, for flag 1:

```bash
TS=$(date -u +%Y%m%dT%H%M%SZ); C=~/.config/noema-orin
cp -p $C/runtime-overrides.env ~/backups/runtime-overrides.$TS.env
cp -p $C/maint-overrides.env   ~/backups/maint-overrides.$TS.env
printf 'NOEMA_INFERENCE_SCHEDULER=1\nNOEMA_SCHED_TURN_DEADLINE_S=5\n' | tee -a $C/runtime-overrides.env >> $C/maint-overrides.env
L=~/noema-players/logs   # mark each unit's log, so later counts read only what the new processes write
for u in noema-player@m0{1..6} noema-maint-patrol; do echo "$u $(stat -c %s $L/$u.log)"; done > ~/backups/log-marks.$TS
```

**3. Roll.**

```bash
cd ~/noema-orin-src && nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.$TS.log 2>&1 < /dev/null &
```

Wait for `[rolling-restart] done`, then check the log for one fresh turn per unit (`took a turn`). If a unit takes no turn within 180 s, the script stops there. Roll back.

**4. Readings (aggregates only, OPERATIONS.md §4).** Take them at +1 h, +6 h and +24 h. Each reading is a 15-minute scheduler summary:

```bash
~/noema-players/.venv/bin/python -m noema_orin.inference_scheduler summary --root ~/noema-players --window-s 900
```

Plus each flag's own measure, below. A reading changes nothing, so it may run from a scheduled task.

**5. The receipt.** At +24 h, write `docs/evidence/V1-FLAG-<n>-<date>.md`, with a JSON receipt and a D-NNN. It holds:
- the readings;
- a T-6 replay, **always in a capped unit (D-173).** On 2026-12-13 the old loader took 9.5 GB of RAM and swap and left the live units 134 MB (D-171). #610 streams the turns instead, and flag 1's replay then ran in under 2.5 minutes under this cap ([receipt](../evidence/V1-FLAG-1-T6-REPLAY-2026-12-18.md)). Over the cap the kernel kills the replay alone, and the receipt says it has no result. Until `main` at `701c516` or later is deployed, add `-E PYTHONPATH=<a checkout of main>/src`. The command:
  ```bash
  O=~/backups/flag<n>-readings; mkdir -p $O
  systemd-run --user --unit=noema-t6-replay-flag<n> --collect \
    -p MemoryMax=1200M -p MemorySwapMax=0 -p CPUWeight=10 -p IOWeight=10 -p RuntimeMaxSec=5400 \
    -p StandardOutput=file:$O/t6-replay.json -p StandardError=file:$O/t6-replay.err \
    ~/noema-players/.venv/bin/python ~/noema-orin-src/scripts/benchmark_inference_backends.py --mode offline-replay \
      --minds-root ~/noema-players --policy repeat-previous --heldout-pct 20 --split-salt d078-heldout-v1
  ```
  Read the report's keys before copying it off the Orin: it must hold only counts, shares and labels (OPERATIONS.md §4).
- whether the flag's rates are no longer `NOT_COMPUTABLE`, which is step 4's "done when".

**6. Rollback**, when the stop rule fires or the receipt says so:

```bash
TS=$(date -u +%Y%m%dT%H%M%SZ); C=~/.config/noema-orin
sed -i 's/^NOEMA_INFERENCE_SCHEDULER=1$/NOEMA_INFERENCE_SCHEDULER=0/' $C/runtime-overrides.env $C/maint-overrides.env
cd ~/noema-orin-src && nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.rollback.$TS.log 2>&1 < /dev/null &
```

Substitute each flag's own key and files.

**Stop rule, every window.**
- Roll back at once if a unit restart-loops (its `NRestarts` climbs), or logs a traceback from the flag's code path. Count `Traceback` with the snippet below.
- Each flag adds its own trigger, below.
- These thresholds are the agent's proposal under D-140's approval. Change them before the window if you disagree.

## Counting log lines

**Where the logs are.** The residents and `maint` write to `~/noema-players/logs/<unit>.log` (`StandardOutput=append`). `journalctl --user` holds none of their lines (`OBSERVED` on 2026-12-09: 0 turn lines in the journal in an hour, against about 1,800 in the files).

**Rotation.** At 8 MB, `noema-logrotate` copies a log to `<unit>.log.1.gz` and truncates it.

**Counting.** Step 2 marks each log's size before the roll. This counts, per unit, the lines matching `P` written since that mark. When a log has rotated since the mark, it adds the rotated tail to the new file.

```bash
M=~/backups/log-marks.<TS>; L=~/noema-players/logs; P='Traceback'
while read -r u off; do f=$L/$u.log
  if [ "$(stat -c %s "$f")" -ge "$off" ]; then n=$(tail -c +$((off+1)) "$f" | grep -c -- "$P")
  else n=$(( $(zcat "$f.1.gz" | tail -c +$((off+1)) | grep -c -- "$P") + $(grep -c -- "$P" "$f") )); fi
  echo "$u $n"; done < $M
```

- **Tested on the Orin** on 2026-12-09 with `P='"turn":'`, both branches, read-only.
- **The limit.** A log that rotates twice, or regrows past its mark after rotating, between the mark and the count would be under-counted. At today's growth that takes days.

## Telling a network drop from a raise

**Why.** The Orin is on Wi-Fi. When the Wi-Fi drops, the websockets library's keepalive task in every unit logs a `Traceback` for `ConnectionClosedError` 1011 ("keepalive ping timeout"). Each unit reconnects and goes on taking turns, with no restart. So a nonzero `Traceback` count alone does not show that a Controller raised. On 2026-12-10 it came from two Wi-Fi drops, not from CW-3 (`OBSERVED`, #425).

**The unit logs carry no timestamps, so check two things.**

1. **The shape, per unit, since the mark.** It prints the exception class and whether the line is a 1011 keepalive timeout, never the message:

   ```bash
   M=~/backups/log-marks.<TS>; L=~/noema-players/logs
   while read -r u off; do f=$L/$u.log
     { if [ "$(stat -c %s "$f")" -ge "$off" ]; then tail -c +$((off+1)) "$f"
       else zcat "$f.1.gz" | tail -c +$((off+1)); cat "$f"; fi; } \
     | awk -v u="${u#noema-}" '/Traceback/ {t=1; next}
         t && /^[^ \t]/ {c=$0; sub(/:.*/, "", c); k=($0 ~ /1011/ && $0 ~ /keepalive/) ? "1011-keepalive" : "other"; print u, c, k; t=0}'
   done < $M | sort | uniq -c
   ```

2. **The Wi-Fi events since the mark, in UTC.**
   - **Which journal.** This reads the system journal of the Wi-Fi daemons. The units' own lines are only in the files above.
   - **The time zone.** The Orin's clock is `America/Los_Angeles`, and `journalctl --since` reads local time, so set `TZ=UTC`:

   - **Band moves (D-149).** The router can move the Orin between 5 GHz and 2.4 GHz without a disconnect. Each move logs `CTRL-EVENT-STARTED-CHANNEL-SWITCH`, then a reassociation and a DHCP restart. The snippet prints each move's new frequency.

   ```bash
   TZ=UTC journalctl --since "<mark time, UTC, YYYY-MM-DD HH:MM:SS>" -t wpa_supplicant -t NetworkManager -q --no-pager -o short-iso \
     | grep -E 'CTRL-EVENT-DISCONNECTED|activated -> failed|CTRL-EVENT-CONNECTED|CTRL-EVENT-STARTED-CHANNEL-SWITCH' \
     | sed -E 's/^([^ ]+) .*(CTRL-EVENT-[A-Z-]+).*freq=([0-9]+).*/\1 \2 \3/;t;s/^([^ ]+) .*(CTRL-EVENT-[A-Z-]+|activated -> failed).*/\1 \2/'
   ```

**Reading it.**
- **A network drop.** Every line from (1) is `ConnectionClosedError 1011-keepalive`, and (2) shows a `CTRL-EVENT-DISCONNECTED`, an `activated -> failed` or a `CTRL-EVENT-STARTED-CHANNEL-SWITCH` in the same window. Record the drop times. It is not a Controller raising.
  - **A band move's span** runs from the switch away from the usual frequency to the switch back.
- **Anything else counts as a raise.** That means another exception class, or a 1011 with none of those three events in (2).
- **Restarts are checked separately.** `NRestarts` climbing is a failure whatever the shape.
- **How far back the journal reaches.**
  - **Since 2026-12-10T07:33:46Z** the Orin's system journal is on the NVMe (`/var/log/journal`, max 4.0 G), about 4 days at today's rate (D-148).
  - **Before that** it was in RAM and held about 3.5 h, because llama-server writes about 1,400 lines a minute into it. For CW-3's window, the capture log on the Mac fills that gap: `~/noema-release-evidence/cw3-after/wifi-events.log`.
  - **After step 2** sends llama-server's output to a file (2d), the journal holds system events for much longer.
- **Tested.** Both snippets ran read-only on the Orin on 2026-12-10 against CW-3's mark. (1) gave 28 lines, all `1011-keepalive`. (2) gave disconnects at 03:15:42Z, 03:16:31Z and 05:05:10Z.
- **Band moves, tested.** The band-move form of (2) ran read-only on the Orin on 2026-12-10, from CW-3's mark. The journal reaches back to 03:54:10Z.
  - **What it gave.** 26 switches, in 13 round trips from 5 GHz to 2.4 GHz and back, from 03:54:10Z to 14:17:31Z. Each round trip lasted from 12 s to 306 s.
  - **The 5 GHz channel changed.** Before 05:05Z the round trips ran 5805 ↔ 2412 MHz; after it, 5260 ↔ 2437 MHz.
  - **Tracebacks.** Only the moves between 11:33Z and 14:33Z match new 1011s, the +15 h reading's 2 (m01, m05). The 6 other round trips after the 05:05Z drop added none.
  - **Turn gaps.** From 11:33Z to 14:33Z, every member's longest turn gap was at most 115 s, which is normal pacing.

## Flag 1: the scheduler, with a 5 s turn deadline

- **Lines, in both files:** `NOEMA_INFERENCE_SCHEDULER=1` and `NOEMA_SCHED_TURN_DEADLINE_S=5`.
- **Took effect when** each of the seven units prints `"inference_scheduler": "on"` at start. Check with the count snippet below and `P='"inference_scheduler": "on"'`; each of the seven units should print `1`.
- **Measure.** From the summary, per class: state counts, `DEADLINE_MISSED`, p95 wait, and Jain's index (overall and per class).
- **The stall measures (D-144).** This window also qualifies the named stall measures that replace PSI. At +24 h, run the summary with `--window-s 86400` and keep each class's `stall` entry: p50 and p95 of each measure, their Spearman against latency and running time, and `by_outcome`. These are `INFERRED`, and they go in the receipt and the bundle's `stall-measures` row.
- **The admission signals (D-169).** At +24 h, reduce the window's capture and read the units' counters again:
  ```bash
  A=~/backups/flag1-readings/admission; S=/sys/fs/cgroup/user.slice/user-$(id -u).slice/user@$(id -u).service/app.slice
  PYTHONPATH=$A PYTHONDONTWRITEBYTECODE=1 ~/noema-players/.venv/bin/python -m noema_orin.admission_signals summary $A/signals.jsonl
  cat $A/events-start.txt
  for d in $S/noema-{llama,embed}-server.service $S/app-noema*player.slice/noema-player@m0*.service $S/noema-maint-patrol.service; do
    echo "$(basename $d) $(grep -E '^(high|oom|oom_kill) ' $d/memory.events | tr '\n' ' ')"
  done
  ```
  Put these in the receipt and the bundle's `336-substitute-admission` row as evidence: each level's share, the longest stretch that was not GREEN, the lowest `mem_available` against AMBER's 1,536 MiB, and any counter that rose since `events-start.txt` (16:35Z). The row stays `PENDING`: it closes with flag 2.
- **Stop.** Roll back if either holds:
  - at the +1 h reading, `turn` `DEADLINE_MISSED` is more than half of its finished calls;
  - `running.running_ms` is above 60,000 on two readings in a row, which means a stuck slot.

  After a rollback, set the turn deadline from the measured p95 before trying again (INFERENCE-SCHEDULER.md, "Turning it on").

## #337's native run (D-142), after flag 1's receipt

**Started 2026-12-18 06:20:36Z (D-174), after `main`'s deploy.** It ends itself by 2026-12-19 06:05:36Z: an hourly reader and an end unit on the Orin apply this section's readings, stop rules and end. Their scripts are in [n337-native-run-2026-12-18/](../evidence/n337-native-run-2026-12-18/).

- **What it does.** Provision the store once, then turn receipts on in both files. Then roll as above.
  ```bash
  ~/noema-players/.venv/bin/python -m noema_orin.inference_scheduler init-receipts --root ~/noema-players
  printf 'NOEMA_SCHED_RECEIPTS=1\nNOEMA_SCHED_RECEIPTS_LIMIT=100000\n' | tee -a $C/runtime-overrides.env >> $C/maint-overrides.env
  ```
  - `init-receipts` refuses to replace an existing store.
  - It needs the scheduler on. Flag 1 stays on.
- **Readings.** Hourly:
  ```bash
  ~/noema-players/.venv/bin/python -m noema_orin.inference_scheduler receipts-summary --root ~/noema-players --limit 100000
  ```
  Also take the scheduler summary at each reading.
- **Stop (D-142).** End early if either holds:
  - `used_pct` is 90 or more;
  - the summary shows **chat** calls requested but none `DONE` over its 15-minute window, which is a hold stuck fail-closed.
    - **Read it from the summary's `residents` totals,** which leave embeddings out. Embeddings take no receipt and kept logging about 27,000 `DONE` rows an hour under flag 1, so a count over every class would never trip.
    - **Then confirm the hold.** Chat calls are few: 77 in flag 1's first 5.5 h. One failed call in a quiet window looks the same. Run `receipts-summary` twice, 2 minutes apart. It is a stuck hold if `held` is 1 both times and the other counts did not move. If `held` is 0, note the failed call and carry on.
- **End at 24 h at the latest.** Set `NOEMA_SCHED_RECEIPTS=0` in both files and roll. Keep the store: no pruning, and the store is the evidence.
- **Then:**
  - write the receipt, with the counts per terminal state and confirmation that no `COMPLETED` was claimed without a commit;
  - run one ADVERSARY pass;
  - #337 closes only on Danny's explicit yes (D-124).

## Flags 2 to 4 and the swap: windows that mind themselves (D-178)

Each of these windows runs for 24 h with no one attending. [`scripts/v1_window.py`](../../scripts/v1_window.py) runs the common steps 1 to 4 and 6 above; step 5, the receipt, is a Mac scheduled task's. The names are `flag2`, `flag3`, `flag4` and `swap`.

```bash
W="$HOME/noema-players/.venv/bin/python -I $HOME/noema-orin-src/scripts/v1_window.py"
$W start flag2            # the pre-check alone: prints each reason not to start, and changes nothing
$W start flag2 --apply    # starts the window
```

- **The pre-check** refuses if:
  - a rolling restart is running;
  - a resident or the llama-server is not active;
  - another window's reader timer is active (#337's `noema-337-read.timer` counts);
  - the window's folder or units exist from an earlier try;
  - MemAvailable is under the 1,536 MiB floor;
  - for a flag, its key is set already, other than to `0` by a rollback, or the file lacks a final newline;
  - for the swap, `llama-server.env` exists, or the finalist's file differs from D-140's size and sha256.
- **`start --apply`:**
  - copies the script into `~/noema-window-<name>/`, so a later checkout cannot change a running window;
  - marks every unit's log;
  - starts the watchers before anything changes: a tegrastats sampler every 10 s (`noema-<name>-tegra`), an hourly reader (`noema-<name>-read.timer`) and the end at +24 h (`noema-<name>-end.timer`). If any one cannot be made, it stops the others, changes nothing and writes `start-failed.json`;
  - backs up `runtime-overrides.env` to `~/backups/` and turns the change on;
  - then rolls: a flag through `deploy/rolling-restart.sh --apply` as the unit `noema-<name>-roll`, with its log in the window's `roll.log`. If that unit cannot start, it puts the file back as it was. The swap restarts as below.
- **Reading 0.** When the roll's log shows `[rolling-restart] done`, take one reading by hand: `$W read flag2`. `$W read flag2 --dry` prints a reading and changes nothing.
- **Each reading** appends one line of aggregates to `readings.jsonl`:
  - per unit: state, `NRestarts`, Traceback shapes since the mark, and whether the process's environment carries the flag line. maint never does, because the flags go in `runtime-overrides.env` alone;
  - log counts are kept since the mark through a cursor per log (`counts.json`). A rotation shows as a new `.1.gz` or a shorter file, and then the rotated tail and all of the new file are read, however far the new file has grown. Only whole lines are read;
  - the flag's session-line counts: flag 2's `reflection_route`, and the lines carrying `goal_planner` for flag 3;
  - the server's state, `NRestarts` and served model file, from its command line;
  - MemAvailable;
  - finished chat calls per class, state and reason since the change took effect (the end of the roll, or the swapped server's first health check). This includes the admission counts for `336-substitute-admission`;
  - the 15-minute scheduler summary;
  - tegrastats' minimum free RAM and peak VDD_IN so far.
- **Stop rules (D-178).** Any one starts `noema-<name>-rollback`, unattended:

  | Rule | Windows |
  |---|---|
  | The `turn` class has 20 or more finished calls since the change, and more than 10 % `DEADLINE_MISSED`. That is above twice flag 1's 24 h share of 0 of 239 | all four |
  | A restart loop: `NRestarts` 2 or more in any resident unit | all four |
  | The flag's roll ended without `done` | flags |
  | The llama-server restarted (`NRestarts` above 0, a new PID, or not active) | swap |
  | MemAvailable under 1,536 MiB at a reading | swap |

- **Rollback**, the same by hand: `$W rollback flag2 --reason <why>`.
  - A flag: the line goes to `0`, then one rolling restart, after any running roll ends.
  - The swap: as below.
  - It judges by the running processes as well as the file. A rolling restart stops at the first unit that takes no turn, which leaves the later units with the flag. So a later attempt rolls again while any resident's environment still carries it.
  - It keeps every attempt in `rollback.json`. The watchers stop only once the change is off everywhere. Until then, each reading starts another attempt, up to 3 in all; after that the readings say `gave_up`.
- **The end at +24 h** takes a final reading with the same rules, stops the sampler and writes `end.json`. A clean window keeps its change on.
- **The receipt.** A Mac scheduled task at +24.5 h does this read-only:
  - it reads `$W summary <name>`, the only output that leaves the Orin;
  - it runs the flag's measure and the T-6 replay (step 5);
  - it writes `docs/evidence/V1-FLAG-<n>-<date>.md` with its JSON, and opens the PR without merging it.
  - The PR is titled "ACTION NEEDED" if `end.json` is missing, `start-failed.json` exists, or a rollback ran. That covers one that did not finish.
- **If the Orin reboots** during a window, its transient units are gone and the change stays on. The close task finds no `end.json`. An attended session then runs `$W end <name>` or `$W rollback <name> --reason reboot`.
- **Tested.**
  - 43 tests in `tests/test_v1_window.py`. They include the three findings of the automated review on #621: a watcher that cannot be made, a rollback whose roll stopped partway, and a log that rotates and then regrows past its mark.
  - On 2026-12-18 the pre-check and a dry reading ran read-only on the Orin. Both pre-checks refused, as they should while #337's reader runs. The swap's pre-check found the finalist's file intact.
  - The dry reading found every unit without the flag and the server serving Qwen2.5-3B, and read the `reflection_route` counts.

## Flag 2: local reflection

- **Line, in `runtime-overrides.env`:** `NOEMA_REFLECT_LOCAL_FALLBACK=1`. It reflects only through the scheduler, in the `reflection` class with a 30 s deadline.
- **Measure.** The session lines' `reflection_route` counts:
  ```bash
  M=~/backups/log-marks.<TS>; L=~/noema-players/logs
  grep -v maint $M | while read -r u off; do tail -c +$((off+1)) $L/$u.log; done | grep -o '"reflection_route": "[a-z_]*"' | sort | uniq -c
  ```
  Also the `reflection` class in the summary.
- **Before this flag: deploy D-169,** in a gap between windows. **Done 2026-12-18** ([receipt](../evidence/DEPLOY-7665f66-2026-12-18.md)). Reflection is the first class that admission can hold, and without D-169 the scheduler cannot see llama-server reach its memory limit.
- **Measure admission too (bundle row `336-substitute-admission`).** Count the reflections that admission held. This prints each finished `reflection` state and reason:
  ```bash
  ~/noema-players/.venv/bin/python - <<'PY'
  import os, sqlite3
  db = os.path.expanduser("~/noema-players/shared/inference-scheduler.db")
  con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
  print(con.execute("select state, reason, count(*) from sched_v1 where cls='reflection' group by 1, 2").fetchall())
  PY
  ```
  If any reason is `not_admitted`, take a 5-minute `admission_signals sample` (INFERENCE-SCHEDULER.md) to see which signal holds it. The row closes on these counts.
- **Stop.** Roll back if both hold, counted from the end of the flag's roll (`--window-s` set to the seconds since then):
  - the `turn` class has at least 20 finished calls;
  - its `DEADLINE_MISSED` share is above 10 %, and above twice flag 1's 24 h share.

  Twice alone is not enough. Flag 1 missed 0 of its first 50 `turn` calls in 5.5 h, and twice 0 trips on the first miss. At about 9 calls an hour, 20 calls take two to three hours.

## Flag 3: the goal planner

- **Line, in `runtime-overrides.env`:** `NOEMA_GOAL_PLANNER=1`.
- **Before.** The owner approved the follow-up after D-186. The deployed package matches the measured version 4. The December 21 replay cleared **the bar (D-178):**
  - the archivist and the custodian each have 8 or more of their 15 held-out goal cases valid;
  - no target is rejected as `id_not_offered` or `id_not_a_world_id` (the report's `target_detail`).

  Below the bar, find the cause, fix it in source and ask the owner before flag 3. The re-measure is `$T9 start --runs base-fa-on --apply` with the harness refreshed to `main` ([T9-BAKEOFF-WINDOW.md](T9-BAKEOFF-WINDOW.md)): 40 minutes at most, with the fleet stopped.
- **Measure.** GoalProposal validity (`replay.metrics.goal_proposal_validity` in the T-6 replay), plus the session lines' `goal_planner` counts and the `goal` class in the summary.
- **Stop.** Use flag 2's rule. If `goal` misses are common, raise `NOEMA_SCHED_GOAL_DEADLINE_S` or lower the cap rather than guess (DECISION-BRIEF-2026-12-08).

## Flag 4: grounded speech

- **Line, in `runtime-overrides.env`:** `NOEMA_GROUNDED_SPEECH=1`.
- **Measure.** Citation survival (`replay.metrics.speech_citation_survival`), and the `speech` class in the summary.
- **Stop.** Use flag 2's rule. If `speech` misses are common, adjust `NOEMA_SCHED_SPEECH_DEADLINE_S` the same way.

## The finalist swap (D-140, D-172, D-178)

- **Before.**
  - Flag 4's receipt is merged, and flag 4 stayed on.
  - The finalist's goal check clears the same bar as flag 3's: `$T9 start --runs qwen3-1.7b --apply`, at most 40 minutes with the fleet stopped. Its report's `cases.scored_with_goal_targets` says how many cases recorded offered targets.
  - Below the bar there is no swap. `memory-power-budget` then closes on flag 4's window: the resident model with all four flags on, from its tegrastats.
- **The change.**
  - `noema-llama-server` reads `~/.config/noema-orin/llama-server.env` (`EnvironmentFile=`), and that file's settings override the unit's own `Environment=` lines. Before the swap the file does not exist.
  - `$W start swap --apply` writes it with three lines: `NOEMA_GGUF_MODEL` naming `models/cand/Qwen3-1.7B-Q4_K_M.gguf`, `LLAMA_ARG_REASONING=off` and `LLAMA_ARG_FLASH_ATTN=on`. These are the flags T-9 measured the finalist with.
  - It then runs one `systemctl --user restart noema-llama-server` and waits up to 180 s for `/health`. If the server is not healthy by then, it rolls back at once.
  - The residents are not restarted. A call in flight during the restart fails and is counted.
- **The 30-minute watch** after the start:
  - every resident takes turns;
  - the reading's `server.model` is the finalist, and `server.env_swap` is true;
  - nothing in the stop rules trips.
- **Rollback.**
  - It moves the file aside to `llama-server.env.rolledback.<TS>`, restarts the server and waits for `/health`.
  - The server is then back on Qwen2.5-3B with the unit's own flags (`-fa` at `auto`), as before the swap.
  - The finalist's file stays in `models/cand/`.
- **The request label.** The residents still send `qwen2.5-3b` as the model name (`NOEMA_LLM_MODEL`'s default). The server serves its one model whatever a request names. So the receipt reads the served model from the server's command line, not from request-side labels.
- **The receipt** closes `memory-power-budget` with the window's minimum free RAM and peak VDD_IN, from 10-second tegrastats samples, with all six residents and four flags on.
  - After a clean window the file stays. Moving the model into `deploy/jetson/noema-llama-server.service` is a later source change, outside the window.
