"""Counts only: after each HARVEST, REPAIR and SUPPLY of m02 and m06, what did the next observation show?"""
import json
from collections import Counter
from pathlib import Path

from noema_orin.replay_eval import load_fleet

MEMBERS = {"m02": "quartermaster", "m06": "surveyor"}


def ents(obs):
    loc = (obs or {}).get("location") or {}
    return [e for e in (loc.get("entities") or (obs or {}).get("entities") or []) if isinstance(e, dict)]


def find(obs, target):
    return next((e for e in ents(obs) if e.get("entity_id") == target), None)


def cyc(a, b):
    ca, cb = (a or {}).get("cycle"), (b or {}).get("cycle")
    if not isinstance(ca, int) or not isinstance(cb, int):
        return "cycle_unknown"
    d = cb - ca
    return "same_cycle" if d == 0 else ("next_cycle" if d == 1 else "later_cycle")


out = {}
for member, data in load_fleet(Path.home() / "noema-players", roles=MEMBERS, stream=True).items():
    c = Counter()
    for t in data["turns"]:
        action = t.get("action") or {}
        verb = str(action.get("action") or "").upper()
        if verb not in ("HARVEST", "SUPPLY", "REPAIR"):
            continue
        o = t.get("outcome")
        res = "unknown" if o is None else ("accepted" if o.get("ok") is True else str(o.get("code") or "refused"))
        args = action.get("arguments") or {}
        obs, nxt = t.get("obs") or {}, t.get("next_obs")
        if verb == "HARVEST":
            target = action.get("target_id") or args.get("entity_id")
            amount = args.get("amount") or 1
            e = find(nxt, target) if nxt else None
            s = e.get("stock_amount") if e else None
            nb = ("no_next_obs" if nxt is None else "next_not_visible" if e is None else
                  "next_stock_unknown" if not isinstance(s, (int, float)) else
                  "next_below_amount" if s < amount else "next_covers_amount")
            c[f"HARVEST {res} | {nb} | {cyc(obs, nxt)}"] += 1
        elif verb == "REPAIR":
            target = action.get("target_id") or args.get("entity_id")
            e = find(nxt, target) if nxt else None
            cond = e.get("condition") if e else None
            nb = ("no_next_obs" if nxt is None else "next_not_visible" if e is None else
                  "next_condition_unknown" if not isinstance(cond, (int, float)) else
                  "next_condition_100" if cond >= 100 else "next_condition_below_100")
            c[f"REPAIR {res} | {nb} | {cyc(obs, nxt)}"] += 1
        else:
            who = args.get("player_id")
            offered = any(isinstance(a, dict) and str(a.get("action") or "").upper() == "SUPPLY"
                          and (a.get("target_id") == who or (a.get("arguments") or {}).get("player_id") == who)
                          for a in obs.get("affordances") or [])
            any_supply = any(isinstance(a, dict) and str(a.get("action") or "").upper() == "SUPPLY"
                             for a in obs.get("affordances") or [])
            c[f"SUPPLY {res} | recipient_{'offered' if offered else 'not_offered'} | "
              f"{'supply_affordances_present' if any_supply else 'no_supply_affordance'}"] += 1
    out[data["role"]] = dict(c.most_common(40))
print(json.dumps(out, sort_keys=True))
