# Why the quartermaster and the surveyor are refused, 2026-12-18 (D-176)

**Verdict: they lose races on a stale observation.** Flag 1's T-6 replay found that the world refuses the quartermaster's actions 17.5% of the time and the surveyor's 7.0%, against under 1% for the other roles, without saying why ([receipt](V1-FLAG-1-T6-REPLAY-2026-12-18.md)). Every refusal is an action the observation said would pass, on a node, entity or recipient that had changed by the time the action landed. This is the mechanism NEXT.md recorded in the #355 soak: each decision uses the previous command's observation, at least one cooldown old. The two roles stand out because they act on the most contested things: low-stock harvest nodes, and players passing through a room.

- **Labels.** The counts are `TELEMETRY`, from the private transition logs, counted on the Orin. That a refusal followed a change between observation and action is `INFERRED` from the next observation; who made the change is not recorded.
- **Receipt.** [refusals-2026-12-18.json](refusals-2026-12-18.json). The four scripts are in [refusals-2026-12-18/](refusals-2026-12-18/). Each prints counts, codes and message templates only; a template has world IDs and numbers replaced.
- **How they ran.** On the Orin, 07:27Z to 07:33Z, each as a transient unit capped like the T-6 replay (D-173: `MemoryMax=1200M`, `CPUWeight=10`, `IOWeight=10`, `Nice=19`). Each took about 35 s. `MemAvailable` was 2.92 GB before the first. #337's native run was on; these read files at idle priority and called no model.
- **The data.** Every turn m02 (quartermaster) and m06 (surveyor) still retain: 4,451 and 5,256 turns.

## The refusals, by verb, code and message

D-136 made refused rows keep the world's message; every refused row here has one.

| Role | Verb and code | Message | Count | Chosen by |
|---|---|---|---|---|
| quartermaster | `HARVEST FORBIDDEN` | Not enough stock available. | 380 | planner |
| quartermaster | `SUPPLY FORBIDDEN` | They are not here to receive supplies. | 376 | planner |
| quartermaster | `SUPPLY BUDGET_EXCEEDED` | Not enough storage in the treasury. | 7 | planner |
| surveyor | `HARVEST FORBIDDEN` | Not enough stock available. | 310 | model 309, fallback 1 |
| surveyor | `REPAIR FORBIDDEN` | That is not repairable here. | 54 | planner |

As a share of each verb's tries: the quartermaster's harvests 380 of 664 (57%) and supplies 383 of 796 (48%); the surveyor's harvests 310 of 761 (41%) and repairs 54 of 177 (31%).

## What the deciding observation showed

- **Harvests.** All 690 refused harvests named a node whose observed stock covered the amount, with the HARVEST affordance available. The quartermaster's were all treasury harvests (`acting_for`), the surveyor's all pack harvests. Accepted harvests looked the same.
- **Repairs.** All 54 refused repairs named an entity the observation showed as repairable, with the affordance available. The engine refuses a repair once the condition reaches 100.
- **Supplies.** Every supply, refused or accepted, named a recipient the observation offered as a SUPPLY target. The engine refuses when the recipient is no longer in the room.

## What the next observation showed

| Role | Verb | Refused, next observation shows the change | Refused, next observation unchanged | No next observation |
|---|---|---|---|---|
| quartermaster | HARVEST | 309 (stock below the amount) | 35 | 36 |
| surveyor | HARVEST | 276 (stock below the amount) | 11 | 23 |
| surveyor | REPAIR | 51 (condition 100) | 0 | 3 |

A refusal takes nothing, so a lower stock or a finished repair in the next observation was someone else's action, between the observation the decision used and the action. All but two were in the same world cycle.

## What it costs

- **A turn each.** A refused action spends no energy or stock. The quartermaster spends 2,544 of its turns on WAIT and the surveyor 3,284, so a lost turn mostly replaces a wait.
- **The fix is unchanged and still not built:** observe again before HARVEST, REPAIR and SUPPLY. It changes behaviour and load. The surveyor's harvests are the model's choice, so a fresh observation would also change what the model sees.

## Not measured

- **Who took the stock, or did the repair.** The logs keep the resident's own actions only.
- **How old each observation was when its action landed.** The rows have the decision's time, not the observation's.
- **The 35 and 11 refused harvests whose next observation still covered the amount.** The stock may have regrown, or another lot rule applied.
