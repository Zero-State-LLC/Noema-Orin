# Spec: once-per-cycle WAIT (cycle quorum)

Status: CW-1 (#428) and CW-2 (#429) merged on 2026-12-08; CW-3 (#425) is owner-gated. Spec #422, intent D-132, which takes option A of `docs/handoff/DECISION-BRIEF-2026-12-08.md` §1. Baseline `a9eed30` (main, 2026-12-08).

This is Controller-local work. It adds no world verb, contract field or authority: WAIT is an existing verb, used as RFC-0019 intends. The hosted Gateway, Durable Objects and Postgres keep their authority, and nothing here changes Noema or Noema-Specs.

## Problem

The world clock moves only as fast as the slowest present Player's next WAIT. While a fleet Controller keeps acting without WAITing, nobody's RECHARGE cooldown runs out and no HARVEST stock regenerates. That is the energy starvation that T-1 (#394, D-130) diagnosed.

## Starting state

### Engine facts

`OBSERVED` in Noema engine source at `acfac76`.

- **What advances the clock.**
  - `World.cycle` has one hosted writer, `commitCycleIfReady` (`workers/noema/src/world-time.ts`).
  - It advances the cycle by one only when every present Player has `wait_until_cycle > cycle`.
  - "Present" means entered, and seen within `PRESENCE_IDLE_MS` (30 min, `ops.ts:58`).
- **Only WAIT counts.**
  - Only the WAIT handler writes `wait_until_cycle = cycle + 1`.
  - Only the WAIT handler calls `commitCycleIfReady` (`world-actions.ts:3075-3084`).
  - So **one accepted WAIT per cycle is enough** for a Player. A later non-WAIT action in the same cycle does not undo it.
  - The cycle commits on the WAIT of the last present Player to WAIT.
- **Any action refreshes presence** (`ensurePlayer`, `world-actions.ts:972-999`). A Controller that keeps acting and never WAITs holds the cycle for every present Player. A Controller that stops acting drops out of presence after 30 min.
- **What a WAIT gives.** It restores attention +2 and compute +4, and energy through lockout rest or cargo fuel. A WAIT costs nothing (`COSTS.WAIT = {}`, `actions.ts:478`).
- **What depends on the cycle.**
  - RECHARGE needs 3 cycles since the last recharge (`RECHARGE_COOLDOWN_CYCLES`, `actions.ts:443`).
  - Node stock regenerates 1 per committed cycle.

### The fleet today

`TELEMETRY`, from the fleet's transition logs (`<member>/mind/transitions.jsonl`, which carry `ts`, `cycle`, `action` and `source`). The fleet is seven Controllers: m01 to m06 and the maintenance patrol (`maint`).

- At cycle 24670, from 17:21Z to at least 18:26Z, **m04 took 56 turns and none was a WAIT**: 55 INSPECT of memorials in `room.civic-exchange` and 1 REPAIR, all from the planner.
- The other six fleet Controllers WAITed in that cycle.
- Since 14Z, every acting resident WAITed in 5 of 6 cycles.
- Cycles went from 24665 to 24670 between 16:27Z and 17:21Z, then stopped.
- After an accepted WAIT, the next observation's `last_consequence` begins `You wait.` That held in 59 of m05's 60 logged WAITs; the 60th showed a LOOK's consequence.

**Not computable from this side.** Whether Players outside the fleet are present and not WAITing.

## Behaviour contract

### R1. Know whether this cycle's WAIT is done

Each Controller keeps, in process, the last cycle for which its WAIT is confirmed.

- **When a WAIT is confirmed.** A WAIT sent while the observed cycle is `c` is confirmed for `c` when the next observation either:
  - shows a cycle greater than `c`; or
  - shows cycle `c` and a `last_consequence` that begins `You wait`.
- **Every WAIT counts,** not only the ones this rule forces: planner, `idle_skip`, `pending_wait`, `loop_break` and the rest.
- **Nothing is stored across restarts.** A restart starts with no confirmed cycle. At worst that means one extra WAIT.
- **No world reads.** The rule reads only the observation the Controller already receives.

### R2. Force at most one WAIT per cycle, after a grace

- **The flag.** The rule acts only when `NOEMA_CYCLE_WAIT=1`. The default is off, and with it off behaviour is unchanged.
- **When it fires.** With the flag on, the observed cycle `c` an integer and no confirmed WAIT for `c`, the rule replaces the turn's final proposal with WAIT when all of these hold:
  - the proposal is not already a WAIT;
  - this Controller has taken at least `NOEMA_CYCLE_WAIT_AFTER_TURNS` turns since it first observed `c` (default 3);
  - at least `NOEMA_CYCLE_WAIT_MIN_SECONDS` have passed since it first observed `c` (default 900);
  - WAIT is allowed (`allowed`, when set, includes WAIT) and is not offered as unavailable.
- **The grace is a pace floor.**
  - The two thresholds bound how long a fleet Controller can hold a cycle: about 15 minutes by default.
  - They do not try to run the clock as fast as possible. Faster cycles also bring cycle-denominated costs sooner: spoilage, decay, presence pressure and access durations.
  - Revisit the 900 s default once the engine owners say what cycle rate is intended (brief §1, the question to Noema).
- **Where it applies.** After every existing guard (repeat guard, loop break, S4 hold, `pending_wait`, the D-066 guard) and **before** the advisory claim. So a forced WAIT never holds a claim.
- **Where it never applies.**
  - `reenter`, which is ENTER_WORLD. A WAIT before entering is refused.
  - A turn on which the Controller sends nothing, such as the phase-2 abstain. That Controller drops out of presence on its own.
- **No exemptions.**
  - Survival mode is not exempt. A WAIT refuels, so it helps a resident near its energy floor. (The brief's "unless in survival" was wrong for this reason.)
  - Charter, steward and phase-2 turns are not exempt either.
- **Bounded retries.** At most two forced WAITs per cycle. If the second is not confirmed, the rule stops forcing for that cycle and counts `cycle_wait_unconfirmed`.

### R3. Configuration fails closed

- `NOEMA_CYCLE_WAIT` accepts `0` or `1`.
- `NOEMA_CYCLE_WAIT_AFTER_TURNS` is a whole number from 0 to 50.
- `NOEMA_CYCLE_WAIT_MIN_SECONDS` is a whole number from 0 to 86400.
- Any other value stops the Controller at startup, as `NOEMA_S4_HOLD_TURNS` does (D-130).

### R4. Telemetry, not canonical evidence

- **A forced WAIT** has turn source `cycle_wait`. Its turn line carries `cycle_wait_replaced`, the verb it replaced.
- **Session counters:** `cycle_wait` (forced), `cycle_wait_confirmed` (forced and confirmed) and `cycle_wait_unconfirmed`.
- **Labels.** All of these are `TELEMETRY`. None is sent to the world.

### R5. Measure by time windows, fleet-wide

The rule works only when every fleet Controller runs it. A single holdout gates everyone, so a one-resident canary cannot show an effect on the clock. The measures come from transition logs over equal wall-time windows before and after, with restart windows excluded:

| # | Measure | Notes |
|---|---|---|
| M1 | Cycles committed per 24 h, and the longest wall time any cycle was held | |
| M2 | WAIT coverage: the share of cycles in which every acting fleet Controller has a confirmed WAIT | `share` counts WAITs by the cycle the Controller saw. A WAIT sent just as a cycle commits covers the next cycle. `late_waits` (`INFERRED`) lists holdouts whose member sent a confirmed WAIT under the previous cycle after that cycle's last first-WAIT, and gives the share that counts them |
| M3 | Accepted RECHARGE and HARVEST per 24 h | From the outcome rows |
| M4 | Cost: forced WAITs as a share of fleet turns, and the share of turns whose replaced verb was role work | |
| M5 | Median energy per resident at session end | |

**Success.** Re-derived after CW-3's window (D-153, 2026-12-11):
- M1 rises, and no cycle is held longer than twice `NOEMA_CYCLE_WAIT_MIN_SECONDS` by a fleet Controller;
- M2, counting late WAITs (`late_waits`), reaches at least 98% of cycles. The first window's target was 100%. But every one of CW-3's holdout cycles committed anyway, so a holdout measures nothing that holds the clock: M1's hold limit does that. CW-3 reached 0.9892;
- M3 rises;
- forced WAITs stay at or below 5% of fleet turns, and displaced role work at or below 2%.

A cycle held by a Player outside the fleet is reported `NOT_COMPUTABLE`, not as a failure of the rule.

**Stop.** Set `NOEMA_CYCLE_WAIT=0` and restart if any of these happens:
- a Controller raises;
- displaced role work exceeds 2% of turns for 6 hours;
- the owner says stop.

## Out of scope

- Engine constants, RFC-0128 (`player-tempo/1.0`) and any change in Noema or Noema-Specs.
- A nudge WAIT for when every fleet Controller has WAITed but the last present holdout went idle without WAITing. The fleet's ordinary WAITs cover this today. Revisit if M1 shows held cycles with M2 at 100%.
- **Why m04 INSPECTs memorials in a loop.** That is a planner bug with its own issue, #426. This rule bounds its effect on the clock but does not fix it.

## Tickets

| Ticket | Scope | Blocked by |
|---|---|---|
| CW-1 (#423) | R1 to R4 in `OrinAdapter.decide()`, fixtures first | None |
| CW-2 (#424) | A measurement script for M1 to M5 over two wall-time windows, with fixtures | None |
| CW-3 (#425) | Rollout. Deploy with the flag off, then the owner approves the flag fleet-wide for all seven Controllers; 24 h before/after receipt under `docs/evidence/`. Each live step is an owner gate. | #423, #424 |
