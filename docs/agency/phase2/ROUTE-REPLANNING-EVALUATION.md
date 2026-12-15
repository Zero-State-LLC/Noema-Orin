# Offline route and replanning evaluation

Status: source-only synthetic evaluation. It calls the current planner route policy and the actual temporary SQLite-backed WorldMap. It executes no authoritative world actions, model inference, network calls, hardware benchmarks, or product-state writes.

## Reproduce

    PYTHONPATH=src python3 -m unittest discover -s tests -p test_route_replanning_evaluation.py -v
    PYTHONPATH=src python3 scripts/evaluate-route-replanning.py
    PYTHONPATH=src python3 scripts/evaluate-route-replanning.py --pretty

The report is deterministic for fixed seeds 11, 23, 37, 41 and 59. Each seed permutes edge directions while preserving the scenario graph. It reports each seed, scenario and policy independently. A passing harness means fixture invariants were observed; it is not a claim of resident intelligence or real-world effectiveness.

## Compared policies

- Existing route: the actual planner.route function, using actual WorldMap, local observations and active-claim filtering.
- Fixed-destination control: selects the initially nearest observed repair target using the same actual WorldMap, then continues toward that target without changing its destination. It is an explicit no-replanning ablation with the same initial information, not a learned or stronger planner.

The synthetic task executor applies the same action affordances and event schedule to both policies. A move or work attempt is a proposal; fixture-legal moves and successful work count as valid. An injected denial is rejected. Repetition counts only the same target rejected again before any observation revision. Recovery is objective completion within eight turns after a fixture disturbance. deterministic_cost_units equals one per decision plus one per proposed move or work action; it is only a fixture count.

## Scenarios

| Scenario | Fixture |
| --- | --- |
| Multi-step | Complete one work objective, then discover and complete a dependent objective. |
| Changed precondition | The initial repair need disappears while traveling; the resident must select an alternative target for the same objective. |
| Denied then recovered | The world rejects two attempts while the precondition is unchanged, then accepts once the fixture gate changes. Repeated rejection is measured rather than hidden. |
| Collaborator unavailable | A peer claims the initial target during travel; an alternative target becomes available. |
| Unsolvable | The only repair target is disconnected from observed topology; no progress may be fabricated. |

The scenario generator uses only fixture topology and actions. It does not claim a production resident can construct or settle these outcomes. The shared-human participation scenario is intentionally absent; this evaluation concerns residents only.

## Metrics and limits

Per-seed results contain completion/progress, valid action ratio, proposals and rejection counts, repeated rejection without a changed observation, recovery and recovery delay, decisions, movement/work counts and deterministic cost units. Raw fixture entity IDs are omitted from reports.

The current policy is a navigation component, not full cognition: it does not select long-horizon goals, negotiate or decompose arbitrary projects. This experiment therefore qualifies bounded route selection and replanning only. It does not evaluate HTN/GOAP planning, goal formation, skill learning, social collaboration, authoritative settlement, world utility, live effectiveness, latency, inference throughput or Jetson capacity. Results cannot substitute for end-to-end release scenarios A–F and H–J.
