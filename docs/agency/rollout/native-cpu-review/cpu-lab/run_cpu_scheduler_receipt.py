"""Disposable CPU scheduler-to-SQLite receipt check; no TCP or production state.

Only a completed execution writes a receipt. Disconnect, cancel and slot release
leave the exact hold RUNNING (#337 forbids them as terminal evidence).
"""
import argparse
import hashlib
import http.client
import json
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from noema_orin.terminal_reservation import FixtureReservation, WorkKey
from run_cpu_loopback import BINARY, HERE, MODEL, MODEL_SHA, connection, metrics_idle, request, wait_until


def key(name):
    return WorkKey('cpu-lab', 'llama', 'generation-1', name)


def disconnect(endpoint, request_id, before_close=lambda: None):
    with connection(endpoint) as conn:
        conn.request('POST', '/completion', json.dumps({'prompt': 'A toy robot counted',
                     'n_predict': 1500, 'stream': True, 'ignore_eos': True, 'temperature': 0,
                     'noema_fixture_request_id': request_id}), {'Content-Type': 'application/json'})
        with conn.getresponse() as reply:
            assert reply.status == 200, reply.status
            for _ in range(16):
                line = reply.readline(16384)
                if line.startswith(b'data: '):
                    assert json.loads(line[6:]).get('stop') is False
                    break
            else:
                raise AssertionError('no nonterminal event')
            before_close()
            if conn.sock is not None:
                conn.sock.shutdown(socket.SHUT_RDWR)


