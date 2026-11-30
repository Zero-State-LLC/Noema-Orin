# Phase II native dashboard projection (#304)

## Boundary

The existing `agency_summary` entry point adds `agency.phase2` to each native dashboard Agent card. This is retained Controller-local **TELEMETRY**, not canonical world evidence, live effectiveness, deployment acceptance or activation authority. The UI uses existing noema-ledger-dark tokens and text nodes. It adds no controls, world writes or new HTTP routes.

Only these files belong to this slice: `src/noema_orin/dashboard/agency.py`, `src/noema_orin/dashboard/static/app.js`, `src/noema_orin/dashboard/static/styles.css` (actual existing plural filename), `tests/test_phase2_dashboard.py`, and this document. Root owns reader/session integration and longitudinal evaluation.

## Pulse producer and isolation contract

`agency_summary(base_mind, role=...)` reads Phase II **only** from `base_mind/agency-status.json`, with the existing no-follow/nonblocking regular-file guard and a 16,384-byte limit. It never enumerates scope directories and never treats `base_mind/agenda.json` or legacy metadata as Phase II proof. Missing, malformed, oversized, nonregular or symlink pulses produce `NOT_COMPUTABLE` availability. Legacy goals may still appear in their existing foundation card, separately from Phase II telemetry.

`project_phase2(raw)` is a pure, idempotent aggregate allowlist. Input is a dict with `planning`, `relationships`, `admission`, and `evaluation` objects, matching the public output keys below, with no wrapper. It constructs every public leaf explicitly. It never accepts IDs, paths, prompts or arbitrary dictionaries as output. Planning counts are capped at 20 dependencies, 5 projects, 40 milestones and 5 per blocked category. Verified milestones cannot exceed total milestones. Nonavailable planning drops planning counts. Other counts cap at 1024 and exclude booleans.

Root owns pulse publication and current authenticated-scope selection. Runtime agendas live directly at `scope.private_path(root)`, not the base mind. Root must derive a pulse only from the selected current scope, clear or replace it on scope loss/change, and never use public READY or ambient configuration to fill missing genesis. Pulse presence is telemetry only and never activates a charter or selects runtime scope. No pulse timestamp or static completion claim is invented by the dashboard.

The optional pure producer helper `summarize_phase2_agenda(selected_current_scope_agenda_dict)` aggregates an **explicitly supplied** agenda. It performs no filesystem reads and is never called by the dashboard reader. After authenticating/selecting scope, the producer may use:

```python
pulse = summarize_phase2_agenda(current_scope_agenda)
# Overlay only actually measured current-scope relationship/admission/evaluation summaries.
redacted_pulse = project_phase2(pulse)
# Root atomically publishes redacted_pulse to base_mind / 'agency-status.json'.
```

## Aggregate fields

- The explicit producer helper reads only the first five supplied agenda steps. It counts at most four bounded-string dependency references per step. Project IDs are used solely for deduplication of at most five projects and are never returned. Only fixed dependency/resource/expiry/manual reason categories are emitted, with unrecognized reasons mapped to `other`. Manual suffixes are discarded.
- Milestones read at most eight values per retained step. `pending`, `observed`, and `blocked` are the only recognized values. A milestone contributes to `milestone_verified_count` only if it is `observed` and the step has `OBSERVED` evidence with a nonnegative integer sequence. The label describes persisted evidence, not independently revalidated world state. INFERRED, missing and malformed evidence cannot verify a milestone.
- The explicit producer helper can consume `agenda.metadata.relationships`, `agenda.metadata.admission`, and `agenda.metadata.stage1_evaluation`, mapping them to pulse `relationships`, `admission`, and `evaluation`. The reader consumes only those aggregate pulse sections. Each is reconstructed leaf by leaf. No producer dictionary or unknown nested field is copied.
- Relationships accept `status` in `OBSERVED`, `INFERRED`, `NOT_COMPUTABLE`, and counts under `categories` for `cooperation`, `reliability`, `reciprocity`, `conflict`, `unknown`. No identity, edge, relationship text, private prompt or sensitive attribute is exported.
- Admission accepts `status` in `idle`, `admitted`, `queued`, `saturated`, `stopped`, `unavailable`, plus `waiting_count` and `active_count`.
- Evaluation accepts `status` in `evaluated`, `insufficient_data`, `incompatible`, `NOT_COMPUTABLE`, plus `sample_count`. It is always labelled `Stage1`, `INFERRED`, `action_selection: unchanged`. It cannot promote a model, veto an action or synthesize an action.
- Metadata counts accept only nonnegative integers, excluding booleans, and saturate at 1024. These are bounded retained summaries, not fleet totals. Missing/malformed aggregate status is `NOT_COMPUTABLE`, not a claim of completion or zero pressure. No static measured success is supplied.

Legacy agenda reads retain the existing 700,000-byte regular-file, nonblocking, no-follow guard but do not feed Phase II. Missing or rejected files yield unknown availability. The dashboard supplies no authenticated live binding, so a configured charter remains `configured_not_active` without independently authenticated Player/world/genesis evidence. Public READY and configuration metadata do not activate it. Accepted receipts still cannot compute useful outcomes.

## Verification receipt

TDD RED: the initial four tests failed explicit `assertIn('phase2', result)` assertions before implementation (2026-11-30). Coverage includes malicious private sentinels, oversized files, malformed nested containers/scalars, unknown enums, boolean/negative/huge counts, dependency/milestone retention bounds, missing genesis, public READY and accepted-not-useful semantics.

Run the dashboard checks from repository root:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p '*dashboard*.py'
node --check src/noema_orin/dashboard/static/app.js
```

At 2026-11-30 13:35Z, the current dashboard discovery suite passed 18 tests in 4.989 seconds. `node --check src/noema_orin/dashboard/static/app.js` and scoped `git diff --check` exited 0. The HTTP disconnect tests print an expected connection-reset server trace while still passing.

Follow-up TDD RED at 13:41Z: two explicit assertion failures demonstrated legacy agenda being incorrectly treated as Phase II proof and the missing pulse reader. The pulse follow-up adds legacy-scope separation, bounded/symlink pulse refusal, idempotent pure sanitization, oversized counts and pulse-cannot-activate regressions.

Follow-up GREEN at 13:42Z: 20 dashboard tests passed in 5.253 seconds. JavaScript syntax and scoped whitespace checks exited 0.

Source-only verification is not permission to deploy or activate. Producer integration and longitudinal acceptance are separately owned by the coordinator.
