# Private fact vector qualification

[Spec 634](https://github.com/Zero-State-LLC/Noema-Orin/issues/634) and [ticket 635](https://github.com/Zero-State-LLC/Noema-Orin/issues/635) cover a local experiment. D-184 leaves every production caller unchanged. The [flag 1 receipt](evidence/V1-FLAG-1-2026-12-13.md) counted 663,046 embedding calls and 401 chat calls. ScheduledEmbedder calls the underlying embedder directly and records duration independently of chat admission. The aggregate has no input cardinality. The synthetic results below cannot quantify historical redundancy.

## Reproduce

Run from the repository root with Python 3.12 and SQLite FTS5.

```sh
PYTHONPATH=src python3 scripts/measure_vector_reuse.py
PYTHONPATH=src python3 -m unittest discover -s tests -p test_vector_reuse.py
```

The control and candidate each ingest 24 facts on 20 rounds. Four values change halfway through. A deterministic 32-dimensional fixture counts every call and checks whether the memory database is in a transaction. After invalidating old values, the experiment compares the top five results on 24 queries. Query inference is excluded from the write counts.

| Measure | Control | Revision supplied |
| --- | ---: | ---: |
| Unique inputs | 28 | 28 |
| Fact embedding calls | 480 | 28 |
| Calls inside a write transaction | 480 | 0 |

The candidate avoided 452 repeat calls and matched all 24 exact result lists. Restricting scoring to 12 FTS candidates retained 84 of 120 top-five entries on this fixture. Exact recall remains the default. The shortlist can miss semantic-only matches. No quality, energy, latency or throughput claim follows from the synthetic vector function.

## Operation and rollback

Only supply the optional `embedding_revision` argument to Memory or Memory.scoped after verifying the immutable model artifact and preprocessing configuration. The identity also binds the model name, dimension and whitespace normalization version. Keep separate directories for separate private scopes. The cache lives in the existing fact_embeddings rows. An optional partial index supports matching current text. No raw input, query or vector is written to telemetry.

A refresh updates the observation sequence within a short transaction. On a miss the thread-affine connection makes one synchronous call outside that transaction, with no queue. Repeated text can reuse a completed vector within that database. A reentrant call cannot enqueue more inference. Independent processes can compute the same miss. The conditional insert discards stale or superseded results and never overwrites a competing insertion. Failures leave the observed fact available to FTS and eligible for a later retry. Queries with a different revision exclude incompatible vectors.

To withdraw, omit the revision and any candidate limit. Legacy reads ignore revision-tagged vectors. A subsequent ordinary observation repopulates the legacy embedding. No data deletion or migration is needed. Keep live qualification separate under D-178.
