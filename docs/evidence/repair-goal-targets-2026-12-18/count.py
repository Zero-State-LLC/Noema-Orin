"""Counts only: per custodian (m03) observation, how many IDs the D-175 slot offered, and how many REPAIR_INFRA could complete on."""
import json
import statistics
from collections import Counter
from pathlib import Path

from noema_orin.goal_planner import observed_ids
from noema_orin.transitions import OUTCOME_KIND, _rows

VERBS = {"REPAIR", "RESTORE", "REMEDIATE"}  # the verbs refresh() and propose_projects bind REPAIR_INFRA through
n, with_target = 0, 0
slot_old, slot_new = [], []
by_verb, ns_new, ns_dropped = Counter(), Counter(), Counter()
for row in _rows(Path.home() / "noema-players" / "m03" / "mind", None):
    if row.get("kind") == OUTCOME_KIND or not isinstance(row.get("obs"), dict):
        continue
    obs = row["obs"]
    ids = {i for i in observed_ids(obs) if not i.startswith("room.")}
    offered = set()
    for a in obs.get("affordances") or []:
        if isinstance(a, dict) and str(a.get("action") or "").upper() in VERBS and isinstance(a.get("target_id"), str):
            offered.add(a["target_id"])
            by_verb[str(a.get("action")).upper()] += 1
    n += 1
    with_target += bool(offered)
    slot_old.append(len(ids))
    slot_new.append(len(offered))
    ns_new.update(i.split(".", 1)[0] if "." in i else "no_dot" for i in offered)
    ns_dropped.update(i.split(".", 1)[0] if "." in i else "no_dot" for i in ids - offered)


def stats(v):
    return {"min": min(v), "median": statistics.median(v), "max": max(v)} if v else None


print(json.dumps({"observations": n, "with_a_completable_target": with_target,
                  "entity_slot_before": stats(slot_old), "entity_slot_after": stats(slot_new),
                  "affordances_by_verb": dict(by_verb), "kept_namespaces": dict(ns_new.most_common(12)),
                  "dropped_namespaces": dict(ns_dropped.most_common(12))}, sort_keys=True))
