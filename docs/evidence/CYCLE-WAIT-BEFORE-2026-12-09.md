# Receipt: CW-3 "before" window, 2026-12-08 to 2026-12-09

CW-3 (#425), the 24 h reading with the cycle-wait rule off, measured with CW-2's `scripts/cycle_rate.py` over all seven fleet Controllers. The "after" window is read the same way once the owner turns the rule on. Spec: [R5 in the cycle-wait SPEC](../agency/cycle-wait/SPEC.md#r5-measure-by-time-windows-fleet-wide).

- **Evidence label:** `TELEMETRY` (the Controllers' private transition logs). Unit identities and process environments are `OBSERVED`. Nothing here is canonical world evidence; it says nothing about world progress or `useful_outcomes`.
- **Window:** 2026-12-08T20:32:00Z to 2026-12-09T20:32:00Z (86,400 s).
- **Exclusions:** none. No unit restarted in the window (below), so no `--exclude` was passed and `excluded_seconds` is 0.
- **Captured:** 2026-12-09, 20:40 to 20:50Z, by a scheduled run over `ssh -4 -o BatchMode=yes orin` (stdin from `/dev/null`), read-only. Nothing on the Orin was changed. Process environments were read for key names only.

## Units and the rule state

Read at 2026-12-09T20:40:43Z with `systemctl --user show <unit> -p MainPID -p NRestarts -p ActiveEnterTimestamp` and each process's `/proc/<pid>/environ`.

| Unit | MainPID | Expected | NRestarts | Active since (UTC) | `NOEMA_CYCLE_WAIT*` keys | `NOEMA_TRANSITION_LOG` key |
|---|---|---|---|---|---|---|
| `noema-player@m01` | 3428682 | 3428682 | 0 | 2026-12-08 19:47:01 | 0 | 1 |
| `noema-player@m02` | 3429301 | 3429301 | 0 | 2026-12-08 19:47:51 | 0 | 1 |
| `noema-player@m03` | 3430333 | 3430333 | 0 | 2026-12-08 19:49:10 | 0 | 1 |
| `noema-player@m04` | 3431034 | 3431034 | 0 | 2026-12-08 19:50:06 | 0 | 1 |
| `noema-player@m05` | 3431571 | 3431571 | 0 | 2026-12-08 19:51:21 | 0 | 1 |
| `noema-player@m06` | 3432217 | 3432217 | 0 | 2026-12-08 19:52:54 | 0 | 1 |
| `noema-maint-patrol` | 3453167 | 3453167 | 0 | 2026-12-08 20:30:46 | 0 | 1 |

Every PID matches the window's start, every unit started before it, and the rule was off in every process for the whole window.

## Coverage

Oldest retained turn row per member, across `transitions-*.jsonl.gz` and `transitions.jsonl` in `~/noema-players/<member>/mind/`:

| Member | Segments | Oldest row (UTC) | Covers window start | Newest row (UTC) |
|---|---|---|---|---|
| m01 | 32 | 2026-12-05 02:24:17 | yes | 2026-12-09 20:40:07 |
| m02 | 32 | 2026-12-05 09:32:36 | yes | 2026-12-09 20:40:12 |
| m03 | 32 | 2026-12-06 13:48:37 | yes | 2026-12-09 20:40:46 |
| m04 | 32 | 2026-12-07 02:51:20 | yes | 2026-12-09 20:40:47 |
| m05 | 32 | 2026-12-03 18:21:47 | yes | 2026-12-09 20:40:50 |
| m06 | 32 | 2026-12-04 22:14:26 | yes | 2026-12-09 20:39:58 |
| `maint` | 7 | 2026-12-08 20:32:18 | from its log's first row (D-134), as expected | 2026-12-09 20:40:51 |

No member is partial. `members_without_logs` is `[]` and all seven are in `members_seen`.

## Reading

```bash
~/noema-players/.venv/bin/python ~/noema-orin-src/scripts/cycle_rate.py \
  --window 2026-12-08T20:32:00Z 2026-12-09T20:32:00Z
```

10,416 fleet turns in the window.

### M1: cycles committed

| Measure | Value |
|---|---|
| First and last cycle seen | 24670 and 24670 |
| Cycles committed | 0 (0.0 per 24 h) |
| Longest hold | cycle 24670, 98,307 s and still open at the window's end |

Cycle 24670 was first seen in the fleet's logs at 2026-12-08T17:13:33Z (window end minus 98,307 s), so it had been open about 3 h 18 min before the window began. It was still the current cycle in every member's newest row at 20:40Z. That is about 27.3 h, and longer than the 130,288 s hold of cycle 24665 only if it stays open past 2026-12-10T05:25Z.

### M2: WAIT coverage

| Measure | Value |
|---|---|
| Closed cycles in the window | 0 |
| Share covered | `NOT_COMPUTABLE` (no closed cycle) |
| Open cycle 24670: acting | m01, m02, m03, m04, m05, m06, `maint` |
| Open cycle 24670: WAITed | m01, m02, m03, m05, m06, `maint` |
| Holdout | m04 |
| Held after the fleet waited | `NOT_COMPUTABLE`, `cycles: []` |

`held_after_fleet_waited.reason` ("every acting fleet Controller had WAITed; still uncommitted after 300 s") is the listing criterion, not a finding; no cycle met it, because m04 never WAITed.

### M3: accepted RECHARGE and HARVEST

| Verb | Accepted | Rejected | Unknown | Accepted per 24 h |
|---|---|---|---|---|
| RECHARGE | 0 | 0 | 0 | 0.0 |
| HARVEST | 0 | 0 | 0 | 0.0 |

### M4: cost

| Measure | Value |
|---|---|
| Forced WAITs | 0 (0.0% of turns) |
| Displaced role work | 0 (0.0% of turns) |

Both are 0 by construction: the rule was off.

### M5: median energy at session end

| m01 | m02 | m03 | m04 | m05 | m06 | `maint` |
|---|---|---|---|---|---|---|
| 1 | 2 | 2 | 5 | 1 | 2 | 80 |

## What held the clock: m04's INSPECT loop (#426)

Verbs per member in the window, counted from the same rows (`TELEMETRY`):

| Member | Turns | Verbs |
|---|---|---|
| m01 | 1,270 | MOVE 846, WAIT 424 |
| m02 | 1,267 | WAIT 1,009, MOVE 258 |
| m03 | 2,792 | WAIT 1,862, MOVE 930 |
| m04 | 1,266 | INSPECT 1,266, no WAIT |
| m05 | 1,271 | MOVE 848, WAIT 423 |
| m06 | 1,274 | WAIT 1,012, MOVE 262 |
| `maint` | 1,276 | WAIT 1,276 |

Every one of m04's 1,266 turns was an INSPECT, spread over 25 memorial targets, up to 56 times each (`entity.memorial.4ac25165` and `entity.memorial.05f513e1`). The other six Controllers had WAITed in cycle 24670, so m04 alone held the world clock for the whole window (`INFERRED` from the quorum rule, RFC-0019: a cycle advances only when every present Player has WAITed; a Player outside the fleet could also have been present and is not visible here). With no cycle committed there was no regen to spend, and no RECHARGE or HARVEST was even attempted.

So the before window is a worst case, not a typical day: the rule, once on, forces m04's WAIT after its minimum interval, which is exactly what R1 to R4 are for. #426's own fix (one INSPECT per target per world cycle) waits for step 2's deploy and is not in either window.

## For context: the earlier pre-deploy reading

CW-2's first reading, 2026-12-07T19Z to 2026-12-08T19Z, before `maint` had a transition log:
- 5 cycles committed;
- cycle 24665 held 130,288 s, with m06 the last to WAIT;
- last waiters: m06 ×3, m02 ×1, m04 ×1;
- RECHARGE accepted 6; HARVEST accepted 20 and rejected 6.

It is **not a like-for-like baseline** for this window: it has no `maint` and a restart (the `1114be6` deploy) inside it, and it was not read with exclusions. It shows only that the clock can move when m04 is not stuck: this window's 0 against that window's 5 is m04's loop, not a drift in the rest of the fleet.

## Next

The owner's gate: add `NOEMA_CYCLE_WAIT=1` to both `~/.config/noema-orin/runtime-overrides.env` and `~/.config/noema-orin/maint-overrides.env`, with one rolling restart of all seven units, then a 24 h "after" window read with the same command and its restart excluded. The commands are in [CW3-AND-DEPLOY-WINDOWS.md](../handoff/CW3-AND-DEPLOY-WINDOWS.md).
