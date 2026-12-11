# Receipt: CW-3 "after" window, 2026-12-09 to 2026-12-10

CW-3 (#425), the 24 h reading with the cycle-wait rule on, measured with CW-2's `scripts/cycle_rate.py` over all seven fleet Controllers. It is read the same way as the [before receipt](CYCLE-WAIT-BEFORE-2026-12-09.md). Spec: [R5 in the cycle-wait SPEC](../agency/cycle-wait/SPEC.md#r5-measure-by-time-windows-fleet-wide).

- **Evidence label:** `TELEMETRY` (the Controllers' private transition logs). Unit identities, process environments and Wi-Fi event types are `OBSERVED`. Nothing here is canonical world evidence. It says nothing about world progress or `useful_outcomes`.
- **Window:** 2026-12-09T23:33:00Z to 2026-12-10T23:33:00Z (86,400 s), with `NOEMA_CYCLE_WAIT=1` on all seven Controllers (m01 to m06 and `maint`).
- **Exclusions:** 24 Wi-Fi spans, 13,052 s in all (D-147, D-149). No restart.
- **Captured:** 2026-12-10T23:56Z to 2026-12-11T00:10Z, over `ssh -4 -o BatchMode=yes orin` (stdin from `/dev/null`), read-only. Nothing on the Orin was changed. Process environments were read for key names and the exact flag line only. Only counts and aggregate JSON left the Orin.
- **Who wrote it.** The scheduled after-receipt task started at 23:45Z but stopped at its first command, waiting for a permission prompt. So the attended session wrote this receipt by the same steps.

## How the rule was turned on

- **When.** In an attended session on 2026-12-09 (TS `20261209T232514Z`).
- **What changed.** Both override files were backed up, and each got the line `NOEMA_CYCLE_WAIT=1` appended. Then one rolling restart ran. It reached `done` at 23:32:13Z, with 7 of 7 units taking a turn.
- **The check at T0.** Every unit was active with NRestarts 0. Every process environment held `NOEMA_CYCLE_WAIT=1` once, and so did each file. There were 0 Tracebacks since the log marks.
- **The marks.** Log marks are in `~/backups/log-marks.20261209T232514Z` on the Orin.

## Units and the rule state

Read at 2026-12-10T23:56:49Z with `systemctl --user show <unit> -p MainPID -p NRestarts -p ActiveEnterTimestamp` and each process's `/proc/<pid>/environ` (key names and the exact line only).

| Unit | MainPID | NRestarts | Active since (UTC) | `NOEMA_CYCLE_WAIT=1` lines | `NOEMA_TRANSITION_LOG` key |
|---|---|---|---|---|---|
| `noema-player@m01` | 113838 | 0 | 2026-12-09 23:25:14 | 1 | 1 |
| `noema-player@m02` | 114287 | 0 | 2026-12-09 23:25:50 | 1 | 1 |
| `noema-player@m03` | 114901 | 0 | 2026-12-09 23:26:35 | 1 | 1 |
| `noema-player@m04` | 115077 | 0 | 2026-12-09 23:27:11 | 1 | 1 |
| `noema-player@m05` | 115478 | 0 | 2026-12-09 23:28:17 | 1 | 1 |
| `noema-player@m06` | 115848 | 0 | 2026-12-09 23:29:27 | 1 | 1 |
| `noema-maint-patrol` | 116277 | 0 | 2026-12-09 23:30:48 | 1 | 1 |

Every start time is the CW-3 roll's, before T0, and every unit is still active with NRestarts 0. So no unit restarted in the window and no restart exclusion is needed. Both `runtime-overrides.env` and `maint-overrides.env` hold the line `NOEMA_CYCLE_WAIT=1` once.

## Coverage

Oldest retained turn row per member, across `transitions-*.jsonl.gz` and `transitions.jsonl` in `~/noema-players/<member>/mind/`, read at about 23:58Z:

| Member | Segments | Oldest row (UTC) | Covers T0 | Newest row (UTC) |
|---|---|---|---|---|
| m01 | 32 | 2026-12-05 20:23:42 | yes | 2026-12-10 23:56:36 |
| m02 | 32 | 2026-12-06 13:51:25 | yes | 2026-12-10 23:56:43 |
| m03 | 32 | 2026-12-07 10:44:16 | yes | 2026-12-10 23:56:38 |
| m04 | 32 | 2026-12-08 08:54:36 | yes | 2026-12-10 23:56:34 |
| m05 | 32 | 2026-12-04 15:51:20 | yes | 2026-12-10 23:56:56 |
| m06 | 32 | 2026-12-06 01:40:55 | yes | 2026-12-10 23:56:45 |
| `maint` | 15 | 2026-12-08 20:32:18 | yes | 2026-12-10 23:56:52 |

No member is partial.

## Exclusions

### Network drops and band moves (D-147, D-149)

- **What is excluded.** Each Wi-Fi drop and each band move is excluded from 60 s before it to 300 s after the reconnect or the switch back, with overlapping spans merged.
- **Where the times come from.**
  - Drops come from the Mac's capture log, `~/noema-release-evidence/cw3-after/wifi-events.log` (#470).
  - Band moves (`CTRL-EVENT-STARTED-CHANNEL-SWITCH`) come from the Orin's journal, which has been on the NVMe since 07:33:46Z.
- **What happened.** There were 2 drops and 27 band-move round trips, merged into 24 spans totalling 13,052 s (3 h 37 min). Every time is UTC on 2026-12-10.

**Turn time lost** is `INFERRED`, from pacing. It is not a measured stall.
- For each member, take its longest turn gap that overlaps the span, minus its p95 gap outside all spans. A gap shorter than the p95 counts as 0.
- "Lost" is the sum over members, in member-seconds.
- The p95 gaps were m01 70, m02 73, m03 31, m04 69, m05 69, m06 71 and `maint` 72 s.
- A streaming script read the turns twice, and both runs gave the same counts (11,251 turns, 3,443 member-seconds lost).

| Span | Event | Seconds | Turns | Expected at pace | Longest gap (member, s) | Lost (member-s) |
|---|---|---|---|---|---|---|
| 03:14:42–03:22:21 | Drop: disconnect 03:15:42, reconnect 03:17:21 | 459 | 56 | 60.0 | m02 98 | 124 |
| 03:53:10–03:59:42 | Band move | 392 | 50 | 51.3 | m06 100 | 39 |
| 04:02:26–04:10:09 | Band move | 463 | 60 | 60.6 | m05 98 | 82 |
| 05:04:10–05:19:05 | Drop: disconnect 05:05:10, reconnect 05:10:25; then a band move to 05:14:05 | 895 | 70 | 117.1 | m04 546 | 2,274 |
| 08:44:05–08:50:17 | Band move | 372 | 46 | 48.7 | m02 102 | 170 |
| 09:23:24–09:34:30 | Band move | 666 | 90 | 87.1 | m02 69 | 0 |
| 09:53:00–09:59:32 | Band move | 392 | 54 | 51.3 | m06 65 | 0 |
| 12:27:09–12:41:13 | Band move | 844 | 114 | 110.4 | maint 68 | 0 |
| 13:16:13–13:27:19 | Band move | 666 | 83 | 87.1 | maint 102 | 178 |
| 14:00:56–14:08:45 | Band move | 469 | 63 | 61.4 | m01 66 | 0 |
| 14:15:59–14:22:31 | Band move | 392 | 51 | 51.3 | m02 103 | 55 |
| 16:34:55–16:41:28 | Band move | 393 | 53 | 51.4 | m02 68 | 0 |
| 16:44:00–16:50:32 | Band move | 392 | 48 | 51.3 | m02 80 | 17 |
| 17:11:17–17:17:49 | Band move | 392 | 51 | 51.3 | m02 78 | 14 |
| 18:02:51–18:09:24 | Band move | 393 | 51 | 51.4 | maint 110 | 38 |
| 18:19:49–18:30:14 | Band move | 625 | 80 | 81.8 | m01 103 | 104 |
| 18:34:48–18:41:20 | Band move | 392 | 51 | 51.3 | maint 116 | 48 |
| 19:12:04–19:18:28 | Band move | 384 | 50 | 50.2 | maint 79 | 15 |
| 19:45:36–20:07:34 | Band move | 1,318 | 171 | 172.4 | m06 102 | 95 |
| 20:22:22–20:32:48 | Band move | 626 | 83 | 81.9 | m05 69 | 25 |
| 20:40:34–20:47:43 | Band move | 429 | 57 | 56.1 | maint 104 | 33 |
| 20:51:50–21:02:24 | Band move | 634 | 82 | 82.9 | m06 75 | 11 |
| 22:15:44–22:22:21 | Band move | 397 | 52 | 51.9 | m02 118 | 45 |
| 23:14:13–23:25:20 | Band move | 667 | 90 | 87.3 | maint 101 | 76 |
| **All 24** | | **13,052** | | | | **3,443** |

The 05:04Z span accounts for 2,274 of the 3,443 member-seconds lost: every member had a gap of 336–546 s across that drop. No other span lost more than 178 member-seconds, and 8 lost none.

### Before 03:15:10Z: no Wi-Fi record

- **Why there is none.** Until 07:33Z the journal was in RAM and had wrapped, and the capture log starts at 03:15:10Z. So drops and band moves from 23:33Z to 03:15Z are `NOT_COMPUTABLE`.
- **The turn record instead.** That span holds 1,748 turns. The longest turn gaps were m01 99, m02 98, m03 64, m04 101, m05 110, m06 107 and `maint` 122 s, against p95 gaps of 31–73 s.
- **So.** The turns show no drop there (`INFERRED`), and nothing in that span is excluded.

### Not exclusions

- **Two live changes the owner chose (D-148).** At 07:33:46Z the journal moved to the NVMe. At 07:34:13Z the Wi-Fi profile's `autoconnect-retries` went to 0. Neither restarted a unit or touched a Controller.
- **A memory squeeze I caused (20:41–20:46Z).**
  - **What happened.** Two read-only `load_turns` readers ran at once, about 1.9 GB each, and `MemAvailable` fell to 70 MB.
  - **The effect.** Nothing restarted, nothing was OOM-killed, Tracebacks stayed at 30, and no turn gap went above 104 s.
  - **Excluded anyway.** It lies wholly inside the 20:40:34–20:47:43Z band-move span.
  - **What changed.** Since then, readers run one at a time (runbook 1d).
- **Reader count race.**
  - **The problem.** Until step 2, the installed reader can lose rows when a log rotates during a read. A 20:40Z read gave 9,762 turns for the window instead of 9,858. #479 fixes this; it ships with step 2.
  - **How this receipt guards against it.** Every count here was read twice and the two agreed. The `late_waits` run below used `main`'s reader, which has the fix, and gave the same turn counts.

## Reading

```bash
~/noema-players/.venv/bin/python ~/noema-orin-src/scripts/cycle_rate.py \
  --window 2026-12-09T23:33:00Z 2026-12-10T23:33:00Z \
  --exclude 2026-12-10T03:14:42Z 2026-12-10T03:22:21Z   # ...and the 23 other spans in the table above
```

- **The two runs.** Run twice, one at a time, with `MemAvailable` at 3,457 MB and 3,799 MB beforehand. The two outputs were identical.
- **Turns.** 9,595 fleet turns outside the exclusions, against 11,251 in the whole window.
- **Members.** `members_without_logs` is `[]` and all seven are in `members_seen`.
- **Which figures are which.** Figures below are with the exclusions unless marked "whole window". The whole-window figures are from the +24 h reading (23:33Z), read the same way without `--exclude`.

### Before and after

| Measure | Before (2026-12-08 20:32Z – 12-09 20:32Z) | After, with exclusions | After, whole window |
|---|---|---|---|
| M1: cycles committed | 0 (24670 to 24670) | 94 (24670 to 24764) | 94 |
| M1: per 24 h | 0.0 | 110.73 (per 24 h of included time, 73,348 s) | 94.0 |
| M1: longest hold | 24670: 98,307 s, still open | 24670: 109,845 s, closed (it began before the rule was on) | the same |
| M2: share covered | `NOT_COMPUTABLE` (no closed cycle) | 0.9677 (90 of 93) | 0.9681 (91 of 94) |
| M2: counting late WAITs (`INFERRED`) | — | 0.9892 | 0.9894 |
| M3: RECHARGE accepted | 0 | 101 (118.97 per 24 h), 0 rejected | 125, 0 rejected |
| M3: HARVEST accepted | 0 | 343 (404.04 per 24 h), 264 rejected | 400, 309 rejected, 7 unknown |
| M4: forced WAITs | 0 | 66 (0.69% of turns) | 83 (0.74%) |
| M4: displaced role work | 0 | 0 (0.0%) | 0 (0.0%) |
| M5: median energy at session end (m01 … m06, `maint`) | 1, 2, 2, 5, 1, 2, 80 | 1, 2, 2, 5, 2, 79, 80 | the same |

### M1: the clock moves

- **24670 committed.** Cycle 24670 had been open since 2026-12-08T17:13:33Z, held by m04's INSPECT loop (#426). It committed 11 minutes into the window: 24671 was first seen at 23:44:18Z. Its 109,845 s hold is the window's longest only because it began 30 h before the rule was on.
- **The other 93 cycles.** Their holds are each cycle's first sighting to the next's, fleet-wide, read twice. They are well inside the spec's bound of twice `NOEMA_CYCLE_WAIT_MIN_SECONDS` (1,800 s):

| Measure | Seconds |
|---|---|
| Longest | 1,064 (24690) |
| Next four | 1,044 (24683), 1,041 (24727), 1,040 (24736), 1,036 (24703) |
| p90 | 1,025 |
| Median | 993 |
| Shortest | 177 |

The median sits just above the 900 s grace. So the clock now runs at about the rule's pace floor (R2), as designed, not faster.

### M2: three holdouts, two explained

| Cycle | Holdout | `late_waits` (`INFERRED`) | What the member did in the cycle |
|---|---|---|---|
| 24711 | m02, m06 | explained: both WAITed under 24710 after its last first-WAIT | m02: HARVEST ×2, then its session ended. m06: HARVEST ×2, REPAIR |
| 24752 | m02 | **not explained** | SUPPLY, HARVEST; no WAIT and no session end |
| 24755 | m02 | explained: m02 WAITed under 24754 after its last first-WAIT | SUPPLY, HARVEST |

- **Where `late_waits` comes from.** The Orin's installed `cycle_rate` has no `late_waits` until step 2. So it was computed from a temporary copy of `main`'s module, as runbook 1f says: read-only, with the copy removed afterwards. Its turn counts matched the installed reader's: 11,251 for the whole window and 9,595 with the exclusions.
- **What a holdout is.** A holdout is a member that acted in a cycle and had no confirmed WAIT there, but the cycle committed anyway. So a holdout did not hold the clock.
- **24752.** Why the world committed it without m02's WAIT is `NOT_COMPUTABLE` from the transition logs. m02's WAIT under 24751 came before that cycle's last first-WAIT, so the late-WAIT rule does not cover it.
- **Against the target.** M2's starting target is 100% (R5). It ends at 96.77%, or 98.92% counting late WAITs. **That target is not met.**
- **Other figures.** `held_after_fleet_waited.cycles` is `[]`. Its `reason` is the listing criterion, not a finding.
- **The last waiter.** m04 was the last to WAIT in 82 of the 90 covered cycles, m02 in 4, m05 in 3 and m01 in 1.

### M3, M4 and M5

- **M3.** RECHARGE and HARVEST were accepted again, after a before window with none. HARVEST rejections were 264 against 343 accepted. This receipt does not read the reasons, and what the counts mean for the world is out of scope (see above).
- **M4.**
  - **Forced WAITs.** All 66 were m04's: 0.69% of turns, against a 5% limit. The whole window had 83, the same as the log's `"cycle_wait_replaced"` lines.
  - **Displaced role work.** None, against a 2% limit. At every 6 h reading it was 0.0.
- **M5.** m06's median energy at session end went from 2 to 79, and m05's from 1 to 2. The rest are unchanged. This receipt does not say why.

## Verbs per member

Counted on the Orin from the same rows over the whole window, read twice (identical). Before values are from the before receipt.

| Member | Before: turns, verbs | After: turns, verbs |
|---|---|---|
| m01 | 1,270: MOVE 846, WAIT 424 | 1,356: MOVE 878, WAIT 460, COMMEMORATE 18 |
| m02 | 1,267: WAIT 1,009, MOVE 258 | 1,331: WAIT 745, SUPPLY 293, HARVEST 193, MOVE 67, RECHARGE 31, REMEDIATE 2 |
| m03 | 2,792: WAIT 1,862, MOVE 930 | 3,189: WAIT 2,037, MOVE 899, REMEDIATE 109, HARVEST 67, REPAIR 46, RECHARGE 31 |
| m04 | 1,266: INSPECT 1,266, no WAIT | 1,343: INSPECT 1,051, WAIT 117 (83 forced), MOVE 68, REPAIR 64, RECHARGE 31, RECONSTRUCT_SUPERSEDE 10, LOOK 2 |
| m05 | 1,271: MOVE 848, WAIT 423 | 1,347: MOVE 750, WAIT 421, ORG_OFFICE_ACT 83, INSPECT 47, RECHARGE 31, LOOK 15 |
| m06 | 1,274: WAIT 1,012, MOVE 262 | 1,341: WAIT 852, MOVE 226, HARVEST 219, REPAIR 43, RECHARGE 1 |
| `maint` | 1,276: WAIT 1,276 | 1,344: WAIT 1,107, HARVEST 237 |

- **m04's loop is still there.** INSPECT is 78% of m04's turns.
- **But it no longer holds the clock.** The rule forces m04's WAIT once per cycle after the grace (R2), 83 times in the window. m04 also WAITed 34 times on its own.
- **The loop's own fix is not in this window.** #436 fixes the loop itself (#426), and it ships with step 2.

## Log counts since the mark

Counted with the snippet in [V1-FLAG-WINDOWS.md](../handoff/V1-FLAG-WINDOWS.md#counting-log-lines), `M=~/backups/log-marks.20261209T232514Z`, at the +24 h reading (23:33–23:36Z).

| Unit | `Traceback` | `"cycle_wait_replaced"` |
|---|---|---|
| `noema-player@m01` | 6 | 0 |
| `noema-player@m02` | 5 | 0 |
| `noema-player@m03` | 5 | 0 |
| `noema-player@m04` | 4 | 83 |
| `noema-player@m05` | 4 | 0 |
| `noema-player@m06` | 3 | 0 |
| `noema-maint-patrol` | 3 | 0 |
| **All** | **30** | **83** |

- **What the 30 Tracebacks were.** Every one is `websockets.exceptions.ConnectionClosedError` with 1011 keepalive. That is a network drop under D-146 as amended by D-149, not a Controller raise.
- **When they came.**
  - 28 came with the 03:15Z and 05:05Z drops.
  - 2 came between 11:33Z and 14:33Z, while the router moved the Orin between bands 14 times.
  - None came after 14:33Z, through 14 more round trips.

## The 3-hourly readings

Copied from the readings file (`~/noema-release-evidence/cw3-after/readings.md`).
- **"Displaced (window)" is corrected.** The file's cells from +12 h on held the forced-WAIT share by mistake; its last row records the correction.
- **The longest-hold column** is the 24670 hold (109,845 s, closed) at every reading, so the table gives each reading's last-6 h longest hold instead.

| UTC | Since T0 | Turns | Cycles committed | Longest hold, last 6 h | Forced WAITs | Displaced (window) | Displaced (last 6 h) | Tracebacks | NRestarts (7 units) | Flag lines | Stop rule |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 12-09 23:50Z | +0.3 h | — | 24670 committed | — | 1 | — | — | 0 | all 0 | 1, 1 | ok |
| 12-10 00:33Z | +1 h | 468 | 3 | — | 4 | 0.0 | — | 0 | all 0 | 1, 1 | ok |
| 05:33Z | +6 h | 2,798 | 22 | — | 23 | 0.0 | 0.0 | 28 | all 0 | 1, 1 | literal trigger; owner kept it on (D-147) |
| 08:33Z | +9 h | 4,221 | 33 | 1,064 (24690) | 34 | 0.0 | 0.0 | 28 | all 0 | 1, 1 | ok |
| 11:33Z | +12 h | 5,654 | 45 | 1,036 (24703) | 43 | 0.0 | 0.0 | 28 | all 0 | 1, 1 | ok; first holdout (24711) |
| 14:33Z | +15 h | 7,077 | 56 | 1,036 (24703) | 54 | 0.0 | 0.0 | 30 | all 0 | 1, 1 | band moves; owner kept it on (D-149) |
| 17:33Z | +18 h | 8,456 | 67 | 1,041 (24727) | 64 | 0.0 | 0.0 | 30 | all 0 | 1, 1 | ok |
| 20:33Z | +21 h | 9,858 | 78 | 1,041 (24727) | 75 | 0.0 | 0.0 | 30 | all 0 | 1, 1 | ok |
| 23:33Z | +24 h | 11,251 | 94 | 1,027 (24737) | 83 | 0.0 | 0.0 | 30 | all 0 | 1, 1 | ok |

## Stop rule: never tripped by a raise

The rule's three stops, as amended (D-147, D-149):
- **A Controller raises.** No unit restarted, and every Traceback was a network drop.
  - **+6 h.** A literal reading of "any Traceback" fired. The owner kept CW-3 on and ruled that a network drop is not a stop (D-147).
  - **+15 h.** Two 1011s came during band moves with no disconnect. The owner kept CW-3 on and ruled that a band move is a network drop (D-149).
- **Displaced role work above 2% over 6 h.** It was 0.0 at every 6 h reading.
- **The owner says stop.** The owner did not.

**Result:** CW-3 ran its full 24 h and the rule stays on.

## Against the spec's starting thresholds (R5)

| Threshold | After | Met |
|---|---|---|
| M1 rises | 0 → 94 cycles | yes |
| No cycle held longer than 1,800 s by a fleet Controller | longest after 24670: 1,064 s | yes |
| M2 reaches 100% | 96.77% (98.92% counting late WAITs; 24752 unexplained) | **no** |
| M3 rises | 0 → 101 RECHARGE and 343 HARVEST accepted | yes |
| Forced WAITs ≤ 5% of turns | 0.69% | yes |
| Displaced role work ≤ 2% | 0.0% | yes |

R5 calls these starting thresholds, to be re-derived after the first window. M2 is the one that misses. Its three holdouts are cycles that committed without a member's WAIT, so none held the clock. The one late WAITs do not explain, 24752, is left `NOT_COMPUTABLE`.

## Next

- **The decision.** CW-3 ends with the rule on, as specified, and this receipt closes #425 (runbook 1f). Rolling back stays available at any time with runbook step 1e (the flag to 0, then one rolling restart).
- **Step 2.** Deploy `main`, then client 0.3.7. It carries #436's loop fix (#426) and #479's reader fix.
