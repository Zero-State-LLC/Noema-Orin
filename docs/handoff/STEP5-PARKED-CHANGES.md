# Step 5: the three parked changes, side by side (D-178)

- **Status:** `DRAFT`, prepared 2026-12-18 before the windows. The "At step 5" cells are filled from the last window's receipt. Until then nothing here is a recommendation.
- **What step 5 asks.** After the last window, the owner picks which of these to build, if any. NEXT.md asks about closing #393, #402 and #405 at the same time.
- **Rule.** None is built before the owner picks (D-178). Each changes resident behaviour, so a built one gets its own window.

## The three changes

| | 1. The quartermaster's credit | 2. Observe again before contested verbs | 3. The archivist's re-inspect rule |
|---|---|---|---|
| **Roles** | m02 quartermaster | m02 quartermaster, m06 surveyor | m04 archivist |
| **The problem** | m02 was `ZERO` useful outcomes in 7 of 7 `EXACT` soak windows. Its verbs (WAIT, SUPPLY, HARVEST, MOVE, RECHARGE) earn no useful kind, with an empty hold and energy 0 to 6 ([role looks](../evidence/SOAK-355-ROLE-LOOKS-2026-12-11.md)) | The world refused m02 17.5 % and the surveyor 7.0 % of the time in flag 1's replay, against under 1 % for the rest. They were lost races: 636 of 744 refused harvests and repairs showed the change in the next observation ([D-176](../evidence/REFUSALS-QM-SURVEYOR-2026-12-18.md)) | m04 inspects on about 74 % of turns, re-inspecting each of 25 targets every cycle (729 INSPECTs over 62 cycles). The engine's `creditInspect` only overwrites OPERATING or DESTROYED, so a re-inspect adds nothing unless the status flipped (`INFERRED`, NEXT.md item 10) |
| **The change** | One of three options (below) | Observe again before HARVEST, REPAIR and SUPPLY | Inspect a target again only when its observed status changed |
| **What it would gain** | Useful outcomes for the one `ZERO` role | Fewer lost turns. A refusal costs one turn and no energy or stock, and both roles spend over half their turns on WAIT | Freed archivist turns, for whatever else its playbook offers |
| **What it costs** | Depends on the option (below) | One more observe per contested action: load on the Worker and the fleet's clock. For the surveyor, whose harvests are the model's, it also changes what the model sees | Small. It could miss a flip between cycles if statuses change without being observed |
| **Evidence so far** | The isolation test, offline half: given one affordable offer, the ordinary policy takes it, and it counts once under D-179 ([note](../evidence/QUARTERMASTER-ISOLATION-355-2026-12-18.md)). Not done: the joined SDK and Worker run, which needs #4 | `TELEMETRY` counts on the Orin, flag 1's replay | `TELEMETRY` counts, soak window |
| **At step 5** | m02's useful outcomes per window under D-179 | Refusal shares by role and verb, from each window's replay | m04's INSPECT share and repeats per cycle |

### The quartermaster's three options (from the role looks)

1. **Post civic contracts too** (`contract_posted`), under D-155's fleet-wide cap of 3 open contracts. The smallest change, but zero-sum: it shares the cap with the founder and the speaker, who earn their credit there.
2. **Keep part of each treasury harvest in its own hold** to stock the storefront. Credit (`trade_completed`) then comes when another Player buys. D-179 counts such a sale on any of m02's trade turns, and reads lots as the engine sends them, so this option can now be measured.
3. **Fund a BUY_ORDER at lower energy than price plus 8.** This risks the energy that everything else needs.

The fleet's energy of 0 to 6 limits all three.

## What to collect, and when

- **At check-in A, after the deploy's watch.** Run `soak_outcomes mark` ([CW3-AND-DEPLOY-WINDOWS.md](CW3-AND-DEPLOY-WINDOWS.md), step 3) so that per-role useful outcomes can be counted under D-179 from the deploy on. It writes a mark file on the Orin and changes nothing else. Keep the marks chained, as in the soak.
- **With each window's receipt:**
  - the `soak_outcomes report` since the last mark, read every 3 h at most so each count stays `EXACT`;
  - the refusal counts by role, verb and message, within the window;
  - m04's INSPECT count, distinct targets per cycle and repeats, within the window.
