# Soak #355: two per-role looks, the quartermaster's zero and the archivist's INSPECTs (2026-12-11)

**Label: `TELEMETRY`.** These are read-only aggregates from the Orin, counts only. No row, observation or private log line left the device. The soak itself is unchanged: no setting, restart or install.

**What this answers.** Step 3's soak (`~/backups/soak-355-r2/`, mark 0 at 2026-12-11T03:54:51Z) is done when every role reads `AT_LEAST_ONE`, or when each other role's zero has a cause observed from its own verbs and refusals ([runbook](../handoff/CW3-AND-DEPLOY-WINDOWS.md#step-3-the-355-soak-observation-only)). After readings 1 to 5 (to 18:55Z):
- the archivist, custodian, founder, speaker and surveyor each read `AT_LEAST_ONE` in at least one window;
- the quartermaster (m02) reads `ZERO` in all five, each window `EXACT` (68 to 76 settled rows per 3 h, far under the journal's 256).

This note gives that zero's cause, so the soak report can cite it. The verdict per role still comes from all eight readings.

## The sources

- **m02's transition log**, read with the rotation-safe reader over its newest 6 segments plus the live file. The read reaches back before mark 0, so the window is whole. It holds 957 turns from 03:54:51Z to about 21:05Z.
- **m02's unit log** (`noema-player@m02.log`, the current file, 895 turn lines). It names each planner step.
- **The code at `main` `49d1910`**: `playbooks/quartermaster.py`, `shop_planner.py` and `outcome_memory.py`.

## Its own verbs earn no useful kind (`OBSERVED`)

| Verb | Turns | Accepted | Refused | Not labelled |
|---|---:|---:|---:|---:|
| WAIT | 541 | 536 | 0 | 5 |
| SUPPLY | 187 | 96 | 89 | 2 |
| HARVEST | 135 | 64 | 71 | 0 |
| MOVE | 72 | 72 | 0 | 0 |
| RECHARGE | 22 | 22 | 0 | 0 |

None of these verbs produces a kind in `USEFUL_OUTCOME_KINDS` (`outcome_memory.py:43`): trade completed, contract fulfilled or posted, agreement formed, infrastructure repaired or constructed, item crafted, reconstruction published, contest resolved, governance published. So m02's zero is what its own verbs give. It is not a counting fault. This table is the recount from the raw transitions that the D-154 learning asks for before blaming the policy. None of the 957 turns submitted a verb that can earn a useful kind, so the journal's zero and the world agree.

**The refusals:**
- 89 SUPPLY, `FORBIDDEN` "They are not here to receive supplies.". The recipient had left the room, the race D-136 first named.
- 70 HARVEST, `FORBIDDEN` "Not enough stock available.". Plus 1 DNS failure.

**The sources of its turns:**
- 486 `idle_skip`: the role's own verb is offered in the room but can't be paid for now, so it WAITs in place to refuel (S4).
- 434 `planner`.
- 37 `loop_break`.

**Its budgets.** Energy was 0 to 6, median 2. Free storage was 16 on every turn: its hold was always empty.

## The useful verbs it was offered (`OBSERVED`)

| Verb | Turns offered | Turns available | Chosen |
|---|---:|---:|---:|
| TRADE | 928 | 928 | 0 |
| AGREEMENT_FORM | 920 | 920 | 0, not in the quartermaster's allow list |
| CONTRACT_POST | 574 | 574 | 0 |
| CONTRACT_FULFILL | 911 | 0 | 0 |
| CRAFT | 915 | 0 | 0 |
| REMEDIATE | 914 | 0 | 0 |
| CONVERT | 948 | 0 | 0 |
| REPAIR | 92 | 48 | 0, not in the allow list |

The unit log agrees: CONTRACT_FULFILL was blocked on 853 turns, with the engine's "completion or delivery requires …" reason.

## Why the playbook takes none of them (`OBSERVED` from the code, `INFERRED` as the cause)

**The planner steps in the unit log:**

| Step | Turns |
|---|---:|
| idle WAIT | 451 |
| SUPPLY_PEER | 183 |
| TREASURY_HARVEST | 125 |
| WAIT_LOCKOUT_REST | 51 |
| loop-break MOVE | 33 |
| QUARTERMASTER_SEEK_WORK | 21 |
| RECHARGE_DEPLETED | 20 |
| SEEK_CUSTODIAN | 10 |
| RECHARGE_TOPUP | 1 |

It spent 857 of those 895 turns in `room.civic-exchange`. The steps that would earn a useful kind never fired:
- **STOREFRONT** (`plan_quartermaster_shop`). It stocks or lists only power cells or tools that are in m02's inventory or already in the stall. Its only other move funds a BUY_ORDER, which needs energy of at least the price plus 8. m02 carried nothing, and its energy never passed 6.
- **TRADE fulfil.** `can_fulfill_trade_listing` takes a listing only if its ask is payable from lots, energy or an item. m02 had none of these.
- **CONTRACT_POST.** The playbook posts only a REPAIR_TARGET contract, and only for a damaged barter stall in its room.
- **CONTRACT_FULFILL, CRAFT, CONVERT and REMEDIATE.** The engine marked each one unavailable on every turn.

**What keeps it there.**
- TREASURY_HARVEST puts its take in the org vault, not m02's hold.
- SUPPLY_PEER gives its budget away.
- So the quartermaster never holds anything to stock, list or pay with. With energy at 0 to 6, its idle turns refuel and do nothing else.

**Verdict for the soak report.** The quartermaster's zero has a cause observed from its own verbs and refusals. `INFERRED`: under the current playbook and the fleet's low energy, it will stay ZERO for the rest of the soak.

## A side finding: HARVEST refusals on nodes that showed stock (`OBSERVED`, cause `INFERRED`)

All 135 of m02's HARVESTs were treasury harvests (`acting_for`), each advertised available, and each asked no more than the node's observed `stock_amount`. 70 were still refused "Not enough stock available.", 60 of them on nodes showing 4 or more. The engine refuses only when the node's stored stock at submit time is below the amount (Noema `acfac76f`, `world-actions.ts:6805`). So the observation m02 decided on was out of date when its command landed. The likeliest cause is other harvesters taking that stock first. That is `INFERRED`, not measured. These refusals cost turns, not useful outcomes, because a treasury harvest is not a useful kind.

**The mechanism, found later the same day (`OBSERVED` in the code).** Every decision uses an observation that is at least one cooldown old.
- **The client.** In the pinned noema-client (`7c9cae9e`), `runner.turn()` decides on the observation from the previous command's response (`runner.py:200`). The play loop then sleeps for the cooldown between turns (`client.py`, `play`) and does not observe again.
- **The Controller.** It passes `--cooldown` (`players.py:285`), and m02 runs with `cooldown_s` 56, as its own start lines show. Its turns averaged about 65 s.
- **The cause of the refusals (`INFERRED`).** A node's stock or a recipient's presence can change in that gap. That fits both the 70 stock refusals and the 89 SUPPLY refusals, where the recipient had left.
- **An option, not built.** Observe again before a contested verb (HARVEST, SUPPLY), or shorten the cooldown. Either changes resident behaviour and load, so it waits with the options below.

**Fleet-wide, most refusals were on an observation that said yes (`OBSERVED`; read 21:26 to 21:33Z).** The window runs from mark 0 (03:54:51Z) to the read. Every member's rows reach back to mark 0. Outcome rows are written when a session ends, so refusals in a session still open at the read are not counted yet. The table counts the refusals whose pre-action observation showed the action would pass:
- **HARVEST.** "Not enough stock available." on a request no larger than the node's observed `stock_amount`.
- **REPAIR.** "That is not repairable here." on a target observed `repairable: true` and offered as available.
- **SUPPLY.** "They are not here to receive supplies."

| Member | Turns | Refusals | HARVEST | REPAIR | SUPPLY | Other refusals |
|---|---|---|---|---|---|---|
| m01 | 976 | 30 | 0 | 1 | 0 | 27 COMMEMORATE (D-163), 1 budget, 1 transport |
| m02 | 978 | 164 | 71 | 0 | 92 | 1 transport |
| m03 | 2,309 | 19 | 13 | 4 | 0 | 2 transport |
| m04 | 981 | 5 | 0 | 3 | 0 | 2 transport |
| m05 | 974 | 2 | 0 | 0 | 0 | 1 budget, 1 transport |
| m06 | 967 | 74 | 64 | 7 | 0 | 3 transport |
| **All** | **7,185** | **294** | **148** | **15** | **92** | **39** |

- **The share.** 255 of the fleet's 294 refusals, 87%, came on an observation that said the action would pass. That is 3.5% of all turns.
- **What the engine reads.** The observation and the HARVEST check both read the node's stored `stock_amount` (`world-actions.ts:1226` and `:6805` at `acfac76f`), and regeneration only raises it. Likewise, REPAIR's check and the observed `repairable` are the same `isRepairable` (`:1227` and `:6608`). So between the observation and the submit, something else drew the stock down or repaired the target. Who did it is not recorded here.
- **What the option above would remove.** At most these 255 turns, in this window. It would not touch m01's 27, which D-163 handles.

## Options, none taken

Each of these changes resident behaviour, so none is built during the soak or inside a flag window.
1. **The quartermaster posts civic contracts too** (`contract_posted`), under D-155's fleet-wide cap of 3 open contracts. The smallest change, but zero-sum: it shares the cap with the founder and speaker, who now earn their credit there.
2. **It keeps part of each treasury harvest in its own hold**, to stock the storefront. Credit (`trade_completed`) then depends on another Player buying.
3. **It funds a BUY_ORDER at lower energy than price plus 8.** This risks the energy that everything else needs.

The fleet's energy of 0 to 6 limits all three. NEXT.md holds the follow-up.

## The archivist's INSPECT share (`OBSERVED`, one cause `INFERRED`)

NEXT.md left "the archivist inspects on most turns" for its own look. #426's fix (at most one INSPECT per target per world cycle) is deployed since step 2 (D-152).

**m04's turns.** In its newest 8 segments (846 turns, all inside the soak, though not reaching back to mark 0) the archivist chose:

| Verb | Turns |
|---|---:|
| INSPECT | 628 (74%) |
| MOVE | 95 |
| WAIT | 70, of them 50 forced by CW-3's cycle wait |
| REPAIR | 23 (18 accepted) |
| RECHARGE | 20 |
| RECONSTRUCT_SUPERSEDE | 10 (all accepted) |

Its useful outcomes come from the REPAIRs and the reconstructions. That is why the archivist reads `AT_LEAST_ONE` in every window.

**#426 holds.** Since mark 0, read over 16 segments so the read covers the whole soak:
- **No repeats.** m04 sent 729 INSPECTs across 62 world cycles and 25 distinct targets, and none repeated a target within a cycle.
- **Per cycle.** The median was 14 INSPECTs.

**Why the share stays high (`INFERRED` from the engine).** At Noema `acfac76f`, `creditInspect` (`discovery.ts`) only overwrites `inspects[subject]` with `OPERATING` or `DESTROYED`.
- **So most of them add nothing.** Inspecting a target again in a later cycle adds nothing unless its status flipped, that is, it became a ruin or its condition reached 0.
- **Not checked.** Whether the INSPECT command credits anything beyond the discovery state.

**A Controller-side option, not built.** Inspect a target again only when its observed status differs from the one last inspected. That would free most of these turns for WAIT, which refuels the archivist and helps CW-3 commit cycles, or for more REPAIR. It changes resident behaviour, so it waits with the quartermaster options above.
