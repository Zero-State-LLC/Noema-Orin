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


## Offline result on pinned source snapshots

The focused suite was run from temporary files fetched from Noema-Orin main at `c8e66070d279b8312450bc0a7699542cfef633c5` and this branch at evaluator head `a2136bd629812f14ce93c78b83c1caa541f534c7`. The command `PYTHONPATH=/tmp/noema-route-eval-check/src python3 -m unittest discover -s /tmp/noema-route-eval-check/tests -p test_route_replanning_evaluation.py -v` returned **7 tests OK**. The CLI report returned `status=PASS` over 5 seeds, 5 scenarios, and 2 policies. This is a focused source snapshot run, not a local Git worktree checkout; the full exact-head GitHub workflows are separate and still required.

| Scenario | Existing route | Fixed destination | Deterministic cost units (route / fixed) |
| --- | --- | --- | ---: |
| Multi-step | 5/5 cases complete, 10/10 goals | 0/5 cases complete, 5/10 goals | 60 / 95 |
| Changed precondition | 5/5 complete; recovered 5/5 | 0/5 complete | 30 / 100 |
| Denied then recovered | 5/5 complete; 10 rejections, 5 repeated before observation change; recovered 5/5 | Same | 50 / 50 |
| Collaborator unavailable | 5/5 complete; recovered 5/5 | 0/5 complete | 30 / 100 |
| Unsolvable | 0/5 complete; zero proposals | 0/5 complete; zero proposals | 15 / 15 |

Across 25 cases per policy (50 total cases), each decision and each proposed move/work action contributes one cost unit. These fixture counts are reproducible comparisons, not estimates of world energy, model compute, latency, or resident utility. The seeded topology only varies direction labels, so the five seeds are deterministic fixture replications, not broad stochastic evidence.
