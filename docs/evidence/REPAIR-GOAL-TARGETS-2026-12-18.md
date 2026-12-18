# What the custodian's repair goal can target, 2026-12-18 (D-177)

**Verdict: the validator accepted targets the repair goal could never complete on.** D-175 left one rule open before flag 3: the goal validator accepted any observed world ID as a `REPAIR_INFRA` target. A step completes only on an offered action with one of its goal's verbs and the step's own target (`proposal_matches_goal`), so a goal on a player, an org or an exit could not complete. Counts on the Orin show how wide the gap was. D-177 closes it.

- **Labels.** The counts are `TELEMETRY`, from the custodian's (m03) private transition logs, counted on the Orin. That the slot is too wide is `OBSERVED` from those counts; what the narrower slot does to validity is `NOT_COMPUTABLE` until a goal replay of cases captured after the deploy.
- **Receipt.** [repair-goal-targets-2026-12-18.json](repair-goal-targets-2026-12-18.json). The script is [repair-goal-targets-2026-12-18/count.py](repair-goal-targets-2026-12-18/count.py), as it last ran; the first run differed in one line (below). It prints counts and namespace prefixes only, never an ID.
- **How it ran.** On the Orin at 07:42Z, twice, each as a transient unit capped like the T-6 replay (D-173: `MemoryMax=1200M`, `CPUWeight=10`, `IOWeight=10`, `Nice=19`). Each took about 10 s and called no model. #337's native run was on.
- **The data.** Every observation the custodian's retained turns hold: 9,565. That is every turn, not only goal boundaries (the D-175 pinned check counted 434 boundary cases), so it says how often a target exists, not what any one boundary offered.

## The entity slot, before and after

| | IDs in the slot (min, median, max) | Observations with at least one |
|---|---|---|
| D-175: every observed world ID that is not a room | 9, 13, 101 | 9,565 (all) |
| Offered REPAIR, RESTORE or REMEDIATE (D-177) | 0, 0, 2 | 2,587 (27%) |
| Offered any of the goal's completion verbs (first run) | 0, 0, 5 | 2,594 (27%) |

- **Kept by D-177:** entity IDs offered REPAIR (616 affordances, counting overhauls) and scar IDs offered REMEDIATE (2,586).
- **Dropped:** players (37,974 sightings), orgs and offices (9,565 each), listings (2,810), contracts (5,982), unrepairable entities, scars not offered REMEDIATE, and IDs with no namespace (27,909).
- **Why not every completion verb.** `GOAL_COMPLETION_VERBS["REPAIR_INFRA"]` also holds CONTRACT_FULFILL, and the first run, with all four verbs, kept 5,982 contract offers. But `refresh()` binds the goal through REPAIR and REMEDIATE (`shared_work`), and `propose_projects` through REPAIR, RESTORE and REMEDIATE; neither ever targets a contract. The goal's target verbs are those three.

## The rule

- **An observed target** of an entity goal must be the target of an offered affordance with one of `TARGET_VERBS[goal]`, available or not. The engine offers REPAIR on exactly the entities it would repair (`isRepairable`), whether or not the player can pay.
- **A target named only in a cited fact** is unchanged: the observation cannot say what it is. Facts carry no world IDs in live data (D-175), so this path is empty today.
- **A fact cannot overrule the observation:** a target the observation shows, without its goal's verbs offered, is rejected even if a cited fact names it.
- **The request.** The entity slot holds the offered targets plus any named only in facts. When it is empty, the entity goal leaves the goal menu, since no answer could validate. That is prompt version 3.
- **Cases.** A boundary case now records `goal_targets`, what each entity goal is offered, so a replay gives the live verdict. A case captured before D-177 has none: it keeps the old rule and gets version 2's request. Every case captured so far is such a case. The D-175 pinned check found 8 or more IDs in every custodian slot, so none of them loses its entity goal.

## Not measured

- **Validity with the narrower slot.** It needs cases captured after a deploy that carries D-177, then a goal replay on a candidate slot.
- **What the agenda does with a planned scar target.** `refresh()` already binds scars through `shared_work`, so the step's completion path is the existing one.
