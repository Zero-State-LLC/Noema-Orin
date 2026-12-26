# Next work — v1 work order and CW-3 rollout

Updated 2026-12-26. Historical snapshots are in [RECOVERY-HISTORY-2026-12-05.md](RECOVERY-HISTORY-2026-12-05.md); they are not current activation instructions.

## At every session start

1. **Token expiry (O4, D-193).** From the repo root, run:

   ```bash
   python3 scripts/token_expiry.py
   ```

   It is read-only. It prints days left per env file and never a token.
   - **Exit 0.** Nothing to do.
   - **Exit 1.** The re-mint is due. It uses the Admin path, so ask the owner once for a yes, then run the steps it prints.
   - **Exit 2.** A token has expired or cannot be read. Ask the owner now.
   - **Exit 3.** Nothing was readable from this machine. Say so, and give the expiry in FACTS.md as not checked.

   Report any `DRIFT` line. From 2027-01-16, the reminder issue that `token-expiry.yml` opens is the same ask.

## Fleet back up: tokens re-minted (2026-12-24, D-191)

All eight Controller tokens were re-minted at 09:49 UTC on December 24. They expire at **09:49 UTC on 2027-01-23**. Every resident took a turn by 09:53:48 UTC and stopped restarting, and `noema-maint-patrol` runs. The mint now sends its own User-Agent, because Cloudflare refuses Python's default one (`error code: 1010`). Before 2027-01-23, re-mint again by the same two steps on the Mac, with the owner's yes:

```bash
python3 ~/.config/noema-orin/admin_login.py
python3 deploy/remint-tokens.py --apply
```

After the re-mint, refresh the record and commit it: `python3 scripts/token_expiry.py --write-record --decision D-NNN`. O4 is settled for now (D-193, [brief](O4-TOKEN-REMINT-BRIEF.md)): the check above runs at every session start, a GitHub issue reminds the owner from 7 days out, and each re-mint keeps the owner's yes.

## Flag 4 stayed on (D-197); check-in D is next

- **The result.** The second run ended at 04:20:51 UTC on 2026-12-26 with no stop, no rollback, no restart and no Traceback ([receipt](../evidence/V1-FLAG-4-2026-12-26.md)). `NOEMA_GROUNDED_SPEECH=1` is still on for the six residents, with the 10 s goal and 12 s turn deadlines.
- **D-196's test passed.** `turn` missed 0 of 48, against 3 of 20 in the [first run](../evidence/V1-FLAG-4-2026-12-25.md).
- **The other classes.** `goal` missed 59 of 870 (6.8 %), `speech` 3 of 27 (11.1 %) and `survival` 24 of 166 (14.5 %).
- **Citation survival** is 38 of 38 sentences. But only 5 of 41 logged drafts changed the text; most of the rest repeated the template (`INFERRED`).
- **Check-in D (D-178), at the owner's next message:**
  1. Merge the receipt PR if every check passes and its title has no ACTION NEEDED.
  2. Flag 4 stayed on, so run the finalist's goal check: `$T9 start --runs qwen3-1.7b --apply` ([T9-BAKEOFF-WINDOW.md](T9-BAKEOFF-WINDOW.md)). It stops the fleet for at most 40 minutes.
  3. Start the swap (`$W start swap --apply`) only if the finalist clears the bar below.
- **The owner's call, not a blocker.** Speech misses are few in number but over 10 %. Raising `NOEMA_SCHED_SPEECH_DEADLINE_S` from its 6 s default would be a runtime override that needs a yes. A longer speech call also holds the model slot longer, and `survival` has only 2 s. A miss costs little: the template goes out instead.
- **The deploy for #650's `token_watch` change** no longer waits for this window. Keep it apart from the goal check and the swap: one live change at a time.
- **Rollback of flag 4 or the turn deadline, by hand:** `$W rollback flag4 --reason <why>` for the flag. For the turn deadline, set the line back to `=5` in both files, then roll. Do not do that while goal calls keep 10 s: that pairing caused the first run's rollback (D-195).

### Flag 4's first run rolled back (D-195)

- **The rollback (OBSERVED).** The reading at 02:42:18 UTC on December 25 counted 20 finished `turn` calls, 3 of them `DEADLINE_MISSED` (15 %). The stop rule started the unattended rollback, which ended at 02:52:40 UTC with `flag_off` after one roll. All seven units took a turn. `NOEMA_GROUNDED_SPEECH=0` is now in the file, and no process carries the flag. The window's watchers stopped. The 10 s goal deadline is still on.
- **Why (TELEMETRY, `sched_v1` aggregates, 13:48:59 to 02:42:18 UTC).** None of the 17 finished `turn` calls waited behind another call. Of the 3 misses, one queued the full 5 s behind a goal call, and one waited 3.8 s behind a goal call and then ran late. The third waited behind nothing, and its own run was slow. All 13 `speech` calls finished (run median 3.7 s, maximum 5.1 s), and no `turn` call waited behind one. Goal calls held the model slot 8.3 % of the time, speech 0.1 %. **INFERRED:** grounded speech did not cause the stop. A `turn` call that arrives during a goal call of up to 10 s cannot meet its 5 s deadline.
- **Power cut (OBSERVED).** The Orin lost power at about 03:17 UTC on December 25, unplugged by accident, and booted at 03:25:34 UTC. Every unit, both servers and all timers came back by themselves. All seven units took a turn within 100 s, with no Traceback and no `NOT_AUTHORIZED`.

### Earlier: Flag 4's window (D-194), on the 10 s goal deadline (D-192)

