"""Isolated model-backed CPU smoke and deny-on-disconnect control; no TCP listener."""
from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time

from noema_orin.terminal_reservation import FixtureReservation, WorkKey

HERE = Path(__file__).resolve().parent
BINARY = HERE.parent / 'llama-receipt-build/bin/llama-server'
MODEL = HERE / 'stories15M-q4_0.gguf'
PIN = 'd14d70f'
MODEL_SHA = '66967fbece6dbe97886593fdbb73589584927e29119ec31f08090732d1861739'


class LocalHTTP(http.client.HTTPConnection):
    def __init__(self, socket_path):
        super().__init__('localhost', timeout=4)
        self.socket_path = str(socket_path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


def request(path, route, payload=None):
    with connection(path) as conn:
        conn.request('POST' if payload else 'GET', route,
                     json.dumps(payload) if payload else None,
                     {'Content-Type': 'application/json'} if payload else {})
        with conn.getresponse() as reply:
            return reply.status, reply.read(65537)


@contextmanager
def connection(path):
    conn = LocalHTTP(path)
    try:
        yield conn
    finally:
        conn.close()


def metrics_idle(path):
    status, text = request(path, '/metrics')
    assert status == 200 and len(text) <= 65536
    gauges = []
    for name in ('requests_processing', 'requests_deferred'):
        matches = re.findall(rb'^llamacpp:' + name.encode() + rb'\s+([0-9]+(?:\.[0-9]+)?)\s*$', text, re.M)
        assert len(matches) == 1, name
        gauges.append(float(matches[0]))
    return not any(gauges)


def wait_until(fn, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(.05)
    return False


def run():
    with MODEL.open('rb') as f:
        assert hashlib.file_digest(f, 'sha256').hexdigest() == MODEL_SHA
    binary_version = subprocess.run([str(BINARY), '--version'], capture_output=True, timeout=5, check=True)
    assert PIN in (binary_version.stdout + binary_version.stderr).decode()
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='noema-cpu-') as temp:
        root = Path(temp)
        endpoint = root / 'llama.sock'
        store_path = root / 'reservations.db'
        store = FixtureReservation.initialize(store_path)
        work = WorkKey('cpu-lab', 'llama', 'generation-1', 'disconnect-fixture')
        fallback = WorkKey('cpu-lab', 'llama', 'generation-1', 'fallback-fixture')
        with (HERE / 'cpu-server.log').open('wb') as log:
            child = subprocess.Popen([str(BINARY), '--model', str(MODEL), '--host', str(endpoint),
                                      '--n-gpu-layers', '0', '--threads', '2', '--parallel', '1',
                                      '--ctx-size', '4096', '--no-warmup', '--no-webui', '--metrics'],
                                     cwd=root, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                     env={'PATH': '/usr/bin:/bin', 'HOME': temp, 'TMPDIR': temp})
            try:
                def ready():
                    if child.poll() is not None:
                        raise RuntimeError('server_exited_before_ready')
                    try:
                        return request(endpoint, '/health')[0] == 200
                    except (OSError, http.client.HTTPException):
                        return False
                assert wait_until(ready, 15), 'readiness deadline'
                status, raw = request(endpoint, '/completion', {'prompt': 'A toy robot said',
                                       'n_predict': 10, 'temperature': 0, 'ignore_eos': True})
                normal = json.loads(raw)
                assert status == 200 and normal.get('stop') is True and normal['tokens_predicted'] == 10
                assert wait_until(lambda: metrics_idle(endpoint), 5)
                assert store.reserve(work) and store.claim(work)
                with connection(endpoint) as conn:
                    conn.request('POST', '/completion', json.dumps({'prompt': 'Once in a test lab',
                        'n_predict': 1500, 'stream': True, 'temperature': 0, 'ignore_eos': True}),
                        {'Content-Type': 'application/json'})
                    with conn.getresponse() as reply:
                        assert reply.status == 200
                        for _ in range(16):
                            line = reply.readline(16384)
                            if line.startswith(b'data: '):
                                partial = json.loads(line[6:])
                                assert partial.get('stop') is False, 'stream already terminal'
                                break
                        else:
                            raise AssertionError('no nonterminal event')
                        if conn.sock is not None:
                            conn.sock.shutdown(socket.SHUT_RDWR)
                assert wait_until(lambda: metrics_idle(endpoint), 8), 'aggregate gauges did not settle'
                reopened = FixtureReservation(store_path)
                assert reopened.status(work) == 'RUNNING' and not reopened.reserve(fallback)
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=5)
            assert child.poll() is not None
        assert FixtureReservation(store_path).status(work) == 'RUNNING'
        trace = (HERE / 'cpu-server.log').read_bytes()
        cancelled = re.findall(rb'cancel task, id_task = ([0-9]+)', trace)
        retired = re.findall(rb'\| task ([0-9]+) \| stop processing:', trace)
        assert len(cancelled) == 1 and cancelled[0] in retired, 'no matching cancel/slot-release trace'
    return {'candidate_commit': PIN, 'cpu_only': True, 'model_sha256': MODEL_SHA,
            'normal_tokens': 10, 'aborted_nonterminal_stream': True, 'aggregate_metrics_returned_to_idle': True,
            'matching_cancel_and_slot_release_observed_in_lab_log': True,
            'fallback_denied_without_terminal_receipt': True, 'reservation_survived_server_exit': True,
            'local_child_reaped': True}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
