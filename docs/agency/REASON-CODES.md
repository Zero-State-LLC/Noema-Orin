# Turn reason codes (T-4)

T-4 (#397) implements the v1 SPEC's R2. When the model chooses a turn, it now returns `{choice, reason_code}`. Before T-4 it returned `{choice, why}`, where `why` was up to 80 characters of free text.

## The codes

The codes live in one module, `src/noema_orin/reason_codes.py`. This is version 1.

| Code | Meaning given to the model |
|---|---|
| `role_work` | your role's own work |
| `goal_step` | a step toward your current goal |
| `need` | restore a budget you are short of |
| `social` | deal with another Player |
| `explore` | go somewhere new |
| `vary` | break a repeat |
| `wait` | nothing better now |

A new code, or a changed meaning, is a new `VERSION`.

## How an answer is checked

- **`local_first`.** The JSON schema sent to llama-server allows only a valid menu index and one of the codes. No other key is allowed.
- **`cloud_first`.** The Worker returns free text, and the first JSON object in it is checked after the call. Extra keys are ignored and not kept.
- **Invalid answers.** An answer that fails is rejected, and the rejection is counted by the first rule it broke:
  - `shape`: not a JSON object, or empty.
  - `choice`: not an integer index into the menu. `true` and `1.0` count as not integers.
  - `reason_code`: missing, not a string, or not exactly one of the codes. Case and spaces count.

  `_ask` then returns nothing. `decide()` takes the existing `_role_fallback` chain, unchanged.

## Where the counts appear

The session line carries two fields, each only when it is non-zero for that session:
- `reason_codes`, for example `{"version": 1, "role_work": 3, "wait": 1}`.
- `choice_rejected`, for example `{"reason_code": 1}`.

The session line names the member and the role, so totals per resident and per role are a sum over these lines.

## Privacy (SPEC R8)

A reason code describes private cognition.
- It never reaches the world. It is not added to the proposal's arguments.
- It is not on the per-turn line, the transition log or the outcome journal. Only the session aggregates above appear.
