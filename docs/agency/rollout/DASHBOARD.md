# Dashboard rollout truthfulness

Source-only D-120 change. No installation, restart, activation, live-world request, or UI redesign is authorized by this slice. Six active processes in an operator snapshot are not six activated agencies.

## Evidence boundary

- `unit_state` / PROCESS ACTIVE describes systemd process state only.
- SSE CONNECTED describes the transport only. It does not establish fresh turns or agency activation.
- Per-agent `freshness` adds `status`, `reason`, `age_seconds`, `max_age_seconds` (300), and `label` (`TELEMETRY`). `current` requires a finite, nonfuture turn timestamp within 300 seconds inclusive, an active process, and a known process-start timestamp no later than the turn. A pre-start turn, an expired turn, or a known inactive process is `stale`. Missing/invalid/future timestamps, unknown process state, and missing/invalid starts are `unknown`, never silently current.
- Public log `time` (or `ts` if `time` is absent) accepts finite nonnegative epoch seconds or timezone-aware ISO timestamps. Unit start accepts those forms and systemd timestamps with a numeric timezone or UTC. Other timezone names are not guessed. File modification times are not turn evidence. Legacy turn lines without timestamps stay unknown.
- Recent role-verb share remains historical observation, not acceptance or useful work. Empty role windows now return `role_rate_recent: null`, rendered N/C, not 0%. Missing `role_action_rate` and `stale_head_rate` also remain null. A recorded zero remains a measured zero.
- `agency_activation: {status: unsupported, reason: no_activation_evidence}` explicitly declines an activation claim. Retained agenda active/pending states are labeled retained telemetry. Configured charter remains `configured_not_active` under the existing aggregate projection, never a proof of live binding.
- `accepted_work: {status: unsupported, count: null}` is not computed from role verbs, Stage1 evaluation, shadow predictions, or journal receipt counts. Existing shadow telemetry remains INFERRED and never establishes accepted outcomes. Stage2 ranking/veto is not activated. Useful outcomes remain NOT_COMPUTABLE.

These are additive aggregate API fields, plus nullable absent-rate corrections. No new private store traversal, identity discovery, public-ready identity inference, raw prompt exposure, or canonical evidence claim is introduced. Existing privacy projection is retained.

## Focused validation

Tests-first RED: `PYTHONPATH=src python3 -m unittest discover -s tests -p test_dashboard_rollout_freshness.py` failed on missing freshness and the prior false 0.0 empty-window rate before implementation.

Final focused run on 2026-11-30: dashboard discovery 12 passed (including 6 new freshness tests), agency dashboard privacy 6 passed, phase2 dashboard 8 passed, native `node --check` and scoped `git diff --check` exited 0. Legacy HTTP-error cleanup emitted ResourceWarnings but no failures.

Checks to rerun:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_dashboard*.py'
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_*agency*dashboard*.py'
PYTHONPATH=src python3 -m unittest discover -s tests -p test_phase2_dashboard.py
node --check src/noema_orin/dashboard/static/app.js
```

The new suite exercises real DashboardStateReader, local HTTP snapshot and SSE routes, age boundary, pre-start turns, nonfinite/future/missing time, timezone forms, and unknown/inactive process state. Existing dashboard test files are unchanged. Only `src/noema_orin/dashboard/state.py`, `src/noema_orin/dashboard/static/app.js`, `tests/test_dashboard_rollout_freshness.py`, and this document belong to this lane. All other files are frozen to this lane and remain root-owned.
