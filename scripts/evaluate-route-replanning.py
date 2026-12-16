#!/usr/bin/env python3
"""Offline seeded evaluation of existing route planning against a fixed-goal control."""
from __future__ import annotations

import argparse
import json
import random
import tempfile
from pathlib import Path

from noema_orin.memory import WorldMap, claim_scope
from noema_orin.planner import route

SEEDS = (11, 23, 37, 41, 59)
SCENARIOS = ("multi_step", "changed_precondition", "denied_then_recovered",
             "collaborator_unavailable", "unsolvable")
MAX_TURNS = 16
RECOVERY_WINDOW = 8
SELF = "fixture-resident"
PEER = "fixture-peer"
WORLD = "fixture-world"
GENESIS = "fixture-genesis"


def fixture(seed: int, scenario: str):
    rng = random.Random(seed)
    rooms = [f"room-{i}" for i in range(5)]
    graph = {room: {} for room in rooms}
    dirs = ("north", "east", "up", "west", "south")
    for i in range(4):
        outward = dirs[(i + rng.randrange(len(dirs))) % len(dirs)]
        graph[rooms[i]][outward] = rooms[i + 1]
        graph[rooms[i + 1]][f"back-{i}"] = rooms[i]
    if scenario == "unsolvable":
        graph["room-isolated-a"] = {"only-exit": "room-isolated-b"}
        graph["room-isolated-b"] = {"back": "room-isolated-a"}
    if scenario == "multi_step":
        tasks = [
            {"id": "first", "goal": "goal-1", "room": rooms[2], "active": True},
            {"id": "second", "goal": "goal-2", "room": rooms[4], "active": False},
        ]
        goal_total = 2
    elif scenario == "changed_precondition":
        tasks = [
            {"id": "initial", "goal": "goal", "room": rooms[4], "active": True},
            {"id": "alternative", "goal": "goal", "room": rooms[2], "active": False},
        ]
        goal_total = 1
    elif scenario == "collaborator_unavailable":
        # At the disturbance, the claimed target is one hop away and the
        # alternative is farther away by a distinct first hop. This makes
        # claim filtering observable in the route decision itself.
        graph["room-1"]["detour"] = "room-3"
        graph["room-3"]["return"] = "room-1"
        tasks = [
            {"id": "initial", "goal": "goal", "room": rooms[2], "active": True},
            {"id": "alternative", "goal": "goal", "room": rooms[4], "active": False},
        ]
        goal_total = 1
    elif scenario == "unsolvable":
        tasks = [{"id": "unreachable", "goal": "goal", "room": "room-isolated-a", "active": True}]
        goal_total = 1
    else:
        tasks = [{"id": "repair", "goal": "goal", "room": rooms[2], "active": True}]
        goal_total = 1
    return graph, tasks, goal_total


def install_map(world_map, graph, tasks, seq):
    by_room = {}
    for task in tasks:
        if task["active"]:
            by_room.setdefault(task["room"], []).append(task)
    for room in sorted(graph):
        active = by_room.get(room, [])
        world_map.observe(room, room, seq, list(graph[room].values()), ["REPAIR"] if active else [])
        entities = [
            {"entity_id": task["id"], "entity_type": "INFRASTRUCTURE",
             "infra_type": "relay", "condition": 20}
            for task in active
        ]
        world_map.observe_shared_work(
            room, "fixture-observer", {"sequence": seq, "location": {"entities": entities}}
        )


def canonical(graph, current, seq):
    return {
        "world_id": WORLD,
        "genesis_id": GENESIS,
        "sequence": seq,
        "location": {
            "room_id": current,
            "exits": [
                {"direction": direction, "to_room_id": destination}
                for direction, destination in sorted(graph.get(current, {}).items())
            ],
        },
    }


