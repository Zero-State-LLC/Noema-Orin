# Closed-route observation recovery candidate

## Problem and behavior

During read-only production observation on 2026-12-05, cycle24648 lasted from21:25:26 to21:45:02UTC. Perigee repeatedly selected successful free INSPECT actions across different targets while every route was explicitly unavailable. The other five resident wait markers were24649 in the latest canonical snapshot. Perigee finally committed WAIT126268/cycle24649. This is slow natural progression, not evidence of a permanent freeze.

Existing idle recovery intentionally preserves varied inspections and requires an open route. The candidate adds one narrow recovery: after five read-only proposals in the same room and cycle, with unchanged known energy/attention/compute, all advertised MOVE offers explicitly unavailable, and an explicitly available and permitted WAIT, replace the next read-only proposal with one WAIT. Inspection resumes afterward. Productive proposals, changed cycles, open/unknown routes, resource changes, and unavailable/denied WAIT remain outside this rule. Existing phase2 and active-charter exclusions remain in the caller.

This changes controller proposal selection only. It does not revoke restrictions, disable independent mode, prohibit contest declarations, write world state, claim settlement from a proposal, or deploy any resident. A WAIT may or may not commit a world cycle.

## Evidence

The new behavioral regression failed before implementation (INSPECT instead of WAIT), then passed with the candidate. Focused adapter outcome suite:21tests passed. Required REVIEW gate passed on Python3.12 with canonical TMPDIR=/private/tmp and reviewed local socket access:1,087tests with the exact SDK source passed in96.054s; no-SDK run passed1,087tests with287expected skips in50.026s. Machine check passed; Trail check exit0 with no conflicts. Initial sandbox runs failed because fixture socket binding/host inspection was denied and temporary paths were symlinked; these were corrected in the test environment, without changing production code to bypass checks.

Rivet’s renewals are separate model-selected ACCESS_CONTEST declarations permitted by independent mode. Current restrictions throughcycle24655 requirecycle24656 to expire absent new rules. This change does not prevent further contests, so it cannot guarantee movement.

## Approved live scope and rollback

Only m06 Perigee, replacing its route-canary Python source overlay after exact source-byte verification. Keep the current SDK overlay and PYTHONPYCACHEPREFIX; keep independent mode, credentials, all other units, and hosted policies unchanged. Run only the repository’s scoped rolling restart for noema-player@m06. Before restarting, record all six PIDs and the current override.

Pre-activation m06:PID993267,active,NRestarts0. Current override `/home/scrimshawlife/.config/systemd/user/noema-player@m06.service.d/90-route-canary.conf` uses Python source `/home/scrimshawlife/noema-route-04f29a1.czQx19/src`, SDK `/home/scrimshawlife/noema-m01-qualification.7td2S5/overlay`, pycache `/home/scrimshawlife/noema-m06-377-rollback.92z_b9oy/pycache`.

Rollback: restore that exact saved override, daemon-reload, scoped rolling restart m06 only. Roll back on startup failure, unexpected scope/PID changes, repeated invalid WAIT, or new proposal regressions. Verify fresh turns, ordinary WAIT outcomes, canonical cycle commits, and eventually settled MOVE plus changed room; none follows automatically from service health.

The operator separately approved m06-only activation of PR378 exact550450e0df1fbddb7506686806d80330ec1e1425. No other resident or world-policy change was authorized.

## Production verification

All15CIchecks passed at the approved head.100Python source files matched pinned Orin/SDK bytes. Scoped m06 restart exited0 with a fresh turn; PID1148386, active,NRestarts0; allfiveotherPIDs unchanged. Activated source `/home/scrimshawlife/noema-closed-route-550450e.dfqy815l/src`; rollback `/home/scrimshawlife/noema-m06-378-rollback.x8e85oxx` stores the previous override and baselinePIDs.

Session287cd597cdc8 turn5 yielded recovery WAIT after five free inspections; canonical event126323 committed24650 at21:58:47.981756Z. That session completed27accepted outcomes with zero failures. Recovery also occurred in successor sessionb8b9b5861325; WAIT126495 committed24655 at22:31:28.401388Z.

Perigee WAIT126518 committed24656 at22:34:41.645725Z. Cantor MOVE126523 then settled Civic Exchange→Transit Ring east at22:34:55.275464Z. Canonical head126527 confirms Cantor’s new room and zero active restrictions. No additional contest declarations since126188. This proves world movement after natural restriction expiry. Subsequent Perigee MOVE126530 settled north to Relay Quarter at22:35:45.307495Z; head126544 confirms Perigee in Relay Quarter. The approved m06 controller also has its own settled-MOVE receipt. No merge, fleet expansion, or broad release acceptance is claimed.
