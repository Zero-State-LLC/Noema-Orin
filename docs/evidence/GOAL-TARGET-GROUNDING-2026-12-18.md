# Goal target grounding: the cause, and the fix, 2026-12-18 (D-175)

**Verdict: the request was at fault, not the rule or the cases.** T-9 (D-172) found the archivist's and custodian's goal proposals rejected for their target under every model, the cause `NOT_COMPUTABLE`. Two counts-only checks on the Orin narrow it:
- **Every captured case of both roles has a target the live validator accepts.** It is named by the observation, so it needs the observation's cite.
- **No fact names a world ID,** in any of the 699 cases. A target can only be grounded through the observation.

So a model fails only by inventing an ID, using the wrong target slot, or not citing the observation. The request allowed all three: the target slots were free strings, and the prompt said neither which slot a target kind fills nor that an observed target needs the observation's cite. Prompt version 2 pins the slots and says both. The validator is unchanged.

- **Labels.** The case counts are `OBSERVED` (counted on the Orin from the captured cases). That the request caused T-9's rejections is `INFERRED`: the replay kept no replies, so no reply was seen. That prompt version 2 fixes it is `NOT_COMPUTABLE` until a goal replay runs it on a model.
- **Receipt.** [goal-target-grounding-2026-12-18.json](goal-target-grounding-2026-12-18.json). The two scripts are in [goal-target-grounding-2026-12-18/](goal-target-grounding-2026-12-18/). Each prints counts and ID namespaces (the part before the first dot) only, never an ID or a fact's text.

## Check 1: can each case be answered? (`oracle.py`, before 07:17Z)

For every case of m03 (custodian) and m04 (archivist), it built each candidate answer: every world ID the observation names, citing the observation, and every world ID a fact names, citing that fact. It ran each through `validate_case`, the live validator, on the deployed package (`7665f66`).

| Role | Goal (target kind) | Cases (held out) | Cases with a valid answer | Valid answers per case |
|---|---|---|---|---|
| archivist | `INSPECT_SCAR` (room) | 266 (43) | 266 (43) | 2 to 5, median 5 |
| custodian | `REPAIR_INFRA` (entity) | 433 (96) | 433 (96) | 8 to 95, median 9 |

- **Every case** has an observation ID to cite and names its own room.
- **Facts gave no candidate** in any case: no fact text holds a world ID.
- **The custodian's 1,236 rejected candidates** are observation targets that are not world IDs: exit directions (`north`, `down`) and bare item names. The validator rightly refuses them.

## Check 2: does the pinned request offer only valid targets? (`pinned.py`)

It ran prompt version 2 from this branch's source, copied to a temporary folder beside the installed package and removed afterwards, over every case.

| Role | Cases | Prompt errors | Empty pinned slot | Slot size | Observed slot values valid with the observation cited | Schema size |
|---|---|---|---|---|---|---|
| archivist | 267 | 0 | 0 | 2 to 5 rooms | 1,294 of 1,294 | 1,648 to 4,126 bytes |
| custodian | 434 | 0 | 0 | 8 to 95 IDs | 12,670 of 12,670 | 1,395 to 3,906 bytes |

One case more for each role than in check 1: the residents kept capturing between the runs.

## What changed (prompt version 2)

- **The target slots are pinned,** for a role with a targeted goal: `target.id` to the world IDs that are not rooms, `target.room` to the room IDs, each drawn from the observation and the offered facts. A slot with nothing to pin is left out. Roles without a targeted goal keep the free target object.
- **The system text** now says that the observation is a source with the id `observation.id`, and that a target taken from it needs that cite. It also says which slot each target kind fills.
- **The replay names the cause of each target rejection** (`target_detail`, counts only), and reports `prompt_version`.
- **The validator is unchanged.** T-9's rates stay comparable, and an observed target still needs the observation's cite.

## Not measured

- **What the models answered in T-9.** The replay kept no replies; from now on `target_detail` counts the cause.
- **Prompt version 2 on a model.** It needs a goal replay on a candidate slot. The replay refuses the residents' server (R10), so that takes a short window like T-9's, which stops the fleet.
- **Whether a pinned entity is worth repairing.** The validator accepts any observed world ID for `REPAIR_INFRA`, players and contracts included. Pinning narrows nothing there, and this gap predates it.
