"""Exec-only inference worker. Input/output are bounded private JSON pipes."""
from __future__ import annotations

import json
import math
import os
import sys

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


def main():
    # Preserve IPC privately before silencing legacy backend prints and errors.
    channel = os.dup(1)
    null = os.open(os.devnull, os.O_RDWR)
    os.dup2(null, 1)
    os.dup2(null, 2)
    os.close(null)
    try:
        raw = sys.stdin.buffer.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError
        request = json.loads(raw)
        response = {'ok': True, 'result': execute(request)}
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
