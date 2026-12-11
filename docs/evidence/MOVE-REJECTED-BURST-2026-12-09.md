# Diagnosis: the `MOVE_REJECTED` burst of 2026-12-03 to 12-05

NEXT.md agent work item 4. Read-only on the Orin, aggregates only. It explains why one restriction episode became about 3,900 refused MOVEs, and checks that each amplifier is closed.

- **Evidence labels.** Counts from the retained transition logs are `TELEMETRY`: Controller-local, not canonical world evidence. Client release dates and commit SHAs are `OBSERVED` from GitHub. The causal reading in "Why" is `INFERRED` from those two.
- **Authorization.** Listed in NEXT.md as agent work that needs no one. Nothing was restarted, edited or deployed.
- **Captured.** 2026-12-09, about 03:10Z to 03:35Z, over `ssh -4 -o BatchMode=yes orin`.
- **Method.** Two throwaway scripts ran under `nice` with the installed source (`~/noema-orin-src`, `1114be6`). They streamed every retained `mind/transitions*` segment for m01 to m06 and maint, and printed counts only. The scripts and their output files were deleted from the Orin afterwards.
  - **Pass 1.** It attributes each refused MOVE by: the day; the code; whether the chosen exit's offer was advertised available; whether it repeats a refusal of the same exit, in the same room, session and world cycle; and the decision source.
  - **Pass 2.** It reads the next observation's `last_consequence` after each refused MOVE in the burst. It masks IDs and digits, and keeps only templates seen at least 20 times and at most 80 characters long, so only engine wording leaves the box.

## Recheck, 2026-12-11 (D-151)

