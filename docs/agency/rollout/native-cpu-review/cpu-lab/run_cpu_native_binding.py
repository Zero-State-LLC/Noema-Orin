"""Verify exact synthetic logical-key bindings on native CPU batch rows."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
from threading import Barrier

from run_cpu_generation_recovery import BINARY, HERE, MODEL, MODEL_SHA, body, request, server


def run(retry_probe=False):
    with MODEL.open('rb') as model:
        assert hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA
    native = BINARY.with_name('noema-native-cpu-lab')
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-bind-') as tmp:
        root = Path(tmp)
        manifest = root / 'manifest.txt'
        manifest.touch(mode=0o600)
        payload = ('selA alice cpu generation-1 same\nselB bob cpu generation-1 same\n'
                   'selC alice cpu generation-1 later\n')
        opts = {'native_target': True, 'trace': True, 'bind_keys': True, 'binary': native, 'retry_probe': retry_probe}
        if retry_probe:
            manifest.write_text(payload)
            with server(root, manifest, 'unused', 'retry-without-binding',
                        **{**opts, 'bind_keys': False}, reject=True):
                pass
        manifest.write_text(payload + 'duplicate alice cpu generation-1 same\n')
        with server(root, manifest, 'unused', 'bind-duplicate', reject=True, **opts):
            pass
        manifest.write_text(payload)
        with server(root, manifest, 'unused', 'bind-mixed', **opts) as (_, endpoint):
            assert request(endpoint, '/completion', body('unbound'))[0] == 400
            assert request(endpoint, '/completion', body('unknown', noema_trace_selector='unknown'))[0] == 400
            barrier = Barrier(2, timeout=3)
            def complete(selector):
                barrier.wait()
                return request(endpoint, '/completion', body('same', n_predict=100, noema_trace_selector=selector))
            with ThreadPoolExecutor(2) as pool:
                issued = [pool.submit(complete, selector) for selector in ('selA', 'selB')]
                replies = [future.result(timeout=8) for future in issued]
            for status, response in replies:
                assert status == 200 and json.loads(response)['tokens_predicted'] == 100
            assert request(endpoint, '/completion', body('same', noema_trace_selector='selA'))[0] == 400
            assert request(endpoint, '/completion', body('same', noema_trace_selector='selB'))[0] == 400
            barrier = Barrier(2, timeout=3)
            with ThreadPoolExecutor(2) as pool:
                contenders = [pool.submit(complete, 'selC') for _ in range(2)]
                assert sorted(f.result(timeout=8)[0] for f in contenders) == [200, 400]
            assert request(endpoint, '/props')[0] == 404
        log = (HERE / 'bind-mixed.log').read_bytes()
        bindings = dict(re.findall(rb'CPU native binding: task=(\d+) manifest_row=(\d+)', log))
        assert set(bindings.values()) == {b'0', b'1', b'2'} and len(bindings) == 3
        mixed = re.findall(rb'CPU native binding: tasks=(\d+),(\d+) manifest_rows=(\d+),(\d+)', log)
        assert mixed, 'no logical key witness at a mixed submission'
        assert all(bindings[a] == x and bindings[b] == y and {x, y} == {b'0', b'1'} for a, b, x, y in mixed)
        released = dict((task, slot) for slot, task in re.findall(rb'release: id\s+(\d+) \| task (\d+) \| stop processing', log))
        later = next(task for task, row in bindings.items() if row == b'2')
        assert released[later] in {released[task] for task, row in bindings.items() if row != b'2'}
        assert b'CPU native binding: membership mismatch' not in log
        assert not any(secret.encode() in log for secret in ('selA', 'selB', 'selC'))
        assert manifest.read_text() == payload
        injected = re.findall(rb'CPU native retry: injected off=0 rows=2 manifest_rows=(\d+),(\d+)', log)
        if retry_probe:
            assert len(injected) == 1, 'expected exactly one two-owner retry injection'
            smaller = log.index(b'retrying with smaller batch size, off = 0, n_batch = 1, ret = 1')
            consumed = list(re.finditer(rb'CPU native retry: consumed off=(\d+) rows=1 manifest_row=(\d+)', log))
            assert [entry.groups() for entry in consumed] == [(b'0', injected[0][0]), (b'1', injected[0][1])]
            assert log.index(b'CPU native retry: injected') < smaller < consumed[0].start() < consumed[1].start()
            assert set(injected[0]) == {b'0', b'1'}
        else:
            assert not injected
    return {'exact_mixed_slices': len(mixed), 'same_request_different_owners_distinct': True,
            'later_task_not_rebound_to_old_key': True, 'trace_remains_non_durable': True,
            'retry_and_tail_preserved': retry_probe}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--retry-probe', action='store_true')
    print(json.dumps(run(parser.parse_args().retry_probe), indent=2))
