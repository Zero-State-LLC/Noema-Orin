"""Native in-flight #333 held work plus a separate, non-runtime stop rehearsal.

Checks raise HarnessFailure explicitly, so running under `python -O` cannot skip them.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Event

from noema_orin.rollout_evidence import FixtureWindow
from gate_fixtures import HEALTHY_EVIDENCE
from rehearsal_gate import eligible_turn
from run_cpu_loopback import wait_until
from run_cpu_single_hold import (FixtureReservation, Key, LaunchRegistry, Ledger, MODEL, MODEL_SHA,
                                 SingleHoldPeer, WorkKey, body, native_with_peer, request)


class HarnessFailure(RuntimeError):
    pass


def check(condition, message):
    if not condition:
        raise HarnessFailure(message)


class PauseProgress(SingleHoldPeer):
    def __init__(self, witness, launch, key, store):
        super().__init__(witness, launch, key, store)
        self.in_flight, self.resume_backend = Event(), Event()

    def event(self, fields):
        if fields[0] == 'A' and not self.in_flight.is_set():
            self.in_flight.set()
            if not self.resume_backend.wait(3):
                return False
        return super().event(fields)


def run():
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='nm-d124-stop-') as tmp:
        root = Path(tmp)
        ledger = Ledger.initialize(root / 'witness.db', bound=True)
        launch = LaunchRegistry.provision(ledger.path, 'cpu').launch('cpu', expected=None)
        key = Key('alice', 'cpu', launch.generation, 'original')
        path = root / 'normative.db'
        store = FixtureReservation.initialize(path)
        peer = PauseProgress(ledger, launch, key, store)
        prior = WorkKey('alice', 'cpu', launch.generation, 'prior')
        fallback = WorkKey('alice', 'new', 'replacement', 'fresh')
        check(store.reserve(prior) and store.record_terminal(prior, 'NEVER_STARTED'), 'prior tombstone')
        window = FixtureWindow(start=0, duration=30, max_turns=3)

        def turn(now, stopped, expected):
            return eligible_turn(window, now=now, stopped=stopped, expected=expected, store_path=path,
                                 **HEALTHY_EVIDENCE)

        # The first turn is granted on the prior exact proof while nothing is held.
        check(turn(1, False, prior), 'first turn on the settled prior key')
        check(store.reserve(peer.key) and ledger.reserve(key), 'reserve the real hold')
        # B1: with the real hold RESERVED, the stale prior proof no longer opens a turn.
        check(not turn(2, False, prior), 'stale prior proof opened a turn over a reserved hold')
        with native_with_peer(root, 'd124-offline-stop', peer) as (_, endpoint):
            with ThreadPoolExecutor(1) as pool:
                result = pool.submit(request, endpoint, '/completion', body('original', noema_trace_selector='sel0'))
                try:
                    check(peer.in_flight.wait(4), repr(peer.error))
                    check(not result.done(), 'reply arrived before the paused progress event')
                    check(store.status(peer.key) == 'RUNNING', store.status(peer.key))
                    with closing(sqlite3.connect(ledger.path)) as db:
                        attempts = db.execute('SELECT outcome FROM slice_attempt').fetchall()
                    check(attempts == [('ACTIVE',)], attempts)
                    # B1: unstopped, neither the stale prior proof nor the real held key opens a turn.
                    check(not turn(3, False, prior), 'stale prior proof opened a turn over running work')
                    check(not turn(4, False, peer.key), 'running held key opened a turn')
                    # Probe the latched window directly: the held key also denies a turn.
                    turn(5, True, peer.key)
                    check(not window.permit_effect(now=5, stopped=False), 'stop did not latch the window')
                    check(not store.reserve(fallback), 'second hold admitted')
                finally:
                    peer.resume_backend.set()  # deliver pending backend evidence, not a human resume
                status, reply = result.result(timeout=4)
                check(status == 200 and json.loads(reply)['tokens_predicted'] == 8, status)
            check(wait_until(lambda: store.status(peer.key) == 'COMPLETED', 3), store.status(peer.key))
            check(not turn(6, False, peer.key), 'late settlement resumed a stopped window')
            check(store.status(fallback) == 'UNKNOWN', store.status(fallback))
        check(peer.error is None, repr(peer.error))
        check(FixtureReservation(path).status(peer.key) == 'COMPLETED', 'receipt after reopen')


if __name__ == '__main__':
    with MODEL.open('rb') as model:
        check(hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA, 'model sha256')
    run()
    print('PASS stop denied new turns over actual active CPU work; a stale prior proof never opened a turn '
          'over the real hold; late exact #333 settlement did not resume')
