# Adapter evidence from an isolated Worker

**OBSERVED** · D-160 keeps the exact engine revision in [engine_rules.py](../src/noema_orin/engine_rules.py). [The source check](../scripts/check_cross_repo.py) compares the cited lines with another checkout. [The behavior check](../scripts/check_engine_behavior.py) exercises the TypeScript command handler and passes its REFINE choices to the existing Orin custodian menu. Both run in CI. The behavior job executes only the reviewed pin.

**OBSERVED** · The [probe](../scripts/engine_probe.mjs) builds a fresh `test.hosted-canonical.*` world and an isolated Agent Player per case. The Controller reads the REFINE affordances from LOOK. The command handler then receives the attempted command even if no matching choice was offered, so refusals have independent outcomes. The comparison checks the pre-command budget and lots on refusals. It uses an in-memory settlement callback.

| Isolated input | Recorded result |
|---|---|
| Two SOUND units, with and without prior REFINED units | OBSERVED · The menu offers REFINE. It produces one additional REFINED unit. |
| REFINED alone, mixed grades, WORN, or a shortfall after reconciliation | OBSERVED · The menu omits REFINE. The refused command leaves material lots and budgets unchanged. |
| Insufficient energy or compute | OBSERVED · Both choices are unavailable. Neither refusal carries an observation. |
| INSPECT with an absent entity | OBSERVED · The refusal projects the same inventory, equipment, material lots and lot lines as LOOK. |
| MOVE with an absent exit | OBSERVED · The refusal carries an observation without the four holdings fields. |

## Reproduction

**OBSERVED** · Use Python 3.10 or newer and Node 24. The adjacent Noema Git store must contain the reviewed D-160 commit. From the Orin root, run the following checks. The optional comparison executes code from the selected commit, so use a reviewed local checkout.

```sh
PYTHONPATH=src python3 scripts/check_engine_behavior.py ../Noema
PYTHONPATH=src python3 scripts/check_engine_behavior.py ../Noema --candidate "$(git -C ../Noema rev-parse HEAD)"
```

**OBSERVED** · The [generated record](../fixtures/engine-behavior.json) stores the source commit and a SHA-256 digest of compact, key-sorted case JSON. A change in revision alone leaves the digest unchanged. The check names missing, unexpected or different cases. After a reviewed D-160 change, `PYTHONPATH=src python3 scripts/check_engine_behavior.py ../Noema --write` generates the record only at ENGINE_PIN. Review its diff with the independent [expectations](../tests/test_engine_behavior.py). A candidate comparison cannot write the record.

**NOT_COMPUTABLE** · These cases cannot establish end-to-end Controller transport, durable receipts, fleet behavior or the outcome of any untested command. The probe makes no hosted requests or changes to the historical receipt source.
