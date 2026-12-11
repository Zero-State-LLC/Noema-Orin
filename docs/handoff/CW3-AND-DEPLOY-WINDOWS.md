# CW-3, step 2's deploy and step 3's soak: the exact commands (2026-12-09)

**Status: step 1 is running (CW-3 on since 2026-12-09T23:25Z; after window T0 23:33Z, see NEXT.md). Steps 2 and 3 have not run.** These are the next three steps of the phase in [NEXT.md](NEXT.md):
- step 1, CW-3 (#425);
- step 2, deploying `main` and then client 0.3.7;
- step 3, the #355 soak, which only reads.

D-135 pre-authorizes both, and D-140 item 5 approves the client install. Both are attended only: one live change at a time, never inside another window. Commands marked "on the Orin" run there, through `ssh -4 -o BatchMode=yes orin '...' < /dev/null` from the Mac.

**What is printed.** Only key names, counts and aggregates (OPERATIONS.md §4). An env file's values are never printed.

**Unit logs.**
- The residents and `maint` write to `~/noema-players/logs/<unit>.log` (`StandardOutput=append`). `journalctl --user` holds none of their lines.
- `L=~/noema-players/logs` throughout.
- Every log count below uses the mark and count snippets in [V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md#counting-log-lines). They count only lines written after the mark, and they also read a log that rotated since.

## Step 1: CW-3 (#425)

**Starts** once the before reading is merged. The scheduled task `noema-cycle-wait-before-reading` fires at 2026-12-09T20:40Z. It writes `docs/evidence/CYCLE-WAIT-BEFORE-2026-12-09.md` and opens a docs PR. Merge it when its checks pass.

**1a. Pre-check (read-only, on the Orin).**

```bash
C=~/.config/noema-orin; U="noema-player@m01 noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06 noema-maint-patrol"
for u in $U noema-dashboard; do echo "$u $(systemctl --user is-active $u) restarts=$(systemctl --user show -p NRestarts --value $u)"; done
grep MemAvailable /proc/meminfo
grep -o '^[A-Z_][A-Z0-9_]*=' $C/runtime-overrides.env $C/maint-overrides.env | tr -d =   # key names only
grep -c '^NOEMA_CYCLE_WAIT' $C/runtime-overrides.env $C/maint-overrides.env              # expect 0 and 0
for f in $C/runtime-overrides.env $C/maint-overrides.env; do [ -z "$(tail -c1 "$f")" ] || echo "$f: no final newline"; done
```

- Every unit must be `active`.
- `maint-overrides.env` must hold `NOEMA_TRANSITION_LOG` (D-134).
- A file with no final newline gets one (`echo >> FILE`) before the append, or the new line would join its last line.

**1b. Back up, append, mark, roll (on the Orin).**

```bash
TS=$(date -u +%Y%m%dT%H%M%SZ); C=~/.config/noema-orin; L=~/noema-players/logs
cp -p $C/runtime-overrides.env ~/backups/runtime-overrides.pre-cw3.$TS.env
cp -p $C/maint-overrides.env   ~/backups/maint-overrides.pre-cw3.$TS.env
printf 'NOEMA_CYCLE_WAIT=1\n' | tee -a $C/runtime-overrides.env >> $C/maint-overrides.env
grep -c '^NOEMA_CYCLE_WAIT=1$' $C/runtime-overrides.env $C/maint-overrides.env   # expect 1 and 1
for u in noema-player@m0{1..6} noema-maint-patrol; do echo "$u $(stat -c %s $L/$u.log)"; done > ~/backups/log-marks.$TS
cd ~/noema-orin-src && nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.cw3.$TS.log 2>&1 < /dev/null &
```

- **The roll.** `rolling-restart.sh` restarts its default seven units, m01 to m06 and `noema-maint-patrol`, and each must log a fresh turn within 180 s. Wait for `[rolling-restart] done`; the log should show 7 `took a turn`.
- **If it stops** ("took no turn" or "not active"), roll back (1e).
- **Never** `pkill -f rolling-restart` over ssh.
- **The after window starts** at the `done` time, rounded up to the minute: `T0`.

**1c. Confirm it took effect (on the Orin).** Each process's environment must hold the line. This prints a count, never a value:

```bash
for u in noema-player@m0{1..6} noema-maint-patrol; do p=$(systemctl --user show -p MainPID --value $u); echo "$u $(tr '\0' '\n' < /proc/$p/environ | grep -c '^NOEMA_CYCLE_WAIT=1$')"; done   # expect 1 each
```

Forced WAITs appear only after a Controller has taken 3 turns and spent 900 s in one cycle (the defaults). So a zero count of `"cycle_wait_replaced"` lines in the first hour is not a failure. The environment check above is the proof.

**1d. The after window: T0 to T0 + 24 h. Readings, all read-only, so a scheduled task may take them.**

Reading times are my proposal; change them if you like: +1 h, then every 3 h from +6 h to +24 h.

```bash
~/noema-players/.venv/bin/python ~/noema-orin-src/scripts/cycle_rate.py --window <T0> <now> \
  | ~/noema-players/.venv/bin/python -c 'import json,sys; w=json.load(sys.stdin)["windows"][0]; print(w["turns"], w["m1_cycle_rate"], w["m4_cost"])'
grep -c '^NOEMA_CYCLE_WAIT=1$' ~/.config/noema-orin/runtime-overrides.env ~/.config/noema-orin/maint-overrides.env   # still 1 and 1
```

**One reader at a time, and check its count (2026-12-10).**
- **Memory.** `cycle_rate` and anything else that calls `load_turns` holds about 1.9 GB on the Orin while it runs. Two at once took `MemAvailable` from about 4 GB to 70 MB at 20:41–20:46Z, inside CW-3. Nothing restarted, nothing was OOM-killed and no turn gap went above 104 s. So run one reader at a time, and only with `MemAvailable` at 3 GB or more (`grep MemAvailable /proc/meminfo`).
- **The count.** Until step 2, the installed reader loses rows when a resident's log rotates during the read. It lists the segments, then opens the live file, so rows rotated in between are lost without an error. At 20:40Z a read gave 9,762 turns for the window instead of 9,858: m04 had rotated at 20:39:45Z, taking 96 rows. The fix ships with step 2. Until then, read every count that goes into a receipt twice, and rerun if the two differ.

Each reading also takes, through the count snippet with the marks from 1b:
- `Traceback`, which should be 0. On a nonzero count, run the checks in [Telling a network drop from a raise](V1-FLAG-WINDOWS.md#telling-a-network-drop-from-a-raise), and take the Wi-Fi events in UTC;
- `"cycle_wait_replaced"`, the forced WAITs;
- each unit's `NRestarts`, which should be unchanged.

**The kiosk toggle drops the line (`OBSERVED` in source).**
- The deployed dashboard (`1114be6`) rewrites `runtime-overrides.env` when its inference-mode toggle is used, and drops the other keys. #434 fixed this, but the fix ships only with step 2.
- So nobody uses the toggle during this window.
- If the line is gone at a reading, re-append it to the file it is missing from, then roll the residents again. Exclude the restart from the window (`--exclude`) and record it in the receipt.

**Stop rule (#425).** Roll back (1e) if any of these holds:
- **A Controller raises.** That is a `Traceback` after the mark that is a raise by [Telling a network drop from a raise](V1-FLAG-WINDOWS.md#telling-a-network-drop-from-a-raise), or a unit whose `NRestarts` climbs. A network drop is not a stop. Record two things, and carry them into the receipt's exclusions (D-147): the Wi-Fi journal's disconnect and reconnect times, in UTC, and the turn time lost.
  - **2026-12-10, +6 h reading.** It counted 28 Tracebacks, all network drops from two Wi-Fi drops, at 03:15Z and 05:05Z. The owner said "Keep it on" (#425), so CW-3 stayed on.
  - **2026-12-10, +15 h reading.** It counted 2 more 1011 keepalive Tracebacks (m01, m05), with no disconnect. In that time the router moved the Orin between 5 GHz and 2.4 GHz 14 times. The owner said "Yes, keep it on" and agreed band moves count as network drops (D-149).
- **Displaced role work** is above 2% of turns over 6 h. From +6 h, each reading also runs `--window <now − 6 h> <now>`. Stop if `m4_cost.displaced_role_share` is above `0.02`.
- **The owner says stop.**

**1e. Rollback (on the Orin).**

```bash
TS=$(date -u +%Y%m%dT%H%M%SZ); C=~/.config/noema-orin
sed -i 's/^NOEMA_CYCLE_WAIT=1$/NOEMA_CYCLE_WAIT=0/' $C/runtime-overrides.env $C/maint-overrides.env
cd ~/noema-orin-src && nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.cw3-rollback.$TS.log 2>&1 < /dev/null &
```

**1f. Close.**
- **The receipt.** Write `docs/evidence/CYCLE-WAIT-AFTER-<date>.md` with M1 to M5 before and after, `TELEMETRY`, any exclusions with their reasons, and the counts from 1d.
  - **M2's holdouts.** Report `share`, and beside it `late_waits.share_counting_late_waits`, marked `INFERRED`. A lone holdout is not a Controller holding the clock if `late_waits` explains it.
    - **Where to compute it.** The Orin's installed `cycle_rate` has no `late_waits` until step 2. So for CW-3 compute it from a temporary copy of `main`'s module. This is read-only, and only the aggregate leaves:

    ```bash
    # on the Mac, in a checkout of main
    ssh -4 -o BatchMode=yes orin 'rm -rf /tmp/lw && mkdir -p /tmp/lw && cp -r ~/noema-orin-src/src/noema_orin /tmp/lw/ && cat > /tmp/lw/noema_orin/cycle_rate.py' < src/noema_orin/cycle_rate.py
    ssh -4 -o BatchMode=yes orin 'cd /tmp && ~/noema-players/.venv/bin/python -W ignore -c "import sys, json; sys.path.insert(0, \"/tmp/lw\"); from pathlib import Path; from noema_orin.cycle_rate import load_turns, measure, parse_time; r = measure(load_turns(Path.home()/\"noema-players\"), parse_time(\"2026-12-09T23:33:00Z\"), parse_time(\"2026-12-10T23:33:00Z\")); print(json.dumps(r[\"m2_wait_coverage\"][\"late_waits\"]))"; rm -rf /tmp/lw' < /dev/null
    ```

    - **Tested** at 2026-12-10T18:00Z. It explained the only holdout, 24711 (m02 and m06), and gave a share of 1.0 counting late WAITs, against 0.9855.
  - **Network drops are exclusions (D-147).** For each disconnect-to-reconnect span from the Wi-Fi check in [Telling a network drop from a raise](V1-FLAG-WINDOWS.md#telling-a-network-drop-from-a-raise), in UTC, run `cycle_rate.py` with `--exclude <disconnect − 60 s> <reconnect + 300 s>`. Give each span's turn time lost. So far, on 2026-12-10: 03:15:42–03:17:21Z and 05:05:10–05:10:25Z. The journal was in RAM until 07:33Z and held only about 3.5 h. So take the drops from the capture log on the Mac, `~/noema-release-evidence/cw3-after/wifi-events.log`, which covers the whole window (#470).
  - **Band moves are exclusions too (D-149).**
    - **Where to find them.** Take them from the Orin's journal with the band-move form of the Wi-Fi check. The journal is on the NVMe since 07:33:46Z, and every move so far came after that.
    - **The span.** Exclude from the switch away − 60 s to the switch back + 300 s, merging spans that overlap.
    - **The ones so far.** There were 13 round trips from 03:54:10Z to 14:17:31Z. Merged with the two drops, they give 11 spans, about 100 min in all: 03:14:42–03:22:21Z (drop), 03:53:10–03:59:42Z, 04:02:26–04:10:09Z, 05:04:10–05:19:05Z (drop and band move), 08:44:05–08:50:17Z, 09:23:24–09:34:30Z, 09:53:00–09:59:32Z, 12:27:09–12:41:13Z, 13:16:13–13:27:19Z, 14:00:56–14:08:45Z and 14:15:59–14:22:31Z.
    - **Before 03:15:10Z** no Wi-Fi event was kept. The RAM journal had wrapped, and the capture log starts there. So drops and band moves from 23:33Z to 03:15Z are `NOT_COMPUTABLE`. As the check for that span, give each member's longest turn gap.
    - **Turn time lost.** Give it for each span. At +15 h no member had a turn gap above 115 s from 11:33Z to 14:33Z, so for band moves it may be close to zero.
  - **Two live changes inside the window, by the owner's choice (D-148).** List them: 07:33:46Z, the journal moved to the NVMe; 07:34:13Z, Wi-Fi `autoconnect-retries` set to 0. Neither restarted a unit, so neither is an exclusion.
- **The decision record.** A D-NNN records the live step and its result.
- **The hand-off.** Update NEXT.md, comment on #425, and close #425 when the receipt is merged.

## Step 2: deploy `main`, then client 0.3.7

**Starts** when CW-3's after receipt is merged. The after window ends 2026-12-10T23:33Z and its receipt task runs at 23:45Z, so about 2026-12-11 00:15Z at the earliest.

**What it ships.**
- **The commit.** `main` as it stands then; call it `D`, and record it in the receipt.
- **The changes.** From `1114be6` (deployed) to `8bff15b` (`main` on 2026-12-10 21:15Z): 7 source files added, 18 changed, none deleted. Outside `src/`: `pyproject.toml` (the client floor), three offline scripts, and the `maint` unit file from #431, which D-134 already installed. The runtime PRs are #431, #434, #436–#438, #440, #443, #447–#450, #453, #458, #461, #464, #467, #476 and #479. #476 changes only the offline `cycle_rate` reader (M2's `late_waits`), never a resident's behaviour. #479 makes transition-log readers survive a rotation. Residents read their own log only at startup, to fit the consequence model, and get the same rows; the readers it fixes are offline (`cycle_rate`, `soak_outcomes`, the `iter_*` reports). Recount with `git diff --stat 1114be6..D -- src` if `main` has moved.
- **New behaviour that starts with no setting:**
  - **m04's INSPECT loop ends (#436, #426).** The archivist INSPECTs each target at most once per world cycle. This changes a resident's actions, so the step 3 soak and any later cycle-rate reading must treat the deploy as a break: never compare across it without saying so.
  - refused outcome rows keep the world's message (D-136);
  - each resident captures goal boundaries to `mind/goal_boundaries.jsonl`, at mode 0600 and at most 1 MiB each (D-138);
  - the consequence shadow keys a command by the offer for its resource (D-137). `NOEMA_CONSEQUENCE_SHADOW` is already set, so this changes the shadow's records only, never an action;
  - the dashboard fixes (#434, #440).
- **Everything else is behind a flag that stays unset:**
  - the four v1 flags;
  - `NOEMA_SCHED_RECEIPTS` and `NOEMA_SCHED_RECEIPTS_KEEP_S` (pruning, D-143);
  - the per-call stall measures (D-144, #461 and #464), which run only inside the scheduler. `scheduler_from_env` returns None unless `NOEMA_INFERENCE_SCHEDULER=1`, so they start with flag 1. The `stall_measures` sampler CLI and step 3's `soak_outcomes` CLI run only when someone invokes them.
- **`NOEMA_CYCLE_WAIT`** stays as CW-3's result left it.

**2a. Pre-check.** Run 1a's unit, memory and key-name checks, plus these three:

```bash
# on the Mac, in a checkout of this repo after git fetch: the expected digests (W is a scratch folder)
W=$(mktemp -d); D=$(git rev-parse origin/main); mkdir $W/old $W/new
git archive 1114be6 | tar -x -C $W/old; git archive $D | tar -x -C $W/new
for t in old new; do (cd $W/$t/src/noema_orin && find . -type f \( -name '*.py' -o -name '*.js' -o -name '*.html' -o -name '*.css' \) | LC_ALL=C sort | xargs shasum -a 256 | shasum -a 256); done
git diff --name-status 1114be6 $D | grep -c '^D'   # expect 0: rsync below deletes nothing
```

```bash
# on the Orin: the installed package's digest (expect the "old" digest), and no code pins (FACTS.md)
PKG=$(~/noema-players/.venv/bin/python -c 'import noema_orin, os; print(os.path.dirname(noema_orin.__file__))')
(cd "$PKG" && find . -type f \( -name '*.py' -o -name '*.js' -o -name '*.html' -o -name '*.css' \) | LC_ALL=C sort | xargs sha256sum | sha256sum)
for u in noema-player@m0{1..6} noema-maint-patrol; do p=$(systemctl --user show -p MainPID --value $u); echo "$u dropins=[$(systemctl --user show -p DropInPaths --value $u)] pythonpath=$(tr '\0' '\n' < /proc/$p/environ | grep -c '^PYTHONPATH=')"; done
df -h ~ | tail -1
```

- **The digests.** If the installed digest does not equal the old one, compare the two sorted lists with `diff` before going on.
  - **The preflight, 2026-12-10T17:30Z, read-only.**
    - The installed digest was `631157c5…8f9ab8`, the old one.
    - `8bff15b` gives a new digest of `b7b4ce40…314e0750f` (rechecked 2026-12-10T21:15Z; the installed digest was still `631157c5…8f9ab8`). It stays that while no commit touches `src/`. Earlier values: `f0e41a2` (before #479) `b37a6c7a…1cd90f9d`; `ca2e3d6` (before #476) `a53938c2…3c683350`.
    - The deploy deletes no file.
- **Code pins.** No unit may have a code-pinning drop-in, and none may set `PYTHONPATH`. D-131 retired the last pins.
  - **m03's drop-in is expected.** `psr1-independent.conf` sets its independent mode and is not a pin. It stays. The preflight showed it and no other drop-in, and `PYTHONPATH` set in no unit.

**2b. Back up (on the Orin).**

```bash
S=$(date -u +%Y%m%d); PKG=$(~/noema-players/.venv/bin/python -c 'import noema_orin, os; print(os.path.dirname(noema_orin.__file__))')
cp -a ~/noema-orin-src ~/backups/noema-orin-src.1114be6.$S && cp -a "$PKG" ~/backups/noema_orin-site.1114be6.$S
diff -rq ~/noema-orin-src ~/backups/noema-orin-src.1114be6.$S && diff -rq "$PKG" ~/backups/noema_orin-site.1114be6.$S && echo backups-equal
```

**2c. Sync and install, from a wheel built on the Mac.**
- **Why a wheel.** `pip install .` on the Orin would download an unpinned setuptools from PyPI. The Orin's venv has no setuptools, pip has no built wheel cached there (read-only, 2026-12-10T21:20Z), and `pyproject.toml` needs `setuptools>=61` to build. That would be a download with no receipt. The 12-08 deploy most likely made one too: its receipt names none (INFERRED).
- **So:**
  - build the pure-Python wheels on the Mac from uv's local cache only (`--offline` fails rather than download);
  - check each wheel's package digest;
  - install on the Orin with `--no-index`, so nothing is downloaded there.
- **Tested 2026-12-10T21:25Z, on the Mac only.**
  - Offline wheels built from `332c4d8` and `1114be6`, with setuptools 84.2.1 from uv's cache, gave exactly `b7b4ce40…314e0750f` (the new digest) and `631157c5…8f9ab8` (the installed one).
  - The source sync stays as it was, because the scripts and `deploy/` run from `~/noema-orin-src`.

```bash
# on the Mac, with W and D from 2a. Expect the old digest, then the new one
for t in old new; do   # build from a copy, so $W/new stays exactly git's tree for the rsync below
  rm -rf $W/b-$t && cp -R $W/$t $W/b-$t
  mkdir -p $W/whl-$t && (cd $W/b-$t && uv build --wheel --offline --out-dir $W/whl-$t . > $W/build-$t.log 2>&1) || { tail $W/build-$t.log; break; }
  rm -rf $W/chk && mkdir $W/chk && (cd $W/chk && unzip -q $W/whl-$t/noema_orin-*.whl && cd noema_orin \
    && find . -type f \( -name '*.py' -o -name '*.js' -o -name '*.html' -o -name '*.css' \) | LC_ALL=C sort | xargs shasum -a 256 | shasum -a 256)
done
ssh -4 -o BatchMode=yes orin "mkdir -p backups/wheel-1114be6 backups/wheel-${D:0:7}" < /dev/null
scp -4 -o BatchMode=yes $W/whl-old/noema_orin-*.whl orin:backups/wheel-1114be6/
scp -4 -o BatchMode=yes $W/whl-new/noema_orin-*.whl orin:backups/wheel-${D:0:7}/
rsync -rc --itemize-changes -e 'ssh -4 -o BatchMode=yes' $W/new/ orin:noema-orin-src/ | grep -c '^<f'   # files changed
```

```bash
# on the Orin, D7 = the first 7 characters of D
~/noema-players/.venv/bin/pip install --no-index --no-deps --force-reinstall ~/backups/wheel-<D7>/noema_orin-*.whl
```

Then rerun 2a's digest on the Orin. It must now equal the "new" digest.

**2d. Restart (on the Orin).**

**First, llama-server's output off the journal (#470, D-148).**
- **Why.** A llama-server binary writes about 1,400 INFO lines a minute to the journal. `ForwardToSyslog=yes` then copies them to `/var/log/syslog`, which has never rotated because `logrotate` is not installed (4.3 GB on 2026-12-10).
- **Which server it is (found at the deploy, 2026-12-11).** The flood comes from `noema-embed-server` (identifier `llama-server`, the same binary), not from `noema-llama-server`, which is quiet. So the drop-in below moves only the quiet server's output. The journald drop-in is what stops the syslog copy. The embed server's lines stay in the journal, which journald caps by itself.
- **The change.** A drop-in sends llama-server's output to `~/noema-players/logs/llama-server.log`, which `noema-logrotate` already rotates (8 MB × 5). A journald drop-in stops the syslog copy.
- **Order.** Both restart something, so they run here, before the residents roll.
- **Out of the repo.** The llama-server unit itself is not in the repo (`~/.config/systemd/user/noema-llama-server.service`); the drop-in is the only change to it.

```bash
D=~/.config/systemd/user/noema-llama-server.service.d; mkdir -p $D
printf '[Service]\nStandardOutput=append:%%h/noema-players/logs/llama-server.log\nStandardError=inherit\n' > $D/log-file.conf
systemctl --user daemon-reload && systemctl --user restart noema-llama-server
sleep 2; PID=$(systemctl --user show -p MainPID --value noema-llama-server)   # the port is ${NOEMA_LLAMA_PORT} in the unit, so read it from the socket
P=$(until ss -ltnp | grep -q "pid=$PID,"; do sleep 5; done; ss -ltnp | grep "pid=$PID," | awk '{print $4}' | sed 's/.*://' | head -1)
until curl -sf "localhost:$P/health" > /dev/null; do sleep 5; done; echo llama-ready
sudo mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nForwardToSyslog=no\n' | sudo tee /etc/systemd/journald.conf.d/zz-noema.conf > /dev/null   # zz-: sorts after rsyslog's /usr/lib/.../syslog.conf
systemd-analyze cat-config systemd/journald.conf | grep '^ForwardToSyslog' | tail -1   # must print ForwardToSyslog=no
sudo systemctl restart systemd-journald
```

**Then compress the old syslog (owner: "Yes, compress it", D-148).**
- **What it holds.** `/var/log/syslog` holds the Orin's only system history since 2026-07-01: about 2.8 M system lines beside the llama-server flood. Keep it, compressed. Nothing is deleted.
- **How `--rm` works.** zstd removes the uncompressed file only after the compressed one is written. The file is then tested.
- **The estimate.** A ratio of about 10.5, from two read-only 200 MB samples on 2026-12-10, so about 4.29 GB becomes about 410 MB. Each sample took under 1 s.

```bash
N=/var/log/syslog.20260701-$(date -u +%Y%m%d)
sudo mv /var/log/syslog $N && sudo systemctl kill -s HUP rsyslog
sudo nice -n 19 ionice -c3 zstd -q -T2 --rm $N && sudo zstd -q -t $N.zst && ls -l $N.zst
```


Checked when all of these hold:
- `llama-ready` printed. The drop-in passed `systemd-analyze --user verify`, and the port-and-health lookup was tried read-only on the Orin on 2026-12-10;
- the last `ForwardToSyslog` in `systemd-analyze cat-config systemd/journald.conf` is `no`. rsyslog ships `/usr/lib/systemd/journald.conf.d/syslog.conf` with `ForwardToSyslog=yes`. Drop-ins apply in filename order across directories, so a file named `noema.conf` loses to it. That happened at the 2026-12-11 deploy, until the file was renamed `zz-noema.conf`;
- `journalctl --user -u noema-llama-server --since -1min` is about 0 lines (the `llama-server` identifier also covers the embed server's flood, which stays);
- `~/noema-players/logs/llama-server.log` exists. After the 2026-12-11 restart it held 846 bytes and did not grow over the next minutes;
- `/var/log/syslog`, if rsyslog recreated it, stays the same size over a minute;
- `zstd -t` passed, and `$N.zst` is about 410 MB.

**Then the deploy's restart:**

```bash
TS=$(date -u +%Y%m%dT%H%M%SZ); L=~/noema-players/logs
systemctl --user restart noema-dashboard
for u in noema-player@m0{1..6} noema-maint-patrol; do echo "$u $(stat -c %s $L/$u.log)"; done > ~/backups/log-marks.$TS
cd ~/noema-orin-src && nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.deploy.$TS.log 2>&1 < /dev/null &
```

Wait for `done` and 7 `took a turn`. Then check:
- **Tracebacks.** With the count snippet, `Traceback` is 0 for every unit, or every one is a network drop by [Telling a network drop from a raise](V1-FLAG-WINDOWS.md#telling-a-network-drop-from-a-raise). Record each drop's time.
- **Restarts.** `NRestarts` is unchanged.
- **The `maint` unit** matches the repo:
  ```bash
  diff "$(systemctl --user show -p FragmentPath --value noema-maint-patrol)" ~/noema-orin-src/deploy/systemd/noema-maint-patrol.service && echo maint-unit-matches
  ```

If a check fails, roll back (2g).

**2e. Client 0.3.7, one unit first (on the Orin).**

**Why after the deploy.** `1114be6`'s allow-lists end at 0.3.6. They are in `official_client.py`, the T4a loopback proof, and `official_isolated.py`, the offline-spark client, and #437 adds 0.3.7 to both. The residents' own path checks no client version (`OBSERVED` in `players.py` and `orin_adapter.py`); 0.3.7's only runtime change is in `noema_client/auth.py`, which Noema-Orin's `src/` never imports (#437).

The file, from PyPI's JSON API:

| | |
|---|---|
| File | `noema_client-0.3.7-py3-none-any.whl` |
| Size | 89,698 bytes |
| sha256 | `955796e15f257452da91c578cfefe9745e9b5577bfd8554047dee062ceee4239` |
| Uploaded | 2026-12-08T00:43Z |

Its declared dependencies equal 0.3.6's: none outside the `ws` and `dev` extras. So `--no-deps` changes nothing else in the shared venv.

```bash
TS=$(date -u +%Y%m%dT%H%M%SZ); V=~/noema-players/.venv/bin; L=~/noema-players/logs
printf 'noema-client==0.3.7 --hash=sha256:955796e15f257452da91c578cfefe9745e9b5577bfd8554047dee062ceee4239\n' > ~/backups/client-0.3.7.req
$V/pip freeze > ~/backups/pip-freeze.pre-0.3.7.$TS
$V/pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes -r ~/backups/client-0.3.7.req
$V/pip freeze | diff ~/backups/pip-freeze.pre-0.3.7.$TS -   # expect only the noema-client line to change
for u in noema-player@m0{1..6} noema-maint-patrol; do echo "$u $(stat -c %s $L/$u.log)"; done > ~/backups/log-marks.$TS
cd ~/noema-orin-src && UNITS="noema-player@m01" nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.client-m01.$TS.log 2>&1 < /dev/null &
```

**Why one unit first.** The venv is shared, so any unit that restarts from now on loads 0.3.7. Check m01 first, then roll the rest:

```bash
cd ~/noema-orin-src && UNITS="noema-player@m02 noema-player@m03 noema-player@m04 noema-player@m05 noema-player@m06 noema-maint-patrol" \
  nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.client-rest.$TS.log 2>&1 < /dev/null &
```

**m01 is checked when all of these hold** (my proposal; change it if you like):
- it took a turn;
- with the count snippet, `Traceback` is 0, or every one is a network drop by [Telling a network drop from a raise](V1-FLAG-WINDOWS.md#telling-a-network-drop-from-a-raise);
- at 15 min, it has taken 3 or more turns (`"turn":`).

**2f. Close.**
- **The receipt.** Write `docs/evidence/DEPLOY-<D short>-<date>.md` in the form of [DEPLOY-CYCLE-WAIT-2026-12-08.md](../evidence/DEPLOY-CYCLE-WAIT-2026-12-08.md). It holds the digests, the changed-file count, the download's name, source, size and sha256, the `pip freeze` diff and the counts.
- **The decision record.** A D-NNN.
- **The hand-off.** Update NEXT.md, and comment on #426 and #437.
- **Next.** Step 3, the 24 h #355 soak, starts right after: [below](#step-3-the-355-soak-observation-only).

**2g. Rollback (on the Orin).**

```bash
# the client: 0.3.6, by hash (noema_client-0.3.6-py3-none-any.whl, 89,688 bytes)
printf 'noema-client==0.3.6 --hash=sha256:9674acbb258e58ea1375f11935183e7afe1734c6719dbbf0f33ff5ef1d93fd26\n' > ~/backups/client-0.3.6.req
~/noema-players/.venv/bin/pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes -r ~/backups/client-0.3.6.req
# the code: from 2b's backups (--delete drops the files added since 1114be6)
S=<2b's date>
rsync -rc --delete ~/backups/noema-orin-src.1114be6.$S/ ~/noema-orin-src/
~/noema-players/.venv/bin/pip install --no-index --no-deps --force-reinstall ~/backups/wheel-1114be6/noema_orin-*.whl   # from 2c; no download
systemctl --user restart noema-dashboard
cd ~/noema-orin-src && nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.rollback.$(date -u +%Y%m%dT%H%M%SZ).log 2>&1 < /dev/null &
```

**The log change, if it alone misbehaves:** `rm ~/.config/systemd/user/noema-llama-server.service.d/log-file.conf && systemctl --user daemon-reload && systemctl --user restart noema-llama-server`, then `sudo rm /etc/systemd/journald.conf.d/zz-noema.conf && sudo systemctl restart systemd-journald`. The journal stays on the NVMe either way.

Roll back the client alone if only 2e failed. Code `1114be6` must not run with client 0.3.7.

## Step 3: the #355 soak (observation only)

**Starts** when 2e's second roll reaches `done` and every unit is active with its `NRestarts` unchanged.

**Restarted (D-156).**
- **The first soak.** It ran from 2026-12-11T01:09:21Z to 03:46Z in `~/backups/soak-355/`.
- **Why it restarted.** D-154 and D-155 were deployed inside it.
- **The current soak.** It runs from mark 0 at 03:54:51Z in `~/backups/soak-355-r2/`. Use that folder in place of `~/backups/soak-355` in the commands below. It changes nothing on the Orin: no setting, no restart, no install. It lasts 24 h and is also flag 1's baseline ([V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md)).

**The count.** A canonical receipt carries no time and no session key (POSTDEPLOY-REPORT.md item 4). So the soak counts a journal delta with `noema_orin.soak_outcomes`, which step 2 ships:
- **`mark`** saves each resident's receipt ids and settled-row counters to a file. The file stays on the Orin, at mode 0600, and is never overwritten.
- **`report`** counts, per role, the receipts that are new since a mark. It prints counts only, never an id.
- **Exact or a lower bound.** The journal keeps its last 256 receipts, and every receipt write comes with one `accepted` or `rejected` increment. So a count is `EXACT` when that member's settled rows rose by 256 or fewer since the mark (`processed_delta`). Otherwise it is `LOWER_BOUND`: that still proves "at least one", but a zero under it is `UNKNOWN`.
- **So readings are every 3 h, chained.** At the +1 h CW-3 reading the fleet took about 67 turns per unit per hour, so a 3 h window holds about 200. Each reading writes the next mark from the same journal reads, so there is no gap between windows. If a window reads `LOWER_BOUND` for a member, shorten the next one.

```bash
# on the Orin, right after 2e's second roll is done: mark 0
D=~/backups/soak-355; mkdir -p -m 700 $D; P=~/noema-players/.venv/bin/python
$P -m noema_orin.soak_outcomes mark --out $D/mark-0.json
for u in noema-player@m0{1..6} noema-maint-patrol; do echo "$u $(stat -c %s ~/noema-players/logs/$u.log)"; done > $D/log-marks
# every 3 h, reading n = 1 to 8: the window since mark n-1, and mark n
n=1; $P -m noema_orin.soak_outcomes report --mark $D/mark-$((n-1)).json --next-mark $D/mark-$n.json > $D/report-$n.json
~/noema-players/.venv/bin/python -c 'import json,sys; r=json.load(open(sys.argv[1])); print(r["roles"]); print({m["member"]: (m["status"], m["new_receipts"], m["useful"], m["count"], m["processed_delta"]) for m in r["members"]})' $D/report-$n.json
```

With each reading, also record health: `Traceback` with the count snippet against `$D/log-marks`, sorted into network drops and raises by [Telling a network drop from a raise](V1-FLAG-WINDOWS.md#telling-a-network-drop-from-a-raise), and each unit's `NRestarts`. Keep the evidence classes apart, as POSTDEPLOY-REPORT.md says: accepted, refused and unknown turns come from `noema_orin.postdeploy`, and useful outcomes only from these reports.

**Reading the result, per role over the 24 h:**
- `AT_LEAST_ONE` if any window says so;
- `ZERO` only if every window is `EXACT` with 0 useful;
- otherwise `UNKNOWN`.

Step 3 is done when every role is `AT_LEAST_ONE`, or each other role has a cause observed from its own verbs and refusals (#355). A traceback or a restart is reported with the soak, and handled as an incident outside this runbook.

**Close.** Write `docs/evidence/SOAK-355-<date>.md`, with per role the verdict, per window the counts and `EXACT` or `LOWER_BOUND`, and the health counts. Comment on #355, update NEXT.md, then start step 4 ([V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md)).
