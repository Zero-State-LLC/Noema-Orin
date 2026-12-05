# Recovery stack review — 2026-12-05

## Scope and verdict

Reviewed the cumulative production changes in OrinAdapter plus the per-PR changed files and exact-head CI. No actionable route-recovery defect found. This is the implementing agent’s review, not an independent approval. Preserve the hosted authority boundary: proposals are not settlement, WAIT is not a guaranteed cycle commit, and no controller can revoke access restrictions.

- #374 (`bf971173`): refused-route handling and official-client handoff fixture. Full request-body drain/half-close is confined to the fake HTTP server.
- #376 (`6ffe57a7`): planner-only verbs no longer hide navigation from a model/fallback that cannot select them; affordable selectable local work still wins. Immutable SDK qualification runs on x86/ARM.
- #377 (`c7e7560`): explicitly unavailable routes constrain decision-local exits before planning, fallback and loop breaking; canonical observations/topology are not permanently edited.
- #378: bounded WAIT after five free read-only turns at the same room/cycle, only with known unchanged budgets, every MOVE explicitly unavailable and WAIT explicitly permitted/available. Existing phase2/active-charter exclusions remain. No productive proposal is replaced.

## Qualification and limits

The deployed code is exact `550450e0df1fbddb7506686806d80330ec1e1425`, independently pinned from later documentation heads. Both local required suites and all 15 CI checks passed before its explicitly approved m06 activation. Production: first session 27/27 accepted; canonical WAIT and MOVE receipts establish recovery and Perigee’s departure. Six later MOVE events were found at head 126570, with no further contest since 126188.

Documentation head `5838f89` initially failed Linux Python 3.10 `test_sigkill_after_upload_retains_host_gate_until_worker_terminates`: exclusion remained true, termination was not observed by the original deadline plus scheduling allowance. The unchanged-head retry succeeded (run 47578050960, attempt 2). The local Python 3.12 stress probe produced four passes/eight pre-upload accept timeouts, not the Linux termination failure. No deadline, host-exclusion assertion, source or test was weakened. Local stress qualification is therefore inconclusive; do not describe the timing problem as fixed.

The current branch changes after the approved source commit are documentation only. Trail and machine checks must remain clean. Fresh CI on the final documentation head must be checked before landing.

## Landing boundary

Proposed order: #374 → #376 → #377 → #378, with normal merge rules, exact-head rechecks, and successor-base adjustment as needed. No admin bypass. A merge conflict or changed source requires renewed review and checks. No package publication, deployment, source-overlay update or fleet expansion is bundled with this source landing.

All four were draft, mergeable and without submitted reviews at inspection. Current AGENTS.md has no standing grant; older FACTS.md wording is not used as fresh merge authority. Obtain one scoped operator decision for this source-only landing after the final head is green, explicitly disclosing the timing-test limitation above.
