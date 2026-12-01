"""Native CPU scheduler to durable fixture: inherited socket pair, no log evidence."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import socket
import sys
import tempfile
from threading import Barrier, Thread

from run_cpu_generation_recovery import BINARY, MODEL, MODEL_SHA, body, request, server, wait_until

sys.path.insert(0, str(BINARY.parents[2] / 'llama-receipt-lab/tools/server/noema-cpu-lab'))
from launch_generation import LaunchRegistry
from two_slot_ownership import Key, Ledger
from native_ledger_peer import Peer


def run():
    with MODEL.open('rb') as model:
        assert hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA
    native = BINARY.with_name('noema-native-cpu-lab')
    options = {'native_target': True, 'trace': True, 'bind_keys': True, 'binary': native}
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-dur-') as temp:
        root = Path(temp)
        ledger = Ledger.initialize(root / 'durable.db', bound=True)
        launch = LaunchRegistry.provision(ledger.path, 'cpu').launch('cpu', expected=None)
        keys = [Key(owner, 'cpu', launch.generation, 'same') for owner in ('alice', 'bob')]
        for key in keys:
            assert ledger.reserve(key)
        manifest = root / 'manifest.txt'
        manifest.touch(mode=0o600)
        manifest.write_text(''.join(f'sel{i} {k.owner} {k.backend} {k.generation} {k.request}\n' for i, k in enumerate(keys)))
        with server(root, manifest, 'unused', 'native-ledger-unsupported-fd', ledger_fd=0, reject=True, **options):
            pass
        peer = Peer(ledger, launch, keys)
        rx, tx = socket.socketpair()
        with rx, tx:
            bridge = Thread(target=peer.serve, args=(rx,), daemon=True)
            bridge.start()
            try:
                with server(root, manifest, 'unused', 'native-durable', ledger_fd=tx.fileno(), ledger_key=peer.key_material(), **options) as (_, endpoint):
                    tx.close()
                    barrier = Barrier(2, timeout=3)
                    def run_request(i):
                        barrier.wait()
                        status, result = request(endpoint, '/completion', body('same', n_predict=16, noema_trace_selector=f'sel{i}'))
                        assert status == 200 and json.loads(result)['tokens_predicted'] == 16
                    with ThreadPoolExecutor(2) as pool:
                        work = [pool.submit(run_request, i) for i in range(2)]
                        try:
                            assert peer.before_close.wait(8), f'no mixed batch close reached: {peer.error!r}'
                            assert all(ledger.state(key) == 'RUNNING' for key in keys)
                            assert not ledger.reserve(Key('alice', 'alt', 'new', 'fallback'))
                            peer.allow_close.set()
                            assert peer.waiting.wait(8), f'no native publication reached: {peer.error!r}'
                            assert ledger.state(peer.first.key) == 'RETIRED'
                            other = next(key for key in keys if key != peer.first.key)
                            assert ledger.state(other) in ('RUNNING', 'RETIRED')
                            assert not ledger.reserve(Key(other.owner, 'alt', 'new', 'fallback'))
                        finally:
                            peer.allow_close.set()
                            peer.release.set()
                        for item in work:
                            item.result(timeout=8)
                    assert wait_until(lambda: all(ledger.state(key) == 'COMPLETED' for key in keys), 3)
            finally:
                peer.release.set()
                tx.close()
                bridge.join(timeout=2)
                if bridge.is_alive():
                    try:
                        rx.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass  # child already closed the other end
                    bridge.join(timeout=2)
            assert not bridge.is_alive() and peer.error is None, repr(peer.error)
        assert peer.mixed > 0
        assert all(Ledger(ledger.path).state(key) == 'COMPLETED' for key in keys)
    return {'exact_native_claims_and_fenced_receipts': True, 'pending_batch_held_both': True,
            'publication_wait_held_both': True,
            'shared_batches': peer.mixed, 'receipts_survived_exit': True}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
