"""Exec-only inference worker. Input/output are bounded private JSON pipes."""
from __future__ import annotations

import json
import math
import os
import select
import signal
import sys
import threading
import time

LIMIT = 1_048_576


def encode_bounded(value):
    output = bytearray()
    for chunk in json.JSONEncoder(allow_nan=False, ensure_ascii=True).iterencode(value):
        data = chunk.encode('ascii')
        if len(output) + len(data) > LIMIT:
            raise ValueError('invalid_request')
        output.extend(data)
    return bytes(output)


def validate_request(request):
    """Exact primitive request, not a general object or adapter transport."""
    required = {'base_url', 'model', 'timeout', 'system', 'user', 'num_predict',
                'tier', 'response_format', 'breaker'}
    if type(request) is not dict or not required <= request.keys() or request.keys() - required - {'cloud'}:
        raise ValueError('invalid_request')
    for key in ('base_url', 'model', 'system', 'user'):
        if type(request[key]) is not str:
            raise ValueError('invalid_request')
    value = request['timeout']
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError('invalid_request')
    if type(request['num_predict']) is not int or not 1 <= request['num_predict'] <= 1_000_000:
        raise ValueError('invalid_request')
    if request['tier'] is not None and type(request['tier']) is not str:
        raise ValueError('invalid_request')
    if request['response_format'] is not None and type(request['response_format']) is not dict:
        raise ValueError('invalid_request')
    breaker = request['breaker']
    if type(breaker) is not dict or set(breaker) != {'consecutive_failures', 'open_until_ts'}:
        raise ValueError('invalid_request')
    if type(breaker['consecutive_failures']) is not int or breaker['consecutive_failures'] < 0:
        raise ValueError('invalid_request')
    if type(breaker['open_until_ts']) not in (int, float) or not math.isfinite(breaker['open_until_ts']):
        raise ValueError('invalid_request')
    if type(request.get('cloud', 0)) is not int or request.get('cloud', 0) < 0:
        raise ValueError('invalid_request')


def execute(request):
    from .health import WorkersAICircuitBreaker
    from .orin_adapter import OrinAdapter

    validate_request(request)
    # Deliberately bypass the SDK-dependent constructor. Only _chat_unadmitted's
    # explicit inference state exists, never cognition, scope, locks or clients.
    adapter = OrinAdapter.__new__(OrinAdapter)
    adapter.base_url = request['base_url']
    adapter.model = request['model']
    adapter.timeout = request['timeout']
    adapter.phase2_enabled = False
    adapter.breaker = WorkersAICircuitBreaker(**request['breaker'])
    adapter.stats_cloud = request.get('cloud', 0)
    answer = adapter._chat_unadmitted(
        request['system'], request['user'], num_predict=request['num_predict'],
        tier=request['tier'], response_format=request['response_format'])
    return {'answer': answer,
            'flags': [bool(getattr(adapter, key, False)) for key in
                      ('_last_local_s1', '_last_local', '_last_remote')],
            'cloud': adapter.stats_cloud,
            'failures': adapter.breaker.consecutive_failures,
            'open_until': adapter.breaker.open_until_ts}


def supervise_owner():
    """Fail closed before backend access, including when the Controller dies.

    The pipe is separate from stdin, which closes after request upload. The
    watchdog is independent of the backend's socket timeout. On Linux a kernel
    parent-death signal supplements EOF and covers a blocked interpreter.
    """
    args = sys.argv[1:]
    if (len(args) != 8 or args[::2] !=
            ['--owner-fd', '--owner-pid', '--deadline', '--host-lock-fd']):
        raise ValueError('worker supervision required')
    owner_fd, owner_pid, deadline = int(args[1]), int(args[3]), float(args[5])
    if owner_fd < 3 or owner_pid <= 0 or not math.isfinite(deadline):
        raise ValueError('invalid worker supervision')
    os.set_inheritable(owner_fd, False)
    lock_fd = int(args[7])
    if lock_fd != -1:
        if lock_fd < 3 or lock_fd == owner_fd:
            raise ValueError('invalid worker lock')
        os.set_inheritable(lock_fd, False)
    if sys.platform == 'linux':
        import ctypes
        # PR_SET_PDEATHSIG is Linux UAPI 1. No preexec_fn in a threaded parent.
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
            raise ValueError('worker supervision unavailable')
    def expired():
        if os.getppid() != owner_pid or time.monotonic() >= deadline:
            return True
        ready, _, _ = select.select([owner_fd], [], [], 0)
        return bool(ready and not os.read(owner_fd, 1))
    if expired():
        os._exit(124)
    def watch():
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or os.getppid() != owner_pid:
                    break
                ready, _, _ = select.select([owner_fd], [], [], remaining)
                if ready and not os.read(owner_fd, 1):
                    break
        finally:
            # Terminate the whole process, including a thread blocked in HTTP.
            # Inherited flock descriptors close only at actual process exit.
            os._exit(124)
    threading.Thread(target=watch, name='inference-owner-watch', daemon=True).start()


def main(run=None):
    """`run` replaces `execute` for the T-13 call worker (`inference_call_worker`); supervision is the same."""
    # Preserve IPC privately before silencing legacy backend prints and errors.
    channel = os.dup(1)
    null = os.open(os.devnull, os.O_RDWR)
    os.dup2(null, 1)
    os.dup2(null, 2)
    os.close(null)
    try:
        supervise_owner()
        raw = sys.stdin.buffer.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError
        request = json.loads(raw)
        response = {'ok': True, 'result': (run or execute)(request)}
        payload = encode_bounded(response)
    except BaseException:
        payload = b'{"ok":false}'
    try:
        view = memoryview(payload)
        while view:
            written = os.write(channel, view)
            view = view[written:]
    finally:
        os.close(channel)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
