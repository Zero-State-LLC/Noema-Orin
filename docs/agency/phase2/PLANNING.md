# Local dependency planning API (#300)

Source-only Controller intentions, not world authority or predicted futures. No new store, scheduler, world verb or model call is introduced.

## API

`AgendaStep` retains its original stable identity, goal kind, target, TTL, receipt evidence and attempts. Optional fields serialize inside the existing five `agenda.json` step records:

- `depends_on`: up to four prerequisite step IDs. Only `done` with OBSERVED completion evidence satisfies a prerequisite. Missing, cyclic and failed prerequisites block. Unfinished prerequisites suspend.
- `resource_requirements`: up to eight nonnegative finite numeric resource amounts. `active_step(seq, observed_budgets=canonical['resources'])` checks the current caller-observed budget. Omitted, boolean, nonfinite or insufficient values never count as funded. Budgets are not persisted, cached, reserved or inferred from predictions. Caller must supply the current observation, not a historical budget.
- `project`: bounded local strings under `project_id`, `role`, `need`, `completion_criterion`. These describe intentions and must not contain private prose or authority claims.
- `milestones`: up to eight local symbolic names, each `pending`, `observed` or `blocked`. Names describe completion of this goal, not independent future actions. Only this goal's existing accepted canonical consequence marks its milestones observed.
- `progress`: bounded evidence summary copied only on accepted canonical completion. Not a new completion channel.
- `alternative_group`: optional local grouping identifier. Alternatives remain independent meaningful goals, not an OR-dependency that silently abandons its siblings.

`suspend(id, reason)` explicitly preserves an alternative in its current slot. `resume(id)` moves suspended work to `resumable`, then normal dependency, budget, scope and TTL checks still apply. Neither operation renews TTL or clears terminal failure. Dependency/resource suspension resumes automatically when its current checks pass. Manual suspension requires explicit resume.

`active_step` returns **one** eligible goal. Bounded age since the last actual attempt can overcome bounded priority, with stable list order for equal scores. Selecting or polling does not fabricate an attempt. No actions are executed here. `needs_refresh` accepts the same optional `observed_budgets` argument. Refresh and receipt reconciliation use their supplied observation resources directly.

## Persistence and completion

Suspended/resumable plans survive refresh and restart unchanged. Referenced prerequisite history, including its transitive closure, occupies existing five slots. The separate 64-original-goal receipt retention pool remains independent and receipt-only. Accepted late receipts keep the original ID and TTL and remain exact-once. Scope invalidation also blocks suspended work. A proposal, action name, progress string, milestone or new contract intention alone never completes a goal.

## Evidence

Assertion RED on 2026-11-30 at 13:30:57Z: five failures against original code, including a missing prerequisite incorrectly selected runnable. Focused **pytest** baseline suite then passed 42 tests with 3 optional SDK skips and 19 subtests. Official-client source pytest profile passed all 45 tests and 19 subtests at 13:33:39Z. These earlier counts are not unittest discovery evidence. The dependency file was subsequently converted to native unittest without dropping its ten behaviors. On 2026-11-30 at 13:45:09Z, `python3 -m unittest discover -s tests -p test_dependency_plans.py` executed 10 tests successfully, and project planner discovery executed 7 tests successfully in both baseline and official-client source profiles. The project cases include six-family subtests and actual six-role institutional projections through installation, serialization/restart, reprojection and proposal matching. These are local fixture results, not installation qualification or live effectiveness.

## Project installation and dispatch glue

`project_planner.install_projects(manager, projects, current_seq)` merges `institutional.propose_projects` goal dictionaries into existing five slots. Equivalent unprojected original goals are enriched in place, preserving their IDs, TTLs, attempts, evidence, progress and existing prerequisites. New dependencies and stronger resource requirements may be added conservatively within the existing bounds. No goal or dependency history is evicted to make room and the receipt archive is untouched. Terminal state cannot be resurrected. Office-review projects with no executable goal are not installed.

Current projection infeasibility or disappearance suspends project work under a `manual:projection:` reason. Fresh feasible reprojection can resume only this projection-owned suspension, not operator suspension, TTL failure or receipt-derived terminal state. Existing progress and milestone states take precedence over reprojection metadata.

`project_goal(manager, current_seq, observed_budgets)` delegates to the existing agenda's single next-goal selector and returns its selected legacy or project-backed goal. It does not hide higher-ranked legacy work or select lower-ranked project work instead. The root adapter owns invoking an existing role playbook and normal authorization. `proposal_matches_goal(step, proposal, options)` accepts dict or official-client-shaped proposals and requires a known agenda completion-family action, exact goal target and an exact current already-authorized menu action/target pair. Targetless offers are not wildcards. The adapter records `AGENDA_WORK` for legacy goals and `PROJECT_WORK` for project goals. A missing or mismatched legal play still abstains without an LLM call or wandering fallback. This is bounded next-action dispatch, not general planning of every legacy goal. It creates no completion evidence and does not substitute for full argument, current-room or scope validation.

Project helper TDD evidence: 10 behavior failures were recorded against no-op absence before implementation on 2026-11-30 at 13:43:09Z. After implementation the tests require the real module import. No production agenda changes were made during this helper follow-up, and no commit, push or live action was performed.