def run_case(seed, scenario, policy_name):
    graph, tasks, goal_total = fixture(seed, scenario)
    by_id = {task["id"]: task for task in tasks}
    completed = set()
    current = "room-0"
    revision = 0
    disturbance_tick = None
    recovery_ticks = None
    last_denied = None
    denied_revision = -1
    proposals = valid = rejected = repeated = moves = work = calls = cost = 0
    stagnant = 0
    claimed_route_avoids_target = None

    with tempfile.TemporaryDirectory(prefix="noema-route-eval-") as temp:
        world_map = WorldMap(Path(temp))
        try:
            install_map(world_map, graph, tasks, 1)
            fixed_target = (
                world_map.where_offered({"REPAIR"}, exclude=current, near=current)
                if policy_name == "fixed_destination" else None
            )
            for tick in range(MAX_TURNS):
                seq = tick + 1
                update = False
                if tick == 1 and scenario == "changed_precondition":
                    tasks[0]["active"], tasks[1]["active"] = False, True
                    revision += 1
                    disturbance_tick = tick
                    update = True
                elif tick == 1 and scenario == "collaborator_unavailable":
                    scope = claim_scope(canonical(graph, current, seq))
                    if scope:
                        world_map.claim_target(
                            by_id["initial"]["id"], PEER, "REPAIR", seq,
                            ttl=MAX_TURNS + 4, scope=scope,
                        )
                    tasks[1]["active"] = True
                    revision += 1
                    disturbance_tick = tick
                    update = True
                elif tick == 4 and scenario == "denied_then_recovered":
                    revision += 1
                    disturbance_tick = disturbance_tick if disturbance_tick is not None else 2
                    update = True
                if update:
                    install_map(world_map, graph, tasks, seq)

                if len(completed) == goal_total:
                    break
                calls += 1
                cost += 1
                obs = canonical(graph, current, seq)
                claims = world_map.active_claims(
                    seq, exclude_member=SELF, scope=claim_scope(obs)
                )
                local = next(
                    (task for task in tasks if task["active"] and task["room"] == current
                     and task["id"] not in claims
                     and (policy_name == "existing_route" or task["room"] == fixed_target)),
                    None,
                )
                if local:
                    proposals += 1
                    work += 1
                    cost += 1
                    denied = scenario == "denied_then_recovered" and tick < 4
                    if denied:
                        rejected += 1
                        if last_denied == local["id"] and denied_revision == revision:
                            repeated += 1
                        last_denied, denied_revision = local["id"], revision
                        stagnant += 1
                    else:
                        valid += 1
                        last_denied, denied_revision = None, -1
                        completed.add(local["goal"])
                        local["active"] = False
                        if scenario == "multi_step" and local["id"] == "first":
                            by_id["second"]["active"] = True
                        install_map(world_map, graph, tasks, seq)
                        stagnant = 0
                        if disturbance_tick is not None and recovery_ticks is None:
                            recovery_ticks = tick - disturbance_tick
                    continue

                if policy_name == "existing_route":
                    direction = route(
                        obs, world_map, {"REPAIR"}, explorer=False,
                        me=SELF, current_seq=seq,
                    )
                elif policy_name == "fixed_destination":
                    hop = world_map.next_hop(current, fixed_target) if fixed_target else None
                    direction = next(
                        (d for d, dest in graph.get(current, {}).items() if dest == hop), None
                    )
                else:
                    raise ValueError("unknown policy")

                if direction is None:
                    stagnant += 1
                    if scenario == "unsolvable" and stagnant >= 3:
                        break
                    continue
                proposals += 1
                cost += 1
                destination = graph.get(current, {}).get(direction)
                if (scenario == "collaborator_unavailable"
                        and policy_name == "existing_route" and tick == 1):
                    claimed_hop = world_map.next_hop(current, by_id["initial"]["room"])
                    claimed_route_avoids_target = (
                        destination is not None and destination != claimed_hop
                    )
                if destination is None:
                    rejected += 1
                    stagnant += 1
                    continue
                valid += 1
                moves += 1
                current = destination
                stagnant = 0

            return {
                "seed": seed, "scenario": scenario, "policy": policy_name,
                "success": len(completed) == goal_total,
                "progress": len(completed), "goal_total": goal_total,
                "valid_action_ratio": round(valid / proposals, 6) if proposals else "NOT_COMPUTABLE",
                "proposals": proposals, "valid_proposals": valid,
                "rejected_actions": rejected,
                "repeated_rejections_without_observation_change": repeated,
                "recovery_ticks": recovery_ticks,
                "recovered": recovery_ticks is not None and recovery_ticks <= RECOVERY_WINDOW,
                "claimed_route_avoids_target": claimed_route_avoids_target,
                "decision_calls": calls, "moves": moves, "work_attempts": work,
                "deterministic_cost_units": cost,
            }
        finally:
            world_map.close()


def evaluate():
    rows = [
        run_case(seed, scenario, policy)
        for seed in SEEDS for scenario in SCENARIOS
        for policy in ("existing_route", "fixed_destination")
    ]
    indexed = {(r["seed"], r["scenario"], r["policy"]): r for r in rows}
    checks = {
        "existing_route_completes_multistep": all(
            indexed[(s, "multi_step", "existing_route")]["success"] for s in SEEDS
        ),
        "existing_route_recovers_changed_precondition": all(
            indexed[(s, "changed_precondition", "existing_route")]["success"]
            and indexed[(s, "changed_precondition", "existing_route")]["recovered"] for s in SEEDS
        ),
        "existing_route_avoids_claimed_peer_work": all(
            indexed[(s, "collaborator_unavailable", "existing_route")]["claimed_route_avoids_target"]
            for s in SEEDS
        ),
        "repeated_denial_is_visible_and_recovers": all(
            indexed[(s, "denied_then_recovered", "existing_route")]["rejected_actions"] >= 2
            and indexed[(s, "denied_then_recovered", "existing_route")]["repeated_rejections_without_observation_change"] >= 1
            and indexed[(s, "denied_then_recovered", "existing_route")]["success"] for s in SEEDS
        ),
        "unsolvable_goal_does_not_fabricate_progress": all(
            not indexed[(s, "unsolvable", p)]["success"]
            and indexed[(s, "unsolvable", p)]["progress"] == 0
            for s in SEEDS for p in ("existing_route", "fixed_destination")
        ),
        "control_is_not_better_on_replanning_cases": all(
            indexed[(s, name, "existing_route")]["progress"]
            >= indexed[(s, name, "fixed_destination")]["progress"]
            for s in SEEDS for name in (
                "multi_step", "changed_precondition", "collaborator_unavailable"
            )
        ),
    }
    return {
        "evidence_scope": "LOCAL_SYNTHETIC_ACTUAL_ROUTE_AND_WORLDMAP",
        "live_world_effectiveness": "NOT_COMPUTABLE",
        "model_inference": "NOT_RUN",
        "hardware_performance": "NOT_MEASURED",
        "control": "same initial WorldMap; fixed initial destination; no replanning",
        "scenario_count": len(SCENARIOS), "seed_count": len(SEEDS), "policy_count": 2,
        "checks": checks, "status": "PASS" if all(checks.values()) else "FAIL",
        "per_seed": rows,
        "limitations": [
            "Outcomes and denial timing are synthetic; no authoritative action executes.",
            "Existing policy is planner.route plus WorldMap, not full resident cognition.",
            "Control is a no-replanning ablation, not a competing learned planner.",
            "Cost units count decisions and proposals; they are not energy, latency, compute, or hardware measures.",
            "This evaluates bounded route selection and reaction to observations, not long-horizon agency.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args(argv)
    report = evaluate()
    print(json.dumps(report, sort_keys=True, indent=2 if args.pretty else None, allow_nan=False))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
