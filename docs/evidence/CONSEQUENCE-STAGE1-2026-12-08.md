# Report: #194 Stage 1 consequence evaluation on real rows, 2026-12-08

T-11 (#404), R12 of the v1 SPEC (#393). This is the D-121 report (matched Brier scores per action), run on the fleet's own transition logs, with R12's free labels and a confusion table at the shadow's existing threshold. The Stage 2 decision packet that reads these numbers is [CONSEQUENCE-STAGE2-PACKET-2026-12-08.md](CONSEQUENCE-STAGE2-PACKET-2026-12-08.md). No Stage 2 decision is taken here.

- **Evidence labels.** Run facts (time, memory, hashes, exit codes) are `OBSERVED`. Whole-log counts of outcomes and refusal codes are `TELEMETRY`: Controller-local receipts, not canonical world evidence. Holdout scores, free labels and the confusion table are `INFERRED`: a model's predictions on held-out turns.
- **Authorization.** The decision brief ([§5](../handoff/DECISION-BRIEF-2026-12-08.md)) marks the Stage 1 report and the packet as not gated. Read-only on the Orin. No restart, env edit, deploy or install.
- **Captured.** 2026-12-08, 21:45 to 22:02Z (the report 21:45 to 21:59Z, the per-day pass 22:01 to 22:02Z), over `ssh -4 -o BatchMode=yes orin` with stdin from `/dev/null`. This was inside CW-3's 24 h "before" window. The runs read files only, and changed nothing the window measures.
- **What is committed.** Aggregates only: counts, rates and Brier scores per member and per verb. No observation text, no action arguments, no room, entity or Player identifiers, and no other Player's content. Members are named by their unit slot (m01 to m06, maint).

## Correction, 2026-12-09 (D-137)

The numbers below are left as they were captured on 2026-12-08. Two of their findings came from a matcher bug, since fixed (D-137):

- **The bug.** The engine lists two `SUPPLY` offers for each Player here: energy first, then storage, with the same target. The model's matcher took the first offer whose target matched, and the Stage 1 reader cut each logged command to its action and target. So m02's `SUPPLY storage` turns were scored against the energy offer, which was `available: false` ("Not enough energy in the treasury."). In every one of those 172 turns, the storage offer was available.
- **"Chosen action advertised unavailable" (the whole-log table).** With the fix, the retained logs on 2026-12-09 hold 328 such turns, all restricted-route `MOVE`s on 2026-12-05: m05 212, m04 107, m02 4, m06 3, m01 2. 327 of them were refused (`TELEMETRY`). `04f29a1` (2026-12-05) already stops a Controller from choosing an explicitly unavailable `MOVE`, and none has occurred since. The table's m02 row (176) was mostly the bug: m02 has 4.
- **What free labels change.** The report says they change one verb, SUPPLY on m02 (tp, fp, fn 6, 6, 7 to 13, 11, 0 at 25%). Rerun on m02 with the fix on 2026-12-09, they change no confusion count at either holdout (`INFERRED`). SUPPLY stays at 6, 6, 7 at 25% and 64, 35, 0 at 50%, the chosen-only numbers, which the fix does not change. Every other member and verb was already unchanged in this report, so free labels change nothing fleet-wide.

## Method

- **Code.** `src/noema_orin/consequence_eval.py` and `scripts/consequence-stage1-report.py` from #438 (`9f4511b`). The model is the shadow's own count table (`consequence.py`, unchanged); the reader is the new `load_observed`.
- **How it ran.** One member at a time, as `nice -n 19 ionice -c 3 timeout 2400 python -I -`. The branch's two files were sent over ssh and loaded in memory. Nothing was written or installed on the Orin. The output went to stdout and was saved on the Mac. The installed `consequence.py` and `transitions.py` are hash-identical to `main` (SHA-256 prefixes below).
- **Rows.** Every retained segment of `mind/transitions.jsonl` (the residents' 32 rotated `.gz` segments plus the live file; `maint`, whose log began at 20:32Z, has only the live file), as on disk at the start of each run. A turn's label is the outcome row with the same session and turn: `ok: true` accepted, `ok: false` refused, and a world-level failure neither scored nor learned. No receipt, or two, leaves the outcome unknown.
- **Scope basis: `observed_world_and_self`.** Production rows carry no scope metadata, so the strict D-121 reader (`load_local`) abstains on every one of them (`incompatible_or_missing_metadata`). `load_observed` scopes rows by the `world` and `self` each observation reports, with the other four scope parts set to the literal `UNOBSERVED`. It never takes scope from a path or configuration. Limits: a world reset that keeps the same world id is not detected, and one `mind/` directory is assumed to be one Controller.
- **Holdout.** Chronological, whole sessions: the newest 25% of each member's sessions are held out (D-121's canonical split), and the rest train. A second run holds out the newest 50%, as a sensitivity check. `min_support` 5, `REJECT_AT` 0.5, the defaults.
- **Two variants.**
  - `chosen_only`: the model learns only from the turns the Controller took.
  - `with_free_labels` (R12): it also learns from every affordance an observation advertised as `available: false`. Each one becomes an `INFERRED` refusal: `BUDGET_EXCEEDED` when the model's key reads its requirements as unmet, else `INVALID_PROPOSAL`. Free labels go into training only. They are never scored, and the baseline stays the real-label prevalence.
- **Scores.**
  - **Brier** on the matched subset: turns that have a known outcome and a model prediction. The **baseline** is the training prevalence of refusal, scored on the same turns.
  - **Confusion** at `REJECT_AT`, on known outcomes: `tp` a predicted refusal that was refused, `fp` a predicted refusal that was accepted (a veto would have blocked a good action), `fn` a refusal the model scored below the threshold, `tn` the rest. `refused_abstained` counts refusals the model had no prediction for.
  - **Preventable share** = tp ÷ all known refusals in the holdout, abstentions included. **False-veto share** = fp ÷ known accepted turns. These describe a veto that does not exist. No new threshold.
- **Per-day counts.** A second read-only pass dated each labelled turn by its own `ts` and classified its outcome with the installed `transitions.about_action`, as the report does. It is a short throwaway script, not committed; it wrote nothing on the Orin and printed counts only.
- **Fleet totals.** `--combine` sums the members' counts and weights their Brier scores by `scored`. Each member's model is trained on its own rows only.

## Results

### Runs (`OBSERVED`)

| Member | Seconds | Peak RSS (MiB) | Turns loaded | Exit |
|---|---|---|---|---|
| m01 | 150.5 | 54 | 5,800 | 0 |
| m02 | 251.5 | 66 | 5,519 | 0 |
| m03 | 68.5 | 56 | 8,196 | 0 |
| m04 | 106.6 | 73 | 4,184 | 0 |
| m05 | 124.7 | 65 | 7,374 | 0 |
| m06 | 92.2 | 48 | 5,947 | 0 |
| maint | 0.4 | 27 | 71 | 2 |

Every member reported the same hashes (SHA-256, first 16 hex): `consequence_eval.py` `94d0900f36a510af` and `consequence-stage1-report.py` `059508fdbedf17eb`, both equal to `main` at `9f4511b`; installed `consequence.py` `1f428a3a2abf788a` and `transitions.py` `9af3ffc4ff8ed7c4`, both equal to `main`. Exit 2 means the canonical holdout is `NOT_COMPUTABLE` (Limits); the JSON is complete.

### Retained rows, whole log (`TELEMETRY`)

| Member | Window (UTC) | Sessions | Turns | Accepted | Refused | World failure | Unknown | Refused share of labelled |
|---|---|---|---|---|---|---|---|---|
| m01 | 12-04 07:58Z to 12-08 21:46Z | 220 | 5,800 | 4,921 | 840 | 13 | 26 | 14.6% |
| m02 | 12-04 13:27Z to 12-08 21:49Z | 213 | 5,519 | 5,343 | 136 | 12 | 28 | 2.5% |
| m03 | 12-05 22:38Z to 12-08 21:54Z | 144 | 8,196 | 8,177 | 7 | 8 | 4 | 0.1% |
| m04 | 12-05 13:32Z to 12-08 21:45Z | 161 | 4,184 | 3,881 | 271 | 11 | 21 | 6.5% |
| m05 | 12-03 01:05Z to 12-08 21:55Z | 282 | 7,374 | 5,039 | 2,274 | 25 | 36 | 31.1% |
| m06 | 12-04 04:24Z to 12-08 21:56Z | 227 | 5,947 | 5,010 | 923 | 11 | 3 | 15.6% |
| maint | 12-08 20:32Z to 12-08 21:58Z | 3 | 71 | 50 | 0 | 0 | 21 | 0.0% |
| **Fleet** | | 1,250 | 37,091 | 32,421 | 4,451 | 80 | 139 | 12.1% |

### Refusals over time: oldest and newest sessions (`TELEMETRY`)

Refused ÷ labelled (accepted + refused). The newest-half and newest-quarter columns are the holdouts' known outcomes; the oldest half is the whole log less the newest half.

| Member | Whole log | Oldest 50% of sessions | Newest 50% | Newest 25% |
|---|---|---|---|---|
| m01 | 840 / 5,761 (14.6%) | 830 / 3,011 (27.6%) | 10 / 2,750 (0.4%) | 2 / 1,259 (0.2%) |
| m02 | 136 / 5,479 (2.5%) | 63 / 2,950 (2.1%) | 73 / 2,529 (2.9%) | 17 / 1,243 (1.4%) |
| m03 | 7 / 8,184 (0.1%) | 5 / 4,750 (0.1%) | 2 / 3,434 (0.1%) | 2 / 1,751 (0.1%) |
| m04 | 271 / 4,152 (6.5%) | 271 / 2,225 (12.2%) | 0 / 1,927 (0.0%) | 0 / 928 (0.0%) |
| m05 | 2,274 / 7,313 (31.1%) | 2,274 / 3,725 (61.0%) | 0 / 3,588 (0.0%) | 0 / 1,577 (0.0%) |
| m06 | 923 / 5,933 (15.6%) | 919 / 3,047 (30.2%) | 4 / 2,886 (0.1%) | 3 / 1,325 (0.2%) |
| maint | 0 / 50 (0.0%) | 0 / 26 (0.0%) | 0 / 24 (0.0%) | 0 / 0 (n/c) |
| **Fleet** | 4,451 / 36,872 (12.1%) | 4,362 / 19,734 (22.1%) | 89 / 17,138 (0.5%) | 24 / 8,083 (0.3%) |

### Refusals by UTC day, residents (`TELEMETRY`)

Refused ÷ labelled turns, dated by the turn's own `ts`. Counted by a second read-only pass (`OBSERVED`: 8 to 9 s and 28 to 29 MiB per member), which classifies outcomes as the report does. Its refusal totals per member equal the whole-log table's. Its labelled counts run slightly higher (m01: 5,785 against 5,761), because the logs grew between the two passes.

| Day (2026) | m01 | m02 | m03 | m04 | m05 | m06 | Fleet | Of which `MOVE_REJECTED` |
|---|---|---|---|---|---|---|---|---|
| 12-03 |  |  |  |  | 667 / 1,254 |  | 667 / 1,254 (53.2%) | 667 |
| 12-04 | 563 / 844 | 0 / 570 |  |  | 822 / 1,233 | 686 / 1,029 | 2,071 / 3,676 (56.3%) | 2,071 |
| 12-05 | 267 / 1,297 | 32 / 1,310 | 1 / 179 | 271 / 558 | 785 / 1,267 | 233 / 1,301 | 1,589 / 5,912 (26.9%) | 1,516 |
| 12-06 | 0 / 1,371 | 31 / 1,361 | 0 / 3,256 | 0 / 1,352 | 0 / 1,361 | 0 / 1,343 | 31 / 10,044 (0.3%) | 0 |
| 12-07 | 8 / 1,217 | 56 / 1,208 | 4 / 2,603 | 0 / 1,209 | 0 / 1,187 | 1 / 1,197 | 69 / 8,621 (0.8%) | 0 |
| 12-08 | 2 / 1,056 | 17 / 1,053 | 2 / 2,146 | 0 / 1,057 | 0 / 1,011 | 3 / 1,063 | 24 / 7,386 (0.3%) | 0 |

Per-member totals: m01 840, m02 136, m03 7, m04 271, m05 2,274, m06 923.

### Refusals by verb and code, whole log

| Verb | Code | m01 | m02 | m03 | m04 | m05 | m06 | maint | Fleet |
|---|---|---|---|---|---|---|---|---|---|
| MOVE | MOVE_REJECTED | 789 | 4 |  | 271 | 2,274 | 916 |  | 4,254 |
| SUPPLY | FORBIDDEN |  | 107 |  |  |  |  |  | 107 |
| COMMEMORATE | FORBIDDEN | 47 |  |  |  |  |  |  | 47 |
| HARVEST | FORBIDDEN |  | 25 | 4 |  |  | 3 |  | 32 |
| REPAIR | FORBIDDEN | 4 |  | 3 |  |  | 3 |  | 10 |
| OTHER | NOT_FOUND |  |  |  |  |  | 1 |  | 1 |

### Chosen action advertised unavailable, whole log

| Member | Turns choosing an advertised-unavailable action | Refused among them | All refusals | Pre-flight blocks in observations (BUDGET_EXCEEDED / INVALID_PROPOSAL) |
|---|---|---|---|---|
| m01 | 2 | 2 | 840 | 111,139 / 14,023 |
| m02 | 176 | 111 | 136 | 153,217 / 88,913 |
| m03 | 0 | 0 | 7 | 86,536 / 13,727 |
| m04 | 171 | 171 | 271 | 55,475 / 10,151 |
| m05 | 212 | 211 | 2,274 | 130,109 / 25,975 |
| m06 | 3 | 3 | 923 | 77,407 / 19,262 |
| maint | 0 | 0 | 0 | 0 / 355 |

### Fleet holdout, last 25% of each member's sessions (`INFERRED`)

| Variant | Members scored | Evaluation turns | Known outcomes | Scored | Brier | Baseline Brier | tp | fp | fn | tn | Refusals known | Refusals abstained | Precision | Recall | Preventable share | False-veto share |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| chosen_only | 6 | 8,244 | 8,083 | 8,080 | 0.0082 | 0.0461 | 10 | 59 | 14 | 7,997 | 24 | 0 | 0.145 | 0.417 | 0.417 | 0.0073 |
| with_free_labels | 6 | 8,244 | 8,083 | 8,080 | 0.0087 | 0.0461 | 17 | 64 | 7 | 7,992 | 24 | 0 | 0.210 | 0.708 | 0.708 | 0.0079 |

Not computable: maint (no_scoreable_predictions).

### Sensitivity: last 50% of sessions (`INFERRED`)

| Variant | Members scored | Evaluation turns | Known outcomes | Scored | Brier | Baseline Brier | tp | fp | fn | tn | Refusals known | Refusals abstained | Precision | Recall | Preventable share | False-veto share |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| chosen_only | 7 | 17,333 | 17,138 | 16,228 | 0.0125 | 0.1179 | 79 | 171 | 10 | 15,968 | 89 | 0 | 0.316 | 0.888 | 0.888 | 0.0100 |
| with_free_labels | 7 | 17,333 | 17,138 | 16,228 | 0.0132 | 0.1179 | 79 | 171 | 10 | 15,968 | 89 | 0 | 0.316 | 0.888 | 0.888 | 0.0100 |

### Per member, 25% holdout

| Member | Status | Train / eval sessions | Eval turns | Scored | Brier | Baseline | tp / fp / fn | Refusals known | Free labels in training |
|---|---|---|---|---|---|---|---|---|---|
| m01 | SCORED | 165 / 55 | 1,289 | 1,259 | 0.0001 | 0.0356 | 2 / 0 / 0 | 2 | 109,916 |
| m02 | SCORED | 159 / 54 | 1,276 | 1,243 | 0.0072 | 0.0137 | 8 / 7 / 9 | 17 | 208,602 |
| m03 | SCORED | 108 / 36 | 1,762 | 1,750 | 0.0010 | 0.0011 | 0 / 0 / 2 | 2 | 79,635 |
| m04 | SCORED | 120 / 41 | 958 | 927 | 0.0002 | 0.0071 | 0 / 0 / 0 | 0 | 43,574 |
| m05 | SCORED | 211 / 71 | 1,626 | 1,577 | 0.0016 | 0.1572 | 0 / 2 / 0 | 0 | 137,024 |
| m06 | SCORED | 170 / 57 | 1,333 | 1,324 | 0.0398 | 0.0412 | 0 / 50 / 3 | 3 | 73,099 |
| maint | NOT_COMPUTABLE | 2 / 1 | 21 | 0 | n/c | n/c | 0 / 0 / 0 | 0 | 250 |

### Per verb, fleet, 25% holdout, chosen actions only

| Verb | Turns | Known | Scored | Refusals known | tp | fp | fn | Brier | Baseline | Precision | Recall | Preventable share |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| WAIT | 3,072 | 3,013 | 3,013 | 0 | 0 | 0 | 0 | 0.0005 | 0.0348 | n/c | n/c | n/c |
| MOVE | 3,062 | 2,998 | 2,998 | 0 | 0 | 52 | 0 | 0.0171 | 0.0651 | 0.000 | n/c | n/c |
| INSPECT | 1,869 | 1,833 | 1,833 | 0 | 0 | 0 | 0 | 0.0000 | 0.0236 | n/c | n/c | n/c |
| LOOK | 150 | 148 | 148 | 0 | 0 | 0 | 0 | 0.0000 | 0.0399 | n/c | n/c | n/c |
| HARVEST | 26 | 26 | 26 | 6 | 2 | 1 | 4 | 0.1668 | 0.2070 | 0.667 | 0.333 | 0.333 |
| SUPPLY | 24 | 24 | 24 | 13 | 6 | 6 | 7 | 0.2695 | 0.5120 | 0.500 | 0.462 | 0.462 |
| ORG_OFFICE_ACT | 11 | 11 | 11 | 0 | 0 | 0 | 0 | 0.0009 | 0.1572 | n/c | n/c | n/c |
| REMEDIATE | 10 | 10 | 10 | 0 | 0 | 0 | 0 | 0.0009 | 0.0000 | n/c | n/c | n/c |
| REPAIR | 7 | 7 | 6 | 3 | 0 | 0 | 3 | 0.3816 | 0.4529 | n/c | 0.000 | 0.000 |
| RECHARGE | 6 | 6 | 4 | 0 | 0 | 0 | 0 | 0.0134 | 0.0415 | n/c | n/c | n/c |
| OTHER | 5 | 5 | 5 | 0 | 0 | 0 | 0 | 0.0204 | 0.0071 | n/c | n/c | n/c |
| COMMEMORATE | 2 | 2 | 2 | 2 | 2 | 0 | 0 | 0.0100 | 0.6624 | 1.000 | 1.000 | 1.000 |

### Per verb, fleet, 25% holdout, with free labels in training

| Verb | Turns | Known | Scored | Refusals known | tp | fp | fn | Brier | Baseline | Precision | Recall | Preventable share |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| WAIT | 3,072 | 3,013 | 3,013 | 0 | 0 | 0 | 0 | 0.0005 | 0.0348 | n/c | n/c | n/c |
| MOVE | 3,062 | 2,998 | 2,998 | 0 | 0 | 52 | 0 | 0.0171 | 0.0651 | 0.000 | n/c | n/c |
| INSPECT | 1,869 | 1,833 | 1,833 | 0 | 0 | 0 | 0 | 0.0000 | 0.0236 | n/c | n/c | n/c |
| LOOK | 150 | 148 | 148 | 0 | 0 | 0 | 0 | 0.0000 | 0.0399 | n/c | n/c | n/c |
| HARVEST | 26 | 26 | 26 | 6 | 2 | 1 | 4 | 0.1668 | 0.2070 | 0.667 | 0.333 | 0.333 |
| SUPPLY | 24 | 24 | 24 | 13 | 13 | 11 | 0 | 0.4530 | 0.5120 | 0.542 | 1.000 | 1.000 |
| ORG_OFFICE_ACT | 11 | 11 | 11 | 0 | 0 | 0 | 0 | 0.0009 | 0.1572 | n/c | n/c | n/c |
| REMEDIATE | 10 | 10 | 10 | 0 | 0 | 0 | 0 | 0.0009 | 0.0000 | n/c | n/c | n/c |
| REPAIR | 7 | 7 | 6 | 3 | 0 | 0 | 3 | 0.3816 | 0.4529 | n/c | 0.000 | 0.000 |
| RECHARGE | 6 | 6 | 4 | 0 | 0 | 0 | 0 | 0.0134 | 0.0415 | n/c | n/c | n/c |
| OTHER | 5 | 5 | 5 | 0 | 0 | 0 | 0 | 0.0204 | 0.0071 | n/c | n/c | n/c |
| COMMEMORATE | 2 | 2 | 2 | 2 | 2 | 0 | 0 | 0.0100 | 0.6624 | 1.000 | 1.000 | 1.000 |

### Per verb, fleet, 50% holdout, chosen actions only

| Verb | Turns | Known | Scored | Refusals known | tp | fp | fn | Brier | Baseline | Precision | Recall | Preventable share |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| MOVE | 6,303 | 6,233 | 5,362 | 0 | 0 | 132 | 0 | 0.0227 | 0.1885 | 0.000 | n/c | n/c |
| WAIT | 6,097 | 6,014 | 6,014 | 0 | 0 | 0 | 0 | 0.0029 | 0.0886 | n/c | n/c | n/c |
| INSPECT | 4,236 | 4,197 | 4,169 | 0 | 0 | 0 | 0 | 0.0068 | 0.0551 | n/c | n/c | n/c |
| LOOK | 441 | 439 | 439 | 0 | 0 | 0 | 0 | 0.0002 | 0.0931 | n/c | n/c | n/c |
| SUPPLY | 100 | 99 | 99 | 64 | 64 | 35 | 0 | 0.2278 | 0.6193 | 0.646 | 1.000 | 1.000 |
| HARVEST | 55 | 55 | 55 | 11 | 5 | 4 | 6 | 0.1604 | 0.2044 | 0.556 | 0.455 | 0.455 |
| ORG_OFFICE_ACT | 43 | 43 | 43 | 0 | 0 | 0 | 0 | 0.0072 | 0.3727 | n/c | n/c | n/c |
| RECHARGE | 15 | 15 | 5 | 0 | 0 | 0 | 0 | 0.0081 | 0.3011 | n/c | n/c | n/c |
| REPAIR | 13 | 13 | 12 | 4 | 0 | 0 | 4 | 0.2283 | 0.3007 | n/c | 0.000 | 0.000 |
| COMMEMORATE | 10 | 10 | 10 | 10 | 10 | 0 | 0 | 0.0025 | 0.5247 | 1.000 | 1.000 | 1.000 |
| OTHER | 10 | 10 | 10 | 0 | 0 | 0 | 0 | 0.0014 | 0.0148 | n/c | n/c | n/c |
| REMEDIATE | 10 | 10 | 10 | 0 | 0 | 0 | 0 | 0.0009 | 0.0000 | n/c | n/c | n/c |

## Reading

1. **Refusals were a burst in older sessions, and are now rare** (`TELEMETRY`).
   - Over the whole retained log, 4,451 of 36,872 labelled turns were refused (12.1%). 4,254 of them (96%) were `MOVE_REJECTED`.
   - 4,362 of the 4,451 fall in the oldest half of each member's sessions. In the newest half, 89 of 17,138 were refused (0.5%); in the newest quarter, 24 of 8,083 (0.3%).
   - m05 had the largest burst: 2,274 refusals, every one in its oldest half (61.0% of its labelled turns there), none in its newest half. m01, m04 and m06 show the same shape. m02 and m03 have no burst.
   - By UTC day: all 4,254 `MOVE_REJECTED` refusals came on 12-03 to 12-05, and there has been none since 12-06. Since 12-06 the fleet has refused 124 of 26,051 labelled turns (0.5%). The burst stopped on the same day for m01, m04, m05 and m06, which points to one shared cause rather than four Controllers changing separately (`INFERRED`). `SPECULATIVE`: NEXT.md records access restrictions from model-selected contests that expired at cycle 24656; whether that is this burst was not checked.
   - This report does not say why. Neither the refusal reasons nor the rooms were read, by design.
2. **The model beats the baseline, mostly because the world changed** (`INFERRED`).
   - Fleet Brier on the 25% holdout is 0.0082, against 0.0461 for the training-prevalence baseline. On the 50% holdout it is 0.0125 against 0.1179.
   - The baseline predicts the training prevalence for every turn, and the old burst inflates that prevalence. MOVE's baseline is 0.0651 at 25% and 0.1885 at 50%, while MOVE had no refusals in either holdout. The model's keys (room, energy, advertised flag and more) separate the contexts that stopped refusing, so much of the gap measures change over time, not skill at foreseeing refusals.
   - Where no burst happened, the gap is small: m03 0.0010 against 0.0011, m02 0.0072 against 0.0137.
   - m06 shows the other side. It had a burst too, but its model kept predicting refusals for MOVE contexts that were accepted later: 0.0398 against 0.0412, with 50 false vetoes and no true ones.
3. **At the shadow's `REJECT_AT` (0.5), a veto would block more good actions than it saves** (`INFERRED`).
   - 25% holdout: tp 10, fp 59, fn 14. Precision 0.145, preventable share 0.417, false-veto share 0.73% of accepted turns.
   - 50 of the 59 false vetoes are m06's, and 52 of the 59 are MOVE. MOVE had no refusals in the holdout.
   - The 50% sensitivity holdout agrees: tp 79, fp 171, fn 10. 132 of the 171 false vetoes are MOVE, again with no MOVE refusals. The MOVE false vetoes are contexts that refused during the old burst and were accepted later.
4. **Free labels help one verb on one member** (`INFERRED`).
   - Training on 651,850 free labels (505,700 `BUDGET_EXCEEDED`, 146,150 `INVALID_PROPOSAL`) moves the fleet's 25% confusion from tp 10, fp 59, fn 14 to tp 17, fp 64, fn 7. Brier gets slightly worse, 0.0082 to 0.0087.
   - The whole change is SUPPLY, all of it m02's: tp, fp, fn go from 6, 6, 7 to 13, 11, 0. Every other verb is unchanged. On the 50% holdout, free labels change no confusion count.
   - This is expected. Every model key includes the advertised flag, so a free label can only inform an action chosen while its affordance was advertised unavailable. Over the whole log that happened 564 times fleet-wide (m02 176, m05 212, m04 171), and 498 of those turns were refused.
5. **Per verb, few refusals are left to predict** (`INFERRED`). In the 25% holdout, only SUPPLY (13), HARVEST (6), REPAIR (3) and COMMEMORATE (2) had any refusals. In the 50% holdout: SUPPLY 64 (all caught, with 35 false vetoes), HARVEST 11, COMMEMORATE 10, REPAIR 4, and MOVE none.
6. **Against #194's last measurement.** On 2026-11-29, the live shadow scored tp 0, fp 6, fn 89 on 3,668 turns. That came from the online shadow's table in `metrics.db`. This report retrains offline, per member, on retained rows. The two are not directly comparable, but both find low precision.

## Limits

- **Retention.** 32 rotated segments reach back 3 to 6 days (the window column). Older history is gone, so these are holdouts of retained sessions, not of each member's whole life.
- **Scope basis.** `observed_world_and_self` does not detect a world reset that keeps the same world id, and it assumes one `mind/` directory is one Controller.
- **Open sessions.** Outcome rows are written at session end, so each member's newest session has unknown outcomes (the Unknown column). For `maint`, whose log began at 20:32Z, that is every held-out turn, so its 25% holdout is `NOT_COMPUTABLE` and the CLI exits 2 by design. Its JSON is complete.
- **Not one instant.** Each run read the files as they were when it opened them. Members were read one after another, between 21:45 and 21:59Z, and the per-day pass at 22:01 to 22:02Z.
- **A near-empty positive class.** With 24 refusals in 8,083 held-out turns, Brier is dominated by accepted turns. The confusion counts are the more useful reading.
- **Counterfactual.** "What a veto would have done" assumes the vetoed turn is simply lost. A Controller would choose something else, and that choice could be worse.
- **Free labels are `INFERRED`.** They take the engine's `available: false` as a refusal. A block is skipped when the model could not key it to its affordance (a non-string target, or an earlier affordance for the same command).
- **One model, one threshold.** This is the shadow's count table with its defaults (`min_support` 5, `REJECT_AT` 0.5). No tuning was done, and none should be read into these numbers.

## Reproduce

The report reads a member's `mind/` directory and writes nothing:

```bash
PYTHONPATH=src python3 scripts/consequence-stage1-report.py --mind ~/noema-players/m01/mind --sensitivity-holdout 0.5 > m01.json
PYTHONPATH=src python3 scripts/consequence-stage1-report.py --combine m01.json m02.json m03.json m04.json m05.json m06.json maint.json > fleet.json
```

The member name is taken from each file's stem. The per-member JSON files are not committed: they hold aggregates only, but nothing here needs them beyond these tables.
