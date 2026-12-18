"""Aggregate-only: can each captured archivist/custodian boundary case be answered with a grounded target?

Prints counts and ID namespaces (the part before the first dot) only. No IDs, fact text or case content.
Run on the Orin with the venv python, against the installed package (D-175).
"""
import json
import statistics
from collections import Counter
from pathlib import Path

from noema_orin.goal_planner import CATALOG_VERSION, ROLE_STEPS, catalog, grounding_candidates, validate_case
from noema_orin.goal_replay import load_cases
from noema_orin.reason_codes import REASON_CODES
from noema_orin.replay_eval import DEFAULT_HELDOUT_PCT, DEFAULT_SPLIT_SALT, split_of

ROLES = {"m03": "custodian", "m04": "archivist"}


def ns(value):
    return value.split(".", 1)[0]


def main():
    cases = load_cases(Path.home() / "noema-players", roles=ROLES)
    report = {}
    for member, rows in sorted(cases.items()):
        role = ROLES[member]
        cat = catalog(role)
        steps = ROLE_STEPS[role]
        per = {}
        for scope in ("all", "heldout"):
            per[scope] = {"cases": 0, "skipped": Counter(), "obs_cite": 0, "room_in_ids": 0, "goals": {}}
        ns_obs, ns_fact = Counter(), Counter()
        for case in rows:
            if case.get("catalog_version") != CATALOG_VERSION:
                per["all"]["skipped"]["catalog_version"] += 1
                continue
            session = case.get("session")
            scopes = ["all"]
            if isinstance(session, str) and session and split_of(session, salt=DEFAULT_SPLIT_SALT, heldout_pct=DEFAULT_HELDOUT_PCT) == "heldout":
                scopes.append("heldout")
            obs = case.get("observation") or {}
            oid, room, ids = obs.get("id"), obs.get("room"), list(obs.get("ids") or [])
            facts = case.get("facts") or []
            fact_cands = [(f.get("id"), sorted(grounding_candidates(str(f.get("text") or "")))) for f in facts]
            if "all" == scopes[0]:
                ns_obs.update(ns(i) for i in ids)
                ns_fact.update(ns(c) for _fid, cands in fact_cands for c in cands)
            for goal, spec in cat.items():
                if spec.target is None:
                    continue

                def rule(target, cites):
                    raw = {"goal_id": goal, "target": target, "steps": [steps[0]], "cites": cites,
                           "reason_code": REASON_CODES[0]}
                    return validate_case(raw, case)[1]

                obs_rules, fact_rules = Counter(), Counter()
                if spec.target == "room":
                    for r in (i for i in ids if i.startswith("room.")):
                        obs_rules[rule({"room": r}, [oid])] += 1
                    for fid, cands in fact_cands:
                        for r in (c for c in cands if c.startswith("room.")):
                            fact_rules[rule({"room": r}, [fid])] += 1
                else:
                    for e in (i for i in ids if not i.startswith("room.")):
                        obs_rules[rule({"id": e}, [oid])] += 1
                    for fid, cands in fact_cands:
                        rooms = [c for c in cands if c.startswith("room.")]
                        for e in (c for c in cands if not c.startswith("room.")):
                            if rooms:
                                fact_rules[rule({"id": e, "room": rooms[0]}, [fid])] += 1
                            elif room and oid:
                                fact_rules[rule({"id": e, "room": room}, [fid, oid])] += 1
                            else:
                                fact_rules[rule({"id": e}, [fid])] += 1
                for scope in scopes:
                    g = per[scope]["goals"].setdefault(goal, {
                        "target": spec.target, "cases_with_obs_candidate": 0, "cases_with_fact_candidate": 0,
                        "cases_with_a_valid_answer": 0, "valid_answers_per_case": [], "oracle_rejects": Counter()})
                    g["cases_with_obs_candidate"] += bool(sum(obs_rules.values()))
                    g["cases_with_fact_candidate"] += bool(sum(fact_rules.values()))
                    n_valid = obs_rules[None] + fact_rules[None]
                    g["cases_with_a_valid_answer"] += bool(n_valid)
                    g["valid_answers_per_case"].append(n_valid)
                    for k, v in (obs_rules + fact_rules).items():
                        if k is not None:
                            g["oracle_rejects"][k] += v
            for scope in scopes:
                per[scope]["cases"] += 1
                per[scope]["obs_cite"] += bool(oid)
                per[scope]["room_in_ids"] += bool(room and room in ids)
        for scope in per.values():
            scope["skipped"] = dict(scope["skipped"])
            for g in scope["goals"].values():
                v = g.pop("valid_answers_per_case")
                g["valid_answers_per_case"] = ({"min": min(v), "median": statistics.median(v), "max": max(v)}
                                               if v else None)
                g["oracle_rejects"] = dict(g["oracle_rejects"])
        report[role] = {"by_scope": per, "obs_id_namespaces": dict(ns_obs.most_common()),
                        "fact_candidate_namespaces": dict(ns_fact.most_common())}
    print(json.dumps(report, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
