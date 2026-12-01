"""Injected CPU scheduler failures keep the normative #333 hold across replacement."""
import hashlib
from pathlib import Path
import shutil
import tempfile

from run_cpu_decode_fault import native_with_fault
from run_cpu_loopback import HERE, wait_until
from run_cpu_single_hold import (FixtureReservation, Key, LaunchRegistry, Ledger, MODEL, MODEL_SHA,
                                 ObservedPeer, native_with_peer, body, request)


FAULT_MARKERS = {
    'decode': b'CPU native fault probe: injected decode failure',
    'post_decode': b'injected post-decode failure after completion',
}


def exercise(probe):
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-fault-') as directory:
        root = Path(directory)
        witness = Ledger.initialize(root / 'witness.db', bound=True)
        launches = LaunchRegistry.provision(witness.path, 'cpu')
        original = launches.launch('cpu', expected=None)
        key = Key('alice', 'cpu', original.generation, 'same')
        path = root / 'normative.db'
        store = FixtureReservation.initialize(path)
        peer = ObservedPeer(witness, original, key, store)
        peer.proceed.set()
        assert witness.reserve(key) and store.reserve(peer.key)
        log_name = f'd124-{probe}'
        with native_with_fault(root, log_name, peer, probe) as (_, endpoint):
            status, _ = request(endpoint, '/completion', body('same', noema_trace_selector='sel0'))
            if probe == 'decode':
                assert status >= 400
            log = HERE / f'{log_name}.log'
            assert wait_until(lambda: FAULT_MARKERS[probe] in log.read_bytes(), 3)
            assert wait_until(lambda: b'discarded unfenced batch completions after failure' in log.read_bytes(), 3)
            assert store.status(peer.key) == 'RUNNING' and witness.state(key) == 'RUNNING'
        assert not peer.at_publish.is_set() and peer.error is None, repr(peer.error)
        reopened = FixtureReservation(path)
        assert reopened.status(peer.key) == 'RUNNING'
        replacement = launches.launch('cpu', expected=original.generation)
        # B1: a fresh request id, so a refusal can only come from the single-hold
        # index, never from a collision on the #333 request_id primary key.
        fresh = Key('bob', 'cpu', replacement.generation, 'fresh')
        next_peer = ObservedPeer(witness, replacement, fresh, reopened)
        assert witness.reserve(fresh) and not reopened.reserve(next_peer.key)
        # Positive control on a scratch copy: once the old hold is terminal, the
        # identical fresh reservation succeeds, so the refusal above is the hold.
        control = FixtureReservation(shutil.copy(path, root / 'control.db'))
        assert control.record_terminal(peer.key, 'CANCELLED_EXECUTION_ENDED') and control.reserve(next_peer.key)
        assert reopened.status(peer.key) == 'RUNNING' and reopened.status(next_peer.key) == 'UNKNOWN'
        with native_with_peer(root, f'{log_name}-replacement', next_peer) as (_, endpoint):
            assert request(endpoint, '/completion', body('fresh', noema_trace_selector='sel0'))[0] == 400
        assert 'rejected scheduler event: C ' in str(next_peer.error), repr(next_peer.error)
        assert not next_peer.at_publish.is_set()
        assert reopened.status(peer.key) == 'RUNNING' and reopened.status(next_peer.key) == 'UNKNOWN'


if __name__ == '__main__':
    with MODEL.open('rb') as model:
        assert hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA
    for fault in FAULT_MARKERS:
        exercise(fault)
    print('PASS native decode and post-decode faults retained the normative hold, which alone blocked a fresh '
          'request id after replacement')