- **Keep each window separate.** D-176's [count.py](../evidence/refusals-2026-12-18/count.py) includes every retained turn. Leave the refusal and INSPECT cells empty until a reader can establish the window and its coverage.
  - Use the UTC start and end in the receipt. Include decisions with `start <= ts < end` so a turn on a shared boundary counts once. Record both bounds and the active flags.
  - In [transitions.py](../../src/noema_orin/transitions.py), the decision row carries `ts`. The separate outcome row has no timestamp. Join outcomes to the selected decisions by member, session and turn. The current `iter_session_turns` drops the decision time and refusal message.
  - Use the same selected decisions for each numerator and denominator. Count missing or conflicting outcomes as unknown. If rotation or a gap prevents a complete comparison, leave that figure unavailable. Publish only aggregates and sanitized message templates.
- **Labels.** Each figure keeps the label its report gives. Counts from different windows are not added together unless each window's flags are named beside them.

## Not measured, and why

- **The quartermaster with real supplier settlement.** It needs #4's isolated attach, which is the owner's.
- **Who took the stock or did the repair** in a lost race. The logs hold each resident's own actions only.
- **How old an observation was when its action landed.** The rows carry the decision's time, not the observation's.

## Closed-window reader

[flag_window_counts.py](../../scripts/flag_window_counts.py) is a read-only analysis adapter. It is separate from the scheduled receipt, the useful-outcome mark chain and the three parked policy changes. Its qualification used temporary synthetic stores only. It never reads the maintenance patrol. To reproduce locally from the repo root, run

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p test_flag_window_counts.py
```

For an authorized closed window, keep all inputs and execution on the device that owns the logs. Use the same resource limits as the T-6 replay and keep the service measurement separate. Supply the receipt's whole UTC epoch seconds and the full list of active flags. The example assumes scheduler and reflection remained on throughout the interval. If an activation or rollback changes that list, split at the observed boundary or leave the comparison empty.

```sh
PYTHONPATH=src python3 scripts/flag_window_counts.py --root "$FLEET_ROOT" \
  --start "$START_EPOCH" --end "$END_EPOCH" --active scheduler reflection
```

- The start is inclusive and the end exclusive. A session may span either boundary. World, player and any present identity fields must stay consistent among selected decisions for each member. Ordinary client rows without genesis are marked `world_and_player_only`. The ordinary world field can be a display name. Do not infer an authenticated identity or join these to other windows. The presence of identity fields alone cannot establish authentication.
- A decision before the start and another at or after the end must bracket the interval. The reader checks session turn continuity, segment numbering and stable file metadata. It fails closed on malformed input, missing brackets, observed gaps or rotation. It caps each member at 100,000 rows, 2 MiB per row and 768 MiB of streamed input. It cannot detect an entirely unlogged session or prove uninterrupted uptime. Use the receipt to establish coverage independently before comparing roles. Keep unavailable figures empty.
- Each decision counts once. Equal outcome copies coalesce. A missing or conflicting label counts as unknown and withholds the affected refusal rate. The denominator is all selected decisions in the group, including world or transport failures. Only recognized action refusals enter the numerator. SDK policy denials and invalid proposals appear separately. Unclassified failures are unknown. An outcome without a decision after the left bracket invalidates the comparison. INSPECT counts are attempts. Distinct targets and repeats use each cycle separately across restarts. Missing target or cycle suppresses that breakdown.
- Output is aggregate telemetry. Only fixed labels for the four D-176 messages, known codes and known verbs can appear. Other values map to fixed buckets. No raw message, target, observation, member identifier or session leaves the reader. The report cannot establish stock ownership, causal credit, observation age or an actual settled world effect.
