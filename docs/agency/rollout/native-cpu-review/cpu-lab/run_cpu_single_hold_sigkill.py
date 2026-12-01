"""Actual backend SIGKILL before publication must retain the normative hold.

Two variants per cut (N1):
- withhold: the peer never accepts the frame that reached it at the cutoff.
  Retention here is caused by the peer, so it only shows that backend death
  and replacement do not release a hold that the peer withheld.
- process: the peer accepts the already-received frame only after the backend
  is dead. The kill is then the variable under test.
  - A cut: progress is recorded, but the dead backend never sends F, R or W,
    so the #333 hold stays RUNNING and blocks fresh work.
  - W cut: an authenticated W that fully arrived after fence and close is the
    scheduler's completion proof and it preceded the death. It commits
    COMPLETED, the lost ACK changes nothing (as in the ACK-loss harness), and
    fresh work is admitted. Process exit itself is never treated as proof.
"""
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
    def __init__(self, witness, launch, key, store, cutoff, after_death='withhold'):
        super().__init__(witness, launch, key, store)
        self.cutoff, self.after_death = cutoff, after_death
        self.arrived, self.dead = Event(), Event()
        self.processed_after_death = None

    def event(self, fields):
        if fields[0] == self.cutoff:
            self.arrived.set()
            if not self.dead.wait(4):
                raise AssertionError('test did not kill the backend at the gate')
            if self.after_death == 'process':
                # The frame fully arrived before the kill; handle it only now.
                self.processed_after_death = super().event(fields)
                return self.processed_after_death
            # The event reached the peer but was never accepted, even after death.
            raise CrashBeforeAcceptance(self.cutoff)
        return super().event(fields)


def generate(endpoint):
    try:
        return request(endpoint, '/completion', body('only', noema_trace_selector='sel0'))
    except (http.client.HTTPException, OSError):
        return None


def exercise(cutoff, after_death='withhold'):
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-kill-') as name:
        root = Path(name)
        witness = Ledger.initialize(root / 'witness.db', bound=True)
        launches = LaunchRegistry.provision(witness.path, 'cpu')
        first = launches.launch('cpu', expected=None)
        key = Key('alice', 'cpu', first.generation, 'only')
        path = root / 'normative.db'
        store = FixtureReservation.initialize(path)
        peer = CrashGate(witness, first, key, store, cutoff, after_death)
        assert witness.reserve(key) and store.reserve(peer.key)
        tag = cutoff.lower() + ('-processed' if after_death == 'process' else '')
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
        released = after_death == 'process' and cutoff == 'W'
        if after_death == 'process':
            # Accepted after death; only the ACK write to the dead backend fails.
            assert peer.processed_after_death is True, peer.normative_tries
            assert isinstance(peer.error, OSError), repr(peer.error)
            if cutoff == 'A':
                with closing(sqlite3.connect(witness.path)) as db:
                    assert db.execute('SELECT outcome FROM slice_attempt').fetchall() != [('ACTIVE',)]
                assert witness.state(key) == 'RUNNING'
        else:
            assert isinstance(peer.error, CrashBeforeAcceptance), repr(peer.error)
        reopened = FixtureReservation(path)
        assert reopened.status(peer.key) == ('COMPLETED' if released else 'RUNNING')
        replacement = launches.launch('cpu', expected=first.generation)
        assert replacement is not None
        fresh = Key('bob', 'cpu', replacement.generation, 'fresh')
        next_peer = SingleHoldPeer(witness, replacement, fresh, reopened)
        assert witness.reserve(fresh) and reopened.reserve(next_peer.key) is released
        with native_with_peer(root, f'd124-kill-{tag}-replacement', next_peer) as (_, endpoint):
            status, response = request(endpoint, '/completion', body('fresh', noema_trace_selector='sel0'))
        if released:
            assert status == 200 and json.loads(response)['tokens_predicted'] == 8
            assert next_peer.error is None, repr(next_peer.error)
            assert reopened.status(peer.key) == 'COMPLETED' and reopened.status(next_peer.key) == 'COMPLETED'
        else:
            assert status == 400
            assert 'rejected scheduler event: C ' in str(next_peer.error), repr(next_peer.error)
            assert reopened.status(peer.key) == 'RUNNING' and reopened.status(next_peer.key) == 'UNKNOWN'


if __name__ == '__main__':
    with MODEL.open('rb') as model:
        assert hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA
    for cut in ('A', 'W'):
        exercise(cut, 'withhold')
        exercise(cut, 'process')
    print('PASS peer-withheld A and W kept the #333 hold across SIGKILL and replacement; with the frame handled '
          'after SIGKILL, death before W kept the hold and a fully arrived fenced W committed COMPLETED')
