"""Real exec/HTTP owner-death regression, without live services or credentials."""
import json
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from noema_orin.host_admission import HostAdmission


CONTROLLER = r'''
import inspect, json, os, subprocess, sys, time
from pathlib import Path
from noema_orin.host_admission import HostAdmission
from noema_orin import inference_deadline
original = subprocess.Popen
def launch(*args, **kwargs):
    child = original(*args, **kwargs)
    print(json.dumps({'worker': child.pid}), flush=True)
    return child
inference_deadline.subprocess.Popen = launch
gate = HostAdmission(Path(sys.argv[1]))
lease = gate.acquire()
assert lease.granted
request = {'base_url': 'http://127.0.0.1:%s/v1' % sys.argv[2],
           'model': 'fixture', 'timeout': 30, 'system': 'fixture-system',
           'user': 'fixture-user', 'num_predict': 80, 'tier': None,
           'response_format': {'type': 'json_object'},
           'breaker': {'consecutive_failures': 0, 'open_until_ts': 0}, 'cloud': 0}
options = {}
if 'host_lock_fd' in inspect.signature(inference_deadline.run_request).parameters:
    options['host_lock_fd'] = (gate.duplicate_for_worker(lease.lease)
                               if hasattr(gate, 'duplicate_for_worker') else gate._fd)
print(json.dumps({'started': time.monotonic()}), flush=True)
inference_deadline.run_request(request, timeout=.8, **options)
'''


def identity(pid):
    """A zombie is terminated, not a running orphan. Include start and command.

    Never infer life from kill(pid, 0), and never signal a reused numeric PID.
    Linux uses kernel start ticks. Darwin uses ps start time and
    command, without treating a zombie as an executing worker.
    """
    if sys.platform == 'linux':
        try:
            raw = Path('/proc/%d/stat' % pid).read_text()
            fields = raw[raw.rfind(')') + 2:].split()
            if fields[0] == 'Z':
                # Linux can expose a zombie leader while another thread is
                # still exiting and retains the shared file table/flock.
                for task in Path('/proc/%d/task' % pid).iterdir():
                    try:
                        task_raw = (task / 'stat').read_text()
                    except FileNotFoundError:
                        continue
                    state = task_raw[task_raw.rfind(')') + 2:].split()[0]
                    if state != 'Z':
                        return (fields[19],)
                return None
            # cmdline becomes empty during exit before descriptors close.
            # Kernel start ticks remain stable through that exit window.
            return (fields[19],)
        except (FileNotFoundError, ProcessLookupError):
            return None
    result = subprocess.run(['ps', '-p', str(pid), '-o', 'stat=', '-o', 'lstart=',
                             '-o', 'command='], capture_output=True, text=True,
                            timeout=2, check=False)
    fields = result.stdout.strip().split(None, 6)
    if len(fields) < 7 or fields[0].startswith('Z'):
        return None
    return tuple(fields[1:])


def cleanup_worker(worker, worker_identity):
    """Signal only the fixture worker whose identity still matches."""
    if worker is not None and worker_identity is not None and identity(worker) == worker_identity:
        try:
            os.kill(worker, signal.SIGKILL)
        except ProcessLookupError:
            # Exit can race with the identity check. Do not replace the test
            # failure or interrupt the remaining fixture cleanup in that case.
            pass


class WorkerCleanupTests(unittest.TestCase):
    def test_exit_between_identity_check_and_kill_preserves_original_failure(self):
        original = AssertionError('host exclusion failed')
        with patch(__name__ + '.identity', return_value=('fixture-start',)), \
             patch(__name__ + '.os.kill', side_effect=ProcessLookupError), \
             self.assertRaises(AssertionError) as raised:
            try:
                raise original
            finally:
                cleanup_worker(123, ('fixture-start',))
        self.assertIs(raised.exception, original)

    def test_matching_worker_is_killed(self):
        with patch(__name__ + '.identity', return_value=('fixture-start',)), \
             patch(__name__ + '.os.kill') as kill:
            cleanup_worker(123, ('fixture-start',))
        kill.assert_called_once_with(123, signal.SIGKILL)

    def test_missing_or_changed_identity_is_not_signalled(self):
        for worker, expected, actual in ((None, None, None), (123, None, None),
                                          (123, ('old',), None),
                                          (123, ('old',), ('new',))):
            with self.subTest(worker=worker, expected=expected, actual=actual), \
                 patch(__name__ + '.identity', return_value=actual), \
                 patch(__name__ + '.os.kill') as kill:
                cleanup_worker(worker, expected)
                kill.assert_not_called()

    def test_other_signal_errors_are_not_suppressed(self):
        with patch(__name__ + '.identity', return_value=('fixture-start',)), \
             patch(__name__ + '.os.kill', side_effect=PermissionError), \
             self.assertRaises(PermissionError):
            cleanup_worker(123, ('fixture-start',))


