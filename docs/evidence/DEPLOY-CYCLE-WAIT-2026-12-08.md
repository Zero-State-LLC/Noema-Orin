# Deploy receipt: `main` with the cycle-wait rule off, 2026-12-08

CW-3 (#425) step 1: deploy `main` with CW-1 (#428) and CW-2 (#429) to the Orin, with `NOEMA_CYCLE_WAIT` unset, so that turning the rule on later is a config change and one rolling restart. Recorded in D-133.

- **Evidence label:** `OBSERVED` deployment facts (process identity and installed bytes). Turn lines are `TELEMETRY`. Nothing here proves world progress or a change in `useful_outcomes`.
- **Authorization:** the owner's words, verbatim: "Yes, deploy main". The question was "Deploy main to the Orin with NOEMA_CYCLE_WAIT off?". It is recorded in the repo state machine (`APPROVED`, 2026-12-08T19:45:58Z).
- **Captured:** 2026-12-08, 19:46 to 19:58Z, over `ssh -4 -o BatchMode=yes orin` (stdin from `/dev/null`). No env file or token was printed; env files were read for key names only.

## What was deployed

| Item | Before | After |
|---|---|---|
| Source (`~/noema-orin-src`) | `da8b032` | `1114be6`, `main` with CW-1 and CW-2. `rsync -rc` changed 16 files (the docs from #420 and #421, and everything from #427 to #429) and deleted nothing. |
| Installed `noema_orin` | sha256 of all 83 `.py`, `.js`, `.html` and `.css` files equals `da8b032`'s | sha256 of all 84 files equals `1114be6`'s. The four that differ from `da8b032` are `orin_adapter.py`, `players.py`, `transitions.py` and the new `cycle_rate.py`. |
| `noema-client` | 0.3.6 | 0.3.6 (unchanged) |
| Unit files and drop-ins | — | unchanged. `deploy/` has no change since `da8b032`. |
| `NOEMA_CYCLE_WAIT*` | in no unit's process environment, and not in `runtime-overrides.env` | unchanged. With no setting, `cycle_wait_config({})` on the Orin returns `CycleWait(enabled=False, after_turns=3, min_seconds=900)`. |
| `runtime-overrides.env` keys | `NOEMA_CONSEQUENCE_SHADOW`, `NOEMA_TRANSITION_LOG` | unchanged |
| v1 flags | unset | unset |

Steps, in order:
1. **Check.** The installed package matched `da8b032` file for file (83 files). Every unit was active with 0 restarts. MemAvailable was 3,642,560 kB.
2. **Back up** to `~/backups/noema-orin-src.da8b032.20261208` (source, 7.2 MB) and `~/backups/noema_orin-site.da8b032.20261208` (installed package, 2.9 MB). `diff -rq` found both equal to what they copied.
3. **Sync** `git archive 1114be6` to `orin:noema-orin-src/` with `rsync -rc`.
4. **Install:** `~/noema-players/.venv/bin/pip install --no-deps --force-reinstall .` exited 0.
5. **Dashboard restart** at 19:46:55Z, before the residents. It took 0.46 s (this morning's took 90 s).
6. **Residents:** `deploy/rolling-restart.sh --apply` under `nohup`, on its default seven units, from 19:47:00Z. Its log is `~/backups/rolling-restart.1114be6.20261208T194700Z.log`.

## Which code each unit runs (`OBSERVED`, 19:56Z)

The table resolves `import noema_orin` with each process's own `argv[0]`, cwd and `PYTHONPATH`. It also hashes the `orin_adapter.py` that the import finds. `1114be6`'s copy starts `b0c12dcbe1c4`.

| Unit | PID | Start (PST) | Restarts | `noema_orin` | `orin_adapter.py` | `noema-client` | `NOEMA_CYCLE_WAIT*` in env |
|---|---:|---|---:|---|---|---|---|
| noema-dashboard | 3428567 | 11:46:55 | 0 | shared venv | `b0c12dcbe1c4` | 0.3.6 | none |
| noema-player@m01 | 3428682 | 11:47:01 | 0 | shared venv | `b0c12dcbe1c4` | 0.3.6 | none |
| noema-player@m02 | 3429301 | 11:47:51 | 0 | shared venv | `b0c12dcbe1c4` | 0.3.6 | none |
| noema-player@m03 | 3430333 | 11:49:10 | 0 | shared venv, `--independent-mode` | `b0c12dcbe1c4` | 0.3.6 | none |
| noema-player@m04 | 3431034 | 11:50:06 | 0 | shared venv | `b0c12dcbe1c4` | 0.3.6 | none |
| noema-player@m05 | 3431571 | 11:51:21 | 0 | shared venv | `b0c12dcbe1c4` | 0.3.6 | none |
| noema-player@m06 | 3432217 | 11:52:54 | 0 | shared venv | `b0c12dcbe1c4` | 0.3.6 | none |
| noema-maint-patrol | 3432857 | 11:54:44 | 0 | shared venv | `b0c12dcbe1c4` | 0.3.6 | none |

`PYTHONPATH` is unset in every unit.

## After the restart (`TELEMETRY`)

- **Rolling restart.** `rolling-restart.sh --apply` logged a fresh turn from each of the seven units, then `[rolling-restart] done` at 19:56:26Z.
- **Dashboard.** `GET /?kiosk=1` and `/api/operator` both answered 200 on `127.0.0.1:8787`, with `Content-Security-Policy` and `X-Frame-Options: DENY`. `noema-dashboard-kiosk` (a system unit) stayed active and was not restarted.
- **Untouched units.** `noema-llama-server` and `noema-embed-server` kept their PIDs (3219861 and 2630693), with 0 restarts.
- **MemAvailable:** 3,675,492 kB at 19:56Z, against 3,642,560 kB before.
- **Turns since each unit's restart,** counted from the old process's `SIGTERM` session line to 19:56:55Z, all with 0 tracebacks:

| Unit | Turns | Actions | Sources |
|---|---:|---|---|
| m01 | 8 | MOVE 6, WAIT 2 | planner 8 |
| m02 | 7 | WAIT 6, MOVE 1 | idle_skip 6, loop_break 1 |
| m03 | 12 | WAIT 8, MOVE 4 | idle_skip 8, loop_break 4 |
| m04 | 6 | INSPECT 6 | planner 6 |
| m05 | 4 | MOVE 2, ORG_OFFICE_ACT 1, WAIT 1 | planner 4 |
| m06 | 3 | WAIT 3 | idle_skip 3 |
| maint | 1 | WAIT 1 | idle_skip 1 |

- **The rule is off.** No turn line has source `cycle_wait` or a `cycle_wait_replaced` field. None of the last 200 transition rows of m01 to m06 carries `replaced`.
- **The clock** (CW-2's `scripts/cycle_rate.py`, run on the Orin from 19:56:30Z). Cycle 24670 is still open, held 11,787 s so far. m01, m02, m03, m05 and m06 have WAITed in it. m04 has not: it is still in the INSPECT loop of #426. `maint` writes no transition log, so the script lists it under `members_without_logs`.
- **Effect on `useful_outcomes` or the clock:** none expected and none claimed. With the rule off, the new code changes no decision.

## Found during the deploy

The `maint` unit loads `maint.env` and `memory-sync.env`. It does not load `runtime-overrides.env`, which the dashboard writes for the residents (D-077). The installed unit equals `deploy/systemd/noema-maint-patrol.service`. So:

- a flag set in `runtime-overrides.env` reaches m01 to m06 and not `maint`. #425's step 3 as written would leave `maint` without the rule;
- for the same reason `maint` writes no transition log, so the "before" and "after" windows cannot see its WAITs.

`maint` needs its own path for both settings, kept apart from the residents' as OPERATIONS.md requires. See D-133.

## Rollback

```bash
# on the Orin, from the backups above
rsync -rc --delete ~/backups/noema-orin-src.da8b032.20261208/ ~/noema-orin-src/   # --delete drops the files #427 to #429 added
cd ~/noema-orin-src && ~/noema-players/.venv/bin/pip install --no-deps --force-reinstall .
systemctl --user restart noema-dashboard
nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.rollback.log 2>&1 < /dev/null &
```
