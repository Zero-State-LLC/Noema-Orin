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
- A live writer can append or rotate during the scan. The report is a best-effort view of retained supported-schema telemetry, not an atomic snapshot, and malformed/torn JSON lines are skipped by the shared transition reader. A completed session can still have missing outcomes after a crash, transport drop or retention pruning.

Output is aggregate counts, bounded refusal-code labels and epoch coverage only. It deliberately omits observations, action arguments, Player IDs, raw exception text and consequence text. Unexpected refusal-code text becomes `OTHER`. `claim_label: TELEMETRY` and `evidence_scope: RETAINED_CONTROLLER_LOGS` do not confer canonical world or settlement authority.

## Remote use without changing fleet code

From a checkout with the tool, copy only the module to an operator scratch path on the Orin, then run it with the existing installed transition reader:

```bash
scp src/noema_orin/postdeploy.py orin:/tmp/noema-postdeploy.py
ssh orin '~/noema-players/.venv/bin/python /tmp/noema-postdeploy.py --since 1796027493'
```

This neither installs a package nor restarts a unit. Do not copy raw private transition logs into this public repository. Store reports privately unless the selected aggregate data is suitable for publication.
