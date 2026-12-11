# Decision packet: #194 Stage 2 (veto), 2026-12-08

T-11 (#404), R12 of the v1 SPEC (#393). This packet reads the Stage 1 report on real rows ([CONSEQUENCE-STAGE1-2026-12-08.md](CONSEQUENCE-STAGE1-2026-12-08.md)) against the question Stage 2 would answer. It is a document only. **No Stage 2 decision is taken here**, and nothing in it changes the Controller.

- **The decision, and whose it is.** Stage 2 would let the consequence model veto a proposed action before it is submitted, when it predicts a refusal. It is an owner gate (D-080, R12). D-125 also paused it. The decision brief (§3) finds D-125's written condition met in substance, but recommends lifting the pause for #337/D-124 receipts only and keeping Stage 2 under D-080.
- **Evidence labels.** Whole-log counts are `TELEMETRY`. Holdout scores and the confusion table are `INFERRED`. "What a veto would have done" is a counterfactual on held-out turns, not a measured effect: an action that was vetoed might have been replaced by a worse one.
- **How to read the confusion.** At the shadow's existing `REJECT_AT` (0.5), a veto turns each `tp` into a saved turn and each `fp` into a good action blocked. `fn` and `refused_abstained` are refusals the veto would not catch. **Preventable share** is tp ÷ all known refusals in the holdout. **False-veto share** is fp ÷ known accepted turns.
- **Recommendation, in one line:** do not veto yet. Keep Stage 2 gated, and fix the two measurable sources of refusals at their source first (options C and D).

## Correction, 2026-12-09 (D-137)

Two findings in this packet came from a matcher bug, since fixed (D-137 and the note in the [Stage 1 report](CONSEQUENCE-STAGE1-2026-12-08.md)). The model keyed m02's `SUPPLY storage` turns by the energy offer listed before the storage offer, and the storage offer was available in every case. The packet's text below is left as written. Read it with these corrections:

- **"What free labels add."** With the fix, free labels change nothing, not "one verb, one member". The 564 turns that chose an action advertised unavailable are 328 restricted-route `MOVE`s on 2026-12-05 in the retained logs, and `04f29a1` already handles those. m02's SUPPLY turns were never advertised unavailable.
- **Option B (veto SUPPLY on m02 with free labels).** At 25% it would save 6 refusals, block 6 accepted SUPPLY turns and miss 7, not 13, 11 and 0. At 50% it is unchanged: 64 saved, 35 blocked. m02's SUPPLY refusals are a timing race: the recipient left before the supply landed (#355, NEXT.md). A key that cannot see the recipient leaving cannot predict that.
- **Option C (fix at the source).** Done: nothing is left to fix. The real cases are the 12-05 `MOVE`s, already handled by `04f29a1`.
- **The recommendation stands, and more firmly:** do not veto yet.

## Update, 2026-12-11: option D is done (D-139, D-151)

- **The cause.** World-side access restrictions were the trigger. A Controller retry loop amplified them, because the client hid the refusal from D-104. The stop on 12-06 was the world: the restrictions expired at cycle 24656 (`INFERRED`). Evidence: [MOVE-REJECTED-BURST-2026-12-09.md](MOVE-REJECTED-BURST-2026-12-09.md#recheck-2026-12-11-d-151).
- **It can recur, and it did.** Restricted routes came back on 12-08 to 12-10. With the three fixes in place, the fleet refused 1 of 8,929 MOVEs (`TELEMETRY`).
- **So "none since 12-06" below is now one:** m03's, on 12-10. D-104 closed that exit after the refusal.
- **The recommendation stands.** A MOVE veto has nothing left to save. Its cost is the 52 and 132 false vetoes in the table below.

## What a veto would have done

On held-out turns, at `REJECT_AT` 0.5, for six residents. `maint`'s log is 1.5 h old, so it is not computable at 25% (`INFERRED`; tables in the [Stage 1 report](CONSEQUENCE-STAGE1-2026-12-08.md)).

| Holdout | Training | Refusals in holdout | Caught (tp) | Good actions blocked (fp) | Missed (fn + abstained) | Precision | Preventable share | False-veto share |
|---|---|---|---|---|---|---|---|---|
| Newest 25% of sessions | chosen actions only | 24 of 8,083 | 10 | 59 | 14 | 0.145 | 0.417 | 0.73% |
| Newest 25% of sessions | with free labels | 24 of 8,083 | 17 | 64 | 7 | 0.210 | 0.708 | 0.79% |
| Newest 50% (sensitivity) | chosen actions only | 89 of 17,138 | 79 | 171 | 10 | 0.316 | 0.888 | 1.00% |
| Newest 50% (sensitivity) | with free labels | 89 of 17,138 | 79 | 171 | 10 | 0.316 | 0.888 | 1.00% |

In every row a veto blocks more accepted actions than it saves refusals.

**Per verb, newest 25%** (verbs with a refusal or a false veto):

| Verb | Refusals | Chosen only: tp / fp / fn | With free labels: tp / fp / fn |
|---|---|---|---|
| SUPPLY | 13 | 6 / 6 / 7 | 13 / 11 / 0 |
| HARVEST | 6 | 2 / 1 / 4 | 2 / 1 / 4 |
| REPAIR | 3 | 0 / 0 / 3 | 0 / 0 / 3 |
| COMMEMORATE | 2 | 2 / 0 / 0 | 2 / 0 / 0 |
| MOVE | 0 | 0 / 52 / 0 | 0 / 52 / 0 |

- **MOVE** is where a veto does harm: no refusals in either holdout, but 52 false vetoes at 25% (50 of them m06's) and 132 at 50%. These are contexts that refused during the 12-03 to 12-05 burst and were accepted after it.
- **SUPPLY** is where a veto could help. Every SUPPLY refusal in the log is m02's (107, `FORBIDDEN`). With free labels the model catches all 13 at 25%, at the cost of 11 accepted SUPPLY turns. At 50% it catches all 64, at the cost of 35.

## Against #194's own criterion

On 2026-11-28, #194 set the condition for revisiting Stage 2: refusals above about 5% of turns, or a single verb with more than 20 positives the model could predict. On 2026-11-29 it found neither met in a form a veto could use.

- **Refusals above about 5% of turns: not met now.** The whole retained log is at 12.1% (4,451 of 36,872), but that is one burst. All 4,254 `MOVE_REJECTED` refusals came on 12-03 to 12-05, and there has been none since 12-06. Since 12-06 the fleet has refused 124 of 26,051 labelled turns (0.5%); in the newest quarter of sessions, 24 of 8,083 (0.3%).
- **A verb with more than 20 predictable positives: met once, narrowly.** In the newest 25%, no verb has more than 13 refusals. In the 50% sensitivity window, SUPPLY has 64, all caught, with 35 false vetoes (precision 0.646), all on one member (m02).
- **The burst itself shows the risk.** During 12-03 to 12-05, MOVE would have met the count criterion many times over. But a model trained on that burst went on to predict MOVE refusals after the burst ended: 132 false vetoes and no true ones in the 50% window. A learned veto learns the world as it was. When the world changes, its errors land on good actions.

## What free labels add

- **One verb, one member.** R12's free labels add 651,850 training labels but change one verb on one member: SUPPLY on m02.
- **Why only that one.** Every model key includes whether the affordance was advertised available. A pre-flight block therefore informs only actions the Controller chose while the engine already marked them unavailable.
- **How rare those are.** That happened 564 times in the whole log (m05 212, m02 176, m04 171), and 498 of them were refused.
- **The rest are out of reach.** The other 3,953 refusals (89%) came on actions the engine advertised as **available**, and free labels cannot inform those at all.

## Options

None of these is taken here.

- **A. Keep Stage 2 gated, and re-measure (recommended: "do not veto yet").**
  - Re-run this report, which is now a single command per member, after CW-3's "after" window. The cycle-wait rule changes when the residents WAIT, and so how fast the world clock moves. Re-run it again if a refusal burst recurs.
  - Cost: none. What it leaves: about 0.3% of turns refused, as now.
- **B. A narrow Stage 2: veto SUPPLY on m02 only, at `REJECT_AT` 0.5, with free labels.**
  - On held-out turns it would have saved 13 refusals and blocked 11 accepted SUPPLY turns (newest 25%), or saved 64 and blocked 35 (newest 50%).
  - A blocked SUPPLY is a delivery that would have been accepted, so at a precision near 0.5 the trade is roughly one refused turn for one lost delivery. Nothing here measures which costs more.
  - It needs the owner's yes (D-080), a default-off flag, a single-resident canary, and a rollback (flag off).
  - Not recommended while option C is open.
- **C. Fix at the source: actions submitted while advertised unavailable (no Stage 2).**
  - 498 refusals came from 564 turns that chose an action the observation already marked unavailable: m05 211 of 212, m04 171 of 171, m02 111 of 176.
  - Find which Controller path submits them, and fix it there with a fixture. That is how #194's earlier refusal clusters were removed (D-085, D-091, D-092, D-104).
  - Caveat: 66 of the 564 were not refused. They were accepted or unlabelled, and the report does not split the two. So a blanket "never submit an advertised-unavailable action" rule could block some good turns. Diagnose first.
  - This is not a learned veto, so D-080 does not gate it. It is a Controller change, so it follows the normal spec, ticket and deploy rules.
- **D. Diagnose the 12-03 to 12-05 `MOVE_REJECTED` burst, read-only.**
  - It is 96% of all refusals in the retained log (4,254). It stopped for m01, m04, m05 and m06 on the same day, which points to one shared cause (`INFERRED`).
  - Reading the refusal reasons, read-only and as aggregates, would say whether it was world-side (for example, access restrictions) or a Controller loop. If it can recur, it is the largest single source of wasted turns. A learned veto would catch it only after it started, and would keep blocking good MOVEs after it ended.

## What would change this

#194's own criterion stays the trigger to revisit. This report's CLI now measures both parts directly, from the transition logs, without the live shadow:
- refusal share, by holdout and by day;
- per-verb tp, fp and fn at `REJECT_AT`.

In this packet's reading (`INFERRED`), a Stage 2 proposal would at least need a verb whose refusals persist in the newest sessions, with precision well above 0.5 on held-out turns, and no burst in its training window. Setting that bar is the owner's call. This packet does not set a threshold.
