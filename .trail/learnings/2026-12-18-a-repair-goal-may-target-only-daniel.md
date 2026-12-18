---
title: A repair goal may target only what its verbs are offered for; cases captured earlier keep the old rule
author: Daniel
date: 2026-12-18
branch: feat/repair-goal-targets
id: l-9c1d4ce2
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/agency/EVALUATION.md
  - docs/agency/GOAL-PLANNER.md
  - docs/evidence/REPAIR-GOAL-TARGETS-2026-12-18.md
  - docs/evidence/repair-goal-targets-2026-12-18.json
  - docs/evidence/repair-goal-targets-2026-12-18/count.py
  - docs/handoff/NEXT.md
  - docs/handoff/V1-FLAG-WINDOWS.md
  - src/noema_orin/goal_planner.py
  - src/noema_orin/goal_replay.py
---

## Decided
An observed target of an entity goal must be the target of an offered affordance with one of the goal's target verbs, available or not. For REPAIR_INFRA those are REPAIR, RESTORE and REMEDIATE, the verbs the agenda's own binders use. A step completes only on an offered action with one of its goal's verbs and the step's target, so any other observed ID (a player, an org, an office, a contract, an exit) gives a goal that can never complete; the custodian's observations named 9 to 101 IDs, of which 0 to 2 qualified. The slot pin follows the same rule, and an entity goal with nothing to target leaves the goal menu (prompt version 3). A target named only in a cited fact keeps the fact rule.

## Tried and ruled out
Using every completion verb of the goal: CONTRACT_FULFILL also completes REPAIR_INFRA and kept about 6,000 contract offers as targets, but no binder points the goal at a contract. Applying the rule to boundary cases that hold no offered targets: changing their verdict would move T-9's baseline and D-175's re-measure, which the D-175 learning keeps fixed.

## Watch out
A case with no `goal_targets` keeps the old rule and gets prompt version 2's request; the replay report's `scored_with_goal_targets` says how many scored cases had the new rule. Most custodian observations offer nothing to repair, so the repair goal is often off the menu by design. Appending a section to DECISIONS.md from a triple-quoted string leaves a blank line at the end, which fails CI's patch hygiene: run `git diff --check` before pushing.

In the code: goal_planner TARGET_VERBS, offered_targets, validate(goal_targets=), boundary_case observation.goal_targets, target_candidates, target_failure "id_no_goal_affordance"; goal_replay cases.scored_with_goal_targets; counts script in docs/evidence/repair-goal-targets-2026-12-18/.
