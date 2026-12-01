"""CPU lab: backend SIGKILL, replacement generation, and fail-closed reclaim."""
from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile

from noema_orin.terminal_reservation import FixtureReservation, WorkKey
from run_cpu_loopback import BINARY, HERE, MODEL, MODEL_SHA, connection, request, wait_until


@contextmanager
def server(root, database, generation, log_name, *, hosts=None, reject=False, binary=BINARY, batch_fault=None,
           trace=False, boundary_probe=False, native_target=False, bind_keys=False, retry_probe=False, ledger_fd=None,
           fault_probe=None, ledger_key=None, draft=None, env_extra=None,
           ctx_size=4096, key_writer_open=False, reject_timeout=3):
    endpoint = root / (log_name + '.sock')
    with (HERE / (log_name + '.log')).open('wb') as log:
        args = [str(binary), '--model', str(MODEL), '--host', hosts or str(endpoint), '--n-gpu-layers', '0',
                '--threads', '2', '--parallel', '2' if trace else '1', '--ctx-size', str(ctx_size), '--no-warmup', '--no-webui']
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(root), 'TMPDIR': str(root),
               'NOEMA_CPU_RECEIPT_LAB_DB': str(database), 'NOEMA_CPU_RECEIPT_LAB_GENERATION': generation}
        if trace:
            env['NOEMA_CPU_SHARED_BATCH_TRACE'] = env.pop('NOEMA_CPU_RECEIPT_LAB_DB')
            del env['NOEMA_CPU_RECEIPT_LAB_GENERATION']
        if boundary_probe:
            env['NOEMA_CPU_SHARED_BATCH_CANCEL_PROBE'] = '1'
        if native_target:
            env['NOEMA_CPU_NATIVE_TARGET'] = '1'
        if bind_keys:
            env['NOEMA_CPU_NATIVE_BIND_KEYS'] = '1'
        if retry_probe:
            env['NOEMA_CPU_NATIVE_RETRY_PROBE'] = '1'
        if batch_fault is not None:
            env['NOEMA_CPU_RECEIPT_LAB_FAIL_BATCH_CLOSE'] = batch_fault
        if ledger_fd is not None:
            env['NOEMA_CPU_NATIVE_LEDGER_FD'] = str(ledger_fd)
        if fault_probe is not None:
            env['NOEMA_CPU_NATIVE_FAULT_PROBE'] = fault_probe
        key_fd = held_writer = None
        if ledger_key is not None:
            # H6: "<root key hex> <launch nonce hex>\n" over an inherited pipe, never the environment.
            key_fd, writer = os.pipe()
            try:
                os.write(writer, ledger_key)
            finally:
                if key_writer_open:
                    held_writer = writer  # test only: the backend must not wait for EOF forever
                else:
                    os.close(writer)
            env['NOEMA_CPU_NATIVE_LEDGER_KEY_FD'] = str(key_fd)
        if draft is not None:
            args += ['--model-draft', str(draft), '--n-gpu-layers-draft', '0', '--spec-draft-n-max', '4', '--spec-draft-n-min', '1', '--spec-type', 'draft-simple']
        if env_extra:
            env.update(env_extra)
        inherited = tuple(fd for fd in (ledger_fd, key_fd) if fd is not None)
        try:
            daemon = subprocess.Popen(args, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                      pass_fds=inherited)
        finally:
            if key_fd is not None:
                os.close(key_fd)
        try:
            if reject:
                try:
                    code = daemon.wait(timeout=reject_timeout)
                except subprocess.TimeoutExpired as failure:
                    raise AssertionError('unsafe lab configuration did not exit') from failure
                assert code == 1 and b'CPU receipt lab:' in (HERE / (log_name + '.log')).read_bytes()
                assert not endpoint.exists()
                yield daemon, endpoint
                return
            def ready():
                assert daemon.poll() is None, 'backend exited before ready'
                try:
                    return request(endpoint, '/health')[0] == 200
                except (OSError, http.client.HTTPException):
                    return False
            assert wait_until(ready, 10), 'backend startup deadline'
            yield daemon, endpoint
        finally:
            if held_writer is not None:
                os.close(held_writer)
            if daemon.poll() is None:
                daemon.terminate()
                try:
                    daemon.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    daemon.kill()
                    daemon.wait(timeout=5)


