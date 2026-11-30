# Phase II persistence isolation (#299)

Source-only D-118. No live installation, migration or permission expansion.

## Integration API

```python
from noema_orin.scope import PersistenceScope, quarantine_inventory
from noema_orin.memory import Memory, WorldMap

scope = PersistenceScope.from_canonical(
    canonical_observation,  # authenticated Player observation, not readiness/config
    profile=explicit_profile,
    protocol=explicit_protocol,
    controller_id=explicit_controller_id,
    expected=previous_scope,  # optional comparison, never fills missing evidence
)
memory = Memory.scoped(root, scope=scope, embedder=embedder)
world_map = WorldMap.scoped(root, scope=scope)
```

The immutable scope requires all six nonempty identities. The observation must
supply world (`world_id` or `world`), genesis (`genesis_id` or `genesis_hash`) and
Player (`self` or `player_id`). Present aliases must agree. Explicit profile,
protocol and Controller identity are local namespace inputs, not invented
server-authenticated claims. If also present in the observation they must agree.
The caller owns the trust boundary: passing arbitrary config as the canonical
argument does not authenticate it. Official client 0.2.0 lacks authenticated
genesis, so its observations cannot activate these strict constructors.

`scope.shared_path(root)` and `scope.private_path(root)` return directories.
Both include a versioned SHA-256 digest over world/genesis/profile/protocol.
Only the private digest additionally includes Controller/Player identity. Six
compatible actors supplied the same root share map observations but not facts,
relations or embeddings. All map tables, including positions, routing edges,
listings, work and claims, are physically partitioned together. Hashing prevents
identifier path traversal. Existing symlink namespace components are rejected.
New SQLite files remain mode 0600 and new leaf directories mode 0700. This is not
a defense against an adversary already able to rewrite the local filesystem.

`Memory(mind)` and `WorldMap(root)` retain legacy compatibility. They are not
Phase II activation APIs. Root-owned adapter/session integration must use
`.scoped(...)`, validate fresh canonical identity on scope changes, close prior
handles and never silently reopen a legacy store after validation failure.
The same private directory API is available to root-owned projects, agenda,
models and evaluation stores without inventing new persistence services.

## Historical quarantine

`quarantine_inventory(root)` is a read-only dry run. It inventories unscoped
files with relative path, size, SHA-256 and `QUARANTINED_UNSCOPED` status. Files
remain in place, including SQLite sidecars. Strict constructors never read,
rename, copy or assign these bytes to a new world. The inventory is local
operator evidence, not public telemetry. No automatic migration exists.

## Test receipts

- Assertion RED, 2026-11-30 13:30:49Z: `PYTHONPATH=src python3 -m unittest discover -s tests -p test_scope_isolation.py -v`, 5 assertion failures, all specifically `Phase II requires a strict Memory constructor`. No import-error substitute.
- GREEN, 2026-11-30 13:31:49Z: same command, expanded to 6 tests, all pass in 0.132 s. Actual SQLite stores verify restart, world/genesis/profile/protocol negative controls, shared six-actor/private-identity derivation, facts/relations/semantic embeddings, listings/work/routes/claims exclusion, safe paths, symlink rejection, modes and immutable historical bytes.
- Legacy compatibility, same time: `PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_memory*.py' -v`, 13 tests pass in 0.131 s.

These are local source tests, not production effectiveness evidence. Actual
worker model identifier was not exposed by session tools. No global model
settings changed and no subordinate workers were spawned for this bounded slice.
