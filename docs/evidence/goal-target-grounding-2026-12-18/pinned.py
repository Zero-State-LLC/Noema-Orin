"""Counts only: with the branch's planner, does each real case get a non-empty pinned slot whose observed values all
validate when the observation is cited? Prints counts and sizes, never IDs or text.

Run on the Orin with the venv python, after copying the source to test to /tmp/gp-src/noema_orin, and remove the
copy afterwards (D-175).
"""
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, "/tmp/gp-src")
from noema_orin.goal_planner import CATALOG_VERSION, PROMPT_VERSION, ROLE_STEPS, catalog, planner_prompt, validate_case  # noqa: E402
from noema_orin.goal_replay import load_cases  # noqa: E402
from noema_orin.reason_codes import REASON_CODES  # noqa: E402

ROLES = {"m03": "custodian", "m04": "archivist"}
assert PROMPT_VERSION == 2
out = {}
for member, rows in sorted(load_cases(Path.home() / "noema-players", roles=ROLES).items()):
    role = ROLES[member]
    goal, spec = next((g, s) for g, s in catalog(role).items() if s.target)
    slot = "room" if spec.target == "room" else "id"
    r = {"cases": 0, "prompt_errors": 0, "slot_empty": 0, "observed_values": 0, "observed_valid": 0,
         "rules_when_invalid": {}, "enum_len": [], "schema_bytes": []}
    for case in rows:
        if case.get("catalog_version") != CATALOG_VERSION:
            continue
        r["cases"] += 1
        try:
            _s, _u, fmt = planner_prompt(case)
        except Exception:
            r["prompt_errors"] += 1
            continue
        props = fmt["json_schema"]["schema"]["properties"]["target"]["properties"]
        values = (props.get(slot) or {}).get("enum") or []
        r["schema_bytes"].append(len(json.dumps(fmt)))
        r["enum_len"].append(len(values))
        if not values:
            r["slot_empty"] += 1
        observed = set((case.get("observation") or {}).get("ids") or [])
        for v in values:
            if v not in observed:
                continue
            r["observed_values"] += 1
            raw = {"goal_id": goal, "target": {slot: v}, "steps": [ROLE_STEPS[role][0]],
                   "cites": [case["observation"]["id"]], "reason_code": REASON_CODES[0]}
            rule = validate_case(raw, case)[1]
            if rule is None:
                r["observed_valid"] += 1
            else:
                r["rules_when_invalid"][rule] = r["rules_when_invalid"].get(rule, 0) + 1
    for k in ("enum_len", "schema_bytes"):
        v = r[k]
        r[k] = {"min": min(v), "median": statistics.median(v), "max": max(v)} if v else None
    out[role] = r
print(json.dumps(out, sort_keys=True))
