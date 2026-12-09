# Diagnosis: the `MOVE_REJECTED` burst of 2026-12-03 to 12-05

NEXT.md agent work item 4. Read-only on the Orin, aggregates only. It explains why one restriction episode became about 3,900 refused MOVEs, and checks that each amplifier is closed.

- **Evidence labels.** Counts from the retained transition logs are `TELEMETRY`: Controller-local, not canonical world evidence. Client release dates and commit SHAs are `OBSERVED` from GitHub. The causal reading in "Why" is `INFERRED` from those two.
- **Authorization.** Listed in NEXT.md as agent work that needs no one. Nothing was restarted, edited or deployed.
- **Captured.** 2026-12-09, about 03:10Z to 03:35Z, over `ssh -4 -o BatchMode=yes orin`.
- **Method.** Two throwaway scripts ran under `nice` with the installed source (`~/noema-orin-src`, `1114be6`). They streamed every retained `mind/transitions*` segment for m01 to m06 and maint, and printed counts only. The scripts and their output files were deleted from the Orin afterwards.
  - **Pass 1.** It attributes each refused MOVE by: the day; the code; whether the chosen exit's offer was advertised available; whether it repeats a refusal of the same exit, in the same room, session and world cycle; and the decision source.
  - **Pass 2.** It reads the next observation's `last_consequence` after each refused MOVE in the burst. It masks IDs and digits, and keeps only templates seen at least 20 times and at most 80 characters long, so only engine wording leaves the box.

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

**Since the burst.** There has been no `MOVE_REJECTED` from 12-06 to 12-09 03:10Z. The 26 refused MOVEs on 12-07 and 12-08 are all `RETRYABLE_TRANSPORT`, a connection failure, not a verdict on the move. No `restricted_exit` line (D-104) appears in any unit's journal since 12-06, consistent with no restriction.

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
