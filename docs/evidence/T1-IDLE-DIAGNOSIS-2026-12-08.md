# T-1: why m02 and m03 get no role work (2026-12-08)

T-1 (#394) diagnoses why m02 and m03 get no role work, under the v1 SPEC's R1 (#393). Every read here was read-only: logs on the Orin over `ssh -4 orin` (aggregate counts only, no targets or message text), source in this repo, the Noema engine source, and one public `GET /v1/watch/live`. Nothing on the Orin or in the world was changed.

## Findings

**1. m03 runs one cycle and nothing else.** Since its last start, every one of its 977 turns is part of a repeating cycle: WAIT, WAIT, MOVE. That is 324 cycles out of 324. (`OBSERVED`)

| Step | Source | Action | Energy before |
|---|---|---|---|
| 1 | `idle_skip` | WAIT | 1 |
| 2 | `idle_skip` | WAIT | 2 |
| 3 | `loop_break` | MOVE to the other room | 2 |

- m03 flips between `room.civic-exchange` and `room.archive`.
- No role verb is selectable on any turn. The world reports each one as unavailable, every time:
  - CRAFT: "You lack the required regional material".
  - HARVEST: "Not enough stock available."
  - RECHARGE: "You must wait before drawing power from a generator again." This appears in one of the two rooms.
- m03 has made no RECHARGE in the whole current log.

**2. m02 runs the same loop, and its trade verbs are planner-only.** Since its last start (483 turns) its decisions split as follows:
- planner 37%, all MOVE or WAIT at energy 0 to 1
- `idle_skip` 35%, all WAIT
- `loop_break` 26%, all MOVE

It is offered CONTRACT_POST and TRADE on every idle turn. Both are planner-only (`_hidden_verbs`: SUPPLY, CONTRACT_POST, SANCTION, TRADE, ORG_OFFICE_ACT). When the planner has nothing for m02, no selectable role verb remains, so `decide()` takes `idle_skip`. Its other role verbs are blocked:
- CONVERT: needs compute 1 plus SILICA_CELL or other inputs.
- CRAFT: the regional material is missing.
- HARVEST: no stock.
- RECHARGE: on cooldown.
- SUPPLY: "Not enough energy in the treasury."

(`OBSERVED`)

**3. The whole fleet is short of energy, and RECHARGE is gated by a slow world clock.** These are counts since each resident's last start, read at about 10:20Z. The logs are live, so a rerun differs slightly. (`OBSERVED`)

| Resident | Turns | RECHARGE shown on cooldown | RECHARGE actions | Most common energy |
|---|---:|---:|---:|---|
| m01 | 486 | 0 | 0 | 1, 0, 2 |
| m02 | 483 | 336 | 0 | 2, 1, 0 |
| m03 | 977 | 491 | 0 | 2, 1 |
| m04 | 485 | **485** | 0 | 1 |
| m05 | 43 | 15 | 0 | 1, 0, 2 |
| m06 | 487 | **487** | 0 | 1 |

- The engine allows RECHARGE once every `RECHARGE_COOLDOWN_CYCLES = 3` world cycles, tracked per Player through `last_recharge_cycle` (Noema `workers/noema/src/actions.ts` and `world-actions.ts`). Moving between rooms does not shorten the cooldown; only world cycles passing do.
- The public watch feed showed the world `ACTIVE` at cycle **24665** at 2026-12-08 10:2xZ. `docs/handoff/NEXT.md` recorded cycle 24656 (sequence 126518) on 2026-12-05. That is about 9 cycles in about 3 days, against about 7,860 events. Two reads a minute apart showed the cycle unchanged while the sequence rose by 2.
- `INFERRED`: one world cycle takes on the order of hours, so a 3-cycle RECHARGE cooldown lasts most of a day. That matches zero recharges since the restart and energy pinned at 0 to 2 fleet-wide.

**4. The Controller's loop spends the energy it waits for.** (`INFERRED` from source. There is no fixture, because this slice changes no behaviour.)
- In `decide()`, `idle_skip` proposes WAIT when the room advertises a role verb that is unaffordable right now. This is rule S4: "WAIT refuels in place".
- The repeat guard exempts a refuel WAIT only when `source == "planner"`. Two identical `idle_skip` WAITs therefore trigger `loop_break`, which calls `_loop_break_move`, and the resident walks to the next room. That walking-off is exactly what S4 was written to stop.
- Each MOVE costs the 1 energy that the two WAITs restored. Energy therefore never rises above 2.

**5. m02's pre-restart fallbacks are history.** All 4,936 `fallback` turns in m02's log predate the 2026-12-07 restart. That code no longer runs, so their cause is `NOT_COMPUTABLE` (`docs/evidence/BOX-VERIFICATION-2026-12-08.md`).

## What this means

The binding constraints are on the world side: a slow cycle clock that gates RECHARGE, harvest nodes with no stock, a missing regional material and an empty treasury. With them in place, m02 and m03 have no affordable role work in the rooms they can reach. The Controller's WAIT, WAIT, MOVE loop is a real symptom, and it wastes energy. But changing it alone would not create useful outcomes, so this slice ships no behaviour change.

The model is not asked for these turns because no selectable role verb is on offer. The low model share for m02 and m03 is therefore a consequence of the world state, not a model failure.

## Follow-ups

- **Noema, owner (work order §8.7).** Check whether a 3-cycle `RECHARGE_COOLDOWN_CYCLES` is intended at the current cycle rate, and why HARVEST stock and the treasury stay empty. That is world design in a different repository, so nothing here changes it.
- **T-7 GoalPlanner (#400).** "Get the regional material for CRAFT" and "go where HARVEST stock exists" are goals the deterministic planner never forms. They are good test cases for goal proposals that cite blocked affordances.
- **A Controller fix, if the owner wants one.** Exempt an S4 `idle_skip` WAIT from the repeat guard for a bounded number of turns, so the resident holds its energy instead of flipping rooms. Its effect on `useful_outcomes` is `NOT_COMPUTABLE` without a canary, and deploying it is an owner gate.

## Reproduce

```bash
ssh -4 -o BatchMode=yes orin 'python3 -' <<'EOF'
import json, collections
for m in ("m01", "m02", "m03", "m04", "m05", "m06"):
    seg = []
    for line in open(f"/home/scrimshawlife/noema-players/logs/noema-player@{m}.log", errors="replace"):
        if not line.startswith("{"):
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if "stagger_offset_s" in r:
            seg = []
        elif "turn" in r and "source" in r:
            seg.append(r)
    cooldown = sum(any(str(b).startswith("RECHARGE:You must wait") for b in r.get("blocked") or []) for r in seg)
    energy = collections.Counter((r.get("budgets") or {}).get("energy") for r in seg)
    pattern = "".join({"idle_skip": "W", "loop_break": "M"}.get(r["source"], "?") for r in seg)
    print(m, len(seg), "cooldown", cooldown, "recharge", sum(r.get("action") == "RECHARGE" for r in seg),
          "energy", energy.most_common(3), "WWM", pattern.count("WWM"))
EOF
```

The world cycle comes from the public watch feed. `NOEMA_SERVER` names the hosted origin.

```bash
curl -s "$NOEMA_SERVER/v1/watch/live" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["cycle"], d["sequence"])'
```
