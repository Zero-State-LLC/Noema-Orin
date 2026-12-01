#!/usr/bin/env python3
"""Deterministic synthetic evaluation through the real Controller-local modules.

No credentials, client connection, model call, fleet root or live world is used.
All state is temporary. Only bounded categories and counts reach stdout.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import tracemalloc
from types import SimpleNamespace as NS

# Support direct execution from any working directory without package installation.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from noema_orin.agenda import AgendaManager, AgendaStep
from noema_orin.charters import get_charter
from noema_orin.dashboard.agency import agency_summary
from noema_orin.memory import Memory
from noema_orin.outcome_memory import OutcomeJournal
from noema_orin.strategy import evaluate_strategy

ROLES = ("founder", "quartermaster", "custodian", "archivist", "speaker", "surveyor")
SCENARIOS = ("accepted", "refused", "masked", "missing", "mismatch", "duplicate", "restart", "expiry")
SENTINEL = "PRIVATE_EVALUATION_SENTINEL"


def _fixture(role):
    before = {"self": "fixture.player", "world_id": "fixture.world", "genesis_id": "fixture.genesis",
              "sequence": 10, "resources": {"energy": 8, "storage": 8},
              "private_prompt": SENTINEL,
              "location": {"room_id": "fixture.room", "exits": [], "entities": []}}
    after = copy.deepcopy(before)
    after["sequence"] = 11
    target = "fixture.target"
    if role == "founder":
        goal, action = "POST_CONTRACT", "CONTRACT_POST"
        before["open_contracts"] = []
        after["open_contracts"] = [{"contract_id": "fixture.contract", "org_id": target,
                                    "poster_id": "fixture.player", "room_id": "fixture.room"}]
    elif role == "quartermaster":
        goal, action = "RESTOCK_STALL", "TRADE"
        before["shop_listings"] = []
        after["shop_listings"] = [{"listing_id": "fixture.listing", "stall_id": target, "fills_remaining": 2}]
    elif role == "custodian":
        goal, action = "REPAIR_INFRA", "REPAIR"
        for canonical, condition in ((before, 20), (after, 60)):
            canonical["location"]["entities"] = [{"entity_id": target, "condition": condition,
                                                   "entity_type": "INFRASTRUCTURE"}]
    elif role == "archivist":
        goal, action = "INSPECT_SCAR", "RECONSTRUCT"
        before["scars"] = [{"scar_id": target, "reconstruction_confidence": .1}]
        after["scars"] = [{"scar_id": target, "reconstruction_confidence": .5}]
    elif role == "speaker":
        goal, action = "HERALD_DIGEST", "BOARD"
        # No supported canonical consequence receipt exists. Acceptance stays
        # distinct from proving a useful communication outcome.
    else:
        goal, action = "SURVEY_FRONTIER", "INSPECT"
        target = "fixture.room"
        after["location"]["exits"] = [{"to_room_id": "fixture.frontier"}]
    proposal = NS(action=action, target_id=target, arguments={"fixture": True, "private_prompt": SENTINEL})
    return goal, proposal, before, after


def _result(proposal, after, scenario):
    return NS(proposal=proposal, ok=scenario != "refused", failure=None, reason=None,
              result=NS(observation=after, settled=True,
                        raw={"body": {"ok": False}} if scenario == "masked" else {},
                        error={"code": "FORBIDDEN"} if scenario == "masked" else None))


def _case(role, scenario, mind):
    goal, proposal, before, after = _fixture(role)
    manager = AgendaManager(steps=[AgendaStep(goal, "fixture.room", proposal.target_id,
                                             created_seq=1, expires_seq=11 if scenario == "expiry" else 50)])
    identity = manager.steps[0].step_id
    manager.save(mind)
    manager = AgendaManager.from_disk(mind)
    preserved = manager.steps[0].step_id == identity
    journal = OutcomeJournal(mind)
    journal.begin_session()
    journal.note(before, proposal)
    actual = copy.deepcopy(proposal)
    if scenario == "mismatch":
        actual.arguments["fixture"] = False
    if scenario == "restart":
        journal = OutcomeJournal(mind)
        journal.begin_session()  # Unknown old-session work must not be rebound.
    report = None if scenario == "missing" else [_result(actual, after, scenario)]
    memory = Memory(mind)
    try:
        counts = journal.reconcile(report, memory, manager)
        duplicates = 0
        if scenario == "duplicate":
            duplicates = journal.reconcile(report, memory, manager)["duplicate"]
        manager.save(mind)
        restored = AgendaManager.from_disk(mind)
        step = restored.steps[0]
        preserved = preserved and step.step_id == identity
        dashboard = agency_summary(mind, role=role)
        public = json.dumps(dashboard, sort_keys=True)
        private_safe = SENTINEL not in public and "fixture.target" not in public
        observed = {"accepted": counts["accepted"], "rejected": counts["rejected"],
                    "unknown": counts["unknown"] + journal.telemetry["retained_unknown"],
                    "duplicate": duplicates, "completed": int(step.status == "done"),
                    "blocked": int(step.status == "blocked"), "identity_preserved": preserved,
                    "goal_evidence": step.evidence.get("label", "NOT_COMPUTABLE"),
                    "privacy_safe": private_safe,
                    "useful_outcomes": dashboard["useful_outcomes"]["status"],
                    "useful_outcomes_count": dashboard["useful_outcomes"]["count"]}
    finally:
        memory.close()
    should_accept = scenario in ("accepted", "duplicate", "expiry")
    has_settled_receipt = scenario in ("accepted", "duplicate", "expiry", "refused", "masked")
    useful_role = role in ("founder", "quartermaster", "custodian", "archivist")
    expected = {"accepted": int(should_accept), "rejected": int(scenario in ("refused", "masked")),
                "unknown": int(scenario in ("missing", "mismatch", "restart")),
                "duplicate": int(scenario == "duplicate"),
                "completed": int(role != "speaker" and scenario in ("accepted", "duplicate")),
                "blocked": int(scenario == "expiry"), "identity_preserved": True,
                "goal_evidence": "OBSERVED" if role != "speaker" and scenario in ("accepted", "duplicate") else "NOT_COMPUTABLE",
                "privacy_safe": True,
                "useful_outcomes": "OBSERVED" if has_settled_receipt else "NOT_COMPUTABLE",
                "useful_outcomes_count": int(should_accept and useful_role) if has_settled_receipt else None}
    return {"scenario": scenario, "observed": observed, "passed": observed == expected}


def evaluate():
    """Return stable synthetic counts. UUIDs, paths and cognition never escape."""
    roles = []
    with tempfile.TemporaryDirectory(prefix="noema-agency-evaluation-") as directory:
        root = Path(directory)
        for role in ROLES:
            charter = get_charter(role)
            _, _, observation, _ = _fixture(role)
            strategy = evaluate_strategy(observation, charter)
            scenarios = []
            for scenario in SCENARIOS:
                mind = root / role / scenario
                mind.mkdir(parents=True)
                scenarios.append(_case(role, scenario, mind))
            roles.append({"role": role, "objective_count": len(charter.objectives),
                          "strategy_evidence": strategy["evidence_status"], "scenarios": scenarios})
    rows = [case for role in roles for case in role["scenarios"]]
    modules = ("agenda.py", "outcome_memory.py", "memory.py", "charters.py", "strategy.py", "dashboard/agency.py")
    digest = hashlib.sha256()
    for name in modules:
        digest.update(name.encode())
        digest.update((ROOT / "src" / "noema_orin" / name).read_bytes())
    return {"schema_version": 1, "claim_label": "OBSERVED", "evidence_scope": "LOCAL_SYNTHETIC_ACTUAL_MODULES",
            "live_effectiveness": "NOT_COMPUTABLE", "module_digest": digest.hexdigest(),
            "maint": "EXCLUDED_UNCHANGED_OPERATOR_POLICY", "roles": roles,
            "totals": {"cases": len(rows), "passed": sum(row["passed"] for row in rows),
                       "failed": sum(not row["passed"] for row in rows)}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help="include non-deterministic local process measurements")
    args = parser.parse_args(argv)
    if args.measure:
        tracemalloc.start()
    started = time.perf_counter()
    report = evaluate()
    if args.measure:
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        report["measurement"] = {"scope": "LOCAL_EVALUATOR_PROCESS",
                                 "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                                 "python_peak_bytes": peak}
    print(json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return int(report["totals"]["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
