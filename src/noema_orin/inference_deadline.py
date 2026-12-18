"""Local inference deadlines: production exec requests, retained fork test utility.

See docs/agency/rollout/DEADLINE.md before activation. Neither API is a sandbox
or proof of remote cancellation. Production integration uses run_request only;
run_llama_call is the T-13 scheduler's receipted path (D-141, flag off).
"""
from __future__ import annotations

import json
import math
import os
import select
import signal
import socket
import subprocess
import sys
import threading
import time

_MAX_RESULT = 1_048_576
_POLL = 0.01
_WORKER_ENV = frozenset({
    'PATH', 'PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'LANG', 'LC_ALL',
    'SSL_CERT_FILE', 'SSL_CERT_DIR', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
    'NO_PROXY', 'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy',
    'NOEMA_INFERENCE_MODE', 'NOEMA_LOCAL_LLM_BASE', 'NOEMA_LOCAL_LLM_MODEL',
    'NOEMA_DECIDE_LOCAL_FALLBACK', 'MEMORY_SYNC_URL', 'MEMORY_SYNC_TOKEN',
})


def _valid_timeout(timeout):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        return False
    try:
        return math.isfinite(timeout) and timeout > 0
    except OverflowError:
        # Integers can exceed the range of the monotonic clock's floats.
        return False


def run_request(request: dict, *, timeout, stop=None, host_lock_fd=None):
    """Exec a fresh inference-only interpreter. Safe from threaded parents.

    Request and response are private capped JSON pipes, never argv or logs.
    All waiting, including request upload, shares one monotonic deadline.
    """
    started = time.monotonic()
    from .inference_worker import encode_bounded, validate_request
    if not _valid_timeout(timeout):
        raise DeadlineError('inference_deadline_invalid')
    if sys.platform not in ('linux', 'darwin'):
        raise DeadlineError('inference_deadline_unsupported')
    invalid = False
    try:
        validate_request(request)
        encoded = encode_bounded(request)
    except Exception:
        invalid = True
    if invalid:
        raise DeadlineError('inference_request_invalid') from None
    if _stopped(stop):
        raise DeadlineError('inference_stopped')
    return _exec_worker('noema_orin.inference_worker', encoded, started=started, timeout=timeout, stop=stop,
                        host_lock_fd=host_lock_fd, on_spawn=None, valid=_valid_result)


def run_llama_call(request: dict, *, timeout, on_spawn=None):
    """Exec one llama-server call in a fresh supervised worker (T-13, D-141). Same machinery as run_request.

    `on_spawn(pid)` runs after the worker exists and before any request byte is written to it; if it raises,
    the worker is killed and reaped without ever receiving the request. Every return and every
    DeadlineError comes after the worker has been killed and reaped. Returns
    `{'outcome': 'completed' | 'server_error' | 'transport_error', 'result': dict | None}`.
    """
    started = time.monotonic()
    from .inference_call_worker import valid_result, validate_call
    from .inference_worker import encode_bounded
    if not _valid_timeout(timeout):
        raise DeadlineError('inference_deadline_invalid')
    if sys.platform not in ('linux', 'darwin'):
        raise DeadlineError('inference_deadline_unsupported')
    invalid = False
    try:
        validate_call(request)
        encoded = encode_bounded(request)
    except Exception:
        invalid = True
    if invalid:
        raise DeadlineError('inference_request_invalid') from None
    return _exec_worker('noema_orin.inference_call_worker', encoded, started=started, timeout=timeout, stop=None,
                        host_lock_fd=None, on_spawn=on_spawn, valid=valid_result)