def run(require_batch_close=False):
    with MODEL.open('rb') as file:
        assert hashlib.file_digest(file, 'sha256').hexdigest() == MODEL_SHA
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='noema-receipt-') as name:
        root = Path(name)
        endpoint, database = root / 'llama.sock', root / 'requests.db'
        store = FixtureReservation.initialize(database)
        log_path = HERE / 'cpu-receipt-server.log'
        with log_path.open('wb') as log:
            args = [str(BINARY), '--model', str(MODEL), '--host', str(endpoint), '--n-gpu-layers', '0',
                    '--threads', '2', '--parallel', '1', '--ctx-size', '4096', '--no-warmup', '--no-webui', '--metrics']
            env = {'PATH': '/usr/bin:/bin', 'HOME': name, 'TMPDIR': name,
                   'NOEMA_CPU_RECEIPT_LAB_DB': str(database), 'NOEMA_CPU_RECEIPT_LAB_GENERATION': 'generation-1'}
            daemon = subprocess.Popen(args, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            try:
                def ready():
                    assert daemon.poll() is None, 'daemon exited before ready'
                    try:
                        return request(endpoint, '/health')[0] == 200
                    except (OSError, http.client.HTTPException):
                        return False
                assert wait_until(ready, 15)
                ordinary = {'prompt': 'A small test', 'temperature': 0, 'n_predict': 10, 'ignore_eos': True}
                done = key('complete')
                assert store.reserve(done)
                status, _ = request(endpoint, '/completion', {**ordinary, 'noema_fixture_request_id': 'wrong'})
                assert status == 400 and store.status(done) == 'RESERVED', 'foreign request accepted'
                status, raw = request(endpoint, '/completion', {**ordinary, 'noema_fixture_request_id': done.request_id})
                assert status == 200 and json.loads(raw)['tokens_predicted'] == 10
                assert wait_until(lambda: store.status(done) == 'COMPLETED', 5), 'missing durable completion'
                if require_batch_close:
                    assert wait_until(lambda: b'deferred retirement reached fenced batch close' in log_path.read_bytes(), 2), (
                        'native completion did not go through the fenced batch-close path')
                status, _ = request(endpoint, '/completion', {**ordinary, 'noema_fixture_request_id': done.request_id})
                assert status == 400, 'terminal ID accepted for second execution'

                # #337: a disconnect, cancel task or slot release is not terminal
                # evidence. The slot goes idle but the durable hold must stay RUNNING
                # and keep blocking new work. Each loss case gets a fresh store
                # because the retained hold blocks the next reservation.
                def retained(work, store_now, name):
                    assert wait_until(lambda: metrics_idle(endpoint), 5), 'slot did not go idle'
                    assert not wait_until(lambda: store_now.status(work) != 'RUNNING', 1), (
                        name + ' wrote a terminal receipt from disconnect or slot release')
                    assert not store_now.reserve(key(name + '-next')), name + ' released capacity without a receipt'
                    held = root / (name + '.db')
                    database.rename(held)
                    return held, FixtureReservation.initialize(database)

                cancelled = key('disconnect')
                assert store.reserve(cancelled)
                disconnect(endpoint, cancelled.request_id)
                cancelled_db, store = retained(cancelled, store, 'disconnect')

                crashed = key('killed-controller')
                assert store.reserve(crashed)
                code = """
import json, sys, time
from run_cpu_loopback import connection
with connection(sys.argv[1]) as c:
    c.request('POST', '/completion', json.dumps(dict(prompt='Synthetic loss case', n_predict=3500,
              stream=True, ignore_eos=True, temperature=0, noema_fixture_request_id='killed-controller')),
              {'Content-Type': 'application/json'})
    with c.getresponse() as response:
        assert response.status == 200
        for _ in range(16):
            event = response.readline(16384)
            if event.startswith(b'data: '):
                assert json.loads(event[6:])['stop'] is False
                break
        else:
            raise AssertionError('no nonterminal event before Controller loss')
        print('STREAMING', flush=True)
        time.sleep(30)
"""
                with (root / 'controller-ready').open('w+b') as marker:
                    controller = subprocess.Popen([sys.executable, '-B', '-c', code, str(endpoint)], stdout=marker)
                    try:
                        assert wait_until(lambda: (root / 'controller-ready').read_bytes() == b'STREAMING\n', 5)
                        assert store.status(crashed) == 'RUNNING'
                    finally:
                        if controller.poll() is None:
                            controller.kill()
                        controller.wait(timeout=5)
                    assert controller.returncode < 0
                crashed_db, store = retained(crashed, store, 'killed-controller')

                # A completion whose receipt cannot be written keeps the hold.
                unresolved, next_request = key('storage-fault'), key('blocked-fallback')
                assert store.reserve(unresolved)
                saved = root / 'hold.db'
                with connection(endpoint) as conn:
                    conn.request('POST', '/completion', json.dumps({'prompt': 'A toy robot counted',
                                 'n_predict': 64, 'stream': True, 'ignore_eos': True, 'temperature': 0,
                                 'noema_fixture_request_id': unresolved.request_id}), {'Content-Type': 'application/json'})
                    with conn.getresponse() as reply:
                        assert reply.status == 200, reply.status
                        removed = finished = False
                        for _ in range(256):
                            line = reply.readline(16384)
                            if not line:
                                break
                            if not line.startswith(b'data: '):
                                continue
                            event = json.loads(line[6:])
                            if not removed:
                                assert store.status(unresolved) == 'RUNNING' and not store.reserve(next_request)
                                database.rename(saved)
                                removed = True
                            if event.get('stop') is True:
                                finished = True
                                break
                        assert removed and finished, 'completion did not finish after store removal'
                assert wait_until(lambda: metrics_idle(endpoint), 5)
                assert not database.exists(), 'missing store was recreated'
                saved.rename(database)
                assert FixtureReservation(database).status(unresolved) == 'RUNNING'
                assert not FixtureReservation(database).reserve(next_request)
            finally:
                if daemon.poll() is None:
                    daemon.terminate()
                    try:
                        daemon.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        daemon.kill()
                        daemon.wait(timeout=5)
        assert FixtureReservation(cancelled_db).status(done) == 'COMPLETED'
        assert FixtureReservation(cancelled_db).status(cancelled) == 'RUNNING'
        assert FixtureReservation(crashed_db).status(crashed) == 'RUNNING'
        assert FixtureReservation(database).status(unresolved) == 'RUNNING'
    return {'cpu_only': True, 'exact_completion_persisted': True,
            'foreign_and_replayed_request_denied': True, 'disconnect_left_hold_running': True,
            'controller_sigkill_left_hold_running': True, 'failed_completion_receipt_write_retained_hold': True,
            'receipt_and_holds_survived_daemon_exit': True, 'daemon_reaped': True}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--require-batch-close', action='store_true')
    print(json.dumps(run(parser.parse_args().require_batch_close), indent=2))
