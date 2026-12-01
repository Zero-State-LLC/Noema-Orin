"""Edge outcomes of the native CPU scheduler delivered into the #333 single-hold store.

empty_prompt (N4): "" is rejected before the claim. The native T frame maps to
#333 NEVER_STARTED from RESERVED, which frees the single hold for fresh work.

server_time_limit (N6f, D-124): t_max_predict_ms is a local timeout under
#330. HTTP 200 arrives, but nothing is published and the #333 hold stays
RUNNING, which blocks fresh work.

client_disconnect (N6e): the client drops a streaming completion mid-stream.
The scheduler cancels the task without a cancel proof, so the #333 hold stays
RUNNING, which blocks fresh work.
"""
import hashlib
import json
from pathlib import Path
import socket
import tempfile
from threading import Event

from run_cpu_generation_recovery import connection
from run_cpu_loopback import HERE, wait_until
from run_cpu_single_hold import (FixtureReservation, Key, LaunchRegistry, Ledger, MODEL, MODEL_SHA,
                                 SingleHoldPeer, WorkKey, body, native_with_peer, request)


def setup(root, request_id):
    witness = Ledger.initialize(root / 'witness.db', bound=True)
    launch = LaunchRegistry.provision(witness.path, 'cpu').launch('cpu', expected=None)
    key = Key('alice', 'cpu', launch.generation, request_id)
    path = root / 'single-hold.db'
    store = FixtureReservation.initialize(path)
    return witness, launch, key, path, store


def fresh_work(launch):
    return WorkKey('bob', 'cpu', launch.generation, 'fresh')


def empty_prompt():
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-empty-') as tmp:
        witness, launch, key, path, store = setup(Path(tmp), 'only')
        peer = SingleHoldPeer(witness, launch, key, store)
        assert witness.reserve(key) and store.reserve(peer.key)
        assert not store.reserve(fresh_work(launch))
        with native_with_peer(Path(tmp), 'd124-empty-prompt', peer) as (daemon, endpoint):
            status, payload = request(endpoint, '/completion', body('only', prompt='', noema_trace_selector='sel0'))
            assert status == 400 and b'retired as NEVER_STARTED' in payload, (status, payload)
            assert store.status(peer.key) == 'NEVER_STARTED' and witness.state(key) == 'NEVER_STARTED'
            # The tombstone consumed the selector; a later claim of the same key is refused.
            assert request(endpoint, '/completion', body('only', noema_trace_selector='sel0'))[0] == 400
            assert daemon.poll() is None
        assert [op for op, _ in peer.normative_tries] == ['T'], peer.normative_tries
        reopened = FixtureReservation(path)
        assert reopened.status(peer.key) == 'NEVER_STARTED'
        assert reopened.reserve(fresh_work(launch))  # capacity released only by the #333 tombstone


def server_time_limit():
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-limit-') as tmp:
        witness, launch, key, path, store = setup(Path(tmp), 'only')
        peer = SingleHoldPeer(witness, launch, key, store)
        assert witness.reserve(key) and store.reserve(peer.key)
        with native_with_peer(Path(tmp), 'd124-time-limit', peer) as (_, endpoint):
            status, payload = request(endpoint, '/completion',
                                      body('only', n_predict=400, t_max_predict_ms=1, noema_trace_selector='sel0'))
            reply = json.loads(payload)
            assert status == 200 and reply['stop_type'] == 'limit' and reply['tokens_predicted'] < 400, reply
            assert wait_until(lambda: b'treated as local timeout' in (HERE / 'd124-time-limit.log').read_bytes(), 2)
            assert not wait_until(lambda: store.status(peer.key) != 'RUNNING', 1), store.status(peer.key)
        assert peer.error is None, repr(peer.error)
        assert 'W' not in [op for op, _ in peer.normative_tries], peer.normative_tries
        reopened = FixtureReservation(path)
        assert reopened.status(peer.key) == 'RUNNING' and not reopened.reserve(fresh_work(launch))
        return reply['tokens_predicted']


class FirstProgressGate(SingleHoldPeer):
    """Pauses on the first accepted slice so the client can drop mid-stream."""
    def __init__(self, *args):
        super().__init__(*args)
        self.paused, self.proceed = Event(), Event()

    def event(self, fields):
        accepted = super().event(fields)
        if fields[0] == 'A' and accepted and not self.paused.is_set():
            self.paused.set()
            if not self.proceed.wait(3):
                raise AssertionError('test did not release the paused slice')
        return accepted


def client_disconnect():
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-cancel-') as tmp:
        witness, launch, key, path, store = setup(Path(tmp), 'only')
        peer = FirstProgressGate(witness, launch, key, store)
        assert witness.reserve(key) and store.reserve(peer.key)
        with native_with_peer(Path(tmp), 'd124-disconnect', peer) as (daemon, endpoint):
            try:
                with connection(endpoint) as conn:
                    data = body('only', n_predict=1000, stream=True, noema_trace_selector='sel0')
                    conn.request('POST', '/completion', json.dumps(data), {'Content-Type': 'application/json'})
                    with conn.getresponse() as reply:
                        assert reply.status == 200
                        assert peer.paused.wait(5), repr(peer.error)
                        assert store.status(peer.key) == 'RUNNING'
                        conn.sock.shutdown(socket.SHUT_RDWR)
            finally:
                peer.proceed.set()
            native = next(iter(peer.tasks))
            log = HERE / 'd124-disconnect.log'
            assert wait_until(lambda: f'cancel task, id_task = {native}\n'.encode() in log.read_bytes(), 5)
            assert not wait_until(lambda: store.status(peer.key) != 'RUNNING', 1), store.status(peer.key)
            assert daemon.poll() is None
        assert peer.error is None, repr(peer.error)
        assert 'W' not in [op for op, _ in peer.normative_tries], peer.normative_tries
        reopened = FixtureReservation(path)
        assert reopened.status(peer.key) == 'RUNNING' and not reopened.reserve(fresh_work(launch))


if __name__ == '__main__':
    with MODEL.open('rb') as model:
        assert hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA
    empty_prompt()
    tokens = server_time_limit()
    client_disconnect()
    print(f'PASS empty prompt tombstoned NEVER_STARTED in #333 before claim and freed the hold; server time limit '
          f'after {tokens} tokens and a mid-stream client disconnect both kept the #333 hold RUNNING')
