"""Exec-only worker for one scheduled llama-server call (T-13, #411, D-141).

`inference_deadline.run_llama_call` starts it with the same supervision as `inference_worker`: an owner EOF
pipe, the owner's PID and an absolute monotonic deadline, so the worker exits on its own when its owner dies
or its deadline passes. The request and the answer travel on private bounded JSON pipes, never argv or logs.
It reports how the HTTP call ended; the scheduler turns that into a #337 receipt. Exit of this local process
says nothing about remote GPU work.
"""
from __future__ import annotations

import math

from .inference_worker import main as _supervised_main

KEYS = frozenset({'base_url', 'model', 'system', 'user', 'response_format', 'max_tokens', 'temperature',
                  'timeout'})
OUTCOMES = ('completed', 'server_error', 'transport_error')


def validate_call(request):
    """Exact primitive request for `call_llama_server_outcome`, nothing else."""
    if type(request) is not dict or set(request) != KEYS:
        raise ValueError('invalid_request')
    for key in ('base_url', 'model', 'system', 'user'):
        if type(request[key]) is not str:
            raise ValueError('invalid_request')
    if request['response_format'] is not None and type(request['response_format']) is not dict:
        raise ValueError('invalid_request')
    if type(request['max_tokens']) is not int or not 1 <= request['max_tokens'] <= 1_000_000:
        raise ValueError('invalid_request')
    for key in ('temperature', 'timeout'):
        value = request[key]
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError('invalid_request')
    if request['timeout'] <= 0:
        raise ValueError('invalid_request')


def valid_result(value):
    return (type(value) is dict and set(value) == {'outcome', 'result'} and value['outcome'] in OUTCOMES
            and (value['result'] is None or (type(value['result']) is dict and value['outcome'] == 'completed')))


def execute(request):
    from .llm_client import call_llama_server_outcome

    validate_call(request)
    outcome, result = call_llama_server_outcome(**request)
    return {'outcome': outcome, 'result': result}


def main():
    return _supervised_main(execute)


if __name__ == '__main__':
    raise SystemExit(main())
