# Next work — route recovery review

Updated 2026-12-05. Historical snapshots are in [RECOVERY-HISTORY-2026-12-05.md](RECOVERY-HISTORY-2026-12-05.md); they are not current activation instructions.

## Verified production state

- m06 Perigee runs approved code `550450e0df1fbddb7506686806d80330ec1e1425` with SDK `a3a43227b983a6ff1dea86c26597741db13959d4`. PID 1148386; zero restarts at the last direct check. First completed session: 27 accepted outcomes, zero failures.
- m04 Vellum remains on approved route source `04f29a1`; no additional resident activation occurred.
- Perigee WAIT 126518 committed cycle 24656. Cantor MOVE 126523 reached Transit Ring; Perigee MOVE 126530 reached Relay Quarter. Head 126544 confirmed Perigee's room. A later read found six more MOVE events, head 126570, and no additional contest since 126188.
- Rivet's independent mode permits model-selected contests. The restrictions were new contest outcomes, not automatic renewal. They expired naturally at cycle 24656. No world access policy was changed.
- Exact paths, rollback, tests and canonical timestamps: [CLOSED-ROUTE-WAIT-QUALIFICATION.md](../CLOSED-ROUTE-WAIT-QUALIFICATION.md).

## Current review queue

The ready-for-agent issue queue is empty. Four draft PRs form one stack: #374 → #376 → #377 → #378. Bases and heads were checked; all are mergeable, with no submitted reviews. Earlier three PRs are green. The documentation head of #378 (`5838f89`) had one failed Python 3.10 owner-death timing test, while the other 14 checks passed. The unchanged-head retry passed (run 47578050960, attempt 2). Preserve both safety assertions. A separate local Python 3.12 stress run had four passes and eight pre-upload timeouts, a different failure; it was stopped without weakening deadlines. That local qualification limitation remains unresolved. The activated code commit itself had all 15 checks green before activation.

The cumulative source/test diff was reviewed without an actionable route-recovery finding. Next: recheck the documentation head CI and obtain the scoped bottom-up landing decision. See [RECOVERY-REVIEW-2026-12-05.md](RECOVERY-REVIEW-2026-12-05.md). Do not silently convert a canary activation approval into merge, fleet expansion, or world-policy authority. Current AGENTS.md says no standing grant; FACTS.md has older merge-grant wording, so do not use that historical sentence to bypass current approval boundaries.

## Remaining boundaries

- Source review/merge is separate from runtime activation. Live source remains the approved commit despite later documentation commits.
- No expansion to m02/m03/m05, package publication, access-policy changes, or broad independent acceptance is authorized here.
- WATCH independent ratings, physical-device/assistive-technology evidence and rights evidence remain separate gates.
- Computer-use remains unavailable: Cua Driver did not answer its permission probe; Co-Agent has no local endpoint. Jev's unavailable-driver stop applies to that lane. SSH and Supabase are working.
