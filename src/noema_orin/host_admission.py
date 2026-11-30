"""Process-owned, nonblocking host-wide Controller request-body exclusion.

This is local admission, never remote kernel cancellation or world authority.
The operator supplies one shared private root for ALL world/profile namespaces.
"""
from __future__ import annotations

from dataclasses import dataclass
import fcntl
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading
import weakref

from .admission import SQLiteAdmission


_gates = weakref.WeakSet()


def _after_fork_child():
    for gate in list(_gates):
        gate._after_fork()


if hasattr(os, 'register_at_fork'):
    os.register_at_fork(after_in_child=_after_fork_child)


@dataclass(frozen=True)
class HostLease:
    """Opaque local handle, not an authorization credential."""
    pid: int
    nonce: object


@dataclass(frozen=True)
class HostAdmissionResult:
    granted: bool
    reason: str
    lease: HostLease | None = None


def system_boot_domain() -> str:
    """Read a kernel boot identity or fail. Never approximate from wall time."""
    if sys.platform.startswith('linux'):
        value = Path('/proc/sys/kernel/random/boot_id').read_text(encoding='ascii').strip()
        import uuid
        return 'linux:' + str(uuid.UUID(value))
    if sys.platform == 'darwin':
        result = subprocess.run(['/usr/sbin/sysctl', '-n', 'kern.boottime'],
                                capture_output=True, text=True, timeout=2, check=True)
        import re
        match = re.fullmatch(r'\{ sec = (\d+), usec = (\d+) \}.*\n?', result.stdout)
        if match:
            return 'darwin:' + match[1] + ':' + match[2]
    raise OSError('kernel boot domain unavailable')


class HostAdmission:
    """Capacity one, no wait, no TTL, no detached daemon, no unlink on release.

    Root must already exist, be owned by the effective user, and have mode0700.
    A trusted same-user operator must not replace root/lock while any process
    participates. Filesystem ACLs and hostile same-UID mutation are outside this
    advisory cooperation boundary. Detected replacement fails closed.
    """
    filename = '.controller-request.lock'

    def __init__(self, host_root: Path):
        self.root = Path(host_root)
        self._fd = None
        self._lease = None
        self._pid = os.getpid()
        self._mutex = threading.Lock()
        _gates.add(self)

    def _after_fork(self):
        # Do not LOCK_UN an inherited open-file description: parent still owns it.
        if self._fd is not None:
            os.close(self._fd)
        self._fd = self._lease = None
        self._pid = os.getpid()
        self._mutex = threading.Lock()

    @staticmethod
    def _private(info, directory=False):
        return (info.st_uid == os.geteuid()
                and stat.S_IMODE(info.st_mode) == (0o700 if directory else 0o600)
                and (stat.S_ISDIR(info.st_mode) if directory else
                     stat.S_ISREG(info.st_mode) and info.st_nlink == 1))

    def _open_root(self):
        if not self.root.is_absolute() or '..' in self.root.parts:
            raise OSError('explicit absolute root without traversal required')
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        fd = os.open('/', flags)
        try:
            for part in self.root.parts[1:]:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
            result, fd = fd, None
            return result
        finally:
            if fd is not None:
                os.close(fd)

    def acquire(self, *, stop=None) -> HostAdmissionResult:
        if SQLiteAdmission._stopped(stop):
            return HostAdmissionResult(False, 'stopped')
        with self._mutex:
            if self._lease is not None:
                return HostAdmissionResult(False, 'busy')
            fd = root_fd = None
            try:
                root_fd = self._open_root()
                root_info = os.fstat(root_fd)
                if not self._private(root_info, True):
                    raise OSError('nonprivate root')
                # Darwin may report ENOENT to a simultaneous O_CREAT loser.
                # Retry once, without sleeping or weakening NOFOLLOW validation.
                for attempt in range(2):
                    try:
                        fd = os.open(self.filename, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC,
                                     0o600, dir_fd=root_fd)
                        break
                    except FileNotFoundError:
                        if attempt:
                            raise
                info = os.fstat(fd)
                if not self._private(info):
                    raise OSError('nonprivate lock')
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return HostAdmissionResult(False, 'busy')
                current = os.stat(self.filename, dir_fd=root_fd, follow_symlinks=False)
                current_root = os.stat(self.root, follow_symlinks=False)
                if ((info.st_dev, info.st_ino) != (current.st_dev, current.st_ino)
                        or (root_info.st_dev, root_info.st_ino) != (current_root.st_dev, current_root.st_ino)
                        or not self._private(current) or not self._private(current_root, True)):
                    raise OSError('replaced lock')
                if SQLiteAdmission._stopped(stop):
                    return HostAdmissionResult(False, 'stopped')
                self._lease = HostLease(os.getpid(), object())
                self._fd, fd = fd, None
                return HostAdmissionResult(True, 'admitted', self._lease)
            except (OSError, ValueError, TypeError):
                return HostAdmissionResult(False, 'host_storage_error')
            finally:
                if fd is not None:
                    os.close(fd)
                if root_fd is not None:
                    os.close(root_fd)

    def duplicate_for_worker(self, lease: HostLease) -> int:
        """Retain the same flock until the inference process actually exits.

        The caller closes this noninheritable duplicate after run_request has
        reaped its child. Only that child explicitly inherits it through exec.
        Closing the Controller's descriptors cannot release the child's lock.
        """
        with self._mutex:
            if (lease is not self._lease or lease is None
                    or lease.pid != os.getpid() or self._fd is None):
                raise ValueError('host lease unavailable')
            return os.dup(self._fd)

    def release(self, lease: HostLease) -> bool:
        with self._mutex:
            if lease is not self._lease or lease is None or lease.pid != os.getpid():
                return False
            fd, self._fd, self._lease = self._fd, None, None
            os.close(fd)
            return True