**[Flag 3's receipt](../evidence/V1-FLAG-3-2026-12-22.md)** merged at check-in C (#647). `goal` had missed its deadline on 716 of 841 calls. The owner chose to raise the goal deadline from 6 s to 10 s before Flag 4 ("Raise to 10 s first").

- **The 10 s deadline** went live at 11:40:02 UTC on 2026-12-24. In its 2-hour watch, `goal` missed 11 of 108 calls (10.2 %, against 85.1 %), and finished proposals took 7.9 s at the median. `turn` had only 6 calls, with 1 miss: residents now decide nearly every turn by the planner (FACTS.md). No unit restarted.
- **Flag 4** (`NOEMA_GROUNDED_SPEECH=1`) started at 13:41:27 UTC. Its roll finished at 13:48:59 UTC, and reading 0 was clean. **It ends at 13:41:27 UTC on 2026-12-25.** The Mac task `v1-flag4-close` writes the receipt PR at 14:12 UTC and does not merge it. If the Mac is off, the task runs when the app next opens.
- **While it runs, change nothing on the Orin.** The deploy for #650's `token_watch` change waits until the window has ended. If the Orin reboots, the window's timers are lost: run `$W end flag4` or `$W rollback flag4 --reason reboot` ([V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md)).
- **Early signal to read at the close (TELEMETRY).** The first hourly reading came at 14:41:32 UTC. `goal` finished 40 calls and missed 4. `speech` finished 2 and missed none. `turn` finished 3 and missed 2 (1 `late`, 1 `queued`). There were no restarts and no Tracebacks.
  - Counted from 11:40:02 UTC, `turn` has missed 3 of 9, against 3 of 507 before the goal deadline changed. That is too few calls for the rule, which needs 20. At about 3 `turn` calls an hour, the window reaches 20 in roughly 6 to 7 hours. If the share holds, the rule rolls Flag 4 back.
  - If it does, the receipt must report the misses' reasons and the `goal` load. A `turn` call that queues behind a 10 s goal call can miss its 5 s deadline. So the goal deadline (D-192) is as likely a cause as grounded speech, and turning Flag 4 off alone may not fix it. The next step goes back to the owner (D-178).
  - Speech calls come only from office notices (`ORG_OFFICE_ACT` with a notice arg) when there are facts to cite. In about 87,000 turns since December 14, no resident sent `MESSAGE`, `SHOUT` or `BOARD`. Expect few live `speech` calls, so citation survival rests mostly on the T-6 replay.
- **What the receipt must show:** the `speech` class's misses and citation survival, and `goal` misses against Flag 3's 85.1 % (D-192's test). Speech runs on the 6 s default with a 200-token cap, about 9.7 s of decoding. If speech misses are common, raising `NOEMA_SCHED_SPEECH_DEADLINE_S` is the owner's call.
- **Rollback of the goal deadline:** delete its line from `runtime-overrides.env`, then run the rolling restart. Do not restore the 11:33 UTC backup: it predates `NOEMA_GROUNDED_SPEECH=1`, so it would turn Flag 4 off too.

**Before the change (OBSERVED, `sched_v1`, 2026-12-23 09:56Z to 2026-12-24 03:20Z, Flag 3 on, read-only, aggregates only).** The table keeps 24 hours, so the window's own rows are gone. These rows ran with the same flag and limits.

| Class | State | Calls | Run time p50 / p90 | Total p50 / p90 | Queue wait p50 / p90 |
|---|---|---|---|---|---|
| goal | DONE | 166 | 5.13 / 5.62 s | 5.39 / 5.85 s | 0.22 / 0.30 s |
| goal | DEADLINE_MISSED | 736 | 5.78 / 5.79 s | 6.01 / 6.01 s | 0.23 / 0.41 s |
| turn | DONE | 504 | 1.43 / 1.90 s | 1.67 / 2.31 s | 0.23 / 0.35 s |
| turn | DEADLINE_MISSED | 3 | | 5.01 / 5.02 s | |

- A late goal call does not finish late: it is cut off at the 6.0 s deadline, because the call's timeout is the time left. So these rows cannot show how long a full proposal takes. Receipts are off, so there are no token counts either.
- At the measured decode rate of about 20.6 tok/s ([decision brief](DECISION-BRIEF-2026-12-08.md)), 6 s holds about 100 generated tokens. The 400-token cap cannot be reached. Lowering the cap below a proposal's length would cut its JSON short.
- **INFERRED.** One call runs at a time with no preemption. A longer goal deadline holds the slot longer, so some turns would wait behind it. Goal calls already hold the slot for about 5.8 s each, yet only 3 of 507 turns missed. A 10 s deadline (about 190 tokens) widens that overlap, and turn misses would likely rise from that low base. The D-178 stop at 10% still applies.

## Next phase: the plan from the board (2026-12-09)

This plan was read from the LCA Roadmap board (org project 18) and this repo's open issues on 2026-12-09 at 01:45Z. Before that day, none of this repo's 12 open issues were on the board; now each one is, with Status, Priority, Workstream, the `M3-Orin-Agency` milestone and Blocker Class. Adding them also brought their 18 closed sub-issues onto the board, through the board's sub-issue workflow: CW-1 and CW-2, T-1 to T-11 except T-9, C1 to C5, and T1. Those are marked Done. The board's other open items are Noema-Specs `ready-for-human` work: the PSR-1 cohort, tier-3 enrollment, the natural-play evidence pack and the STUDY gate (#321, #362, #363, #383 and #421 to #423). None of those is this repo's to do while G-003 stays `BLOCKED`.

The phase has five steps, done in order. D-135 pre-authorizes steps 1 and 2, and the agent work below. Step 3 is observation only. Steps 4 and 5 were approved on 2026-12-09: "Yes, approve all seven" (D-140). They still run in order, one live change at a time and never inside another window. At the earliest, the phase takes about a week: CW-3 needs two days, and step 3 and each of the four flags need a 24 h window.

| Step | What | Issues | Starts | Gate | Done when |
|---|---|---|---|---|---|
| 1. Finish CW-3 | **Done (D-150).** The rule ran its 24 h and stays on; [after receipt](../evidence/CYCLE-WAIT-AFTER-2026-12-10.md) | #425, #422 | 2026-12-09 20:40Z (scheduled before reading) | Pre-authorized; attended only | The after receipt and a D-NNN are merged, and #425 is closed |
| 2. Deploy `main`, then client 0.3.7 | **Done (D-152), 2026-12-11.** `main` at `f32200e` (package `b7b4ce40…`), flags off, then 0.3.7 on m01, then on the rest; [receipt](../evidence/DEPLOY-f32200e-2026-12-11.md) | #426, #437 | When the after receipt merges: the window ends 2026-12-10T23:33Z, so about 2026-12-11 00:15Z | Pre-authorized; attended only | A deploy receipt shows all eight units on the new commit and 0.3.7, with no tracebacks |
| 3. Baseline soak | A 24 h multi-role `useful_outcomes` soak, observation only. It is also step 4's baseline | #355 | **Closed 2026-12-12T03:57:33Z** after 7 readings in `~/backups/soak-355-r2/` ([SOAK-355-2026-12-12.md](../evidence/SOAK-355-2026-12-12.md)). Five roles `AT_LEAST_ONE`; the quartermaster `ZERO` over 7 `EXACT` windows, with an observed cause. Step 3 is done, and the report is merged (#511). The first soak (01:09–03:46Z) closed with every role ZERO and EXACT | None: observation only | The soak report shows every role at 1 or more, or each zero explained by an observed cause. Counted per role with `soak_outcomes` (D-145) |
| 4. v1 flags, one at a time | The scheduler first, with `NOEMA_SCHED_TURN_DEADLINE_S=5`. Then local reflection, then the goal planner, then grounded speech. Each gets a 24 h window and a T-6 replay | #393 | **Flag 1's window is closed and it stays on (D-171);** [receipt](../evidence/V1-FLAG-1-2026-12-13.md). Its T-6 replay ran on 2026-12-18 (D-173, [receipt](../evidence/V1-FLAG-1-T6-REPLAY-2026-12-18.md)). **Flag 2 stayed on** after its December 20 closing reading at 09:36:48 UTC ([receipt](../evidence/V1-FLAG-2-2026-12-20.md), D-185). The [Flag 3 window](../evidence/DEPLOY-794bf4f-2026-12-21.md) opened on December 21 and **stayed on** at its December 22 end ([receipt](../evidence/V1-FLAG-3-2026-12-22.md), D-190). The goal deadline went to 10 s before Flag 4 (D-192). **Flag 4's first run** opened on December 24 (D-194) and **rolled back** on December 25 at 02:42 UTC on turn misses caused by the goal calls ([receipt](../evidence/V1-FLAG-4-2026-12-25.md), D-195). With the turn deadline at 12 s (D-196), **its second run stayed on** at its December 26 end ([receipt](../evidence/V1-FLAG-4-2026-12-26.md), D-197) | Approved (D-140): one flag at a time, rollback is the flag to `0` and one rolling restart | Each flag has its receipt, and its rates are no longer `NOT_COMPUTABLE` |
| 5. Qualification inputs, then the bundle | The T-9 bake-off batch, right after flag 1's window and before #337's native run (D-153). T-13, once D-125's pause on #337 is lifted. Then T-12 assembles the v1 bundle | #402, #411, #337, #405 | Between step-4 windows. **T-9 ran 2026-12-18 (D-172, [receipt](../evidence/T9-BAKEOFF-2026-12-18.md)): Qwen3-1.7B is the finalist.** #337's native run ended clean on 2026-12-19 (D-181), and its ADVERSARY pass found it meets D-124 with caveats (D-182). **#337 closed 2026-12-19 on Danny's yes (D-183).** | Approved (D-140): the two named T-9 downloads and one window, the D-125 lift for #337/D-124 only, #337's closure after its native run, and the finalist swap. #310's canary still waits on its own open items | `V1-HARDWARE-QUALIFICATION.md` has no `PENDING` item: each is `OBSERVED` or `NOT_COMPUTABLE` with a cause |

**The chain from here (D-178, agreed 2026-12-18).** The owner settled it in a grilling: "Yes, all five", "Yes, all four", "Yes, all three", "Yes, all four", "Yes, record it". A check-in is the owner's next message after the event before it. D-187 and D-188 record the owner's decisions after the below-bar result at check-in B. If the session's permission mode blocks a restart or a new scheduled task, ask once, quoting the approval.
1. **Check-in A, once #337's receipt PR exists** (from 07:00Z on 2026-12-19). **Done 2026-12-19 (D-182):** #630 merged, the ADVERSARY pass ran ([page](../evidence/V1-337-ADVERSARY-2026-12-19.md)), `main` at `9495326` is deployed ([receipt](../evidence/DEPLOY-9495326-2026-12-19.md)) with a clean watch, mark 0 is written, and flag 2 started 2026-12-19 09:36:39Z. #337 closed on Danny's yes the same day (D-183).
   - **Approved ahead (owner, 2026-12-18 21:35Z):** "Yes, at check-in A", for the install and rolling restart, flag 2 after a clean watch, and flag 2's close task (D-178's amendment). If auto mode blocks one of them, quote these words and that question when asking; do not work around the block.
   - Merge the receipt PR once every check passes. If its title says "ACTION NEEDED", stop and report instead.
   - Run one ADVERSARY pass by a fresh-context subagent, then ask the owner one question: close #337 (D-124).
   - Deploy `main`, so D-175, D-177 and D-179 go live: one rolling restart, then a 30-minute watch.
   - After a clean watch, run `soak_outcomes mark` ([CW3-AND-DEPLOY-WINDOWS.md](CW3-AND-DEPLOY-WINDOWS.md), step 3) into `~/backups/step5-marks/mark-0.json`. It writes a file and changes nothing else. Step 5 counts each role's useful outcomes under D-179 from it ([STEP5-PARKED-CHANGES.md](STEP5-PARKED-CHANGES.md)).
   - If every unit took a turn on a new PID, with 0 restarts and only network-drop Tracebacks, start flag 2 (`$W start flag2 --apply`, [V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md)). Then create its Mac close task for +24.5 h. Otherwise stop and report.
2. **Check-in B and its follow-up.** #642 merged. [Version 3](../evidence/T9-BAKEOFF-2026-12-21.md) missed the Archivist threshold. The owner approved one repeat after #643. [Version 4](../evidence/T9-GOAL-V4-2026-12-21.md) scored 15/15 for the Archivist and 13/15 for the Custodian, with no disallowed ID rejections. Do not repeat that window.
   - **[Deployment and opening](../evidence/DEPLOY-794bf4f-2026-12-21.md) (D-188).** The owner separately approved the guarded deployment and conditional Flag 3 start. Version 4 is installed. After the clean watch, Flag 3 opened at 01:37:39 UTC on December 21. It closed at 01:37:49 UTC on December 22 and stayed on (D-190). The scheduled receipt task never ran; the receipt was written on December 24.
3. **Check-in C: done (D-191).** The owner's message on 2026-12-24 was check-in C. The end record reads `stays_on`, with no rollback or ACTION NEEDED, and the receipt merged (#647). Flag 3 stayed on. The owner chose a 10 s goal deadline (D-192). After its clean watch, Flag 4 opened at 13:41:27 UTC (D-194). It rolled back at 02:42 UTC on December 25 on turn misses caused by the goal calls (D-195). The second run opened at 04:20:45 UTC on a 12 s turn deadline (D-196) and stayed on (D-197).
4. **Check-in D, after flag 4's receipt, if flag 4 stayed on.** It did (D-197), so this is the owner's next message.
   - Merge the receipt PR if every check passes and its title has no ACTION NEEDED.
   - Run the finalist's goal check: `$T9 start --runs qwen3-1.7b --apply`.
   - Only if it clears the same bar, start the swap in the same check-in (`$W start swap --apply`), with a 30-minute watch.
   - Below the bar there is no swap: `memory-power-budget` closes on flag 4's window.
5. **After the last window's receipt.**
   - Open the T-12 bundle PR.
   - Write one page comparing the three parked changes.
   - Ask the owner one question: whether to close #393, #402 and #405, and which parked change to build.
- **The bar.** The archivist and the custodian each have 8 or more of their 15 held-out goal cases valid. No target is rejected as `id_not_offered` or `id_not_a_world_id`.
- **Any rollback stops the chain.** The next live step goes back to the owner with its cause, though the re-measure still runs.
- **Each window minds itself:** an hourly reader, unattended rollback and the end at +24 h ([V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md), "Windows that mind themselves").
- **Staged for check-in A (2026-12-18, 10:47Z), and deployed at it (D-182).** `main` at `9495326` installed this wheel on 2026-12-19; `main` had changed only docs since `d83c461`.
  - `main` at `d83c461` (#624) changes `src/` only in `goal_planner.py` and `goal_replay.py` (D-175, D-177), and in `outcome_memory.py` and `typed_memory_writers.py` (D-179). The source sync would change 44 files and delete none (dry run, 10:47Z).
  - Its wheel, built offline on the Mac, is on the Orin at `~/backups/wheel-d83c461/`: sha256 `9c9bcbcd…ff945725`, package digest `cb82f0ec…c78e353e`, which matches the source tree. `~/backups/wheel-cdd4643/` is superseded.
  - The [check-in A deploy](../evidence/DEPLOY-9495326-2026-12-19.md) installed `cb82f0ec…c78e353e`. The previous digest was `06188142…73535aa5` from `7665f66`. Its wheel at `~/backups/wheel-931847b/` is the rollback.
  - The deploy follows [CW3-AND-DEPLOY-WINDOWS.md](CW3-AND-DEPLOY-WINDOWS.md) 2a to 2c, as the [`7665f66` receipt](../evidence/DEPLOY-7665f66-2026-12-18.md) did. Its source sync brings `scripts/v1_window.py` to `~/noema-orin-src`, where `$W` runs it. If `main` moves first, rebuild.
- **Step 5 measurement only (2026-12-20).** The [closed-window reader](STEP5-PARKED-CHANGES.md#closed-window-reader) joins decision times to private outcome rows in place. Synthetic checks cover rotation, restarts, partial labels and the ordinary client shape. The active window, scheduled receipt and role policies are unchanged.
- **Parked until step 5,** none built before the owner picks:
  - the quartermaster's credit options ([SOAK-355-ROLE-LOOKS-2026-12-11.md](../evidence/SOAK-355-ROLE-LOOKS-2026-12-11.md));
    - **Its isolation test, offline half, ran 2026-12-18** ([note](../evidence/QUARTERMASTER-ISOLATION-355-2026-12-18.md)). Given one affordable offer, the ordinary policy takes it, and a settled fulfilment counts once.
    - The test found two counting gaps. **D-179 fixed both (owner, 2026-12-18):** trade credit goes only to a trade m02 is a party to, and lots are read by material, grade and amount. No retained live receipt held either kind, so D-167's baseline stands. It goes live with check-in A's deploy.
    - The joined SDK and Worker run needs #4's isolated attach.
  - re-observing before contested verbs (D-176);
  - the archivist's re-inspect rule.

  One page lays them side by side, with what each window must collect: [STEP5-PARKED-CHANGES.md](STEP5-PARKED-CHANGES.md).

**Steps 1 to 3: the exact commands are in [CW3-AND-DEPLOY-WINDOWS.md](CW3-AND-DEPLOY-WINDOWS.md).** That covers:
- the pre-checks;
- turning CW-3 on in both override files;
- proving it took effect from each process's environment;
- the after-window readings and #425's stop rule;
- the deploy, with package digests;
- client 0.3.7, pinned by hash, on m01 first;
- every rollback.

**CW-3 is done: the rule stays on (D-150, 2026-12-11).** The [after receipt](../evidence/CYCLE-WAIT-AFTER-2026-12-10.md) (`TELEMETRY`) reads 2026-12-09T23:33Z to 2026-12-10T23:33Z, with 24 Wi-Fi spans (13,052 s) excluded.
- **M1.** 94 cycles committed, against 0 before. Cycle 24670 committed at 23:44:18Z, after about 30 h. After it, no cycle was held longer than 1,064 s, and the median hold was 993 s.
- **M2.** 0.9677, or 0.9892 counting late WAITs. It misses its 100% target by one holdout that late WAITs do not explain, 24752 (m02). A holdout cycle committed anyway, so none held the clock.
- **M3.** 101 RECHARGE and 343 HARVEST accepted, against 0 and 0.
- **M4.** Forced WAITs were 0.69% of turns, all m04's, and there was no displaced role work.
- **The stop rule.** It never tripped on a raise. All 30 Tracebacks were network drops (D-147, D-149), and no unit restarted.
- **m04.** It still INSPECTs (78% of its turns) but no longer holds the clock. #436's fix (#426) ships with step 2.
- **Rollback.** Runbook 1e stays available at any time.

**The T-9 window ran on 2026-12-18 (D-172, [receipt](../evidence/T9-BAKEOFF-2026-12-18.md)).** One detached job from 04:44:25Z to 05:17:20Z, by [T9-BAKEOFF-WINDOW.md](T9-BAKEOFF-WINDOW.md), with the harness from `main` at `7e988dd`. The residents were stopped for 33 minutes. The window closed itself with the clocks restored, and every resident took a turn after it.
- **Qwen3-1.7B is the finalist (`INFERRED`).** It ties Qwen2.5-3B on GoalProposal validity (60 of 90 each), decodes 52% faster and kept 501 MiB more free RAM. Qwen3-4B-Instruct-2507 ties on validity but is 20% slower with 715 MiB less. Nothing is swapped now: the swap is its own window after flag 4 (D-153).
- **Before flag 3: the archivist's and custodian's goal targets (D-175).** T-9 found them rejected under every model. Counts on the Orin then showed every case of both roles has a valid observed target, and no fact names any world ID. So the request was at fault. Prompt version 2 pins the target slots to grounded world IDs and says which slot each target kind fills and that the observation must be cited. The validator is unchanged. ([evidence](../evidence/GOAL-TARGET-GROUNDING-2026-12-18.md))
  - **Check-in B measured version 3 (D-186).** The Archivist missed the bar. [Results and source repair](../evidence/T9-BAKEOFF-2026-12-21.md). The owner approved the [version 4 repeat](../evidence/T9-GOAL-V4-2026-12-21.md) and then the conditional rollout (D-188).
  - **Done in source (D-177): a repair goal targets only what it can repair.** The validator accepted any observed world ID for `REPAIR_INFRA`. Counts on the Orin found the custodian's slot at 9 to 101 IDs (players, orgs, offices, contracts), of which 0 to 2 were offered REPAIR, RESTORE or REMEDIATE. Only those now validate, and only those are pinned (prompt version 3). Cases captured before it keep the old rule and get version 2's request, so the replay above still measures D-175. ([evidence](../evidence/REPAIR-GOAL-TARGETS-2026-12-18.md))
- **Memory.** llama-server restarted with an empty prompt cache, so MemAvailable (3.21 GB at 05:22Z) will fall back to about 2.2 GB over about 15 hours ([ORIN-MEMORY-2026-12-11.md](../evidence/ORIN-MEMORY-2026-12-11.md)).
- **The bundle.** `bakeoff-winner`, `nsight-profile` and `stall-measures` are `OBSERVED`; `memory-power-budget` waits for the swap window.

**Flag 1's T-6 replay ran on 2026-12-18 (D-173, [receipt](../evidence/V1-FLAG-1-T6-REPLAY-2026-12-18.md)).** It took under 2.5 minutes in a unit capped at 1,200 MiB with no swap. JSON schema validity was 6,941 of 6,941, and the `repeat-previous` agreement 0.243. Every later flag's replay runs in the same capped unit ([V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md) step 5).

**`main` at `7665f66` is deployed (2026-12-18, 05:49:42Z, D-174, [receipt](../evidence/DEPLOY-7665f66-2026-12-18.md)).** D-169 is live: admission reads the model servers' cgroup memory. All 7 units took a turn on new PIDs, with 0 restarts and 0 Tracebacks, and the 30-minute watch after it was clean (06:19:46Z: the same PIDs, 0 restarts, 0 Tracebacks, 33 to 77 turns a unit). No resident database changed: the new evidence store attaches only through Phase II, which the residents do not use. A first try at 05:31Z was put back when the session's permission mode blocked the restart; the owner then approved it ("Approve all three").

**#337's native run ended clean (D-181, [receipt](../evidence/V1-337-NATIVE-RUN-2026-12-19.md)).** Receipts were on from 2026-12-18 06:20:36Z. The end timer ended the run on schedule at 2026-12-19 06:05:38Z, and its roll exited 0 at 06:13:03Z with 7 `took a turn`. The store is kept.
- **Counts.** 324 receipts: 316 `COMPLETED`, 8 `FAILED`, 0 `NEVER_STARTED`, 0 `CANCELLED_EXECUTION_ENDED`, none held, `used_pct` 0.324. 2 of the 8 `FAILED` match a `survival` deadline miss (`INFERRED`).
- **No stop rule fired** in 25 hourly readings: `held` 0, `NRestarts` 0 and 0 Tracebacks in every unit.
- **Receipts are off everywhere (07:00Z).** Both override files hold `NOEMA_SCHED_RECEIPTS=0` and no `=1`. All 7 processes run on new PIDs with the `=0` line, and no `noema-337-*` timer is left.
- **"No `COMPLETED` without a commit" is `NOT_COMPUTABLE`** from aggregates; the ADVERSARY pass takes it up.
- **The ADVERSARY pass (D-182, [page](../evidence/V1-337-ADVERSARY-2026-12-19.md)): MEETS D-124 WITH CAVEATS.** The store is the #333 fixture and `COMPLETED` is committed before any result returns (from source), and the numbers match the readings. The caveats: the run was on the GPU llama-server, not a native CPU build (D-140's reframing, not cited in D-124); the 8 `FAILED` have no known cause; and D-124's same-key retry rule is not built as written.
- **Closed 2026-12-19 on Danny's yes (D-183):** "Yes, close #337", accepting those caveats. The bundle row is `OBSERVED`; receipts stay off, and a standing `NOEMA_SCHED_RECEIPTS=1` needs its own yes.

**Private dashboard scheduler telemetry (source).** The hardware strip shows decode tokens/s, chat requests enqueued in the last minute, recorded embedding attempts in the last minute, and current waiting, admission-held and running scheduler rows. The dashboard reads bounded aggregates from the existing local scheduler database. Embedding attempts include failures and bypass the chat queue. `N/C` means the store is unavailable, telemetry coverage is unknown, or the applicable read bound was reached.

**Private dashboard KV occupancy and evidence availability (source).** The hardware strip displays the configured local llama-server's KV occupancy gauge, marks a fallback sample as stored, and shows `N/C` when neither source has a valid value. The resident cards and Planning Digest distinguish unavailable agenda or journal counts from recorded zeros. Useful outcomes continue to use settled canonical receipts as their denominator.

**Step 2 is done (D-152, 2026-12-11).** `main` at `f32200e` and client 0.3.7 run on all seven Controllers, flags off and CW-3's rule on.
- **The checks.** 0 Tracebacks and 0 restarts after the deploy roll. m01 took 16 turns in 16 minutes on 0.3.7 before the rest rolled.
- **The logs.** llama-server's output goes to a file, and the journal no longer copies to syslog (`zz-noema.conf`). The old syslog is kept as a 427 MB `.zst`.
- **Found.** The log flood is `noema-embed-server`'s, not `noema-llama-server`'s. Its lines stay in the journal, which caps itself. Moving them to a file would be a separate small live change.
- **The kiosk toggle** no longer drops other overrides (#434 is deployed).

**CW-3's +6 h reading (2026-12-10T05:33Z): kept on by the owner.**
- **The readings.** 22 cycles were committed, 88 per 24 h; before CW-3 it was 0. The displaced share was 0.0.
- **The Tracebacks.** All 28 were 1011 keepalive drops from two Orin Wi-Fi outages, at 03:15Z and 05:05Z, with no restarts (D-146).
- **+15 h (14:33Z).** There were 2 more 1011s (m01, m05), with no disconnect.
  - **The band moves.** Since 03:54Z the router has moved the Orin from 5 GHz to 2.4 GHz and back 13 times.
  - **The owner's call.** "Yes, keep it on": band moves count as network drops (D-149).
  - **Exclusions.** The receipt excludes 11 spans, about 100 min, listed in the runbook's 1f.
  - **The router.** Fixing its 5 GHz channel is the owner's, after 23:33Z.
- **M2's one holdout, cycle 24711, is a WAIT that straddled a commit (`INFERRED`).** m02 and m06 WAITed under 24710 about 30 s after its last first-WAIT, so in the world those WAITs covered 24711. `cycle_rate` now reports this as `late_waits` beside `share`, and the receipt gives both (runbook 1f).
- **The decision.** The owner said "Keep it on". From then on, network drops are not a stop (D-147). The after receipt lists them as exclusions with their lost turn time.

**The Orin's network and logs (#470, D-148).**
- **Wi-Fi stays.** The owner said "Keep Wi-Fi".
- **Applied on 2026-12-10, no restarts.** At 07:33:46Z the system journal moved from RAM to the NVMe; at 07:34:13Z Wi-Fi was set to retry forever.
- **Step 2 (2d) also** sends llama-server's output to a file, stops the syslog copy, and compresses the old 4.3 GB syslog to about 410 MB (owner: "Yes, compress it").
- **The AP's channel (D-153).** The owner pins 5 GHz to a non-DFS channel (36 to 48, or 149 to 161) on their router before flag 1. The agent records the time when told.
- **The Ethernet cable is a direct Mac-to-Orin link (D-166, owner, 2026-12-12).** The owner's words: "cable should just provide faster comms from the mac to the orin". The fleet stays on Wi-Fi (D-148). D-165, a move to the router, is withdrawn and was never carried out.
  - **Set up 2026-12-12T04:08:48Z** ([receipt](../evidence/MAC-ORIN-CABLE-2026-12-12.md)). The Orin's wired profile is IPv6 link-local only, so there is no DHCP and no default route; the fleet's route is still Wi-Fi.
    - **`ssh orin`**, including `ssh -4 orin`, takes the cable whenever the Orin answers on it, and Wi-Fi otherwise. `ssh orin-wifi` always takes Wi-Fi.
    - **Speed.** The cable gave 97.8 MB/s and 0.8 ms; Wi-Fi gave 32.6 MB/s and 17 ms.

**Unit logs are files.** The residents and `maint` log to `~/noema-players/logs/<unit>.log`, not the journal. [V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md#counting-log-lines) now counts from those files: its `journalctl` checks would always have read 0.

**Transition logs are archived (D-157, 2026-12-11).** The KEEP prune had already deleted about 60–75% of all rows. All 213 segments are now copied to `~/noema-archive/transitions/` on the Orin's NVMe, and since 19:04Z an hourly user timer copies each new one ([receipt](../evidence/TRANSITION-ARCHIVE-2026-12-11.md)). Neither touches a Controller. Exporting, moving or training on the archive stays an owner gate.

**Owner answers of 2026-12-18, cross-repo grilling round 1.** The owner's words: "Yes, all six".
1. **The other actor is the owner's.** Something signed in as `scrimshawlife-ctrl` pushes to agent PR branches and merges PRs on green (FACTS.md). Keep re-fetching the head before a push and checking each merged tree; do not stop to flag it.
2. **Billing is the owner's to fix.** GitHub refuses Actions jobs on every private Zero-State-LLC repo (39 on 2026-12-18) because an account payment failed. Agents do not make repos public to get around it; each visibility change is the owner's call (FACTS.md).
3. **No Noema deploy just for the WATCH bundles.** noema.guru runs `0ee5b01d` (deployed 2026-12-17 06:53Z), from before Noema#1202, so its server and bundles agree. Noema#1222 (`8f466bca`) committed the rebuilt bundles and a CI drift check; they ship with the next deploy the owner approves.
4. **Noema#1147 (Pawl gate).** The `pawl-approved` label exists and is not applied. The branch was updated to main at `d1c8c7d8`; main gained no tests since the baseline, so it holds. The owner applies the label at the PR's head; the agent merges by hand once the guard passes.
5. **The owner's `~/Noema-Orin` checkout** was fast-forwarded to main. Its old `AGENTS.md` and `NEXT.md` edits are in a named stash; the untracked work order is untouched.
6. **Licences.** None added to the public Noema repos; that stays the owner's call.

**Round 2 (2026-12-19), "Yes, all three".** Agents may fix CI-only breakage on astra branches and nothing else; Noema-godot stays public; the old graft 0.29.0 package and MCP server are removed (FACTS.md). Graft's nine global hooks in `~/.claude/settings.json` are still there: auto mode refused the edit as "Undermining Oversight", so removing them waits on the owner. They now run trail 0.30.5, so the cost is each hook firing twice.

**Cross-repo checks (2026-12-12).** OBSERVED Run `PYTHONPATH=src python3 scripts/check_cross_repo.py ../Noema` with the candidate Noema commit checked out and `ENGINE_PIN` available in its Git history. CI checks Noema main. It compares each cited TypeScript excerpt, allowing relocation and indentation changes. A match covers only those excerpts. It cannot prove equivalent behavior in their callers.

- OBSERVED Run `PYTHONPATH=src python3 scripts/check_engine_behavior.py ../Noema` with Node 24 for the ten isolated cases at ENGINE_PIN. [Adapter evidence](../ENGINE-COMPARISON.md) explains the reviewed candidate comparison, the generated result and the limits of the in-memory run.
- OBSERVED The check also compares both workflows with Noema’s `spec-compat.json` client pin and hosted version. For a reviewed release, append `--write` to regenerate checkout refs, SHA checks and version fields. The Orin support table and independent qualification tests still require review. D-161’s historical receipt pin stays frozen.
- OBSERVED CI checks the PR title, body and commit messages for issue-closing syntax on pull request runs. Use `Refs owner/repo#N` and repeat the D-159 manual check after an edit. These checks provide no authority for a rollout or a change to an owner pause.

**Cross-repo drift (D-159 onward).** The [drift report](CROSS-REPO-DRIFT-2026-12-11.md) ranked four risks highest, and the owner asked for all four to be fixed, one PR each. Done so far:
- **D-159.** The route-candidate gate qualifies on client 0.3.7, the Orin's client. A test now holds it to `ci.yml`'s pin.
- **#337 is reopened.** A keyword in #456's body had auto-closed it, against D-124. #497's body did the same at 20:11Z with "closed" before the reference, and it was reopened within the minute. D-159's warning and `docs/agents/issue-tracker.md` now list all nine keywords and the grep to run before opening a PR.

- **D-160 (row 1, done in source).** Copied engine rules now live in `engine_rules.py`, pinned to Noema `acfac76f`. The adapter's REFINE and CONVERT checks are retired, because the engine's `available` is exact since Noema #990.
  - **No live effect expected.** None of 4,090 recent turns carried items or a rig, or chose REFINE or CONVERT.
  - **Deployed 2026-12-12T04:27Z** as `dfe1ba6` ([receipt](../evidence/DEPLOY-dfe1ba6-2026-12-12.md), D-167).

- **D-161 (rows 3 and 4).** The Specs source pin `619d0674` is frozen and labelled (owner: "Freeze and label"). SPEC.md, the README and `receipts.py` call it the historical approval pin and point to the glossary pin `e42851f6`, ADR-013 and ADR-015. Receipts are unchanged.

All four highest risks are fixed in source. Only D-160 changes Controller code, and it has been on the Orin since 2026-12-12 (`dfe1ba6`, D-167). Rows 5 and 7 (re-pinning Noema-Orin in other repos) and Specs' citation of #336 need the owner's approval to post there.

**Training a Noema model is held (D-158).** The owner said "go", then "Keep them on Orin" for goal-planner cases, then "Hold training" after the [brief](TRAINING-BRIEF.md). The only data that may leave the Orin, the stripped transition export, would train a model that mostly copies the playbooks. Since 19:21Z the hourly archive timer also keeps every goal-boundary and proposal line ([receipt](../evidence/TRANSITION-ARCHIVE-2026-12-11.md#update-the-goal-planners-capped-logs-d-158-1916-to-1921z)). Nothing is exported, downloaded or trained. Revisit when O-2 is ruled and D-138 lifted, when llama.cpp's LoRA training lands, or when the v1 flags produce proposals worth learning from.

**Agent work that needs no one, done while step 1 runs.** All of it is source-only and merges under D-135. It reaches the Orin only with step 2's deploy, whose receipt names it. In this order:

1. **Done in source (D-136): refused outcome rows keep the world's message.** m02's SUPPLY race (#355) was `INFERRED` only because the message was missing. The message is in the private transition log only, not the turn line, which stays codes only. It reaches the Orin with step 2's deploy. After that, count refusals by verb, code and message on the Orin.
2. **Done (D-137): why residents submit actions the observation already marks unavailable.** With the scoring fixed, the only cases in the retained logs are 328 restricted-route `MOVE`s on 2026-12-05, already handled by `04f29a1`; none since (rechecked 2026-12-11: none in 40,629 turns from 12-06; see D-137). m02's 172 `SUPPLY storage` turns had been scored against the energy offer. The fix to the consequence model's matcher reaches the Orin with step 2. It also corrects the T-11 reports (see T-11 below).
3. **Done in source (D-138): a T-9 harness mode that replays goal boundaries.** Each resident now writes the GoalPlanner's input at every boundary to a private `mind/goal_boundaries.jsonl`, even with the planner off, and never asks a model to do it. `--mode goal-replay` scores a candidate's GoalProposal validity on the held-out cases with the live validator. Capture starts with step 2's deploy. Read the first counts after a day.
4. **Done (D-139): the `MOVE_REJECTED` burst of 12-03 to 12-05.** Restrictions from model-selected access contests met three amplifiers:
   - **The offer said available.** The Worker advertised restricted exits as available until `1318f1d2`.
   - **D-104 never saw the refusal.** Clients before 0.3.6 dropped the refusal text, so D-104 never fired. 94% of the 3,869 refusals repeated one exit in one cycle, up to 19 times.
   - **The Controller ignored unavailable offers.** On 12-05 it still chose exits marked unavailable, until `04f29a1`.

   All three are closed. The client floor is now 0.3.6. Evidence: [MOVE-REJECTED-BURST-2026-12-09.md](../evidence/MOVE-REJECTED-BURST-2026-12-09.md).

   **Rechecked 2026-12-11 (D-151).** The burst stopped on 12-06 because the world's restrictions expired, not because of a Controller change. Restrictions came back on 12-08 to 12-10 and cost one refusal in 8,929 MOVEs (m03, 12-10). D-104 then closed that exit. D-104 did fire 10 times in the burst, not never. No fix is needed.
5. **Done: the T-12 bundle skeleton.** When it shipped it held one `PENDING` (the #355 soak), one `NOT_COMPUTABLE` (PSI), one `OBSERVED` (#194's reports) and eight `OWNER_GATED`; D-140 has since moved the owner-gated items to `PENDING` or `OBSERVED`. `tests/test_t12_qualification_bundle.py` keeps the table and the JSON receipt in step, and refuses a complete bundle with anything pending. Files: [V1-HARDWARE-QUALIFICATION.md](../evidence/V1-HARDWARE-QUALIFICATION.md) and [the receipt](../evidence/v1-hardware-qualification.json).
6. **Done in source (D-145): step 3's soak counter.** A receipt carries no time, so `noema_orin.soak_outcomes` counts the receipts new since a mark, per role, and says whether each count is `EXACT` or a `LOWER_BOUND`. Readings are every 3 h, chained. It ships with step 2 and runs only when invoked. The commands are in [CW3-AND-DEPLOY-WINDOWS.md](CW3-AND-DEPLOY-WINDOWS.md#step-3-the-355-soak-observation-only).

7. **Done in source: the transition-log reader survives a rotation.** It reads `_rows`, behind `cycle_rate`, `soak_outcomes` and every `iter_*` reader. At 20:40Z on 2026-12-10, a read gave 9,762 turns instead of 9,858: m04's log rotated between the reader listing its segments and opening its live file, and 96 rows were lost without an error. A prune at that moment raised `FileNotFoundError` instead.
   - **The fix.** The reader now opens the live file first and every segment before reading any. If a rotation lands in between, it reads again; if every attempt races, it raises.
   - **Until it ships.** It reaches the Orin with step 2. Until then, read every count that goes into a receipt twice, and run one reader at a time: each holds about 1.9 GB (runbook 1d).

8. **Done in the runbook: step 2 downloads nothing on the Orin.** `pip install .` there would have fetched an unpinned setuptools from PyPI, because the venv has none. So 2c now builds the wheels for `1114be6` and `D` on the Mac from uv's cache only (`--offline`), and checks each one's package digest. Tested: they give `631157c5…` and `b7b4ce40…`. The Orin then installs with `--no-index`, and 2g's rollback installs the `1114be6` wheel the same way.

9. **Done in source (D-154): busy-room repairs are counted.** The journal's copy of an observation used to drop any list longer than 24, so every repair in a room listing more than 24 entities went uncredited, and its repair goal never completed.
   - **The scale.** 54 real repairs in 12 h by m03, m04 and m06.
   - **The fix.** The copy keeps the action's own target. A replay on the Orin's real rows changed exactly those 54 scores and nothing else.
   - **Deployed** 2026-12-11T03:47Z as `2a64f33` (D-156); the soak restarted on it.
   - **Still open for #355.**
     - Scar remediation has no useful kind; that is a spec question.
     - Residents never choose the TRADE, AGREEMENT_FORM, CONTRACT_POST and RECONSTRUCT_PUBLISH they are offered; that is a per-role investigation.
       - **The quartermaster's part is diagnosed** ([SOAK-355-ROLE-LOOKS-2026-12-11.md](../evidence/SOAK-355-ROLE-LOOKS-2026-12-11.md), read-only). In readings 1 to 5, m02 is the only role at ZERO, each window `EXACT`.
       - **Why it is zero.** Its own verbs are WAIT, SUPPLY, HARVEST, MOVE and RECHARGE, and none of them is a useful kind. Its hold was empty on every turn and its energy was 0 to 6, so the storefront, trade fulfilment and contract steps never fire. CONTRACT_FULFILL, CRAFT, CONVERT and REMEDIATE were never available to it.
       - **What it means for the soak.** That is an observed cause, which is what step 3 needs. Three options for a fix are written down, and none is built: each changes resident behaviour, so not during the soak or a flag window.
       - **Readings so far (`~/backups/soak-355-r2/`): the soak is closed.** Seven readings, from mark 0 at 03:54:51Z to mark 7 at 2026-12-12T03:57:33Z. The report is [SOAK-355-2026-12-12.md](../evidence/SOAK-355-2026-12-12.md).
         - **The verdicts.** The founder, custodian, archivist, speaker and surveyor read `AT_LEAST_ONE`. The quartermaster reads `ZERO`, every window `EXACT`, with the cause above. So step 3 is done.
         - **The counts.** Every window is `EXACT` but two cells in reading 7, which ran 6 h 41 min: m03 and m04 are `LOWER_BOUND`, and each still reads at least one.
         - **Health at the close.** 48 Tracebacks: 46 1011 keepalive drops and 2 `IncompleteRead` raises, none new since 02:25Z. `NRestarts` is 1 on m06 and maint-patrol, 0 on the rest; all seven are active.
         - **Then two restarts ([SOAK-355-RESTARTS-2026-12-11.md](../evidence/SOAK-355-RESTARTS-2026-12-11.md), read at 02:25Z).** maint-patrol exited at 21:55:22Z and m06 at 22:05:17Z, each with status 1, and each has `NRestarts=1`. Both raised `http.client.IncompleteRead` while the Wi-Fi was moving between bands. By then there were 48 Tracebacks: 46 keepalive drops and these 2 raises. D-164 fixes the cause in source (item 12). The soak report cites the note under health.
         - **Memory ([ORIN-MEMORY-2026-12-11.md](../evidence/ORIN-MEMORY-2026-12-11.md)).** MemAvailable fell from 3.15 GB at mark 0 to about 2.2 GB by 15:41Z, then held at 2.12 to 2.22 GB. The residents' memory was flat. The fall was llama-server's prompt cache refilling after its 00:19Z restart, under its 1024 MiB cap (`INFERRED`). The soak report should cite it under health, and flag 1 should compare against about 2.2 GB.
         - **Done (D-167).** The report is merged (#511). The owner counted the soak as flag 1's baseline, `dfe1ba6` was deployed, and flag 1 started.
     - Five of six residents sit at 0 to 5 energy.
     - **Most refusals came on an observation that said yes** (same note, fleet-wide since mark 0). 255 of the fleet's 294 refusals, 3.5% of all turns, were HARVEST, REPAIR or SUPPLY that the pre-action observation showed would pass. Each decision uses the previous command's observation, at least one cooldown (56 s for m02) old. The fix, not built, is to observe again before those verbs. It changes behaviour and load, so it waits with the other options.
     - **It also explains flag 1's high refusal shares (D-176, 2026-12-18).** The quartermaster's 17.5% and the surveyor's 7.0% are all this kind: harvests whose node was drained, repairs already done, and supplies whose recipient had left. The next observation showed the change in 636 of 744 refused harvests and repairs. A refusal costs a turn, and both roles spend over half their turns on WAIT. ([evidence](../evidence/REFUSALS-QM-SURVEYOR-2026-12-18.md))
10. **Done in source (D-155): the founder and speaker can post civic contracts.**
   - **The bug.** The engine shows the home org's treasury only to the quartermaster, so their contract planner read it as empty, and neither had ever posted.
   - **The fix.** They now read the vault level the fleet last saw, plus a fleet-wide count of the org's open contracts. That count keeps them below the engine's cap of 3 even though each view lists only its own room's contracts.
   - **Deployed** 2026-12-11T03:47Z as `2a64f33` (D-156); the soak restarted on it.
   - **Also measured.**
     - The playbooks, not the model, choose almost every turn.
     - Every offered agreement peer already has an agreement.
     - The archivist inspects on most turns; that loop still needs its own look.
       - **Looked at (same note).** #426's rule holds: 729 INSPECTs over 62 cycles, with no target repeated within a cycle. The share stays near 74% because m04 re-inspects each of 25 targets every cycle.
       - **Why that adds little (`INFERRED`).** The engine's `creditInspect` only overwrites the target's OPERATING or DESTROYED status, so a re-inspect adds nothing unless the status flipped.
       - **The fix, not built.** Inspect a target again only when its observed status changed. It changes behaviour, so it waits with the quartermaster options.
11. **Done in source (D-163, correcting D-162): a COMMEMORATE names the memory it means.**
   - **The bug.** All 27 of m01's COMMEMORATEs since mark 0 were the model's. Each named one offered scar as its target and was refused "That memory has already been commemorated here." The engine offers only memories not yet commemorated, so the scar was still open.
     - **Why.** The pinned client sends a COMMIT target as `entity_id`. The engine's COMMEMORATE reads only `attractor_id` or `scar_id`, so it checked the room's first crystallized lore instead, which already has its monument. REMEDIATE reads `scar_id` the same way.
     - **The playbooks were fine.** The archivist playbook and the founder planner already set the ref; only the model's path dropped it.
   - **The fix.** `decide()` fills `scar_id` from the target on any COMMEMORATE or REMEDIATE that names neither ref, as the engine's own text command does.
   - **D-162, as merged, was wrong.** It recorded `commemorated` for the proposal's target on that refusal, which here would have marked the open scar as done. It now records the fact only when the proposal named its ref, so the engine checked that one.
   - **Deployed 2026-12-12T04:27Z** as `dfe1ba6` ([receipt](../evidence/DEPLOY-dfe1ba6-2026-12-12.md), D-167).
12. **Done in source (D-164): a cut-off HTTP response ends the session, not the process.**
   - **The bug.** noema-client 0.3.7 retries a command only on `OSError`-family faults. A response cut off mid-body raises `http.client.IncompleteRead`, an `HTTPException`, and `_run_player` re-raised it. So a Wi-Fi blip in the middle of a turn ended the process, and systemd restarted it. It did so twice in the soak (item 9).
   - **The fix.** `_is_transport_drop` also counts `http.client.HTTPException`. The session ends, the loop reconnects after one cooldown, and the process stays up. A bug in our own code still raises.
   - **Not built.** Retrying within the turn under the same idempotency key belongs in noema-client, which is another repository.
   - **Deployed 2026-12-12T04:27Z** as `dfe1ba6` ([receipt](../evidence/DEPLOY-dfe1ba6-2026-12-12.md), D-167).

**Owner answers of 2026-12-11 (D-153).** The owner's words: "Yes, all nine".
- **#422.** M2 is re-derived to at least 98% counting late WAITs, and #422 closes.
- **Flag 1.** It starts when the soak ends, on clean health, without waiting for the owner. The soak's verdict does not gate it.
  - **Health was not clean; the owner counted the soak anyway (D-167).** maint-patrol and m06 had each restarted once (item 9). The owner's words: "Yes, count it".
  - **Flag 1 is on since 2026-12-12T04:44Z.** First `main` was deployed with D-160, D-163 and D-164 ([receipt](../evidence/DEPLOY-dfe1ba6-2026-12-12.md)) and checked for 10 minutes. Then both override files gained `NOEMA_INFERENCE_SCHEDULER=1` and `NOEMA_SCHED_TURN_DEADLINE_S=5`, with backups and log marks at `20261212T043746Z`.
    - **The roll.** It reached `done` at 04:44:36Z. All seven units printed `"inference_scheduler": "on"`, with `NRestarts` 0 and no Traceback.
    - **The window is closed: no rollback rule fired, and flag 1 stays on (D-171, [receipt](../evidence/V1-FLAG-1-2026-12-13.md)).**
      - **The closing reading was late,** at +37.5 h (2026-12-13T18:15Z). Over its last 24 h, `turn` missed 0 of 239, `survival` missed 8 of 162 (all m01's), and Jain's index was 0.9996.
      - **Open: 20 of 39 keepalive drops have no Wi-Fi event near them.** All fell between 12:15Z and 19:07Z on 2026-12-12. They are not from the scheduler's code.
      - **Done: the T-6 replay (D-173).** The first try used up the Orin's memory and was stopped. #610 made `load_fleet` stream each member's turns, and the replay then ran on 2026-12-18 in under 2.5 minutes, in a unit capped at 1,200 MiB with no swap ([receipt](../evidence/V1-FLAG-1-T6-REPLAY-2026-12-18.md)).
      - **Flag 3 is under observation (D-188).** [Flag 2](../evidence/V1-FLAG-2-2026-12-20.md) stayed on after the final reading on December 20 (D-185). #337's native run ended clean (D-181) and its ADVERSARY pass met D-124 with caveats; #337 closed on Danny's yes (D-183). The T-9 window ran on 2026-12-18 (D-172).
    - **Readings.** Scheduled tasks on the Mac took +6 h at 10:46Z (a comment on #393) and the closing reading. Stop rules: [V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md#flag-1-the-scheduler-with-a-5-s-turn-deadline). Each reading is saved on the Orin in `~/backups/flag1-readings/`, by `reading.sh` there (counts and aggregates only).
    - **Admission was not reading the units (D-169).** SPEC R4 wants each unit's cgroup memory; the scheduler passed none. Flag 1 is not affected, because admission never holds its two classes. The [December 18 deploy](../evidence/DEPLOY-7665f66-2026-12-18.md) included D-169 before flag 2. The following notes describe the earlier flag 1 readings.
      - **Read at 16:23Z.** 135 chat calls and none held. Swap-in was at most 8.2 pages/s against AMBER's 64. No resident's unit has hit its memory limit since the roll. llama-server's `high` count is 840 and steady: **read it again at +24 h**, because any rise happened inside the window.
      - **A read-only capture runs to the end of the window (owner: "Yes, start it").** The user unit `noema-admission-capture` started at 16:35Z on 2026-12-12 and stops itself at 04:44Z. It writes one line a second to `~/backups/flag1-readings/admission/signals.jsonl`. At +24 h, read it and the counters as [V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md#flag-1-the-scheduler-with-a-5-s-turn-deadline) shows. To stop it early: `systemctl --user stop noema-admission-capture`.
    - **+6 h (10:46Z): every stop rule clear, flag 1 stays on.**
      - **Since the roll:** `turn` 55 `DONE` and 0 missed; `survival` 26 `DONE` and 1 missed (m01, 05:54Z). `running` null, `NRestarts` 0 on every unit, 0 Tracebacks, 0 transport drops.
      - **maint-patrol has no scheduler rows, and that is not a bypass.** It is `cloud_first`, so the cloud answered its 55 model turns. Its local fallback goes through the scheduler too, and even a failed call would leave a row.
    - **+1 h (05:45Z): every stop rule clear, flag 1 stays on.**
      - **The deadline rule.** `turn` had 3 finished, 0 `DEADLINE_MISSED` (share 0.000, against the 0.5 limit), with a p95 wait of 23 ms.
      - **No stuck slot.** `running` was empty.
      - **Health.** All seven units have `NRestarts` 0, with no Traceback and no transport drop. `MemAvailable` is 2.21 GB.
      - **Other classes.** `embed` had 7,870 `DONE`. The other classes were empty, as expected: flags 2 to 4 are off, and no resident hit the energy floor.
    - **The queue sees model turns.** From the roll to 05:45Z it logged 7 `turn` calls, from m02 and m06, all `DONE`. The fleet's model turns after each process logged `"inference_scheduler": "on"` were m02 1, m06 5 and maint 5.
      - **One extra call (`INFERRED`, not traced call by call).** A model call can end as a non-model turn. Either the adapter rejects the answer and falls back, or a loop break overrides it; m02 and m06 logged 5 `loop_break` turns each. So the queue's 7 against 6 model turns is expected.
      - **maint-patrol** is `cloud_first`, so its turns reach the local queue only as a fallback.
      - **m06's earlier model turns** ran in its old process, before the roll restarted it, because the flag's log marks precede the roll.
    - **Few model turns.** Most turns come from planners, so the window's `turn` sample will be small.
- **The order after flag 1.** T-9 (done 2026-12-18, D-172), then #337's native run (ended clean 2026-12-19, D-181), then flag 2 (D-182, stayed on December 20 under D-185).
- **The owner's router.** The owner pins its 5 GHz channel before flag 1.
- **Unchanged or deferred.** The embed server's log stays in the journal. T-11's live export waits until after flag 4.
- **Done.** The stalled receipt session is archived, and Noema#1160 has its follow-up.
- **Two follow-on answers ("Yes, both").**
  - Flag 1 starts even if the router's channel is not pinned yet; a pin during the window is recorded, not a stop.
  - The finalist swap, if any, comes after flag 4, as its own 24 h window with all flags on.

**Owner decisions this phase needs: all answered 2026-12-09 (D-140).** The owner's words: "Yes, approve all seven".
1. **Each v1 flag, scheduler first (step 4).** Approved, one at a time, each after the previous one's 24 h window. The exact procedure is [V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md): override files, rolling restart, readings, stop rules, rollback, and #337's native run after flag 1.
2. **D-125's pause, lifted for the #337/D-124 receipts only (step 5).** T-13 is done in source (D-141): `NOEMA_SCHED_RECEIPTS`, off by default.
   - **#337's native run: limit approved (D-142).** The owner's words: "Yes, 100,000 limit for the native run".
     - The run uses `NOEMA_SCHED_RECEIPTS_LIMIT=100000`, no pruning, and lasts 24 h at most; then the flag goes off.
     - It follows the first v1 flag (the scheduler), attended, in a gap between flag windows. It provisions the store with `init-receipts`. Its commands are in [V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md).
     - **Stop rule.** End early if `receipts-summary` shows `used_pct` at 90 or more, or the scheduler `summary` shows chat calls requested but none `DONE` over its 15-minute window (a stuck hold; how to read and confirm it is in the runbook). At one call a second, 24 h is 86,400 calls, so the run fits at up to about 1.15 calls a second.
   - **Before the flag becomes standing: pruning.** Without it a full store fails closed, so every chat call abstains.
     - **Decided and built (D-143).** The owner's words: "agreed", to [RECEIPT-PRUNING-BRIEF.md](RECEIPT-PRUNING-BRIEF.md). Terminal receipts are pruned 24 h after they resolve, by `NOEMA_SCHED_RECEIPTS_KEEP_S=86400`, with per-hour counts kept and the ledger pruned with them. Held rows are never touched.
     - **Still needs its own yes:** a standing `NOEMA_SCHED_RECEIPTS=1`, with KEEP set, after #337's native run. The native run itself keeps KEEP unset.
3. **The T-9 batch (step 5).** Approved: Qwen3-4B-Instruct-2507 and Qwen3-1.7B, both Q4_K_M from Hugging Face. Each exact file and size goes in its receipt. One window with residents paused, in a gap between flag windows.
4. **The cycle-rate questions.** Posted to the engine owners as Zero-State-LLC/Noema#1160 on 2026-12-09.
5. **Also decided:**
   - O-1: the D-124 hold covers chat calls only.
   - Client 0.3.7 goes in with step 2's deploy.
   - #194 Stage 2: no veto now.
   - #337 closes after its native run. Closed 2026-12-19 (D-183).
   - The T-9 finalist swap is approved.

   #310's canary is `OWNER_GATED` (D-180): not in this chain, and the bundle completes without it.

**No spare board (owner, 2026-12-09).** #336's PSI kernel, #330's PSI-first plan, #310's "target pressure is unqualified" and the bundle's `336-psi` row all assumed one.
- **Decided (D-144):** "Yes, replace PSI", to [NO-SPARE-BOARD-BRIEF.md](NO-SPARE-BOARD-BRIEF.md). The sampler `noema_orin.stall_measures` is built ([STALL-MEASURES.md](../agency/STALL-MEASURES.md)). It reaches the Orin with step 2's deploy. #336 is closed as not planned, #330 is re-scoped, and #310 is updated.
- **Measure stall with what the stock kernel already counts,** under each measure's own name: run-queue wait from `/proc/schedstat`, direct-reclaim and refault rates from `/proc/vmstat`, and NVMe busy share. No root is needed.
- **Qualify them on the residents' Orin, read-only,** in flag 1's window and the T-9 window.
- **Never boot a PSI kernel there.** It has no boot fallback.

**Board items that belong to other owners, left as found:**
- Noema#1062 is closed without a merge but is still on the board, with no status.
- Specs #321 and the draft "Gate B phase5 verify delegation to Galadriel" have no status.
- Specs #362 and #363 read Blocked on this board and Todo on the Noema-Specs Kanban (project 17).

## In progress: v1 architecture work order (updated 2026-12-08)

[V1-ARCHITECTURE-WORK-ORDER.md](V1-ARCHITECTURE-WORK-ORDER.md) is the current plan. D-127 adopts it and D-128 records its architecture. Nothing in it is live; every §8 gate still needs the owner.

**Merged to `main` on 2026-12-08.** The owner's words, verbatim: "Yes, merge in order". All were squash-merged in this order:

| PR | What | Commit |
|---|---|---|
| #415 | Two CI flake fixes (receipts SIGTERM, reflection session helper) | `2e90abd` |
| #391 | Read-only box verification receipt, D-127 | `62ee097` |
| #392 | Slice 1 hygiene: TRT embed port 8083, `NOEMA_EMBED_URL`, dashboard headers, `?token=` refused | `e450f6d` |
| #406 | Orin ADR 0002, `docs/agency/v1/SPEC.md`, D-128, D-129 | `6bd4539` |
| #407 | T-1: S4 hold and map-free loop break (D-130) | `36505cc` |
| #408 | T-3: admission on real kernel signals | `fd6d166` |
| #409 | T-10: operator hub tab and hosted health strip | `623776e` |
| #410 | T-6: offline replay harness | `871ea59` |
| #412 | T-2: host-wide class scheduler (`NOEMA_INFERENCE_SCHEDULER`, off) | `daa7c70` |
| #413 | T-5: local reflection only through the scheduler | `1cca6ec` |
| #414 | T-8: grounded speech (`NOEMA_GROUNDED_SPEECH`, off) | `62b22cc` |
| #416 | T-4: `{choice, reason_code}` turn choice | `fa1c1bc` |
| #417 | T-7: GoalPlanner (`NOEMA_GOAL_PLANNER`, off) | `795a3d5` |

How the merges were checked:
- **One integration gate first.** Before merging anything, every branch was merged in this order into one local tree, and the full gate ran on it: 1335 tests OK with `noema_client`, and OK without (315 skipped). Final `main` is byte-identical to that tree.
- **A cross-PR break it caught.** T-6's schema test checked the pre-T-4 `{choice, why}` shape. The fix is test-only and went in with #416.
- **Conflict resolutions.** These were only append-only `DECISIONS.md` entries and adjacent additions in `orin_adapter.py`, `players.py` and `docs/DASHBOARD.md`. Each resolved branch passed its tests before it was merged.

**A follow-up, merged after the stack.** The owner's words: "Yes, merge both" (#419 and this hand-off, once CI was green). #419 (`995255f`) feeds T-6's replay from the T-7 and T-8 private logs. Its gate ran 1338 OK, then 1338 OK (315 skipped), and its CI passed 17 checks with 1 skipped. T-4 (#397) and T-10 (#403) are closed, with evidence comments.

**Deployed 2026-12-08, every v1 flag off** ([receipt](../evidence/DEPLOY-MAIN-2026-12-08.md)). With the canary pins retired, all eight units run `main` (D-131).

**Ticket graph:** Spec #393, tickets T-1 to T-12 (#394 to #405), with native blocking edges. T-1 to T-8 and T-10 are merged. T-2 follows D-129 (option B: no receipts yet); the receipts, and joining the queue to `ScheduledInferenceExecutor`, are T-13 (#411). T-9's batch plan is below; its on-device runs are live steps. T-11's code is merged (#438, `9f4511b`), and its Stage 1 report and Stage 2 packet are in `docs/evidence/` (T-11 below). D-125 pauses #194 **Stage 2** only, not the Stage 1 report, the packet or the export code (decision brief §5). T-13 needs D-125's pause on #337/D-124 lifted. T-12 comes last. T-6's harness now reads `proposal_validity()` (T-7) and `citation_survival()` (T-8) from the fleet's private logs (#419, merged as `995255f`). Both rates stay `NOT_COMPUTABLE` until a flag is on for a resident.

**T-9 gate (#402), one owner approval for a batch:** every bake-off run disrupts residents. The box receipt (#391) shows MemAvailable at about 1,902 MiB with six residents and the kiosk, against the 1,536 MiB admission floor: roughly 370 MiB spare. The smallest candidate, Qwen3-1.7B Q4_K_M, is about 1.1 GB of weights alone (`INFERRED` from published file sizes), so no candidate server fits beside the residents.

**The approved batch (D-140) ran on 2026-12-18 (D-172, [receipt](../evidence/T9-BAKEOFF-2026-12-18.md)), by [T9-BAKEOFF-WINDOW.md](T9-BAKEOFF-WINDOW.md).** One attended window, 1 to 2 h with residents paused, in a gap between step-4 flag windows.
- **The two downloads are pinned by commit, size and SHA-256.** Both come from unsloth, Apache-2.0:
  - `Qwen3-4B-Instruct-2507-Q4_K_M.gguf`, 2,497,281,120 bytes;
  - `Qwen3-1.7B-Q4_K_M.gguf`, 1,107,409,472 bytes.

  Qwen publishes no Q4_K_M of either, so the files come from a community quantizer. Llama-3.2-3B and Phi-4-mini are not approved.
- **The runs:** the current Qwen2.5-3B with `-fa on`, then `-fa off`, then `jetson_clocks` max against default clocks; then each candidate. Each candidate also gets GoalProposal validity, from `--mode goal-replay` (D-138).
- **The Nsight profile's command is now written,** so the profile shares the window. One profile of the current model, ended by `nsys --duration`.
- **Read-only checks on 2026-12-09 (`OBSERVED`):**
  - 303 GB free; `curl`, `sha256sum`, `nsys` 2026.5.1, `tegrastats` and passwordless `jetson_clocks` are all present.
  - The resident server already runs a `q8_0` KV cache, with flash attention left at `auto`. So the A/B sets `-fa` explicitly.
- **Still not in this batch:** peak RAM under the full six-resident load. It needs the finalist on the resident server, which is the separate approved swap step, with rollback to Qwen2.5-3B.

**T-1 result (#407):** m02 and m03 idle because the world offers them no affordable role work. Since the 2026-12-07 restart, no resident has recharged: the engine's 3-cycle RECHARGE cooldown meets a world clock that moved about 9 cycles in 3 days, so energy is pinned at 0 to 2 fleet-wide. Two Controller causes made it worse, and both are fixed with fixtures (D-130): the repeat guard walked m02 off S4 work, and m03's map-free loop break always took the alphabetically first exit. A correction: m03's WAITs are no-route WAITs, not S4 as first written. Effect on `useful_outcomes` is `NOT_COMPUTABLE` until a resident runs it.

**Observed 2026-12-08 (`TELEMETRY`, public `/version`):** the hosted Gateway now advertises `official_client: noema-client==0.3.7`, deployed 2026-12-08T08:51Z. The Orin venv runs 0.3.6. Source support for 0.3.7 is in (#437; item 8 below); the fleet was not changed.

**Owner decisions pending:**
- **Done: `main` (`da8b032`) deployed to the Orin, 2026-12-08, every v1 flag off.** The owner's words: "Yes, deploy main". The receipt is [DEPLOY-MAIN-2026-12-08.md](../evidence/DEPLOY-MAIN-2026-12-08.md).
  - **Pins retired the same morning.** The owner's words: "Yes, retire the pins". All eight units now run `main` from the shared venv with `noema-client` 0.3.6 (D-131).
  - Every unit took a turn after its restart, with no tracebacks.
  - The canary drop-ins are backed up in `~/backups/canary-dropins.20261208/`.
- **Standing grant (D-135, 2026-12-08).** The owner said "yesses are granted". AGENTS.md's "Standing grant" section lists what is pre-authorized: merging my own green PRs, deploying merged `main` with flags off, and CW-3's rollout and stop rule. It also lists what still needs a yes each time: other runtime flags, posting outside the repo, and downloads.
- **Every open decision is researched, with a recommendation, in [DECISION-BRIEF-2026-12-08.md](DECISION-BRIEF-2026-12-08.md).** In brief:
  1. **World clock (highest leverage).** The cycle advances only when every present Player has WAITed (RFC-0019 quorum), so the fleet's own non-WAIT turns hold back RECHARGE and HARVEST regen. Spec written (D-132): #422, `docs/agency/cycle-wait/SPEC.md`. Tickets: #423 (CW-1) and #424 (CW-2), both startable; #425 (CW-3) is the owner-gated rollout. Today m04 alone holds cycle 24670 with an INSPECT loop (#426). CW-1 (#428, `abc96ff`) and CW-2 (#429, `1114be6`) are merged, and main CI is green on both. `1114be6` is deployed to the Orin with the rule off (D-133, [receipt](../evidence/DEPLOY-CYCLE-WAIT-2026-12-08.md)). CW-2's first reading (`TELEMETRY`): cycle 24665 was held 130,288 s with m06 the last to WAIT, and every accepted RECHARGE and HARVEST in the last 24 h came after 16:30Z. `maint` got its own `maint-overrides.env` (#431) and its transition log is on (D-134, [receipt](../evidence/MAINT-TRANSITION-LOG-2026-12-08.md)), so CW-2 now measures all seven Controllers. The 24 h "before" window runs 2026-12-08T20:32Z to 2026-12-09T20:32Z. After it:
     - **The before reading is done** ([receipt](../evidence/CYCLE-WAIT-BEFORE-2026-12-09.md), `TELEMETRY`, no restarts, full coverage): 0 cycles committed, because m04's INSPECT loop (#426) alone held cycle 24670 open for the whole window, and 0 RECHARGE or HARVEST. The next owner gate is `NOEMA_CYCLE_WAIT=1` in both `~/.config/noema-orin/runtime-overrides.env` and `~/.config/noema-orin/maint-overrides.env` with one rolling restart of all seven units, then a 24 h after window.
     - **Done: the rule is on (2026-12-09, attended, D-135).** The before receipt merged as #463. Both override files were backed up (`~/backups/*.pre-cw3.20261209T232514Z.env`) and got `NOEMA_CYCLE_WAIT=1` at 23:25:14Z. One rolling restart followed: `done` at 23:32:13Z, 7 of 7 units took a turn. Proof at T0: every unit active with NRestarts 0, `NOEMA_CYCLE_WAIT=1` once in each of the seven process environments and in both files, 0 Tracebacks since the log marks (`~/backups/log-marks.20261209T232514Z`). **First effect (`TELEMETRY`, 23:50Z):** m04 took its first forced WAIT (1 `cycle_wait_replaced` line), and cycle 24670, held about 30.6 h, committed: all seven are in cycle 24671. 0 Tracebacks, 0 restarts. **The after window is 2026-12-09T23:33Z to 2026-12-10T23:33Z.** Readings so far are in `~/noema-release-evidence/cw3-after/readings.md` on the Mac. A one-time scheduled task (`noema-cw3-after-receipt`, 2026-12-10T23:45Z) writes the after receipt as a PR and does not merge it. A recurring 3-hourly reading task was refused by the auto-mode classifier, so the stop rule is checked only when a session is attended.
     - Do not use the dashboard's inference-mode toggle until #434 (merged, `f943abe`) is deployed. Before that fix, the toggle drops the other overrides. Its deploy waits until the "after" window ends.
     - #426's fix also waits for that deploy. The archivist will INSPECT each target at most once per world cycle; the engine's `creditInspect` makes repeats add no evidence. Deploying it inside a window would change m04's behavior mid-measurement. The cycle-rate question is posted: Zero-State-LLC/Noema#1160 (D-140).
     - #440 (merged, `181818a`) also waits for that deploy. The kiosk banner read `ALERTS (9)` on 2026-12-08, all `rsi_rollback`, all crit. Eight were `fitness_regression`: the ratchet's canary scored worse and the last good persona and knobs came back, as designed (8 rollbacks against 68 promotions that day). After the deploy those are muted and hard-limit rollbacks warn; no rollback is crit. Until then the kiosk keeps showing them as crit, and they are not a fault. Levels: `docs/DASHBOARD.md`.
     - The one hard-limit rollback (m02, `rejection_rate=0.2609`, 17:32Z) is a race, not a bug (`INFERRED` from m02's transition log, 16:00 to 23:00Z). m02, holding the Reach Compact Quartermaster office, offered `SUPPLY storage` to residents in its room. 13 of 24 were refused `FORBIDDEN`. Every refused recipient was gone by m02's next turn (65 to 133 s later); 10 of the 11 accepted ones were still there. The engine's only `FORBIDDEN` on that path that fits is "They are not here to receive supplies." (Noema `acfac76`, `world-actions.ts` SUPPLY handler); the Controller logs the code, not the message. A refused SUPPLY costs only the turn; fleet-wide on 2026-12-08 it was 21 `SUPPLY`/`HARVEST` `FORBIDDEN` in 8,629 turns. No code change. Revisit after CW-3, which changes how often residents move: preferring recipients seen in the room on two consecutive turns would cut these, as would logging the refusal message.
  2. **v1 flags.** One at a time: scheduler, then local reflection (it needs the scheduler), then the goal planner, then grounded speech. Set `NOEMA_SCHED_TURN_DEADLINE_S=5` first: the 2 s default covers queue wait plus the whole call, and measured cold turn calls take 2.3–4.5 s.
  3. **D-125.** Lifted for #337/D-124 receipts only, 2026-12-09 (D-140). T-13 is unblocked.
  4. **O-1.** The hold covers chat calls only.
  5. **T-11. Done (#404).** The code is merged (#438, `9f4511b`). The [Stage 1 report](../evidence/CONSEQUENCE-STAGE1-2026-12-08.md) ran read-only on all seven Controllers. The [Stage 2 packet](../evidence/CONSEQUENCE-STAGE2-PACKET-2026-12-08.md) takes no decision and recommends "do not veto yet".
     - **What the numbers show.** Refusals were a `MOVE_REJECTED` burst on 12-03 to 12-05 (4,254 of 4,451). Since 12-06 they are 0.5% of labelled turns.
     - **A veto would do harm.** At `REJECT_AT` 0.5 on the newest 25% of sessions it would catch 10 refusals and block 59 accepted actions.
     - **Free labels change one thing:** SUPPLY on m02. **Corrected 2026-12-09 (D-137):** this came from a matcher bug that keyed `SUPPLY storage` by the energy offer; both reports carry a dated note.
     - **Agent follow-ups, not gated by D-080.** Find why residents submit actions already advertised unavailable (498 refusals): done 2026-12-09 (D-137), see the next-phase agent work item 2. Diagnose the burst, read-only.
     - **Owner gates.** Stage 2 itself. Training on the stripped export, or running a model trained on it (R12).
     - **Left for a separate decision.** Running the export on live data, and moving its file off the Orin. This slice kept the export to code.
  6. **T-9.** A reduced, corrected batch. Production already runs a q8_0 KV cache, and `nsys` is installed.
  7. **`jetson_clocks`.** Measure it in the T-9 window, not as a standing change.
  8. **Client 0.3.7.** The source-only change is done (#437): 0.3.7 is in `SUPPORTED_CLIENT_VERSIONS`, and CI is pinned to `v0.3.7` (`7c9cae9e`). **Installed on all seven Controllers (D-152).** The steps it followed:
     - Not before CW-3's "after" window ends, and only after the deploy of the `main` that carries this change.
     - The deploy's own `pip install --no-deps --force-reinstall .` does not change the client. The install is its own step: `~/noema-players/.venv/bin/pip install --no-cache-dir noema-client==0.3.7`.
     - The venv is shared, so any unit that restarts after the install picks up 0.3.7. Restart one unit first. Check that it takes a turn with no tracebacks and no connect refusals, then roll the rest.
     - Rollback: install `noema-client==0.3.6` and restart the same units.
  9. **Private map for m03.** Defer.
  10. **T-12.** Last.

## Verified production state

- **2026-12-12 (OBSERVED).** All seven Controllers run `noema_orin` at `dfe1ba6` with `noema-client` 0.3.7. `NOEMA_CYCLE_WAIT=1` (D-150) and flag 1's two lines (D-167) are in both override files. Receipt: [DEPLOY-dfe1ba6-2026-12-12.md](../evidence/DEPLOY-dfe1ba6-2026-12-12.md). The entries below are older states.
- **2026-12-09 01:45Z (OBSERVED, read-only):** unchanged from the 2026-12-08 entry below. The file hashes match `1114be6`, `noema-client` is 0.3.6, all eight units are active, and no flag is set in either overrides file.
- **2026-12-08 (OBSERVED, D-133 and D-134).** All eight units run `noema_orin` at `1114be6` from the shared venv, with `noema-client` 0.3.6. Every v1 flag is off and `NOEMA_CYCLE_WAIT` is unset. `NOEMA_TRANSITION_LOG=1` is on for the six residents (since 2026-11-27) and for `maint` (since 2026-12-08T20:30Z, through `maint-overrides.env`). Receipts: [DEPLOY-CYCLE-WAIT-2026-12-08.md](../evidence/DEPLOY-CYCLE-WAIT-2026-12-08.md) and [MAINT-TRANSITION-LOG-2026-12-08.md](../evidence/MAINT-TRANSITION-LOG-2026-12-08.md).
- Earlier: `da8b032` on 2026-12-08 16:46Z (D-131, [receipt](../evidence/DEPLOY-MAIN-2026-12-08.md)); before that the m06 and m04 canary pins, now retired.

## Isolated cross-repository verification

The [guarded vote check](../GUARDED-VOTE-CHECK.md) records the reviewed draft inputs, replay procedure, release control and withdrawal order for the [suite work order](https://github.com/Zero-State-LLC/Noema-Specs/issues/529). Its synthetic checks leave D-178, production settings and the existing candidate branches unchanged.

## Cross-repo check (2026-12-09 01:45Z)

- **Engine:** `Zero-State-LLC/Noema` `main` is still `acfac76`, from 2026-12-08 08:56Z. The Gateway's public `/version` reports Worker `d841ac46`, the Worker that `acfac76` pins (#1159). No drift.
- **Client:** `noema-client` `main` is `v0.3.7` (`7c9cae9e`). PyPI's latest is 0.3.7, and the Gateway advertises `noema-client==0.3.7`. CI has been pinned to it since #437. The Orin runs 0.3.6 until step 2.
- **Specs:** `main` is `4268334b`, one commit past `e42851f6`, the commit the vocabulary links point at. That commit is Specs #527, which moved Specs' Noema-Orin pin from `5787cfc` to `0775c3e`. GLOSSARY has not changed, so the links are current. Specs' pin is now one docs-only commit behind (#445), which is not worth a change in another repo on its own.
- **The Gateway's Specs commit:** `/version` reports `specs_git` `9ab9887a`, 6 commits behind Specs `main`. Specs' own `current-state.v1.yaml` records `production_implements_specs: 9ab9887a`, so the two agree. The six commits are pin syncs, handoff notes, field notes, and the Draft RFC-0151 and RFC-0152; none of them changes a contract the Orin uses.
- **The Orin (read-only):** the installed `noema_orin` is `1114be6`; the hashes of `dashboard/state.py` and `inference_scheduler.py` match that commit, not `main`. All eight units are active, and so are the kiosk, llama and embed servers. Neither overrides file sets a v1 flag or `NOEMA_CYCLE_WAIT`. The load average is 1.4.
- **Fixed in this repo the same day:**
  - three stale lines in FACTS.md: client 0.2.0, "kiosk NOT installed", and the old merge-grant wording;
  - the work order's gate that said this repo has "no standing grant", which now notes D-135.
- **Still not adopted:** Specs' Draft controller enrollment portability, RFC-0151 and RFC-0152.
- **Earlier check (2026-12-08 22:15Z):** it found the stale Specs pin (fixed by Specs #527) and a CI flake in the inference scheduler. The scheduler checked the deadline before admission, so a slow enqueue recorded `queued` for a call admission held. Fixed in #443 (`aaefa32`); the scheduler is off in production. This Mac's local review gate failed only its real-process timing tests, at load averages of 71 to 187. The same gate passed on GitHub (run 48179468146).

## Outcome journal admission

D-127 / #591 extends the #604 admission fence to unreadable, malformed and aliased existing journals. Resident and maintenance startup report `OUTCOME_JOURNAL_UNAVAILABLE` and exit 3 before starting an SDK session. A failed session-checkpoint write also exits 3 before play. Phase II checks recorded Controller, profile and protocol against the bound scope before opening its other scoped stores. Abandoning an unresolved receipt preserves those identity fields when present. A missing journal can start normally. A readable version-1 journal can carry historical corruption counts.

## Boundaries

- What may be done without asking, and what still needs the owner's yes each time, is in AGENTS.md's "Standing grant" section (D-135). Live Orin changes are attended only, one at a time, and none starts inside a CW-3 measurement window.
- The 2026-12-05 review queue, its pre-upload diagnosis and its hosted qualification are history: the cleanup-race fix merged as #379 (`7c35614`). They are in [RECOVERY-HISTORY-2026-12-05.md](RECOVERY-HISTORY-2026-12-05.md).

## Private embedding measurement

[Reproduction, results and rollback](../VECTOR-REUSE.md) for D-184 are offline only. No live caller opts in. Keep exact recall. The next measurement needs a verified model revision and an authorized window after D-178.
