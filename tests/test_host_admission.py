"""Host request admission acceptance, real subprocesses only."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import sqlite3

from noema_orin.admission import SQLiteAdmission
from noema_orin.host_admission import HostAdmission, system_boot_domain


class HostAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = (Path(self.temp.name) / 'host').resolve()
        self.root.mkdir(mode=0o700)

    def tearDown(self):
        self.temp.cleanup()

    def test_cross_namespace_processes_share_host_capacity(self):
        code = '''import sys,sqlite3
from pathlib import Path
from noema_orin.admission import SQLiteAdmission
from noema_orin.host_admission import HostAdmission
scoped=SQLiteAdmission(sqlite3.connect(':memory:'),scope=sys.argv[2])
assert scoped.acquire('inference','owner','request',pressure=0).granted
g=HostAdmission(Path(sys.argv[1]))
print('ready',flush=True)
sys.stdin.readline()
r=g.acquire()
print(r.reason,flush=True)
sys.stdin.readline()
if r.granted: g.release(r.lease)
'''
        children = [subprocess.Popen([sys.executable, '-c', code, str(self.root), scope],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                    for scope in ('world-a.hosted', 'world-b.hosted', 'world-a.offline-fixture')]
        try:
            for child in children:
                self.assertEqual(child.stdout.readline().strip(), 'ready')
            for child in children:
                child.stdin.write('go\n')
                child.stdin.flush()
            results = [child.stdout.readline().strip() for child in children]
            self.assertEqual(results.count('admitted'), 1)
            self.assertEqual(results.count('busy'), 2, results)
        finally:
            for child in children:
                child.stdin.close()
                child.wait(timeout=5)
                child.stdout.close()

    def test_fork_child_cannot_release_parent_lock(self):
        gate = HostAdmission(self.root)
        result = gate.acquire()
        pid = os.fork()
        if pid == 0:
            valid = not gate.release(result.lease) and not HostAdmission(self.root).acquire().granted
            os._exit(0 if valid else 1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 0)
        self.assertFalse(HostAdmission(self.root).acquire().granted)
        self.assertTrue(gate.release(result.lease))

    def test_hardlink_missing_root_and_flock_failure(self):
        self.assertFalse(HostAdmission(self.root / 'missing').acquire().granted)
        lock = self.root / '.controller-request.lock'
        lock.touch(mode=0o600)
        os.link(lock, self.root / 'second-name')
        self.assertFalse(HostAdmission(self.root).acquire().granted)
        (self.root / 'second-name').unlink()
        with patch('noema_orin.host_admission.fcntl.flock', side_effect=OSError('unavailable')):
            self.assertFalse(HostAdmission(self.root).acquire().granted)
        result = HostAdmission(self.root).acquire(stop=lambda: (_ for _ in ()).throw(ValueError()))
        self.assertEqual(result.reason, 'stopped')

    def test_native_boot_provider_stable(self):
        self.assertEqual(system_boot_domain(), system_boot_domain())

    def test_shared_across_instances_and_namespaces(self):
        a, b = HostAdmission(self.root), HostAdmission(self.root)
        first = a.acquire()
        self.assertTrue(first.granted)
        self.assertEqual(b.acquire().reason, 'busy')
        self.assertFalse(b.release(first.lease))
        self.assertTrue(a.release(first.lease))
        second = b.acquire()
        self.assertTrue(second.granted)
        self.assertTrue(b.release(second.lease))
        self.assertTrue((self.root / '.controller-request.lock').exists())

    def test_process_kill_releases_kernel_lock(self):
        code = '''import sys,time
from pathlib import Path
from noema_orin.host_admission import HostAdmission
g=HostAdmission(Path(sys.argv[1]))
r=g.acquire()
print(r.granted,flush=True)
time.sleep(30)
'''
        child = subprocess.Popen([sys.executable, '-c', code, str(self.root)], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), 'True')
            gate = HostAdmission(self.root)
            self.assertEqual(gate.acquire().reason, 'busy')
            child.kill()
            child.wait(timeout=5)
            result = gate.acquire()
            self.assertTrue(result.granted)
            gate.release(result.lease)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)
            child.stdout.close()

    def test_stop_and_invalid_paths_fail_closed(self):
        stop = threading.Event()
        stop.set()
        self.assertEqual(HostAdmission(self.root).acquire(stop=stop).reason, 'stopped')
        self.root.chmod(0o755)
        self.assertFalse(HostAdmission(self.root).acquire().granted)
        self.root.chmod(0o700)
        link = Path(self.temp.name) / 'link'
        link.symlink_to(self.root, target_is_directory=True)
        self.assertFalse(HostAdmission(link).acquire().granted)
        lock = self.root / '.controller-request.lock'
        parent_link = Path(self.temp.name) / 'parent-link'
        parent_link.symlink_to(self.root.parent, target_is_directory=True)
        self.assertFalse(HostAdmission(parent_link / 'host').acquire().granted)
        lock.symlink_to(Path(self.temp.name) / 'outside')
        self.assertFalse(HostAdmission(self.root).acquire().granted)

    def test_worker_duplicate_retains_lock_until_last_descriptor_closes(self):
        gate = HostAdmission(self.root)
        duplicate = getattr(gate, 'duplicate_for_worker', None)
        self.assertTrue(callable(duplicate), 'worker must retain the actual host flock')
        result = gate.acquire()
        fd = duplicate(result.lease)
        try:
            self.assertFalse(os.get_inheritable(fd))
            self.assertTrue(gate.release(result.lease))
            other = HostAdmission(self.root)
            self.assertEqual(other.acquire().reason, 'busy')
            with self.assertRaises(ValueError):
                duplicate(result.lease)
        finally:
            os.close(fd)
        successor = other.acquire()
        self.assertTrue(successor.granted)
        other.release(successor.lease)

    def test_replaced_inode_and_bad_file_permissions_deny(self):
        gate = HostAdmission(self.root)
        result = gate.acquire()
        lock = self.root / '.controller-request.lock'
        lock.rename(self.root / 'moved')
        lock.touch(mode=0o600)
        self.assertFalse(gate.acquire().granted)
        gate.release(result.lease)
        lock.chmod(0o644)
        self.assertFalse(HostAdmission(self.root).acquire().granted)
