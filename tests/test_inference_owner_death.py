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


PROC = Path('/proc')
# Linux task states once exit is complete. Z is a zombie. X (x on 2.6.33-3.13)
# is a zombie its reaper is releasing: /proc can show X just *after* Z.
EXITED = ('Z', 'X', 'x')
# include/linux/sched.h: set as a thread enters do_exit, which never returns
# to user mode.
PF_EXITING = 0x4


def linux_tasks(pid, proc=PROC):
    """Kernel start ticks and each task's (state, flags), or None once gone.

    A task released between the listing and its read has fully exited. Skip
    it; do not take the whole process for gone.
    """
    try:
        raw = (proc / str(pid) / 'stat').read_text()
        names = os.listdir(proc / str(pid) / 'task')
    except (FileNotFoundError, ProcessLookupError):
        return None
    tasks = []
    for name in names:
        try:
            task_raw = (proc / str(pid) / 'task' / name / 'stat').read_text()
        except (FileNotFoundError, ProcessLookupError):
            continue
        fields = task_raw[task_raw.rfind(')') + 2:].split()
        tasks.append((fields[0], int(fields[6])))
    # cmdline becomes empty during exit before descriptors close.
    # Kernel start ticks remain stable through that exit window.
    return raw[raw.rfind(')') + 2:].split()[19], tasks


def linux_identity(pid, proc=PROC):
    found = linux_tasks(pid, proc)
    # Linux can expose a zombie leader while another thread is still exiting
    # and retains the shared file table/flock: that has not terminated.
    if found is None or all(state in EXITED for state, _ in found[1]):
        return None
    return (found[0],)


def linux_executing(pid, recorded, proc=PROC):
    """Can a task of the recorded process still run its own code?

    The kernel drops a flock in do_exit, when the last thread closes the
    shared file table; that thread still shows R or D until it is a zombie.
    Every thread sets PF_EXITING on entering do_exit, before the table closes.
    """
    found = linux_tasks(pid, proc)
    return (found is not None and (found[0],) == recorded
            and any(state not in EXITED and not flags & PF_EXITING
                    for state, flags in found[1]))


def linux_holds_flock(pid, lock_path, proc=PROC):
    """Does the process hold a descriptor on the file carrying lock_path's flock?"""
    inode = str(os.stat(lock_path).st_ino)
    fdinfo = proc / str(pid) / 'fdinfo'
    for name in os.listdir(fdinfo):
        try:
            text = (fdinfo / name).read_text()
        except FileNotFoundError:
            continue
        for line in text.splitlines():
            # lock:  1: FLOCK  ADVISORY  WRITE <pid> <major>:<minor>:<inode> 0 EOF
            # A waiter reads "1: -> FLOCK", so it does not match.
            fields = line.split()
            if (fields[:1] == ['lock:'] and fields[2:3] == ['FLOCK'] and 'WRITE' in fields
                    and fields[-3].rsplit(':', 1)[-1] == inode):
                return True
    return False


def identity(pid):
    """A zombie is terminated, not a running orphan. Include start and command.

    Never infer life from kill(pid, 0), and never signal a reused numeric PID.
    Linux uses kernel start ticks. Darwin uses ps start time and
    command, without treating a zombie as an executing worker.
    """
    if sys.platform == 'linux':
        return linux_identity(pid)
    result = subprocess.run(['ps', '-p', str(pid), '-o', 'stat=', '-o', 'lstart=',
                             '-o', 'command='], capture_output=True, text=True,
                            timeout=2, check=False)
    fields = result.stdout.strip().split(None, 6)
    if len(fields) < 7 or fields[0].startswith('Z'):
        return None
    return tuple(fields[1:])


def executing(pid, recorded):
    """Could the recorded worker still run its own code?

    Linux reads PF_EXITING (linux_executing). Darwin has no such view, so any
    process with the recorded identity counts as executing.
    """
    if sys.platform == 'linux':
        return linux_executing(pid, recorded)
    return recorded is not None and identity(pid) == recorded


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


