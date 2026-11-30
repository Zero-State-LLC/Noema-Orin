"""Durable reservation protocol for the synthetic scheduler, not live admission.

The fixture's trusted backend is the only caller of claim/record_terminal. This
module cannot authenticate a backend or prove accelerator completion. Use a
private, stable test directory; do not open a resident state database.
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
            db.executescript(_SCHEMA)
        return store

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self._uri, uri=True, timeout=0.2, isolation_level='IMMEDIATE')) as db:
            if db.execute('PRAGMA user_version').fetchone() != (1,):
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
        if parts is None or type(outcome) is not str or outcome not in (
                'NEVER_STARTED', 'COMPLETED', 'CANCELLED_EXECUTION_ENDED'):
            return False
        allowed_from = 'RESERVED' if outcome == 'NEVER_STARTED' else 'RUNNING'
        try:
            with self._db() as db:
                # A never-started proof is an atomic tombstone. A delayed claim
                # can no longer transition it to RUNNING after this commits.
                return db.execute(f'UPDATE work SET state = ? WHERE {_KEY} AND state IN (?, ?)',
                                  (outcome, *parts, allowed_from, outcome)).rowcount == 1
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
