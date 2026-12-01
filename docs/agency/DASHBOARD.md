# Agency dashboard telemetry

The native loopback dashboard adds a read-only agency panel to each existing ledger-dark Controller card. Existing control authorization, audited actions and SSE transport remain unchanged. No new controls, framework, service restart or live configuration changes are part of this slice.

## Public projection

`dashboard.agency.agency_summary(mind, role=..., live_binding=None)` reads bounded regular JSON files without following symlinks. It does not instantiate the outcome journal or mutate state. `DashboardStateReader` includes the result as `agents[].agency` in snapshot HTTP and SSE events and as `agency` in agent detail.

- `agenda.json`: at most five goal summaries. Goal kinds are keys from `agenda.GOAL_COMPLETION_VERBS`, statuses are `pending`, `active`, `done`, `blocked`, or `unknown`. No target, arguments, free-text reasons, evidence IDs or private intent is copied. Evidence count is one only for a retained `OBSERVED` evidence summary. Last verified sequence is a Controller-local reported evidence sequence, not an independent world-health claim.
- `outcome-journal.json`: version 1, `pending` and `abandoned` arrays, `counters` mapping. Only fixed accepted/rejected/abandoned_unknown/evicted_unknown/corrupt counters and unresolved counts are projected. Accepted/rejected retained pending rows are settled receipts, not unresolved work. Missing, malformed or unsupported journal state remains settlement `unknown`. A readable journal with no unresolved receipts is settlement `idle`, not proof of world progress.
- `charter.json`: default display is `not_configured`, `invalid`, or `configured_not_active`. Merely setting enabled does not activate a display. Optional caller-supplied independently validated player/world/genesis binding must pass `charters.load_active_charter` before the projection can say `active`. The production dashboard reader does not currently possess that independent full binding, so it deliberately does not supply it. The pinned hosted canonical observation has `world` as a string and no genesis evidence. Hosted charter activation is therefore **BLOCKED: missing genesis evidence**, not enabled by a locally configured genesis value. Active labels are configuration/binding telemetry, not proof that runtime execution adopted a charter. Only active canonical-registry presentation and objective keys can be shown, never file-supplied mission or ambition text.

Agenda `idle`, `blocked`, `active` and `unknown` are separate from settlement uncertainty. Bare accepted receipt counts are not useful outcomes. `useful_outcomes` is computed deterministically from verified settled canonical receipts (`compute_useful_outcomes`, `source: "canonical_receipts"`), returning `status: "NOT_COMPUTABLE"` (with `count: null`, `numerator: 0`, `denominator: 0`) when `denominator == 0`, and `status: "OBSERVED"` with explicit `numerator`/`denominator` when settled canonical receipts exist. Unknown is not zero verified progress.

## Privacy and rendering

Snapshot `active_step` and detail agenda are safe summaries, not raw agenda rows. Detail returns identity/version, numeric known knobs and numeric RSI summaries. Raw persona intent, lessons, quarantine content, memories and relations are withheld. Legacy `facts`, `relations` and `quarantine` response arrays stay empty for shape compatibility, with separate counts. Memory SQL is count-only. The former memory search UI no longer discloses private content. Existing controller actions are preserved.

The panel and drawer use DOM `textContent`, never private input interpolated into HTML. Existing page escaping stays intact. Other pre-existing operational map, identity and action telemetry is not reclassified as canonical evidence by this feature.

## Verification

`tests/test_agency_dashboard.py` starts with an absent-function RED case, covers missing/invalid/legacy agenda state, strict malicious-state projection, settlement versus accepted receipts, complete charter binding/mismatch/disabled cases and actual ephemeral loopback snapshot/detail/SSE responses. No live dashboard process is touched. Run:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test*dashboard.py'
node --check src/noema_orin/dashboard/static/app.js
```
