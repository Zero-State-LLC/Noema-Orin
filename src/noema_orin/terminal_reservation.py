"""Durable reservation protocol for the synthetic scheduler, not live admission.

The fixture's trusted backend is the only caller of claim/record_terminal. This
module cannot authenticate a backend or prove accelerator completion. Use a
private, stable test directory; do not open a resident state database.

Schema 2 (T-13, D-141) adds the terminal state FAILED: the local worker is
confirmed gone and no result was committed (D-124 "Timeout hold release").
New stores are schema 2. Schema-1 stores keep working exactly as before and
can never hold FAILED; they are never migrated in place.

D-143: `TerminalReservationStore.prune_terminal` deletes terminal rows only,
for keys its caller names (T-13's reaper, after counting them). The schema is
unchanged and the fixture itself has no delete.
"""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import sqlite3

_LIMIT = 300
_KEY = 'scope = ? AND backend = ? AND generation = ? AND request_id = ?'
_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE work (
    scope TEXT NOT NULL, backend TEXT NOT NULL, generation TEXT NOT NULL,
    request_id TEXT PRIMARY KEY NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('RESERVED', 'RUNNING', 'COMPLETED',
                                         'CANCELLED_EXECUTION_ENDED', 'NEVER_STARTED'))
);
CREATE UNIQUE INDEX one_held_reservation ON work ((1)) WHERE state IN ('RESERVED', 'RUNNING');
PRAGMA user_version = 1;
COMMIT;
"""
_SCHEMA_V2 = """
BEGIN IMMEDIATE;
CREATE TABLE work (
    scope TEXT NOT NULL, backend TEXT NOT NULL, generation TEXT NOT NULL,
    request_id TEXT PRIMARY KEY NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('RESERVED', 'RUNNING', 'COMPLETED',
                                         'CANCELLED_EXECUTION_ENDED', 'NEVER_STARTED', 'FAILED'))
);
CREATE UNIQUE INDEX one_held_reservation ON work ((1)) WHERE state IN ('RESERVED', 'RUNNING');
PRAGMA user_version = 2;
COMMIT;
"""
_VERSIONS = ((1,), (2,))
_PRUNE_MAX = 500
_TERMINAL = ('NEVER_STARTED', 'COMPLETED', 'CANCELLED_EXECUTION_ENDED', 'FAILED')


@dataclass(frozen=True)
class WorkKey:
    scope: str
    backend: str
    generation: str
    request_id: str


def _parts(key):
    if type(key) is not WorkKey:
        return None
    parts = key.scope, key.backend, key.generation, key.request_id
    if not all(type(v) is str and 0 < len(v) <= 128 and v.isascii() and
               all(c.isalnum() or c in '._:-' for c in v) for v in parts):
        return None
    return parts


class FixtureReservation:
    """One held request across all scopes on a pre-provisioned store.

    Commits persist before a positive return. There is no timeout, aging, or
    generation override for unresolved work. Bounded tombstones never expire;
    capacity fails closed at the fixture limit. Opening never creates a store.
    """
    def __init__(self, path: Path):
        self._uri = Path(path).absolute().as_uri() + '?mode=rw'

    @classmethod
    def initialize(cls, path: Path):
        """Explicitly provision a brand-new fixture store, never replace one."""
        path = Path(path)
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        store = cls(path)
        with closing(sqlite3.connect(store._uri, uri=True)) as db:
            db.execute('PRAGMA synchronous=FULL')
            db.executescript(_SCHEMA_V2)
        return store

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self._uri, uri=True, timeout=0.2, isolation_level='IMMEDIATE')) as db:
            if db.execute('PRAGMA user_version').fetchone() not in _VERSIONS:
                raise sqlite3.DatabaseError('unknown schema')
            db.execute('PRAGMA synchronous=FULL')
            with db:
                yield db

    def reserve(self, key):
        parts = _parts(key)
        if parts is None:
            return False
        try:
            with self._db() as db:
                return db.execute(
                    "INSERT INTO work SELECT ?, ?, ?, ?, 'RESERVED' "
                    'WHERE (SELECT COUNT(*) FROM work) < ?', (*parts, _LIMIT)).rowcount == 1
        except sqlite3.Error:
            return False

    def claim(self, key):
        """Atomic backend admission: only a reserved request can start."""
        parts = _parts(key)
        if parts is None:
            return False
        try:
            with self._db() as db:
                return db.execute(f"UPDATE work SET state = 'RUNNING' WHERE {_KEY} AND state = 'RESERVED'",
                                  parts).rowcount == 1
        except sqlite3.Error:
            return False

    def record_terminal(self, key, outcome):
        """Record a trusted fixture scheduler proof, not an HTTP acknowledgement."""
        parts = _parts(key)
        if parts is None or type(outcome) is not str or outcome not in _TERMINAL:
            return False
        allowed_from = 'RESERVED' if outcome == 'NEVER_STARTED' else 'RUNNING'
        try:
            with self._db() as db:
                if outcome == 'FAILED' and db.execute('PRAGMA user_version').fetchone() != (2,):
                    return False  # a schema-1 store cannot hold FAILED: the hold stays
                # A never-started proof is an atomic tombstone. A delayed claim
                # can no longer transition it to RUNNING after this commits.
                return db.execute(f'UPDATE work SET state = ? WHERE {_KEY} AND state IN (?, ?)',
                                  (outcome, *parts, allowed_from, outcome)).rowcount == 1
        except sqlite3.Error:
            return False

    def supports_failed(self):
        """True only for a readable schema-2 store, the only kind that can record FAILED."""
        try:
            with self._db() as db:
                return db.execute('PRAGMA user_version').fetchone() == (2,)
        except sqlite3.Error:
            return False

    def status(self, key):
        parts = _parts(key)
        if parts is not None:
            try:
                with self._db() as db:
                    row = db.execute(f'SELECT state FROM work WHERE {_KEY}', parts).fetchone()
                    if row is not None:
                        return row[0]
            except sqlite3.Error:
                pass
        return 'UNKNOWN'


class TerminalReservationStore(FixtureReservation):
    """Single-hold SQLite terminal reservation store for scheduled inference execution (#333/#337).

    Enforces the same durable `RESERVED -> RUNNING -> COMPLETED / CANCELLED_EXECUTION_ENDED /
    FAILED`, `RESERVED -> NEVER_STARTED` single-hold invariant as `FixtureReservation`
    (FAILED only on a schema-2 store):
    - Only one request across all scopes may be in `RESERVED` or `RUNNING` at any instant.
    - Commits use `PRAGMA synchronous=FULL` and `BEGIN IMMEDIATE`.
    - Opening never creates or replaces a missing store; callers must call `initialize(path)`
      on a dedicated reservation database (never a resident state database).
    - HTTP 200 responses without a durable `COMPLETED` commit from `record_terminal` are never
      counted as completed execution.
    """

    _MAX_BOUND = 100_000

    def __init__(self, path: Path, *, limit: int = _LIMIT):
        if type(limit) is not int or not 1 <= limit <= self._MAX_BOUND:
            raise ValueError('invalid reservation limit')
        super().__init__(path)
        self._limit = limit

    @classmethod
    def initialize(cls, path: Path, *, limit: int = _LIMIT):
        if type(limit) is not int or not 1 <= limit <= cls._MAX_BOUND:
            raise ValueError('invalid reservation limit')
        path = Path(path)
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        store = cls(path, limit=limit)
        with closing(sqlite3.connect(store._uri, uri=True)) as db:
            db.execute('PRAGMA synchronous=FULL')
            db.executescript(_SCHEMA_V2)
        return store

    def reserve(self, key):
        parts = _parts(key)
        if parts is None:
            return False
        try:
            with self._db() as db:
                return db.execute(
                    "INSERT INTO work SELECT ?, ?, ?, ?, 'RESERVED' "
                    'WHERE (SELECT COUNT(*) FROM work) < ?',
                    (*parts, self._limit),
                ).rowcount == 1
        except sqlite3.Error:
            return False

    def prune_terminal(self, request_ids, before_delete=None):
        """Delete terminal rows for these request ids only (D-143); return the counts actually deleted, per state.

        One short `BEGIN IMMEDIATE` on the store, at most 500 ids. Every delete names the terminal states, so a
        held RESERVED or RUNNING row is never deleted, whatever the caller believes. `before_delete(present)`
        sees `{request_id: state}` for the ids present, under the same lock and before any delete; if it raises,
        nothing is deleted. Returns None, deleting nothing, when the store cannot be read. Works on schema 1 and 2.
        The fixture (`FixtureReservation`) has no delete.
        """
        ids = list(request_ids)
        if len(ids) > _PRUNE_MAX or any(type(i) is not str for i in ids):
            raise ValueError('invalid prune batch')
        if not ids:
            return {}
        terminal = ','.join('?' * len(_TERMINAL))
        try:
            with self._db() as db:
                db.execute('BEGIN IMMEDIATE')
                present = dict(db.execute(
                    f"SELECT request_id, state FROM work WHERE request_id IN ({','.join('?' * len(ids))})",
                    ids).fetchall())
                if before_delete is not None:
                    before_delete(dict(present))
                deleted = {}
                for request_id, state in present.items():
                    if state in _TERMINAL and db.execute(
                            f'DELETE FROM work WHERE request_id = ? AND state IN ({terminal})',
                            (request_id, *_TERMINAL)).rowcount == 1:
                        deleted[state] = deleted.get(state, 0) + 1
                return deleted
        except sqlite3.Error:
            return None

    def summary(self) -> dict[str, int]:
        counts = {
            'RESERVED': 0,
            'RUNNING': 0,
            'COMPLETED': 0,
            'CANCELLED_EXECUTION_ENDED': 0,
            'NEVER_STARTED': 0,
            'FAILED': 0,
        }
        try:
            with self._db() as db:
                for state, n in db.execute('SELECT state, COUNT(*) FROM work GROUP BY state').fetchall():
                    if state in counts:
                        counts[state] = int(n)
        except sqlite3.Error:
            return {'status': 'UNKNOWN', **counts, 'total': 0, 'held': 0}
        total = sum(counts.values())
        held = counts['RESERVED'] + counts['RUNNING']
        return {**counts, 'total': total, 'held': held}