class LinuxProcOracleTests(unittest.TestCase):
    """The Linux /proc reading behind identity() and executing(), on a fake /proc."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.proc = Path(temporary.name)

    def task(self, tid, state, flags=0, pid=123):
        line = '%d (python3) %s 1 1 1 0 -1 %d 0 0 0 0 0 0 0 0 20 0 2 0 777 0\n' % (
            tid, state, flags)
        (self.proc / str(pid) / 'task' / str(tid)).mkdir(parents=True, exist_ok=True)
        (self.proc / str(pid) / 'task' / str(tid) / 'stat').write_text(line)
        if tid == pid:
            (self.proc / str(pid) / 'stat').write_text(line)

    def test_reaped_zombie_reads_as_terminated_before_and_during_its_reap(self):
        # CI saw Z (terminated) and then X, which the old helper read as alive.
        for state in ('Z', 'X'):
            with self.subTest(state=state):
                self.task(123, state, PF_EXITING)
                self.assertIsNone(linux_identity(123, self.proc))
                self.assertFalse(linux_executing(123, ('777',), self.proc))

    def test_thread_in_do_exit_has_not_terminated_but_cannot_execute(self):
        # Its flock is already dropped. The old helper read that as overlap.
        self.task(123, 'Z', PF_EXITING)
        self.task(124, 'R', PF_EXITING)
        self.assertEqual(linux_identity(123, self.proc), ('777',))
        self.assertFalse(linux_executing(123, ('777',), self.proc))

    def test_task_outside_do_exit_is_executing(self):
        for leader, thread in (('T', 'T'), ('Z', 'R')):
            with self.subTest(leader=leader, thread=thread):
                self.task(123, leader, PF_EXITING if leader == 'Z' else 0)
                self.task(124, thread)
                self.assertEqual(linux_identity(123, self.proc), ('777',))
                self.assertTrue(linux_executing(123, ('777',), self.proc))
                self.assertFalse(linux_executing(123, ('778',), self.proc),
                                 'a reused PID is not the recorded worker')

    def test_task_released_while_listed_does_not_end_the_process(self):
        self.task(123, 'Z', PF_EXITING)
        self.task(124, 'Z', PF_EXITING)
        self.task(125, 'S')
        released = self.proc / '123' / 'task' / '124' / 'stat'
        read_text = Path.read_text

        def read(path, *args, **kwargs):
            if path == released:
                raise ProcessLookupError
            return read_text(path, *args, **kwargs)

        with patch.object(Path, 'read_text', read):
            self.assertEqual(linux_identity(123, self.proc), ('777',))
            self.assertTrue(linux_executing(123, ('777',), self.proc))

    def test_gone_process(self):
        self.assertIsNone(linux_identity(123, self.proc))
        self.assertFalse(linux_executing(123, ('777',), self.proc))

    def test_flock_holder_is_found_by_the_lock_file_inode(self):
        lock = self.proc / 'lock'
        lock.write_text('')
        inode = lock.stat().st_ino
        fdinfo = self.proc / '123' / 'fdinfo'
        fdinfo.mkdir(parents=True)
        held = 'pos:\t0\nlock:\t1: FLOCK  ADVISORY  WRITE 9 00:3f:%d 0 EOF\n'
        (fdinfo / '3').write_text(held % (inode + 1))
        (fdinfo / '4').write_text('lock:\t2: -> FLOCK  ADVISORY  WRITE 9 00:3f:%d 0 EOF\n' % inode)
        self.assertFalse(linux_holds_flock(123, lock, self.proc), 'other file or waiter only')
        (fdinfo / '5').write_text(held % inode)
        self.assertTrue(linux_holds_flock(123, lock, self.proc))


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
                if sys.platform == 'linux':
                    # PDEATHSIG kills the worker within moments of its owner's
                    # death, before admission can be tried. Prove first that the
                    # worker holds the flock, so owner death alone cannot drop it.
                    self.assertTrue(linux_holds_flock(worker, root / HostAdmission.filename),
                                    'worker must hold the host flock itself')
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
                exclusion = not acquired.granted or not executing(worker, worker_identity)
                if acquired.granted:
                    gate.release(acquired.lease)
                    acquired = None
                if owner_signal == signal.SIGKILL and identity(worker) == worker_identity:
                    try:
                        os.kill(worker, signal.SIGCONT)
                    except ProcessLookupError:
                        pass
                # The observation that ends the wait is the result: never re-read.
                while True:
                    terminated = identity(worker) != worker_identity
                    if terminated or time.monotonic() >= started + 1.3:
                        break
                    time.sleep(.01)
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