def key(name, generation='generation-1'):
    return WorkKey('cpu-lab', 'llama', generation, name)


def body(request_id, **extra):
    return dict(prompt='A tiny CPU fixture', temperature=0, n_predict=8, ignore_eos=True,
                noema_fixture_request_id=request_id) | extra


def kill_midstream(daemon, endpoint, store, active):
    with connection(endpoint) as conn:
        conn.request('POST', '/completion', json.dumps(body(active.request_id, stream=True, n_predict=3500)),
                     {'Content-Type': 'application/json'})
        with conn.getresponse() as reply:
            assert reply.status == 200
            for _ in range(16):
                line = reply.readline(16384)
                if line.startswith(b'data: '):
                    assert json.loads(line[6:]).get('stop') is False
                    break
            else:
                raise AssertionError('no nonterminal backend event')
            daemon.send_signal(signal.SIGSTOP)
            try:
                assert store.status(active) == 'RUNNING', 'request already settled before kill'
            finally:
                daemon.kill()
                daemon.wait(timeout=5)
            assert daemon.returncode == -signal.SIGKILL


def run():
    with MODEL.open('rb') as file:
        assert hashlib.file_digest(file, 'sha256').hexdigest() == MODEL_SHA
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-gen-') as temp:
        root = Path(temp)
        held_db = root / 'held.db'
        store = FixtureReservation.initialize(held_db)
        active, fallback = key('backend-crash'), key('fallback', 'generation-2')
        assert store.reserve(active)
        with server(root, held_db, 'generation-1', 'gen-crash') as (daemon, endpoint):
            kill_midstream(daemon, endpoint, store, active)
        with server(root, held_db, 'generation-2', 'gen-replace') as (_, endpoint):
            assert request(endpoint, '/completion', body(active.request_id))[0] == 400
            assert request(endpoint, '/completion', body(fallback.request_id))[0] == 400
            reopened = FixtureReservation(held_db)
            assert reopened.status(active) == 'RUNNING' and not reopened.reserve(fallback)
        assert FixtureReservation(held_db).status(active) == 'RUNNING'

        # Control case: a different generation also cannot adopt an older *unstarted* reservation.
        pending_db = root / 'pending.db'
        pending_store = FixtureReservation.initialize(pending_db)
        pending = key('unstarted-old-generation')
        assert pending_store.reserve(pending)
        with server(root, pending_db, 'generation-2', 'gen-pending') as (_, endpoint):
            status, _ = request(endpoint, '/completion', body(pending.request_id,
                                  noema_fixture_generation='generation-1'))
            assert status == 400, 'replacement claimed foreign reservation'
            assert pending_store.status(pending) == 'RESERVED'
        with server(root, pending_db, '', 'gen-invalid', reject=True):
            assert pending_store.status(pending) == 'RESERVED'

        # A clean independent fixture proves this is not a deny-all implementation.
        clean_db = root / 'clean.db'
        clean_store = FixtureReservation.initialize(clean_db)
        eligible = key('own-new-generation', 'generation-2')
        assert clean_store.reserve(eligible)
        with server(root, clean_db, 'generation-2', 'gen-clean') as (_, endpoint):
            assert request(endpoint, '/completion', body(eligible.request_id))[0] == 200
            assert wait_until(lambda: clean_store.status(eligible) == 'COMPLETED', 5)
        assert FixtureReservation(clean_db).status(eligible) == 'COMPLETED'
    return {'backend_sigkill_during_active_stream': True, 'old_hold_survived_replacement': True,
            'fallback_denied': True, 'foreign_reserved_request_denied': True,
            'clean_new_generation_completed': True, 'all_children_reaped': True}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
