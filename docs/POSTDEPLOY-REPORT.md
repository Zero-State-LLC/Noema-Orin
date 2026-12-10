# Read-only post-deployment outcome report

Run against retained Controller transition logs, without credentials, network calls, database writes or service restarts:

```bash
PYTHONPATH=src python3 -m noema_orin.postdeploy \
  --root "$HOME/noema-players" --since 1796027493
```

`--since` is an inclusive Unix epoch. Optional `--until` is exclusive, so a fixed window can be rerun. Use repeatable `--member m02 --member m06` to narrow the default seven-member report. All retained numbered gzip segments and the current JSONL file are read. The tool does not silently limit the segment count.

## Interpretation

- Join turn and outcome rows on **(session, turn)**. Outcome rows have no timestamp, so the selected turn supplies the time boundary.
- `labelled = accepted + refused`; `turns = labelled + unknown`.
- Missing, invalid or contradictory outcomes are **unknown**, never accepted. Exact duplicates count once. Conflicting duplicate turn records are unknown as well.
- `NO_LOGS` means no transition files are present, as is currently expected for maint. It is not a healthy or accepted result. `READ_ERROR` means the member could not be read reliably; that member's counts are cleared rather than presenting a partial scan as complete.
- Exit 1 on a read error, 0 otherwise. Invalid arguments exit 2. Exit 0 does not mean world health, no refusals, full historical coverage or completed deployment acceptance.
- In builds that emit `outcomes.formation_fence_full`, this session-summary counter reports newly processed, verified formation attempts that were not credited because the replay fence was full. The journal retains its cumulative count across restarts. This is diagnostic telemetry, not a settlement count; an already-credited replay does not increment it, and a missing field on older builds is not an observed zero.
- A live writer can append or rotate during the scan. The report is a best-effort view of retained supported-schema telemetry, not an atomic snapshot, and malformed/torn JSON lines are skipped by the shared transition reader. A completed session can still have missing outcomes after a crash, transport drop or retention pruning.

Output is aggregate counts, bounded refusal-code labels and epoch coverage only. It deliberately omits observations, action arguments, Player IDs, raw exception text and consequence text. Unexpected refusal-code text becomes `OTHER`. `claim_label: TELEMETRY` and `evidence_scope: RETAINED_CONTROLLER_LOGS` do not confer canonical world or settlement authority.

## Attribute a bounded canary window

Use this checklist only after a separately authorized activation. The report above is read-only; it does not authorize a shared-venv install, a restart, or fleet widening. Record only approved aggregate evidence in the public issue.

1. **Before activation:** Record the reviewed source commit, candidate wheel SHA-256, expected SDK and live Worker pin, qualified package bytes, and rollback artifact. For each selected unit retain `MainPID`, `ExecMainStartTimestamp`, `NRestarts`, and the stdout log device, inode and size. Record the retained canonical journal receipt baseline privately. Do not reset or seed live journals.
2. **After activation:** Record the new `MainPID` and `ExecMainStartTimestamp` and confirm the unit uses the intended installed interpreter. Verify installed package bytes against the candidate wheel and the installed SDK version. A file check by itself is not proof an old process switched code; require both the new process identity and artifact evidence. Check that excluded units kept their PIDs.
3. **Close a fixed window:** On the device, convert the verified unit start time to Unix seconds, choose an exclusive end time after a completed session, and use that member's own bounds. Before and after collection, recheck PID, start time and automatic restart count; a changed identity invalidates a single-process window. For example, the read-only capture for `m05` is:

   ```bash
   unit=noema-player@m05.service
   systemctl --user show "$unit" -p MainPID -p ExecMainStartTimestamp -p NRestarts -p ActiveState
   start=$(systemctl --user show "$unit" -p ExecMainStartTimestamp --value)
   since=$(date -d "$start" +%s)  # GNU date on the Jetson
   until=$(date +%s)
   "$HOME/noema-players/.venv/bin/python" -m noema_orin.postdeploy \
     --root "$HOME/noema-players" --member m05 --since "$since" --until "$until"
   systemctl --user show "$unit" -p MainPID -p ExecMainStartTimestamp -p NRestarts -p ActiveState
   ```

   GNU `date +%s` truncates fractions; if an old and new process could both have logged in the start second, use a stricter boundary or exclude the ambiguous rows. A completed session summary must be after the verified start; a fresh turn only proves liveness. If stdout rotated, resolve the window from retained segments or mark the session count unknown.
4. **Keep evidence classes separate:** Report completed sessions and aggregate accepted/refused/unknown transition counts separately from `useful_outcomes`. The capped `outcome-journal.json` receipts contain no timestamp or session key. A journal delta can corroborate an attributable result but is not a complete post-start denominator; a pre-restart baseline may include the old process's final writes. If you cannot bind a settlement receipt to the candidate's window, report attribution as unknown. For a fixed window, `python -m noema_orin.soak_outcomes` counts that delta from a mark and says whether each count is `EXACT` or a `LOWER_BOUND` ([CW3-AND-DEPLOY-WINDOWS.md](handoff/CW3-AND-DEPLOY-WINDOWS.md#step-3-the-355-soak-observation-only)). Do not credit ordinary notices, offer acceptance, or a replay as new formation.
5. **Record a disposition:** Use the table below per member. A health failure, automatic restart, attribution gap, or missing completed session blocks widening; no qualifying outcome in a clean window is a hold, not evidence of a crash. Preserve role-specific blockers in #355 and do not use one role's result to assert another's effectiveness. A rollback or later restart is a separate operational decision.

| Member | Source / wheel SHA / SDK / Worker | PID / start UTC / window UTC | Completed sessions / restart delta / tracebacks | Accepted / refused / unknown | Attributable useful settlement or unknown | Disposition |
|---|---|---|---|---|---|---|
| `<member>` | `<artifact and runtime pins>` | `<exact process and fixed bounds>` | `<counts or unknown>` | `<retained telemetry>` | `<verified aggregate / no proof>` | `<hold / rollback proposed / widening proposed>` |

## Remote use without changing fleet code

From a checkout with the tool, copy only the module to an operator scratch path on the Orin, then run it with the existing installed transition reader:

```bash
scp src/noema_orin/postdeploy.py orin:/tmp/noema-postdeploy.py
ssh orin '~/noema-players/.venv/bin/python /tmp/noema-postdeploy.py --since 1796027493'
```

This neither installs a package nor restarts a unit. Do not copy raw private transition logs into this public repository. Store reports privately unless the selected aggregate data is suitable for publication.
