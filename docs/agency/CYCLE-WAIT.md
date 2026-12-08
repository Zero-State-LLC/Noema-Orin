# Once-per-cycle WAIT (CW-1, #423; spec #422; D-132)

The hosted world commits a cycle only when every present Player has WAITed in it (RFC-0019; engine `acfac76`, `world-time.ts`). Only WAIT writes `wait_until_cycle`, so one accepted WAIT covers a Player for the cycle, whatever it does next. A resident that keeps acting without WAITing holds the clock for everyone. On 2026-12-08 m04 did exactly that: 56 planner turns at cycle 24670, and no WAIT.

With `NOEMA_CYCLE_WAIT=1`, a resident that has not WAITed in the current cycle WAITs once, after a grace. The flag defaults off, and with it off nothing changes.

## What it does

- **Confirmation.** A WAIT sent at cycle `c` counts as done when the next observation either:
  - shows a later cycle; or
  - shows cycle `c` and a `last_consequence` beginning `You wait`.

  Every WAIT counts, whatever chose it. The state lives in the process, so a restart starts fresh.
- **The forced WAIT.** The rule replaces the turn's proposal with WAIT when all of these hold:
  - the cycle has no confirmed WAIT;
  - the proposal is not already WAIT;
  - the resident has taken at least `NOEMA_CYCLE_WAIT_AFTER_TURNS` turns in this cycle (default 3);
  - at least `NOEMA_CYCLE_WAIT_MIN_SECONDS` have passed since it first saw this cycle (default 900);
  - WAIT is allowed and is not offered as unavailable.

  **The grace is a pace floor.** It bounds how long a resident can hold a cycle. It does not race the clock: faster cycles also bring spoilage, decay and access expiry sooner.
- **Where it runs.** After every existing guard, and before the advisory claim, so a forced WAIT never holds a claim.
- **Where it never runs.**
  - On re-entry (`ENTER_WORLD`).
  - On a turn that sends nothing.
  - Survival, charter and phase-2 turns are **not** exempt: a WAIT refuels.
- **Retries.** At most two forced WAITs per cycle. After that the cycle is left alone.

## Settings

| Variable | Values | Default |
|---|---|---|
| `NOEMA_CYCLE_WAIT` | `0` or `1` | `0` (off) |
| `NOEMA_CYCLE_WAIT_AFTER_TURNS` | Whole number, 0 to 50 | 3 |
| `NOEMA_CYCLE_WAIT_MIN_SECONDS` | Whole number, 0 to 86400 | 900 |

Any other value stops the resident at startup.

## Telemetry

All of it is `TELEMETRY`, and none of it is sent to the world.

- **Turn line.** A forced WAIT has `source: "cycle_wait"` and `cycle_wait_replaced`, the verb it replaced.
- **Transition rows.** A forced WAIT's row has `source: "cycle_wait"` and `replaced`, so CW-2 (#424) can measure displaced role work.
- **Session line.** A session line carries `cycle_wait` when any count is non-zero:
  - `forced`;
  - `confirmed`, forced WAITs that were confirmed;
  - `unconfirmed`, forced WAITs that were not confirmed.

## Turning it on

Turn it on for all seven fleet Controllers at once: m01 to m06 and `maint`. A single holdout gates everyone, so a one-resident canary cannot show an effect on the clock.

Rollout, measurement and the stop rule are in #425. Deploying and turning the flag on are owner gates.

`runtime-overrides.env` reaches the six residents only. `maint` reads its own `maint-overrides.env` instead (D-133, D-134), so turning the rule on means adding `NOEMA_CYCLE_WAIT=1` to both files, then one rolling restart of all seven units. `maint`'s transition log has been on since 2026-12-08 (D-134).

Before #434's fix, the dashboard's inference-mode toggle rewrote `runtime-overrides.env` with only `NOEMA_INFERENCE_MODE`. That dropped `NOEMA_CYCLE_WAIT`, `NOEMA_TRANSITION_LOG` and `NOEMA_CONSEQUENCE_SHADOW` at the next restart. Do not use the toggle until the fix is deployed. The deploy waits until CW-3's "after" window ends (D-135's sequencing rule).
