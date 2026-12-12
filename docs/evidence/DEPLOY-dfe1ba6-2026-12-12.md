# Deploy receipt: `main` at `dfe1ba6` (D-160, D-163, D-164), 2026-12-12

This deploys three Controller changes, after the #355 soak and before flag 1 (D-167):
- **D-160 (#496).** Copied engine rules live in `engine_rules.py`, and the adapter trusts the engine's REFINE and CONVERT `available`.
- **D-163 (#504).** A COMMEMORATE or REMEDIATE names its memory in `scar_id`. It narrows D-162 (#502).
- **D-164 (#508).** A cut-off HTTP response ends the session, not the process.

- **Evidence label.** These are `OBSERVED` deployment facts: installed bytes, process identity and unit state. Turn counts are `TELEMETRY`. Nothing here measures the changes' effect.
- **Authorization.**
  - D-135's standing grant covers deploying merged `main` with every new flag off.
  - The owner chose the timing: "Yes, count it" (D-167), on the recommended path of deploying in the gap after the soak and then starting flag 1.
- **Captured.** 2026-12-12, 04:15 to 04:37Z, by an attended session over `ssh orin`. That alias now runs over the Mac-to-Orin cable (D-166).
  - **Secrets.** No env file or token was printed.
  - **Process environments.** Only line counts were read, for `NOEMA_CYCLE_WAIT=1`, `NOEMA_INFERENCE_SCHEDULER=` and `PYTHONPATH=`.

## What was deployed

| Item | Before | After |
|---|---|---|
| Source (`~/noema-orin-src`) | `2a64f33` | `dfe1ba6`, `main` after #511. `rsync -rc` changed 43 files and deleted none |
| Installed `noema_orin` (package digest, runbook 2a) | `6d62a5f179a4ec7bf1ef1e6c79b0a580499f5a6218a4d717eb0eb133d084f723` (`2a64f33`'s) | `0d9607f99581daa9902e64f81a3826bf5418076a64e30bae13fbc8fb3276d12e` (`dfe1ba6`'s, the same from `git archive` on the Mac and from the wheel) |
| How it was installed | — | A wheel built on the Mac with `uv build --wheel --offline`, then `pip install --no-index --no-deps --force-reinstall` on the Orin. Nothing was downloaded |
| `noema-client` | 0.3.7 | unchanged |
| `NOEMA_CYCLE_WAIT` | `1` in every unit (D-150) | unchanged: `1` in all 7 running processes |
| v1 flags, `NOEMA_SCHED_*` | unset | unset: no `NOEMA_INFERENCE_SCHEDULER=` line in any process |
| `deploy/jetson/archive-transitions.py` (D-157 timer) | `5f8a933e…` | unchanged: the Orin's copy already equalled `main`'s |

**The source change, `2a64f33` to `dfe1ba6`, in `src/`:**
- one file added, `engine_rules.py`;
- eight changed: `institutional.py`, `orin_adapter.py`, `outcome_memory.py`, `players.py`, `receipts.py` (a comment only, D-161), `rsi.py` and `strategy.py`;
- none deleted.

Outside `src/` are the D-157 and D-158 archive files, which were already on the Orin, plus docs and tests.

### The wheels

| Wheel | Built from | sha256 | Package digest |
|---|---|---|---|
| `~/backups/wheel-2a64f33/noema_orin-0.0.1-py3-none-any.whl` (rollback, from D-156) | `2a64f33` | unchanged | `6d62a5f1…d084f723` (rebuilt offline on the Mac to check) |
| `~/backups/wheel-dfe1ba6/noema_orin-0.0.1-py3-none-any.whl` | `dfe1ba6` | `f8abd3909f1ae94d9dee2d65d0921422cd5bc529ffee287e8a4ba676a309d5c7` | `0d9607f9…3276d12e` |

## Steps, in order (UTC)

1. **Pre-check (about 04:16Z), read-only.** Every item passed:
   - the installed digest equalled `2a64f33`'s;
   - all 7 units were active;
   - no unit had a code pin; m03's `psr1-independent.conf` is expected;
   - no process set `PYTHONPATH`;
   - no roll was running;
   - the client was 0.3.7;
   - `MemAvailable` was 2.16 GB, near the 2.2 GB plateau of [ORIN-MEMORY-2026-12-11.md](ORIN-MEMORY-2026-12-11.md);
   - 300 GB was free.
2. **Backups.** `~/backups/noema-orin-src.2a64f33.20261212` (8.4 MB) and `~/backups/noema_orin-site.2a64f33.20261212` (3.2 MB). `diff -rq` found both equal to what they copied.
3. **Sync and install.**
   - The rsync changed 43 files and deleted none.
   - After the wheel install, the installed digest is `0d9607f9…`.
   - `players.py` holds `_is_transport_drop`, and `engine_rules.py` is present.
4. **Restart.**
   - At 04:19:44Z: `noema-dashboard`, then `deploy/rolling-restart.sh --apply` over all 7 units. The log marks are `~/backups/log-marks.20261212T041944Z`.
   - The roll reached `done` with 7 `took a turn` by 04:27:09Z.

## Checks after the roll (04:27Z)

- **Units.** All 7 are active on new PIDs: m01 1848245, m02 1848842, m03 1849514, m04 1849953, m05 1850894, m06 1851964, maint 1852546.
- **Restarts.** `NRestarts` is 0 in every unit.
  - m06 and maint-patrol had 1 each from the soak (D-164). systemd zeroes the counter on a deliberate restart, so flag 1 starts from 0 everywhere.
- **Errors since the log marks.** `Traceback` 0 and `memory_error` 0 in every unit.
- **Turns since the log marks.** m01 7, m02 7, m03 17, m04 7, m05 7, m06 8, maint 7.
- **The rest.** The `maint` unit matches the repo, and `noema-dashboard` is active.
- **Resources.** `MemAvailable` was 2.42 GB.

## Rollback

Use the runbook's 2g, with this deploy's backups:
```bash
rsync -rc --delete ~/backups/noema-orin-src.2a64f33.20261212/ ~/noema-orin-src/
~/noema-players/.venv/bin/pip install --no-index --no-deps --force-reinstall ~/backups/wheel-2a64f33/noema_orin-*.whl
systemctl --user restart noema-dashboard
cd ~/noema-orin-src && nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.rollback.$(date -u +%Y%m%dT%H%M%SZ).log 2>&1 < /dev/null &
```

## Not measured here

- **D-163's effect.** Whether m01's COMMEMORATEs now reach the scar they name is read from refusal counts after a day of turns.
- **D-164's effect.** It shows only when a command response is cut off: a `transport_drop` line where there used to be a restart.
