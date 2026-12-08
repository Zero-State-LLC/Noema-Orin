# D-118 / #301: Stage 1 consequence evaluation

## Boundary

This source-only evaluator exercises the **existing** D-080 / #194 Stage 1
`ConsequenceModel.fit` and `predict`. It does not replace that model, alter action
choice, rank proposals, veto commands, synthesize actions, save learned tables,
export training data, pool Controllers, contact a service or write to a world.
Stage 2 veto and Stage 3 synthesis remain unauthorized. Predictions and reports
are **INFERRED telemetry**, not canonical world evidence.

## API for integration

`noema_orin.consequence_eval` exposes:

- `EvaluationTurn(session, turn, timestamp, scope, version, labelled)` where
  `labelled` is the existing `(observation, action, next_observation, outcome)`
  tuple. `timestamp` is finite epoch seconds. `scope` is a complete six-string
  tuple `(profile, world, genesis, protocol, controller, player)`, independently
  verified by the host caller. It is not an enrollment or authentication API.
- `evaluate(rows, *, holdout_fraction=.25, min_support=5, max_keys=2048)` returns
  only fixed-key aggregates. It never mutates input, returns predictions per row
  or updates the model with evaluation rows.
- `load_local(mind)` reads one Controller-local directory using the existing
  `transitions.iter_labelled` join. It includes rotated gzip segments and the
  live file. Raw input remains in host memory and is never returned by the CLI.

Host-local invocation, with existing source import setup:

```bash
PYTHONPATH=src python3 scripts/evaluate-consequence.py --mind /local/controller/mind
```

Exit 0 means at least one metric was scoreable. Exit 2 means NOT_COMPUTABLE.
Failures emit a fixed sanitized reason, not exception strings or paths. Do not
copy private logs to run this command. Run on the host where the logs already
exist. There is deliberately no fleet path, network endpoint or output-file flag.

## Protocol and conservative exclusions

1. All input must have one exact, complete scope and transition schema version
   1. Mixed Players, Controllers, profiles, worlds, genesis or protocols fail
   closed before fitting. Missing identity is not assigned from configuration,
   a directory name, public readiness or the first record.
2. Whole sessions are sorted by their earliest epoch timestamp. The earlier
   sessions train, the later fraction evaluates. Every training timestamp must
   be strictly less than every evaluation timestamp. Equal boundary timestamps,
   an interleaved session spanning the boundary or fewer than two sessions
   yields NOT_COMPUTABLE. A single long session is never split into turns.
3. Repeated `(session, turn)` has weight one. Different records for that key
   quarantine it completely. Conflicting timestamps abstain from the run rather
   than letting a duplicate move the chronological boundary. Duplicate outcome
   receipts in local logs are unknown, even if they agree. This intentionally
   overrides the reader's last-receipt-wins join for evaluation.
4. Only exact boolean outcomes about the action train or score. Missing labels,
   outages, transport/store failures and revision races remain unknown, using
   the existing `about_action` classification. Unknown labels teach neither
   rejection nor resource/room consequences. Missing following observations do
   not prevent scoring known rejection outcomes.
5. The local reader clears cross-scope next observations, rejects unknown schema
   versions before the legacy reader can silently discard them, and detects
   file-list/size/mtime changes during its multiple read passes. It does not lock
   or modify live files. Run against quiescent retained logs for reproducibility.
6. The default and maximum model-key bound is the existing 2,048 keys, with the
   existing bounded distinct-delta counters unchanged. A smaller bound of at
   least three keys is allowed. Local decompressed input is capped at 160 MiB
   and 100,000 parsed rows. This is **not** a measured 160 MiB whole-process RSS
   guarantee: Python objects and reader passes add overhead. No model service,
   GPU, pooled private table or model promotion is introduced.

## Aggregate metrics

- Rejection prediction and abstention counts, coverage, labelled scoring counts
  and unknown outcomes, overall and per verb. A fixed public verb allowlist is
  used. Other strings collapse to `OTHER`, never arbitrary report keys.
- Aggregate support histogram from the existing model's reported `support`.
  Its support is the model's most-specific available component, not a new
  per-output confidence guarantee.
- Rejection Brier score on known outcomes with a numeric prediction. A
  deterministic training-prevalence rejection baseline scores **the same
  subset**, so abstention cannot create an unmatched comparison denominator.
- Ten fixed rejection calibration bins with count, mean prediction and observed
  rejection frequency. Empty bins are omitted, not reported as zero error.
