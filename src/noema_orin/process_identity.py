"""Process start identity: has a local process actually exited? (T-13, D-141)

Never infer life from kill(pid, 0) and never trust a bare numeric PID, which the kernel can reuse. This is the
identity check of `tests/test_inference_owner_death.py`, with one change: an identity that cannot be read is
UNKNOWN (`IdentityUnknown`), never death. Only a successful read that finds no process, a zombie, or a
different start identity confirms that the recorded process is gone.

Linux uses the kernel start ticks. A zombie leader whose other threads still run (and may still hold its
descriptors) counts as running. Darwin uses the `ps` start time; a zombie counts as exited. Unlike the test
helper, the Darwin identity leaves out the command: a framework Python re-execs itself right after spawn, so the
same live worker briefly shows another command, which would read as a false death. The start time never changes
across exec; Darwin PIDs only wrap after 99,999 spawns, so a reuse inside the same second is not a practical case.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys


class IdentityUnknown(OSError):
    """The process table could not be read. Callers must fail closed."""


def identity(pid: int) -> tuple[str, ...] | None:
    """The running process's start identity, or None once it has exited. Raises `IdentityUnknown`."""
    if type(pid) is not int or pid <= 0:
        raise IdentityUnknown('invalid pid')
    if sys.platform.startswith('linux'):
        try:
            raw = Path('/proc/%d/stat' % pid).read_text()
        except (FileNotFoundError, ProcessLookupError):
            return None
        except OSError as exc:
            raise IdentityUnknown('unreadable') from exc
        fields = raw[raw.rfind(')') + 2:].split()
        if len(fields) < 20:
            raise IdentityUnknown('unparsable')
        if fields[0] != 'Z':
            # cmdline empties during exit before descriptors close; start ticks stay stable.
            return ('linux', fields[19])
        try:
            tasks = list(Path('/proc/%d/task' % pid).iterdir())
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise IdentityUnknown('unreadable') from exc
        for task in tasks:
            try:
                task_raw = (task / 'stat').read_text()
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise IdentityUnknown('unreadable') from exc
            if task_raw[task_raw.rfind(')') + 2:].split()[:1] != ['Z']:
                return ('linux', fields[19])
        return None
    if sys.platform == 'darwin':
        try:
            result = subprocess.run(['/bin/ps', '-p', str(pid), '-o', 'stat=', '-o', 'lstart='],
                                    capture_output=True, text=True, timeout=5, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            raise IdentityUnknown('ps failed') from exc
        out = result.stdout.strip()
        if result.returncode == 1 and not out:
            return None  # ps found no such process
        if result.returncode != 0 or not out:
            raise IdentityUnknown('ps failed')
        fields = out.split(None, 6)
        if fields[0].startswith('Z'):
            return None
        if len(fields) < 6:
            raise IdentityUnknown('unparsable')
        return ('darwin', *fields[1:6])
    raise IdentityUnknown('unsupported platform')


def confirmed_gone(pid: int, recorded) -> bool:
    """True only when a successful read shows the process with `recorded` identity no longer runs."""
    if recorded is None:
        return False
    try:
        current = identity(pid)
    except IdentityUnknown:
        return False
    return current is None or list(current) != list(recorded)
