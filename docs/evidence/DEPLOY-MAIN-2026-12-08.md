# Deploy receipt: `main` to the Orin, 2026-12-08

Two owner-approved live steps, recorded in D-131. First the deploy. Then the four canary pins were retired, so that every unit runs `main` ([below](#canary-pins-retired-1640-to-1646z)).

- **Evidence label:** `OBSERVED` deployment facts (process identity and installed bytes). Turn lines are `TELEMETRY`. Nothing here proves world progress or a change in `useful_outcomes`.
- **Authorization:** the owner's words, verbatim: "Yes, deploy main". The question was "Deploy main to the Orin, with every v1 flag off?". It is recorded in the repo state machine (`APPROVED`, 2026-12-08T16:25:07Z).
- **Captured:** 2026-12-08, 16:13 to 16:38Z, over `ssh -4 -o BatchMode=yes orin` (stdin from `/dev/null`). No env file or token was printed.

## What was deployed

| Item | Before | After |
|---|---|---|
| Source (`src/`, `deploy/`, `pyproject.toml`) | `8e0726b`. Every file's git blob id matches that commit. | `da8b032`, the `main` that holds the v1 stack and #419 |
| Installed `noema_orin` | the same | sha256 of all 83 `.py`, `.js`, `.html` and `.css` files equals `main`'s |
| `noema-client` | 0.3.6 | 0.3.6 (unchanged) |
| Unit files | — | unchanged. The installed `noema-player@.service`, `noema-dashboard.service` and `noema-maint-patrol.service` equal the repo's. The repo's only `deploy/` change since `8e0726b` is a comment in `noema-embed-server.service`. |
| v1 flags | unset | unset. `NOEMA_GOAL_PLANNER`, `NOEMA_GROUNDED_SPEECH`, `NOEMA_REFLECT_LOCAL_FALLBACK`, `NOEMA_INFERENCE_SCHEDULER` and `NOEMA_SCHED_*` are in no unit's process environment. |
| `NOEMA_TRANSITION_LOG` | `1` for m01 to m06 | unchanged. It has been set since 2026-11-27 in `~/.config/noema-orin/runtime-overrides.env`; m04 to m06 showed it before their restart. EVALUATION.md, GOAL-PLANNER.md and NEXT.md said it was off; they are corrected in this PR. |

Steps, in order:
1. **Back up** to `~/backups/noema-orin-src.8e0726b.20261208` (source) and `~/backups/noema_orin-site.8e0726b.20261208` (installed package).
2. **Sync** `git archive da8b032` to `orin:noema-orin-src/` with `rsync -rc` (60 files changed, nothing deleted).
3. **Install:** `~/noema-players/.venv/bin/pip install --no-deps --force-reinstall .` exited 0.
4. **Dashboard restart.** `systemctl --user restart noema-dashboard` ran before the residents' restart. The old server reads `static/` from disk on each request, so after step 3 it would have served the new `app.js`, which calls `/api/operator`, to a server without that endpoint.
5. **Residents:** `deploy/rolling-restart.sh --apply` on its default seven units.

## Which code each unit ran after the deploy (before the pins were retired)

`main` reaches only the units that have no code pin. Earlier owner-approved canaries pin four residents through drop-ins in `~/.config/systemd/user/noema-player@mXX.service.d/`, and this deploy left those drop-ins alone.

The table resolves `import noema_orin` with each process's own `argv[0]`, cwd and `PYTHONPATH`.

| Unit | PID after | Start (PST) | Restarts | Loads `noema_orin` from | Code |
|---|---:|---|---:|---|---|
| noema-dashboard | 3306121 | 08:27:11 | 0 | the shared venv | **`main`** (has T-4's `reason_codes.py`) |
| noema-player@m01 | 3306303 | 08:27:23 | 0 | `~/noema-m01-qualification.7td2S5/overlay` (full package, via `90-pr373-canary.conf`) | pinned, unchanged |
| noema-player@m02 | 3307005 | 08:28:19 | 0 | the shared venv | **`main`** |
| noema-player@m03 | 3307781 | 08:29:19 | 0 | the shared venv, `--independent-mode` (`psr1-independent.conf`) | **`main`** |
| noema-player@m04 | 3308387 | 08:30:25 | 0 | `~/noema-route-04f29a1.czQx19/src` (`90-route-canary.conf`) | pinned `04f29a1`, unchanged |
| noema-player@m05 | 3308897 | 08:31:36 | 0 | its own venv, `~/noema-formation-qual.Pt0oJ6/venv` (`90-formation-canary.conf`) | pinned, unchanged |
| noema-player@m06 | 3309782 | 08:33:06 | 0 | `~/noema-closed-route-550450e.dfqy815l/src` (`90-route-canary.conf`) | pinned `550450e`, unchanged |
| noema-maint-patrol | 3311440 | 08:35:05 | 0 | the shared venv | **`main`** |

So D-130's two fixes reach the two residents they were written for, m02 and m03, and T-4's typed turn choice reaches m02, m03 and maint-patrol. Moving m01, m04, m05 or m06 onto `main` means retiring their canary drop-ins, which is an owner decision.

## After the restart (`TELEMETRY`)

- **Rolling restart.** `rolling-restart.sh --apply` logged a fresh turn from each of the seven units, then `[rolling-restart] done`.
- **Dashboard.** The restart took 90 s, because the old stop path deadlocks until SIGKILL. Afterwards `GET /?kiosk=1` answered 200, the response carried `Content-Security-Policy` and `X-Frame-Options: DENY`, and `/api/operator` answered 200 with the hosted health strip. `noema-dashboard-kiosk` (a system unit) stayed active and was not restarted. It reloads every 30 min.
- **Untouched units.** `noema-llama-server` and `noema-embed-server` kept their PIDs (3219861 and 2630693), with 0 restarts.
- **MemAvailable:** 2,070,560 kB (about 2,022 MiB) at 16:38Z, against 1,876,068 kB before.
- **Rows since each unit's start row,** up to 16:38Z, all with 0 tracebacks:

| Unit | Turns | Actions | Sources |
|---|---:|---|---|
| m01 | 9 | MOVE 6, WAIT 3 | planner 9 |
| m02 | 8 | WAIT 6, MOVE 2 | idle_skip 6, loop_break 1, planner 1 |
| m03 | 13 | WAIT 9, MOVE 4 | idle_skip 9, loop_break 4 |
| m04 | 6 | INSPECT 6 | planner 6 |
| m05 | 5 | MOVE 3, ORG_OFFICE_* 1, WAIT 1 | planner 5 |
| m06 | 3 | INSPECT 2, LOOK 1 | model 2, loop_break 1 |
| maint | 2 | WAIT 2 | idle_skip 2 |

- **D-130 in the rows.** m02's turn rows carry D-130's `s4_hold` field, and m03's MOVEs come from `loop_break`.
- **Effect on `useful_outcomes`:** `NOT_COMPUTABLE`. No session has closed since the restart, and T-1 found that m02 and m03 have no affordable role work while energy is pinned near 0, so idle WAITs are expected.

## Canary pins retired (16:40 to 16:46Z)

- **Authorization:** the owner's words, verbatim: "Yes, retire the pins". The question was "Retire the canary pins so m01, m04, m05 and m06 also run main?". It is recorded in the state machine (`APPROVED`, 2026-12-08T16:40:27Z).
- **Nothing unique was lost.** Each drop-in held only a code pin, and each pinned version's files match an older commit on `main`'s first-parent history (git blob ids compared):
  - m01: overlay = `67f5f9f`;
  - m04: `04f29a1`;
  - m05: venv = `6909e70`;
  - m06: `550450e`.
- **Steps:**
  1. Copy each `90-*canary.conf` to `~/backups/canary-dropins.20261208/`, then remove it. m03's `psr1-independent.conf` stays.
  2. `systemctl --user daemon-reload`. All four units then showed no drop-ins and `ExecStart` on the shared venv.
  3. `UNITS="noema-player@m01 noema-player@m04 noema-player@m05 noema-player@m06" deploy/rolling-restart.sh --apply`. Each unit took a fresh turn, then `done`.

| Unit | PID | Start (PST) | Restarts | `noema_orin` | `noema-client` | `PYTHONPATH` |
|---|---:|---|---:|---|---|---|
| noema-player@m01 | 3315497 | 08:40:44 | 0 | shared venv, `main` | 0.3.6 | unset |
| noema-player@m02 | 3307005 | 08:28:19 | 0 | shared venv, `main` | 0.3.6 | unset |
| noema-player@m03 | 3307781 | 08:29:19 | 0 | shared venv, `main` | 0.3.6 | unset |
| noema-player@m04 | 3316058 | 08:41:30 | 0 | shared venv, `main` | 0.3.6 | unset |
| noema-player@m05 | 3317158 | 08:42:56 | 0 | shared venv, `main` | 0.3.6 (was 0.3.3 in its own venv) | unset |
| noema-player@m06 | 3318462 | 08:44:36 | 0 | shared venv, `main` | 0.3.6 | unset |
| noema-maint-patrol | 3311440 | 08:35:05 | 0 | shared venv, `main` | 0.3.6 | unset |
| noema-dashboard | 3306121 | 08:27:11 | 0 | shared venv, `main` | 0.3.6 | unset |

After the restart, up to 16:46Z, all with 0 tracebacks (`TELEMETRY`):

| Unit | Turns | Actions | Sources |
|---|---:|---|---|
| m01 | 5 | MOVE 4, WAIT 1 | planner 5 |
| m04 | 4 | INSPECT 4 | planner 4 |
| m05 | 2 | WAIT 1, MOVE 1 | planner 2 |
| m06 | 1 | WAIT 1 | idle_skip 1 |

MemAvailable was 2,039,260 kB. The canary source directories (`~/noema-m01-qualification.7td2S5`, `~/noema-route-04f29a1.czQx19`, `~/noema-formation-qual.Pt0oJ6` and `~/noema-closed-route-550450e.dfqy815l`) are still on disk for rollback.

To restore a pin, copy its file back from the backup, then run `systemctl --user daemon-reload` and `UNITS=noema-player@mXX deploy/rolling-restart.sh --apply`.

## Rollback of the deploy

```bash
ssh -4 orin 'rsync -a --delete ~/backups/noema-orin-src.8e0726b.20261208/ ~/noema-orin-src/ && cd ~/noema-orin-src && ~/noema-players/.venv/bin/pip install --no-deps --force-reinstall .'
```

Then restart `noema-dashboard` and run `deploy/rolling-restart.sh --apply`. The installed code's dashboard stop path hands `shutdown()` to a thread, where the old one deadlocked until systemd's SIGKILL (90 s on this deploy). Its stop time has not been measured.