Option D of the [Stage 2 packet](CONSEQUENCE-STAGE2-PACKET-2026-12-08.md#options) asked two things this report left implicit: what stopped the burst on 12-06, and whether it can recur. A second read-only pass answers both. It also corrects one check in "Since the burst".

- **Captured.** 2026-12-11, 00:10 to 00:15Z, over `ssh -4 -o BatchMode=yes orin`. Reads only: nothing was written, restarted or installed on the Orin.
- **Method.** Three throwaway scripts, each sent over ssh's stdin to `nice -n 19 ionice -c 3 timeout 900 python3 -I -`, one member at a time. They printed counts only.
  - **Transition logs.** Every retained `mind/transitions*` segment. The script opened the live file first and every segment before reading any, and keyed turns by session and turn. Per UTC day it counted: MOVE outcomes by code and turn source; whether the chosen exit was advertised unavailable; unavailable MOVE offers by reason; and whether the next observation's `last_consequence` said the route was restricted. Reasons were masked as in pass 2. Runs took 8.8 to 9.4 s and 17 to 25 MiB per resident, and 4.2 s for maint.
  - **Unit log files.** `~/noema-players/logs/<unit>.log` and its rotated `.gz` files. For each D-104 `restricted_exit` line, the script printed its `until_cycle` and the verb and source of the turn before it.
  - **Contests.** Per day, turns whose verb names ACCESS, CONTEST or RESTRICT, and observations that list an `OPEN` contest.
- **What is retained now.** The oldest rows are from 12-04 (m05), 12-05 (m01, only its last 52 observations, all at cycle 24656), 12-06 (m02, m06), 12-07 (m03) and 12-08 (m04, maint). So this pass sees only the burst's tail, on m05. The counts in "Results" remain the burst's record.

**MOVEs per day, all members** (`TELEMETRY`). Restricted-route offers are MOVE offers advertised unavailable with the engine's reason "That route is restricted." The only other reason seen at least 20 times is "You do not have enough energy." 18 offers had rarer reasons (m04 17, m06 1) and are not classified.

| Day | MOVEs | Accepted | `MOVE_REJECTED` | `RETRYABLE_TRANSPORT` | Unknown | Chose an exit marked unavailable | Restricted-route offers seen | World cycle |
|---|---|---|---|---|---|---|---|---|
| 12-04 (m05 only) | 280 | 0 | 280 | 0 | 0 | 0 | 0 | 24645 |
| 12-05 (m05, m01's tail) | 858 | 73 | 785 | 0 | 0 | 212 | 1,300 | 24645 to 24656 |
| 12-06 | 1,779 | 1,779 | 0 | 0 | 0 | 0 | 0 | 24656 |
| 12-07 | 2,457 | 2,446 | 0 | 11 | 0 | 0 | 0 | 24656 to 24665 |
| 12-08 | 2,808 | 2,768 | 0 | 14 | 26 | 0 | 186 | 24665 to 24670 |
| 12-09 | 3,232 | 3,232 | 0 | 0 | 0 | 0 | 714 | 24670 to 24671 |
| 12-10 | 2,889 | 2,884 | 1 | 0 | 4 | 0 | 24 | 24671 to 24766 |
| 12-11, to 00:13Z | 24 | 12 | 0 | 0 | 12 | 0 | 0 | 24766 to 24767 |

The 12-08 row equals the "Results" table's row, counted the day after.

**What stopped it on 12-06: the world** (`INFERRED` from the counts above).
- On 12-05, m05's observations carried 1,300 restricted-route offers: the Worker had begun marking them (`1318f1d2`). On 12-06 and 12-07, no retained observation of any member carried one. Every unavailable MOVE offer on those days said "not enough energy".
- The world cycle reached 24656 at the end of 12-05 and stayed there all of 12-06. The restrictions ran through cycle 24655 and expired at 24656, at 22:34Z on 12-05. A canonical head then showed zero active restrictions (`OBSERVED` in [CLOSED-ROUTE-WAIT-QUALIFICATION.md](../CLOSED-ROUTE-WAIT-QUALIFICATION.md)).
- No Controller change explains the stop:
  - D-104 fired only 10 times in the whole burst (see the correction below).
  - noema-client 0.3.6, which lets D-104 see a refusal, was released on 12-07, after the stop.
  - `04f29a1` only stops the Controller choosing an exit already marked unavailable. 3,542 of the burst's refusals were on exits advertised available.
- So the burst stopped on four members on the same day because one world event ended it.

**It recurred on 12-08 to 12-10, and cost one refusal** (`TELEMETRY`).
- **The trigger came back.** Restricted-route offers returned: 924 over the three days, seen by m03 (416), m05 (269), m02 (162) and m01 (77).
- **The fixes held.** The first restricted offer on 12-08 came at 17:00Z, after D-131's deploy at 16:46Z. So every resident that saw one ran `main` with `04f29a1` and noema-client 0.3.6. (Before D-131, m05 ran `6909e70`, which predates `04f29a1`; see D-137's recheck.) In those days the fleet made 8,929 MOVEs, and none chose an exit marked unavailable. One was refused `MOVE_REJECTED`: m03 on 12-10 at cycle 24727. It was a loop-break MOVE whose exit was not marked unavailable in that observation. The next observation said the route was restricted. D-104 closed the exit until cycle 24732, and no further refusal followed.
- **Who declared the restrictions is `NOT_COMPUTABLE` here.** In the burst, model-selected `ACCESS_CONTEST` declarations by m03 (Rivet) caused them. This time it was not a resident's logged turn: in the retained windows, no turn chose a verb naming ACCESS, CONTEST or RESTRICT. The observations' contest list showed no `OPEN` contest on any retained day, the burst's tail included, so it cannot show the declarer either.
- **The comparison.** The same kind of world trigger cost 1 refusal in three days, against 3,869 in the burst's three days.

**Correction: D-104's lines are in the unit log files, not the journal.**
- "Since the burst" below says no `restricted_exit` line appears in any unit's journal since 12-06. That check could not have found one. The units write to `~/noema-players/logs/<unit>.log`, and the journal holds none of their lines (`OBSERVED` on 2026-12-09, [V1-FLAG-WINDOWS.md](../handoff/V1-FLAG-WINDOWS.md#counting-log-lines)).
- The unit log files, whose rotated copies reach back before the burst, hold 19 D-104 lines (`TELEMETRY`):
  - **Before the burst: 8.** Firing cycles 23528 to 24249: m01 4, m06 2, m02 1 and m03 1.
  - **In the burst's last cycles: 10.** Firing cycles 24645 to 24655: m06 7, m01 3. So D-104 did fire, but only about once per 390 refused MOVEs. Pass 2 found the restricted text after 8 refusals, which agrees.
  - **After the burst: 1.** m03's, on 12-10 at cycle 24728, after the refusal above.

**Recommendation.**
- **The cause.** World-side access restrictions were the trigger. A Controller retry loop amplified them, because the client hid the refusal from D-104. The stop on 12-06 was the world, not the Controller.
- **No fix is needed.** There is no Controller fix to make and nothing to report to the engine owners. The engine marks restricted exits and the Controller honors the mark. When an exit is not marked in the observation, as in m03's case, D-104 closes it after one refusal. Independent mode permits contests, so restrictions will recur. That is expected play, not a defect.
- **For Stage 2.** A MOVE veto has nothing left to save: 1 refusal in 8,929 MOVEs during a recurrence. A model trained across the burst would block MOVEs the world now accepts. This supports the packet's "do not veto yet".
- **Watch.** D-104's memory lives in the adapter and is emptied whenever it rebinds (`_bind_phase2` calls `_detach_phase2`). So after a rebind a Controller can spend one refusal per restricted exit that is not marked unavailable. That is not worth a change while the Worker marks restricted exits. If a recurrence ever costs more than a handful of refusals, re-run this pass.

## Results

**MOVEs per day, all members** (`TELEMETRY`; 12-09 is a partial day, to about 03:10Z):

| Day | MOVEs | Accepted | Refused | Unknown |
|---|---|---|---|---|
| 12-03 | 651 | 0 | 651 | 0 |
| 12-04 | 1,865 | 0 | 1,864 | 1 |
| 12-05 | 1,451 | 97 | 1,354 | 0 |
| 12-06 | 2,839 | 2,839 | 0 | 0 |
| 12-07 | 2,940 | 2,928 | 12 | 0 |
| 12-08 | 2,808 | 2,768 | 14 | 26 |
| 12-09 | 373 | 354 | 0 | 19 |

**The burst, 12-03 to 12-05: 3,869 refused MOVEs.**

- **By member:**
  - m05: 2,264 (12-03 651, 12-04 828, 12-05 785)
  - m06: 794 (12-04 563, 12-05 231)
  - m01: 700 (12-04 473, 12-05 227)
  - m04: 107 (12-05)
  - m02: 4 (12-05)
  - m03 and maint: none.
- **By code:** `MOVE_REJECTED` 3,857, `RETRYABLE_TRANSPORT` 12.
- **What the offer said:** advertised **available** 3,542 (all of 12-03 and 12-04, and 1,027 on 12-05); advertised **unavailable** 327, all on 12-05.
- **Repeats:** 3,623 of 3,869 (94%) repeated a refusal of the same exit, in the same room, session and world cycle. One (session, room, exit, cycle) took up to 19 refusals. The commonest counts were 17 to 19: m06 had 32 exit-cycles with 18 refusals each, m01 26 with 18, and m05 19 with 17.
- **Source:** the planner chose 3,861 of them, and loop break 8. None was a model choice.
- **What the next observation said:** pass 2 read m01, m04, m05 and m06, which hold 3,865 of the 3,869; m02's 4 were not read. 3,563 of those refusals have a next observation in the same session. Every one is in the same room. After 3,553 of them (99.7%), `last_consequence` was the template "You take in `<room>`.", the consequence of an earlier free look. "That route is restricted." appeared after 8.

**Since the burst.** There has been no `MOVE_REJECTED` from 12-06 to 12-09 03:10Z. The 26 refused MOVEs on 12-07 and 12-08 are all `RETRYABLE_TRANSPORT`, a connection failure, not a verdict on the move. No `restricted_exit` line (D-104) appears in any unit's journal since 12-06, consistent with no restriction. (This check was vacuous, and one restriction did reach a Controller on 12-10: see the 2026-12-11 recheck above.)

## Why it was a burst

- **The trigger.** Model-selected `ACCESS_CONTEST` declarations restricted Civic Exchange's routes. Rivet's independent mode permits those contests. A restriction lasts 4 world cycles, and cycles committed slowly, so it held for days. They expired naturally at cycle 24656 on 2026-12-05 22:34Z ([CLOSED-ROUTE-WAIT-QUALIFICATION.md](../CLOSED-ROUTE-WAIT-QUALIFICATION.md)).
- **Amplifier 1: the offer said available.** Until Worker `1318f1d2` on 12-05, the engine gated MOVE offers on energy alone, so a restricted exit was advertised available (D-104's 11-29 finding). That covers 3,542 of the 3,869.
- **Amplifier 2: D-104 never saw the refusal.** D-104 closes an exit for 4 cycles when the next observation's `last_consequence` says "that route is restricted".
  - **The client dropped the text.** noema-client 0.3.4 and 0.3.5 did not carry a `MOVE_REJECTED`'s text into the next observation. The observation kept the previous consequence: "You take in `<room>`." after 99.7% of them.
  - **The copy came later.** The copy (`_pending_move_refusal`, noema-client #91, `122deafd`, committed 12-05 17:49Z) first shipped in v0.3.6 (`f211ef04`), released 12-07 03:27Z.
  - **The effect.** The planner sent the same exit again on the next turn, up to 19 times in one cycle. On 11-29, with the text present, D-104 had cut a run like this to its first refusal.
- **Amplifier 3: an explicit unavailable offer was not honored.** On 12-05, after the Worker began marking restricted offers unavailable, 327 MOVEs were still chosen against them. `04f29a1` (12-05) made the Controller honor an explicit unavailable MOVE offer.

## What closes each amplifier now

| Amplifier | Closed by | Live since |
|---|---|---|
| Offer advertised available | Worker `1318f1d2` marks restricted MOVE offers unavailable | 2026-12-05 |
| D-104 blind to the refusal | noema-client 0.3.6 carries the refusal (#91). The Orin runs 0.3.6 (`OBSERVED` 2026-12-09) | 2026-12-07 |
| Unavailable offer chosen | Controller `04f29a1`; closed-route WAIT recovery (#378) | 2026-12-05 |

**What was still open.** `pyproject.toml` allowed `noema-client>=0.3.2`, so an install with 0.3.4 or 0.3.5 would make D-104 silently dead again. D-139 raises the floor to 0.3.6. `tests/test_restricted_exit.py` and `tests/test_ci_workflow.py` keep it there.

## Limits

- **Rotation.** Rotation keeps up to 32 gzip segments per member, so the earliest rows of 12-03 have rotated out since the Stage 1 report counted 4,254 `MOVE_REJECTED` on 12-08. These are the counts still retained on 12-09. The proportions, not the totals, are the finding.
- **Repeats are a lower bound.** "Same exit" keys on the room, the exit and the world cycle as observed, within one session. A run that crossed a session restart counts as a new first refusal.
- **Unpaired refusals.** 302 of the 3,865 refusals that pass 2 read ended a session or preceded a gap, so they have no next observation to read.
