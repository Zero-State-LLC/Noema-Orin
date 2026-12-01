"""Synthetic exact-answer scorecard with CPU wall time, PSI and #333 receipts.

Checks raise HarnessFailure explicitly, so running under `python -O` cannot skip them.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile
import time

from noema_orin.consequence_eval import evaluate
from noema_orin.pressure_probe_fixture import Snapshot, reduce_stalls
from run_cpu_loopback import wait_until
from scorecard_tasks import TASKS
from scorecard_rubric import output_matches, useful
from run_cpu_single_hold import (FixtureReservation, Key, LaunchRegistry, Ledger, MODEL, MODEL_SHA,
                                 SingleHoldPeer, body, native_with_peer, request)


class HarnessFailure(RuntimeError):
    pass


def check(condition, message):
    if not condition:
        raise HarnessFailure(message)


def take_snapshot():
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    stamp = time.monotonic_ns() // 1000
    return Snapshot(boot, stamp, Path('/proc/pressure/memory').read_text())


def run_case(index, name, question, expected):
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-scorecard-') as tmp:
        root = Path(tmp)
        witness = Ledger.initialize(root / 'witness.db', bound=True)
        launch = LaunchRegistry.provision(witness.path, 'cpu').launch('cpu', expected=None)
        key = Key('synthetic', 'cpu', launch.generation, f'scorecard-{index}')
        path = root / 'normative.db'
        store = FixtureReservation.initialize(path)
        peer = SingleHoldPeer(witness, launch, key, store)
        check(witness.reserve(key) and store.reserve(peer.key), 'reserve the hold')
        with native_with_peer(root, f'scorecard-{name}', peer) as (_, endpoint):
            first = take_snapshot()
            started = time.perf_counter_ns()
            status, raw = request(endpoint, '/completion', body(key.request, prompt=question, n_predict=24,
                                                               seed=42, noema_trace_selector='sel0'))
            receipt_wait_timed_out = None
            if status == 200:
                receipt_wait_timed_out = not wait_until(lambda: store.status(peer.key) == 'COMPLETED', 2)
            elapsed_ms = (time.perf_counter_ns() - started) / 1e6
            last = take_snapshot()
            state = FixtureReservation(path).status(peer.key)
            proof = reduce_stalls(first, last, boot=first.boot, now_us=time.monotonic_ns() // 1000,
                                  max_age_us=200_000, max_interval_us=3_000_000)
        response = json.loads(raw) if status == 200 else {}
        content = response.get('content')
        exact = output_matches(content, expected)
        return {'task': name, 'http_status': status, 'output_matches': exact, 'elapsed_ms': round(elapsed_ms, 3),
                'receipt': state, 'receipt_wait_timed_out': receipt_wait_timed_out, 'pressure_status': proof.status, 'psi_some_pct': proof.some_pct,
                'psi_full_pct': proof.full_pct, 'useful': useful(content, expected, state)}


def run():
    with MODEL.open('rb') as model:
        check(hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA, 'model sha256')
    rows = [run_case(i, *task) for i, task in enumerate(TASKS)]
    return {'scope': 'synthetic CPU proof of the measurement rubric, not workload or model qualification',
            'rows': rows, 'attempted': len(rows), 'useful': sum(row['useful'] for row in rows),
            'receipt_counts': dict(Counter(row['receipt'] for row in rows)),
            'pressure_counts': dict(Counter(row['pressure_status'] for row in rows)),
            'useful_definition': 'exact normalized answer AND normative #333 COMPLETED',
            'stage1': {'status': evaluate([])['status'], 'canonical_outcomes': 0,
                       'reason': 'synthetic tasks are not labelled canonical turns; no coverage or Brier claim'},
            # All fixed tasks run; a harness failure aborts rather than emitting a partial report.
            'skipped': 0}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
