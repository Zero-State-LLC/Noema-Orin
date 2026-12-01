"""Loss of the native ACK does not undo or substitute for a #333 commit.

Cuts after C and W follow a #333 write. Cuts after P, S, A, F and R (N6b)
follow lab-only evidence after the claim: the #333 hold must stay RUNNING.
"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import socket
import sqlite3
import tempfile
from threading import Event

from run_cpu_loopback import wait_until
from run_cpu_single_hold import (FixtureReservation, Key, LaunchRegistry, Ledger, MODEL, MODEL_SHA,
                                 SingleHoldPeer, WorkKey, body, native_with_peer, request)


class CutAckPeer(SingleHoldPeer):
    def __init__(self, witness, launch, key, store, cutoff):
        super().__init__(witness, launch, key, store)
        self.cutoff = cutoff
        self.ops = []
        self.cut = Event()

    def serve(self, conn):
        self.conn = conn
        super().serve(conn)

    def event(self, fields):
        self.ops.append(fields[0])
        return super().event(fields)

    def acknowledge(self, seq):
        if self.ops[-1] == self.cutoff:
            # Called only after event() accepted. Close the actual channel before sendall.
            self.conn.shutdown(socket.SHUT_RDWR)
            self.cut.set()
        return super().acknowledge(seq)


def exercise(cutoff):
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-ack-') as tmp:
        root = Path(tmp)
        witness = Ledger.initialize(root / 'witness.db', bound=True)
        registry = LaunchRegistry.provision(witness.path, 'cpu')
        original = registry.launch('cpu', expected=None)
        key = Key('alice', 'cpu', original.generation, 'same')
        store_path = root / 'single-hold.db'
        store = FixtureReservation.initialize(store_path)
        peer = CutAckPeer(witness, original, key, store, cutoff)
        assert witness.reserve(key) and store.reserve(peer.key)
        expected_state = 'COMPLETED' if cutoff == 'W' else 'RUNNING'
        with native_with_peer(root, f'd124-ack-loss-{cutoff.lower()}', peer) as (_, endpoint):
            status, payload = request(endpoint, '/completion', body('same', noema_trace_selector='sel0'))
            if cutoff == 'C':
                assert status == 400
            elif cutoff in ('R', 'W'):
                # The final HTTP reply is queued before R and W: 200 is not completion.
                assert status == 200 and json.loads(payload)['tokens_predicted'] == 8
            else:
                assert status >= 400, status
            assert peer.cut.wait(3), repr(peer.error)
            assert store.status(peer.key) == expected_state
        assert isinstance(peer.error, BrokenPipeError), repr(peer.error)
        assert peer.ops[-1] == cutoff and peer.ops.count(cutoff) == 1, peer.ops
        with closing(sqlite3.connect(witness.path)) as db:
            batches = db.execute('SELECT fenced FROM batch').fetchall()
        if cutoff == 'C':
            assert peer.ops == ['C'] and batches == []
        elif cutoff in ('P', 'S', 'A'):
            assert batches == [(0,)], batches
        else:
            assert batches and all(row == (1,) for row in batches), batches
        if cutoff == 'W':
            assert peer.ops[-2:] == ['R', 'W']
        if cutoff == 'R':
            assert 'W' not in peer.ops and witness.state(key) == 'RETIRED'
        reopened = FixtureReservation(store_path)
        assert reopened.status(peer.key) == expected_state and not reopened.reserve(peer.key)
        replacement = registry.launch('cpu', expected=original.generation)
        replay = SingleHoldPeer(witness, replacement, key, reopened)
        with native_with_peer(root, f'd124-ack-replay-{cutoff.lower()}', replay) as (_, endpoint):
            assert request(endpoint, '/completion', body('same', noema_trace_selector='sel0'))[0] == 400
        assert 'rejected scheduler event: C ' in str(replay.error), repr(replay.error)
        assert reopened.status(peer.key) == expected_state
        # A different exact work key can only proceed if the old one really settled.
        next_launch = registry.launch('cpu', expected=replacement.generation)
        assert not reopened.reserve(WorkKey('bob', 'cpu', next_launch.generation, 'same'))
        fresh = Key('bob', 'cpu', next_launch.generation, 'fresh')
        followup = SingleHoldPeer(witness, next_launch, fresh, reopened)
        assert witness.reserve(fresh)
        assert reopened.reserve(followup.key) == (cutoff == 'W')
        with native_with_peer(root, f'd124-ack-fresh-{cutoff.lower()}', followup) as (_, endpoint):
            status, payload = request(endpoint, '/completion', body('fresh', noema_trace_selector='sel0'))
            if cutoff == 'W':
                assert status == 200 and json.loads(payload)['tokens_predicted'] == 8
                assert wait_until(lambda: reopened.status(followup.key) == 'COMPLETED', 3)
            else:
                assert status == 400 and reopened.status(followup.key) == 'UNKNOWN'
        assert reopened.status(peer.key) == expected_state


if __name__ == '__main__':
    with MODEL.open('rb') as model:
        assert hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA
    for point in ('C', 'P', 'S', 'A', 'F', 'R', 'W'):
        exercise(point)
    print('PASS ACK loss after C, P, S, A, F, R and W preserved the #333 claim or receipt, denied old replay, '
          'and admitted fresh work only after the W receipt')
