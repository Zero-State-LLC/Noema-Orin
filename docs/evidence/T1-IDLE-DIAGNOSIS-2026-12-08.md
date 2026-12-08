# T-1: why m02 and m03 get no role work (2026-12-08)

T-1 (#394) diagnoses why m02 and m03 get no role work, under the v1 SPEC's R1 (#393). Every read here was read-only: logs on the Orin over `ssh -4 orin` (aggregate counts only, no targets or message text), source in this repo, the Noema engine source, and one public `GET /v1/watch/live`. Nothing on the Orin or in the world was changed.

**Correction (second read, about 11:55Z).** The first version of this note said m03's WAITs were S4 WAITs. They are not.
- m03's turn lines show an empty hold (storage 16), so its idle goal is its supply verb HARVEST, which is out of stock.
- m03 runs `--independent-mode`. That mode has no world map (D-125), so the idle branch never routes. Each WAIT is a no-route WAIT.
- The two-room flip comes from the loop break's exit choice; see finding 4.
- m02's WAITs in room.civic-exchange are S4, as first written.

Both Controller causes now have a fixture and a fix (D-130, `tests/test_t1_idle_hold.py`).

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

**4. Two Controller causes keep the loop going.** (Turn shapes `OBSERVED` in the second read; each cause reproduced by a fixture in `tests/test_t1_idle_hold.py`.)

- **m02: the repeat guard walks it off S4 work.**
  - In `decide()`, `idle_skip` proposes WAIT when the room advertises a role verb that is unaffordable right now. This is rule S4: "WAIT refuels in place".
  - m02's turn lines in room.civic-exchange show CRAFT, CONVERT and RECHARGE blocked and its hold empty. That is S4.
  - The repeat guard exempts a refuel WAIT only when `source == "planner"` (D-065). The third WAIT in a row therefore triggers `loop_break`, and the planner's lockout-rest WAIT counts toward the three. The resident walks to the next room, which is what S4 was written to stop.
  - Each MOVE costs the 1 energy that the WAITs restored, so energy stays at 2 or below.
- **m03: the loop break without a world map.**
  - m03 runs `--independent-mode`, which sets `world_map = None` (D-125).
  - The idle branch routes toward the goal room only with a map (D-044), so every idle turn is a no-route WAIT.
  - `_loop_break_move` picks the least recently seen exit from the map. Without a map it took `sorted(exits)[0]`, the alphabetically first direction, every time.
  - From room.civic-exchange that exit leads to the archive, and from the archive the only way out leads back. m03 never saw a third room.

**5. m02's pre-restart fallbacks are history.** All 4,936 `fallback` turns in m02's log predate the 2026-12-07 restart. That code no longer runs, so their cause is `NOT_COMPUTABLE` (`docs/evidence/BOX-VERIFICATION-2026-12-08.md`).

## What this means

The binding constraints are on the world side: a slow cycle clock that gates RECHARGE, harvest nodes with no stock, a missing regional material and an empty treasury. With them in place, m02 and m03 have no affordable role work in the rooms they can reach.

The Controller's WAIT, WAIT, MOVE loop is real, and it wastes energy. The owner approved fixing it (D-130):
- **m02.** An S4 WAIT now holds for up to `NOEMA_S4_HOLD_TURNS` WAITs in a row in one room (default 6) before the guards may walk it off. A value of 2 or less restores the old behaviour.
- **m03.** Without a map, the loop break now takes the exit to the room this session stood in longest ago, or never, so m03 explores instead of flipping between two rooms.

Neither fix creates role work the world does not offer. Their effect on `useful_outcomes` stays `NOT_COMPUTABLE` until a resident runs them.

The model is not asked for these turns because no selectable role verb is on offer. The low model share for m02 and m03 is therefore a consequence of the world state, not a model failure.

## Follow-ups

- **Noema, owner (work order §8.7).** Check whether a 3-cycle `RECHARGE_COOLDOWN_CYCLES` is intended at the current cycle rate, and why HARVEST stock and the treasury stay empty. That is world design in a different repository, so nothing here changes it.
- **T-7 GoalPlanner (#400).** "Get the regional material for CRAFT" and "go where HARVEST stock exists" are goals the deterministic planner never forms. They are good test cases for goal proposals that cite blocked affordances.
- **Deploying D-130 (owner gate).** Restart the residents on the merged code. Then count the `s4_hold` turn lines and the distinct rooms m03 visits.
- **Routing in independent mode (owner).** m03 still never routes toward a goal room, because D-044 routing needs a map. A private, per-resident map would restore it without shared state. That changes what independent mode keeps, so it is left for the owner.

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
