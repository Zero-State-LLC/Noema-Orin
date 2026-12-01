"""D-124: native CPU completion delivered into the unchanged #333 store."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Event, Thread
import time

from noema_orin.terminal_reservation import FixtureReservation, WorkKey
from run_cpu_peer_crash import (MODEL, MODEL_SHA, Key, Ledger, LaunchRegistry, Peer, body,
                                native_with_peer, request)


NORMATIVE_ATTEMPTS = 4  # bounded: 4 x (0.2 s #333 busy timeout + pause) stays under the native 4 s ACK deadline
NORMATIVE_PAUSE = 0.05


class SingleHoldPeer(Peer):
    """The batch ledger validates scheduler evidence; only #333 releases a hold.

    One request per launch: only manifest row 0 exists. Any other row is
    refused before the lab ledger is touched, so a second concurrent request on
    the n_parallel=2 target is denied cleanly instead of crashing the peer.

    Mapping into #333 (under the launch registry write lock, writer revalidated):
    C -> claim (RESERVED to RUNNING); W -> COMPLETED (RUNNING only);
    T -> NEVER_STARTED (RESERVED only, so it cannot follow a claim).
    Nothing maps to CANCELLED_EXECUTION_ENDED: the native patch sends no cancel
    proof, so cancel, local timeout, fault and backend death keep the hold.
    A #333 write is retried a bounded number of times, each attempt under a
    fresh writer check, and only while handling the native frame that carries
    the proof. Only a refused #333 write is retried (for example SQLITE_BUSY
    past the 0.2 s store timeout); a revoked writer or a registry failure ends
    the attempt. Lab ledger state is never read back as authority for a #333
    write, and there is no repair after the frame is answered.
    """

    def __init__(self, witness, launch, key, store, attempts=NORMATIVE_ATTEMPTS):
        super().__init__(witness, launch, [key])
        self.store = store
        self.registry = LaunchRegistry(witness.path)
        self.key = WorkKey(key.owner, key.backend, key.generation, key.request)
        self.normative_attempts = attempts
        self.normative_tries = []
        self.allow_close.set()
        self.release.set()

    def event(self, fields):
        op, *args = fields
        if (op == 'C' and args[1:2] != ['0']) or (op == 'T' and args[:1] != ['0']):
            return False  # unknown manifest row: one request per launch
        if not super().event(fields):
            return False
        if op not in ('C', 'T', 'W'):
            return True
        if op == 'W' and self.tasks[int(args[0])].key != self.keys[0]:
            return False
        return self.normative(op)

    def normative_write(self, op):
        if op == 'C':
            return self.store.claim(self.key)
        if op == 'T':
            return self.store.record_terminal(self.key, 'NEVER_STARTED')
        return self.store.record_terminal(self.key, 'COMPLETED')

    def normative(self, op):
        tries = 0
        try:
            for attempt in range(self.normative_attempts):
                if attempt:
                    time.sleep(NORMATIVE_PAUSE)
                tries += 1
                try:
                    # The witness transaction is already closed. Revalidate with the same
                    # write lock as launch CAS and keep it until the #333 operation ends.
                    with self.registry.writer(self.launch):
                        if self.normative_write(op):
                            return True
                except (PermissionError, sqlite3.Error):
                    return False  # revoked writer or registry failure: never retried
            return False
        finally:
            self.normative_tries.append((op, tries))


class ObservedPeer(SingleHoldPeer):
    def __init__(self, witness, launch, key, store):
        super().__init__(witness, launch, key, store)
        self.at_publish, self.proceed, self.finished = Event(), Event(), Event()
        self.accepted = None

    def event(self, fields):
        if fields[0] != 'W':
            return super().event(fields)
        self.at_publish.set()
        if not self.proceed.wait(3):
            return False
        try:
            self.accepted = super().event(fields)
            return self.accepted
        finally:
            self.finished.set()


def exercise(locked):
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-') as tmp:
        root = Path(tmp)
        witness = Ledger.initialize(root / 'witness.db', bound=True)
        launch = LaunchRegistry.provision(witness.path, 'cpu').launch('cpu', expected=None)
        native_key = Key('alice', 'cpu', launch.generation, 'only')
        store_path = root / 'single-hold.db'
        store = FixtureReservation.initialize(store_path)
        peer = ObservedPeer(witness, launch, native_key, store)
        foreign = WorkKey('bob', 'cpu', launch.generation, 'only')
        fallback = WorkKey('alice', 'other', 'replacement', 'new')
        assert witness.reserve(native_key) and store.reserve(peer.key)
        assert not store.reserve(foreign)
        with native_with_peer(root, 'd124-locked' if locked else 'd124-success', peer) as (_, endpoint):
            with ThreadPoolExecutor(1) as pool, closing(sqlite3.connect(store_path)) as locker:
                result = pool.submit(request, endpoint, '/completion', body('only', noema_trace_selector='sel0'))
                try:
                    assert peer.at_publish.wait(5), repr(peer.error)
                    status, payload = result.result(timeout=2)
                    assert status == 200 and json.loads(payload)['tokens_predicted'] == 8
                    assert witness.state(native_key) == 'RETIRED'
                    assert store.status(peer.key) == 'RUNNING' and not store.reserve(fallback)
                    assert store.status(foreign) == 'UNKNOWN'
                    if locked:
                        locker.execute('BEGIN IMMEDIATE')
                    peer.proceed.set()
                    assert peer.finished.wait(2)
                    assert peer.accepted is not locked
                finally:
                    peer.proceed.set()
                    locker.rollback()
            if locked:
                assert request(endpoint, '/completion', body('only', noema_trace_selector='sel0'))[0] == 400
        assert witness.state(native_key) == 'COMPLETED'  # never substitutes for a #333 receipt
        reopened = FixtureReservation(store_path)
        assert reopened.status(peer.key) == ('RUNNING' if locked else 'COMPLETED')
        assert reopened.status(foreign) == 'UNKNOWN'
        assert reopened.reserve(fallback) is not locked
        if locked:
            assert 'rejected scheduler event: W ' in str(peer.error), repr(peer.error)
        else:
            assert peer.error is None, repr(peer.error)


def transient_contention():
    """N3: a brief conflicting #333 writer during publication is retried, not fatal."""
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-busy-') as tmp:
        root = Path(tmp)
        witness = Ledger.initialize(root / 'witness.db', bound=True)
        launch = LaunchRegistry.provision(witness.path, 'cpu').launch('cpu', expected=None)
        native_key = Key('alice', 'cpu', launch.generation, 'only')
        store_path = root / 'single-hold.db'
        store = FixtureReservation.initialize(store_path)
        peer = ObservedPeer(witness, launch, native_key, store)
        assert witness.reserve(native_key) and store.reserve(peer.key)
        with native_with_peer(root, 'd124-transient', peer) as (_, endpoint):
            with ThreadPoolExecutor(1) as pool, closing(sqlite3.connect(store_path, check_same_thread=False)) as locker:
                result = pool.submit(request, endpoint, '/completion', body('only', noema_trace_selector='sel0'))
                try:
                    assert peer.at_publish.wait(5), repr(peer.error)
                    assert result.result(timeout=2)[0] == 200
                    locker.execute('BEGIN IMMEDIATE')
                    releaser = Thread(target=lambda: (time.sleep(0.3), locker.rollback()))
                    releaser.start()
                    peer.proceed.set()
                    assert peer.finished.wait(3)
                    releaser.join()
                finally:
                    peer.proceed.set()
            assert peer.accepted is True, peer.normative_tries
            op, tries = peer.normative_tries[-1]
            assert op == 'W' and 1 < tries <= peer.normative_attempts, peer.normative_tries
        assert peer.error is None, repr(peer.error)
        assert witness.state(native_key) == 'COMPLETED'
        assert FixtureReservation(store_path).status(peer.key) == 'COMPLETED'


