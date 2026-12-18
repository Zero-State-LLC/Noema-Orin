"""Counts only: what each refused (and accepted) HARVEST, SUPPLY and REPAIR of m02 and m06 saw when it was chosen.

Buckets of the decision's own observation; no IDs, targets, text or numbers beyond bucket labels.
"""
import json
from collections import Counter
from pathlib import Path

from noema_orin.replay_eval import load_fleet

MEMBERS = {"m02": "quartermaster", "m06": "surveyor"}


def ents(obs):
    loc = (obs or {}).get("location") or {}
    return [e for e in (loc.get("entities") or (obs or {}).get("entities") or []) if isinstance(e, dict)]


def affordance(obs, verb, target):
    for a in (obs or {}).get("affordances") or []:
        if isinstance(a, dict) and str(a.get("action") or "").upper() == verb and a.get("target_id") == target:
            return "available" if a.get("available") is True else "unavailable"
    return "absent"


def outcome_class(outcome):
    if outcome is None:
        return "unknown"
    return "accepted" if outcome.get("ok") is True else str(outcome.get("code") or "refused")


out = {}
for member, data in load_fleet(Path.home() / "noema-players", roles=MEMBERS, stream=True).items():
    c = Counter()
    for t in data["turns"]:
        action = t.get("action") or {}
        verb = str(action.get("action") or "").upper()
        if verb not in ("HARVEST", "SUPPLY", "REPAIR"):
            continue
        args = action.get("arguments") or {}
        target = action.get("target_id") or args.get("entity_id")
        obs = t.get("obs") or {}
        res = outcome_class(t.get("outcome"))
        src = str(t.get("source") or "").upper() or "NONE"
        if verb == "HARVEST":
            amount = args.get("amount") or 1
            stock = next((e.get("stock_amount") for e in ents(obs) if e.get("entity_id") == target), None)
            if not isinstance(stock, (int, float)):
                sb = "stock_not_visible"
            elif stock < 1:
                sb = "stock_below_1"
            elif stock < amount:
                sb = "stock_below_amount"
            else:
                sb = "stock_covers_amount"
            ab = "amount_1" if amount == 1 else ("amount_2_5" if amount <= 5 else "amount_over_5")
            c[f"HARVEST {res} | {sb} | {ab} | {'treasury' if args.get('acting_for') else 'pack'} | "
              f"affordance_{affordance(obs, 'HARVEST', target)} | {src}"] += 1
        elif verb == "SUPPLY":
            who = args.get("player_id")
            in_entities = any(e.get("entity_id") == who for e in ents(obs))
            players = ((obs.get("location") or {}).get("players") or [])
            in_players = any((p.get("player_id") if isinstance(p, dict) else p) == who for p in players)
            where = "in_room_entities" if in_entities else ("in_room_players" if in_players else "not_in_observation")
            c[f"SUPPLY {res} | {where} | {src}"] += 1
        else:
            ent = next((e for e in ents(obs) if e.get("entity_id") == target), None)
            rep = "target_not_visible" if ent is None else f"repairable_{ent.get('repairable')}"
            c[f"REPAIR {res} | {rep} | affordance_{affordance(obs, 'REPAIR', target)} | {src}"] += 1
    out[data["role"]] = dict(c.most_common(40))
print(json.dumps(out, sort_keys=True))