- Budget delta mean absolute error per known finite budget, plus denominator.
  Room-change Brier score plus denominator, when both room identities and the
  prediction are available. Missing quantities are NOT_COMPUTABLE or absent
  with an explicit zero/absent denominator, never imputed outcomes.
- `rollout_metrics` is always NOT_COMPUTABLE. No report includes Player IDs,
  Controller IDs, room IDs, session IDs, action arguments, private text, raw
  observations, raw outcomes or learned keys/tables.

## Qualification and limitations

Assertion RED was observed before implementation at 2026-11-30 13:31:37Z:
`test_actual_model_and_baseline` expected `SCORED` but the minimal API returned
`NOT_COMPUTABLE` (one failure, four missing-field errors). The earlier import
failure is not used as the assertion-RED receipt. The initial actual-model
implementation then passed all seven tests at 13:32:36Z. Expanded synthetic
reader, calibration, duplicate, outage and CLI cases passed 13 tests at
13:33:37Z. Final consequence-family acceptance at 13:35:30Z ran **44 tests in
0.356s, OK (3 existing optional-client skips)**, including all 16 new evaluator
tests without skips. `git diff --check` passed and `git diff --numstat` showed
no changes to `consequence.py` or `transitions.py`. The three skipped existing
adapter tests require noema-client, absent from this interpreter. Re-run:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_consequence*.py' -v
```

Synthetic acceptance demonstrates evaluation mechanics, not predictive utility.
The baseline is intentionally simple, not a claim of superiority. Calibration
on tiny samples does not qualify vetoes. Coverage may be low and calibration
conditional on predictions is subject to selection bias. Retention gaps, pruned
sessions and torn lines cannot establish completeness. These are retained-session
holdouts, not proof that a session's entire original history survived retention.
Metadata is only as trustworthy as its authenticated host provenance.

**Current legacy transition logs do not establish the full six-part scope.**
In particular the current hosted observation omits authenticated genesis and the
historical log does not establish profile/protocol/Controller scope. The reader
therefore abstains on those logs. The evaluator does not reinterpret legacy
private history. The coordinated optional scoped-writer extension below enables
new private logs only when its fresh identity checks succeed. No real private
logs, live rollout, causal action improvement, latency, process RSS or fleet-wide
effectiveness were measured in this slice.

## Optional scoped private transition metadata

The coordinated source extension adds an optional explicit
`TransitionLog(mind, scope=PersistenceScope(...))`. The legacy constructor and
transition schema version 1 remain valid. This is private telemetry metadata,
not a new hosted observation/command contract or authenticated-genesis
substitute. The original canonical observation and proposal must not be mutated.

The exact loader mapping is from the **logged observation copy**:

| Logged `obs` field | `PersistenceScope` source | Evaluation tuple slot |
| --- | --- | --- |
| `profile` | `profile` | 0 |
| `world_id` | observed `world_id` / `world` | 1 |
| `genesis_id` | observed `genesis_id` / `genesis_hash` | 2 |
| `protocol_version` | explicit local `protocol` | 3 |
| `controller_id` | explicit local `controller_id` | 4 |
| `self` | observed `self` / `player_id` | 5 |

Profile, protocol and Controller identity are explicit local namespace inputs,
not claims authenticated by the hosted server. World, genesis and Player must
be freshly observed and match the supplied validated scope. Missing or
contradictory identity must abstain **before writing or consuming a turn**.
Conflicting aliases or existing local metadata must not be overwritten to make
a mismatch appear valid. No environment variable or directory name grants a
scope, and an absent optional scope retains the historical unscoped format.

`tests/test_scoped_transition_metadata.py` tests this through the actual writer,
`iter_labelled`, `load_local`, `evaluate` and the existing model. It creates only
synthetic temporary logs and asserts aggregate reports omit every fixture
identity and private argument sentinel. Assertion RED was observed at
2026-11-30 13:44:08Z: the explicit optional `scope` constructor parameter was
missing. This assertion-RED receipt is independent of constructor TypeErrors.
The writer implementation belongs to the coordinator, not the evaluator worker.

GREEN against that implementation was observed at 13:52:01Z: **8 scoped
metadata tests in 0.022s, OK**, no skips. At 13:52:10Z, the combined command below
ran **78 tests in 0.438s, OK (5 pre-existing optional-client skips)**. All 24 new
evaluator and scoped-metadata tests ran without skips. `git diff --check` passed.

```bash
PYTHONPATH=src:tests python3 -m unittest test_consequence test_consequence_evaluation test_scoped_transition_metadata test_transitions -v
```

## Strict Phase II terminal labels

Independent P2 `4740552156` showed that aggregate journal counters cannot certify every result in a cumulative report. The scoped adapter now supplies `validated_turns` as original proposal-bearing report ordinals, only after exact journal matching, raw scope validation and definitive outcome reconciliation. Explicit `settled=True` plus a validated after-observation is required for accepted training labels. Transport ambiguity, absent commands, journal overflow and unsettled acceptance abstain. A definitive action rejection may be known without a settled after-observation.

Filtering happens after ordinal pairing, never by compressing the report. A missing append or incomplete report causes count-mismatch abstention. Valid rows in mixed reports remain labelable without shifting invalid rows into their places. Strict labels deduplicate after successful writes, leaving a failed write retryable. The legacy `validated_turns=None` writer contract is unchanged. Generic journal compatibility for `settled=None` is not promoted into a terminal training label. These labels remain Controller-local telemetry, not canonical settlement authority or Stage 2 permission.

## T-11 (#404): the report on real rows

The strict reader above abstains on every production row, because no production Controller writes scope metadata yet (that writer runs only under Phase II). T-11 adds a second reader, so that the D-121 report can be run on the fleet's real rows. The strict reader is unchanged.

**`load_observed(mind, *, newest_segments=None, max_rows=100_000)`.** This reader streams one `mind/` directory:
- It reads the rotated segments first, then the live file up to its size when opened, so a rotation during the read can drop rows but never repeats them.
- It keeps only what `evaluate` and the model read (`model_view`).
- It shares identical affordance and entity lists between views. On m04's real log (4,182 turns), peak RSS was 73 MiB, against 604 MiB without sharing.
- Scope:
  - Rows that carry scope metadata keep it exactly as written.
  - Rows without it are scoped by the observed `world` and `self` only, and the other four parts are the literal `UNOBSERVED`. That is less than the six-part scope above. In particular, a world reset with the same world id would not be detected, and one directory is assumed to hold one Controller's rows.
  - Rows with neither identity get no scope, so `evaluate` fails closed.
  - The CLI prints this as `scope_basis`.

**Additions to `evaluate`** (existing fields unchanged):
- **`free_labels=True`.**
  - Each training observation's pre-flight blocks (`free_labels(obs)`) are folded into the fit as refusals: affordances advertised `available: false`, coded `BUDGET_EXCEEDED` when the model's key reads the stated requirements as unmet, else `INVALID_PROPOSAL`, with `failure: PREFLIGHT_BLOCK`. They are `INFERRED` labels.
  - They are never scored, never taken from the holdout, and do not change the training prevalence used as the baseline.
  - Every model key includes the advertised flag, so free labels can only change predictions for a chosen action whose affordance was advertised unavailable.
- **`confusion` and per-verb counts.** `tp`, `fp`, `fn` and `tn` are counted at the shadow's existing `REJECT_AT` (0.5), together with `refused_known`, `refused_abstained` and `accepted_known`. From these come `precision`, `recall`, `preventable_share` (tp over all known refusals, abstentions included) and `false_veto_share` (fp over known accepted turns). These describe a veto that does not exist. They set no threshold.
- **Verb allowlist.** It now includes the engine verbs seen in the fleet's rows (`SUPPLY`, `RECHARGE`, `LOOK`, `BUILD` and others), so they are no longer folded into `OTHER`.

**`combine_reports({member: report})`** adds per-member reports into fleet totals. Counts are summed and Brier scores are weighted by `scored`. Each member keeps its own table (#194), so pooling is over reports, never rows.

On the host where the logs are, one Controller at a time:

```bash
PYTHONPATH=src python3 scripts/consequence-stage1-report.py --mind ~/noema-players/m01/mind --sensitivity-holdout 0.5 > m01.json
PYTHONPATH=src python3 scripts/consequence-stage1-report.py --combine m01.json m02.json   # fleet totals
```

The output holds:
- the canonical 25% holdout, scored twice: on chosen actions only (`chosen_only`) and with free labels in training (`with_free_labels`);
- an optional second holdout (`sensitivity`);
- whole-log counts (`log`): outcomes, refusal codes by verb, how often the chosen action was advertised unavailable, and free labels per observation.

It prints no path, identity, session id, room id or text. Tests: `tests/test_t11_consequence_stage1.py`.

The training export is a separate module: [`docs/agency/v1/TRAINING-EXPORT.md`](../v1/TRAINING-EXPORT.md).

Results on the fleet's rows, 2026-12-08: [the Stage 1 report](../../evidence/CONSEQUENCE-STAGE1-2026-12-08.md) and [the Stage 2 decision packet](../../evidence/CONSEQUENCE-STAGE2-PACKET-2026-12-08.md).