def reject_foreign_reservation():
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-foreign-') as tmp:
        root = Path(tmp)
        witness = Ledger.initialize(root / 'witness.db', bound=True)
        launch = LaunchRegistry.provision(witness.path, 'cpu').launch('cpu', expected=None)
        native_key = Key('alice', 'cpu', launch.generation, 'only')
        store = FixtureReservation.initialize(root / 'single-hold.db')
        peer = ObservedPeer(witness, launch, native_key, store)
        foreign = WorkKey('bob', 'cpu', launch.generation, 'only')
        assert witness.reserve(native_key) and store.reserve(foreign)
        with native_with_peer(root, 'd124-foreign', peer) as (_, endpoint):
            assert request(endpoint, '/completion', body('only', noema_trace_selector='sel0'))[0] == 400
        assert 'rejected scheduler event: C ' in str(peer.error), repr(peer.error)
        assert not peer.at_publish.is_set()
        assert store.status(peer.key) == 'UNKNOWN' and store.status(foreign) == 'RESERVED'
        with closing(sqlite3.connect(witness.path)) as db:
            assert db.execute('SELECT count(*) FROM batch').fetchone() == (0,)


if __name__ == '__main__':
    with MODEL.open('rb') as model:
        assert hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA
    exercise(False)
    exercise(True)
    transient_contention()
    reject_foreign_reservation()
    print('PASS exact #333 completion, held SQLite contention keeps the hold, transient contention retried '
          'to COMPLETED, and foreign reservation refusal')