def _exec_worker(module, encoded, *, started, timeout, stop, host_lock_fd, on_spawn, valid):
    from .inference_worker import LIMIT
    deadline = started + timeout - min(.05, timeout * .1)
    if time.monotonic() >= deadline:
        raise DeadlineError('inference_deadline_exceeded')
    child = None
    owner_read = owner_write = None
    reason = None
    result = None
    try:
        owner_read, owner_write = os.pipe()
        inherited = (owner_read,)
        if host_lock_fd is not None:
            if type(host_lock_fd) is not int or host_lock_fd < 3:
                raise ValueError('invalid host lock descriptor')
            os.fstat(host_lock_fd)
            inherited += (host_lock_fd,)
        child = subprocess.Popen(
            [sys.executable, '-m', module,
             '--owner-fd', str(owner_read), '--owner-pid', str(os.getpid()),
             '--deadline', repr(started + timeout),
             '--host-lock-fd', str(host_lock_fd if host_lock_fd is not None else -1)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, close_fds=True, bufsize=0,
            pass_fds=inherited,
            env={key: value for key, value in os.environ.items() if key in _WORKER_ENV})
        os.close(owner_read)
        owner_read = None
        if on_spawn is not None:
            on_spawn(child.pid)  # before upload: a refusal here means the worker never gets the request
        os.set_blocking(child.stdin.fileno(), False)
        os.set_blocking(child.stdout.fileno(), False)
        offset = 0
        payload = bytearray()
        while True:
            if _stopped(stop):
                reason = 'inference_stopped'
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                reason = 'inference_deadline_exceeded'
                break
            writing = [child.stdin] if not child.stdin.closed else []
            readable, writable, _ = select.select(
                [child.stdout], writing, [], min(_POLL, remaining))
            if writable:
                try:
                    offset += os.write(child.stdin.fileno(), encoded[offset:offset + 65536])
                except BlockingIOError:
                    pass
                if offset == len(encoded):
                    child.stdin.close()
            if readable:
                try:
                    chunk = os.read(child.stdout.fileno(), min(65536, LIMIT + 1 - len(payload)))
                except BlockingIOError:
                    continue
                if not chunk:
                    envelope = json.loads(payload)
                    if (type(envelope) is not dict or envelope.get('ok') is not True
                            or not valid(envelope.get('result'))):
                        reason = 'inference_worker_failed'
                    else:
                        result = envelope['result']
                    break
                payload.extend(chunk)
                if len(payload) > LIMIT:
                    reason = 'inference_worker_failed'
                    break
    except Exception:
        reason = 'inference_worker_failed'
    finally:
        for fd in (owner_read, owner_write):
            if fd is not None:
                os.close(fd)
        if child is not None:
            if child.stdin is not None:
                child.stdin.close()
            if child.stdout is not None:
                child.stdout.close()
            # No preexec_fn, Python fork callback, or background request thread.
            # SIGKILL cannot be intercepted by copied legacy signal handlers.
            try:
                child.kill()
            except ProcessLookupError:
                pass
            child.wait()
    if reason is not None:
        raise DeadlineError(reason) from None
    if _stopped(stop):
        raise DeadlineError('inference_stopped')
    if time.monotonic() - started >= timeout:
        raise DeadlineError('inference_deadline_exceeded')
    return result


def _valid_result(value):
    if type(value) is not dict or set(value) != {'answer', 'flags', 'cloud', 'failures', 'open_until'}:
        return False
    return (type(value['answer']) is dict and type(value['flags']) is list
            and len(value['flags']) == 3 and all(type(flag) is bool for flag in value['flags'])
            and type(value['cloud']) is int and value['cloud'] >= 0
            and type(value['failures']) is int and value['failures'] >= 0
            and type(value['open_until']) in (int, float) and math.isfinite(value['open_until']))


class DeadlineError(RuntimeError):
    """Fixed public reason only. Never carries backend exceptions or requests."""


def _stopped(stop):
    if stop is None:
        return False
    try:
        return bool(stop.is_set())
    except BaseException:
        # A broken stop source cannot authorize more inference.
        return True


def _child(channel, function):
    try:
        # No inherited stop/termination handler may prevent local cancellation.
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        # Close copied SQLite/session/lease descriptors, never use their handles.
        keep = channel.fileno()
        directory = '/proc/self/fd' if sys.platform == 'linux' else '/dev/fd'
        descriptors = [int(name) for name in os.listdir(directory) if name.isdigit()]
        null = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(null, fd)
        for fd in descriptors + [null]:
            if fd > 2 and fd != keep:
                try:
                    os.close(fd)
                except OSError:
                    pass
        # Incremental encoding caps the IPC buffer, including huge results.
        payload = bytearray(b'1')
        for chunk in json.JSONEncoder(allow_nan=False, ensure_ascii=True).iterencode(function()):
            encoded = chunk.encode('ascii')
            if len(payload) + len(encoded) > _MAX_RESULT:
                raise ValueError
            payload.extend(encoded)
        channel.sendall(payload)
    except BaseException:
        try:
            channel.sendall(b'0')
        except BaseException:
            pass
    finally:
        channel.close()
        os._exit(0)


def _reap(pid):
    """SIGKILL then reap, including cancellation while decoding or receiving."""
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    while True:
        try:
            os.waitpid(pid, 0)
            return
        except InterruptedError:
            continue


def run_bounded(callable, *, timeout, stop=None):
    """Run one entire inference chain in a disposable child, returning JSON data.

    Main thread, single Python thread, POSIX fork only. Errors are sanitized.
    The parent owns stop checks and deadline, and always reaps before returning.
    Reserve up to 50 ms (10% of budget) for kill/reap. OS scheduling and kernel
    stalls cannot be given a strict mathematical bound by a user-space process.
    """
    started = time.monotonic()
    if not _valid_timeout(timeout):
        raise DeadlineError('inference_deadline_invalid')
    if (sys.platform not in ('linux', 'darwin') or not hasattr(os, 'fork')
            or threading.current_thread() is not threading.main_thread()
            or threading.active_count() != 1):
        raise DeadlineError('inference_deadline_unsupported')
    if _stopped(stop):
        raise DeadlineError('inference_stopped')
    deadline = started + timeout - min(.05, timeout * .1)
    parent = child = None
    pid = None
    result = None
    reason = None
    try:
        parent, child = socket.socketpair()
        pid = os.fork()
        if pid == 0:
            parent.close()
            _child(child, callable)
        child.close()
        child = None
        parent.setblocking(False)
        payload = bytearray()
        while True:
            if _stopped(stop):
                reason = 'inference_stopped'
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                reason = 'inference_deadline_exceeded'
                break
            ready, _, _ = select.select([parent], [], [], min(_POLL, remaining))
            if not ready:
                continue
            piece = parent.recv(min(65536, _MAX_RESULT + 1 - len(payload)))
            if not piece:
                if not payload or payload[0] != ord('1'):
                    reason = 'inference_worker_failed'
                else:
                    result = json.loads(payload[1:])
                    if time.monotonic() >= deadline:
                        reason = 'inference_deadline_exceeded'
                break
            payload.extend(piece)
            if len(payload) > _MAX_RESULT:
                reason = 'inference_worker_failed'
                break
    except Exception:
        reason = 'inference_worker_failed'
    finally:
        if parent is not None:
            parent.close()
        if child is not None:
            child.close()
        if pid is not None and pid > 0:
            _reap(pid)
    # Raise outside exception handlers: no private backend traceback chaining.
    if reason is not None:
        raise DeadlineError(reason) from None
    if _stopped(stop):
        raise DeadlineError('inference_stopped')
    if time.monotonic() - started >= timeout:
        raise DeadlineError('inference_deadline_exceeded')
    return result
