"""Actual backend SIGKILL before publication must retain the normative hold."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import http.client
import json
from pathlib import Path
import signal
import sqlite3
import tempfile
from threading import Event

from run_cpu_single_hold import (FixtureReservation, Key, LaunchRegistry, Ledger, MODEL, MODEL_SHA,
                                 SingleHoldPeer, body, native_with_peer, request)


class CrashBeforeAcceptance(Exception):
    pass


class CrashGate(SingleHoldPeer):
    def __init__(self, witness, launch, key, store, cutoff):
        super().__init__(witness, launch, key, store)
        self.cutoff = cutoff
        self.arrived, self.dead = Event(), Event()

    def event(self, fields):
        if fields[0] == self.cutoff:
            self.arrived.set()
            if not self.dead.wait(4):
                raise AssertionError('test did not kill the backend at the gate')
            # The event reached the peer but was never accepted, even after death.
            raise CrashBeforeAcceptance(self.cutoff)
        return super().event(fields)


def generate(endpoint):
    try:
        return request(endpoint, '/completion', body('only', noema_trace_selector='sel0'))
    except (http.client.HTTPException, OSError):
        return None


def exercise(cutoff):
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-kill-') as name:
        root = Path(name)
        witness = Ledger.initialize(root / 'witness.db', bound=True)
        launches = LaunchRegistry.provision(witness.path, 'cpu')
        first = launches.launch('cpu', expected=None)
        key = Key('alice', 'cpu', first.generation, 'only')
        path = root / 'normative.db'
        store = FixtureReservation.initialize(path)
        peer = CrashGate(witness, first, key, store, cutoff)
        assert witness.reserve(key) and store.reserve(peer.key)
        tag = cutoff.lower()
        with native_with_peer(root, f'd124-kill-{tag}', peer) as (daemon, endpoint):
            with ThreadPoolExecutor(1) as pool:
                future = pool.submit(generate, endpoint)
                try:
                    assert peer.arrived.wait(5), repr(peer.error)
                    assert store.status(peer.key) == 'RUNNING'
                    assert witness.state(key) == ('RUNNING' if cutoff == 'A' else 'RETIRED')
                    with closing(sqlite3.connect(witness.path)) as db:
                        if cutoff == 'A':
                            assert db.execute('SELECT outcome FROM slice_attempt').fetchall() == [('ACTIVE',)]
                            assert db.execute('SELECT fenced FROM batch').fetchall() == [(0,)]
                            assert not future.done()
                        else:
                            assert db.execute('SELECT count(*) FROM batch WHERE fenced=0').fetchone() == (0,)
                            status, response = future.result(timeout=2)
                            assert status == 200 and json.loads(response)['tokens_predicted'] == 8
                finally:
                    daemon.kill()
                    daemon.wait(timeout=3)
                    peer.dead.set()
                assert daemon.returncode == -signal.SIGKILL
                if cutoff == 'A':
                    assert future.result(timeout=3) is None
        assert isinstance(peer.error, CrashBeforeAcceptance), repr(peer.error)
        reopened = FixtureReservation(path)
        assert reopened.status(peer.key) == 'RUNNING'
        replacement = launches.launch('cpu', expected=first.generation)
        assert replacement is not None
        fresh = Key('bob', 'cpu', replacement.generation, 'fresh')
        next_peer = SingleHoldPeer(witness, replacement, fresh, reopened)
        assert witness.reserve(fresh) and not reopened.reserve(next_peer.key)
        with native_with_peer(root, f'd124-kill-{tag}-replacement', next_peer) as (_, endpoint):
            assert request(endpoint, '/completion', body('fresh', noema_trace_selector='sel0'))[0] == 400
        assert 'rejected scheduler event: C ' in str(next_peer.error), repr(next_peer.error)
        assert reopened.status(peer.key) == 'RUNNING' and reopened.status(next_peer.key) == 'UNKNOWN'


if __name__ == '__main__':
    with MODEL.open('rb') as model:
        assert hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA
    exercise('A')
    exercise('W')
    print('PASS SIGKILL before fenced progress or receipt kept the #333 hold across replacement')