@unittest.skipUnless(sys.platform in ('linux', 'darwin'), 'POSIX host gate qualification')
class OwnerDeathTests(unittest.TestCase):
    def test_sigkill_after_upload_retains_host_gate_until_worker_terminates(self):
        self._exercise(signal.SIGKILL)

    def test_stopped_controller_cannot_disable_worker_absolute_deadline(self):
        self._exercise(signal.SIGSTOP)

    def _exercise(self, owner_signal):
        with tempfile.TemporaryDirectory() as temporary, socket.socket() as listener:
            root = Path(temporary).resolve() / 'host'
            root.mkdir(mode=0o700)
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            listener.settimeout(5)
            # Explicit allowlist: do not carry operator tokens, private prompts,
            # cloud credentials or arbitrary proxy settings into the fixture.
            env = {key: os.environ[key] for key in ('PATH', 'PYTHONPATH', 'SYSTEMROOT')
                   if key in os.environ}
            env.update(NOEMA_INFERENCE_MODE='local_first', MEMORY_SYNC_URL='',
                       NOEMA_DECIDE_LOCAL_FALLBACK='0')
            controller = subprocess.Popen(
                [sys.executable, '-c', CONTROLLER, str(root),
                 str(listener.getsockname()[1])], env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, start_new_session=True, bufsize=0)
            worker = worker_identity = peer = None
            gate = HostAdmission(root)
            acquired = None
            try:
                records = []
                for _ in range(2):
                    self.assertTrue(select.select([controller.stdout], [], [], 5)[0],
                                    'sanitized controller status missing')
                    records.append(json.loads(controller.stdout.readline()))
                worker = next(record['worker'] for record in records if 'worker' in record)
                worker_identity = identity(worker)
                started = next(record['started'] for record in records if 'started' in record)
                peer, _ = listener.accept()
                peer.settimeout(3)
                raw = b''
                while b'\r\n\r\n' not in raw:
                    chunk = peer.recv(65536)
                    self.assertTrue(chunk, 'worker closed before HTTP upload')
                    raw += chunk
                header, body = raw.split(b'\r\n\r\n', 1)
                length = next(int(line.split(b':', 1)[1]) for line in header.split(b'\r\n')
                              if line.lower().startswith(b'content-length:'))
                while len(body) < length:
                    chunk = peer.recv(65536)
                    self.assertTrue(chunk, 'worker closed during HTTP upload')
                    body += chunk
                worker_identity = identity(worker)
                self.assertIsNotNone(worker_identity, 'actual HTTP worker must be alive')
                self.assertLess(time.monotonic() - started, .8,
                                'fixture must kill Controller before original deadline')
                # Hold the worker only in the death case. Linux PDEATHSIG may
                # legitimately terminate even a stopped worker immediately.
                if owner_signal == signal.SIGKILL:
                    os.kill(worker, signal.SIGSTOP)
                os.kill(controller.pid, owner_signal)
                if owner_signal == signal.SIGKILL:
                    controller.wait(timeout=3)
                acquired = gate.acquire()
                # Admission is legal if the kernel has already killed the
                # worker. Only admission overlapping actual execution fails.
                exclusion = not acquired.granted or identity(worker) != worker_identity
                if acquired.granted:
                    gate.release(acquired.lease)
                    acquired = None
                if owner_signal == signal.SIGKILL and identity(worker) == worker_identity:
                    try:
                        os.kill(worker, signal.SIGCONT)
                    except ProcessLookupError:
                        pass
                while time.monotonic() < started + 1.3 and identity(worker) == worker_identity:
                    time.sleep(.01)
                terminated = identity(worker) != worker_identity
                self.assertEqual((exclusion, terminated), (True, True),
                                 'host exclusion while worker alive and termination by original '
                                 '.8s deadline (+.5s scheduling allowance) are both required')
                if owner_signal == signal.SIGSTOP:
                    # The owner never observed its own deadline while stopped.
                    # Its independent worker watchdog must still terminate I/O.
                    self.assertIsNone(controller.poll())
                    controller.kill()
                    controller.wait(timeout=3)
                acquired = gate.acquire()
                while not acquired.granted and time.monotonic() < started + 1.3:
                    time.sleep(.005)
                    acquired = gate.acquire()
                self.assertTrue(acquired.granted, 'host gate must reopen after worker death')
            finally:
                if acquired is not None and acquired.granted:
                    gate.release(acquired.lease)
                cleanup_worker(worker, worker_identity)
                if controller.poll() is None:
                    controller.kill()
                controller.wait(timeout=3)
                controller.stdout.close()
                if peer is not None:
                    peer.close()


if __name__ == '__main__':
    unittest.main()
