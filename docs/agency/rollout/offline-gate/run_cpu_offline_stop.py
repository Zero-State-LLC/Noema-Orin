"""Native in-flight #333 held work plus a separate, non-runtime stop rehearsal."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Event

from noema_orin.rollout_evidence import FixtureWindow
from rehearsal_gate import eligible_turn
from run_cpu_loopback import wait_until
from run_cpu_single_hold import (FixtureReservation, Key, LaunchRegistry, Ledger, MODEL, MODEL_SHA,
                                 SingleHoldPeer, WorkKey, body, native_with_peer, request)
from test_gate import BEFORE, HEALTHY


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
        assert store.reserve(prior) and store.record_terminal(prior, 'NEVER_STARTED')
        assert store.reserve(peer.key) and ledger.reserve(key)
        window = FixtureWindow(start=0, duration=30, max_turns=3)

        def turn(now, stopped, expected):
            return eligible_turn(window, now=now, stopped=stopped, expected=expected, store_path=path,
                                 first=BEFORE, last=HEALTHY, boot='synthetic-boot', now_us=2010,
                                 max_age_us=100, max_interval_us=2000, some_limit=5, full_limit=2)

        assert turn(1, False, prior)
        with native_with_peer(root, 'd124-offline-stop', peer) as (_, endpoint):
            with ThreadPoolExecutor(1) as pool:
                result = pool.submit(request, endpoint, '/completion', body('original', noema_trace_selector='sel0'))
                try:
                    assert peer.in_flight.wait(4), repr(peer.error)
                    assert not result.done()
                    assert store.status(peer.key) == 'RUNNING'
                    with closing(sqlite3.connect(ledger.path)) as db:
                        assert db.execute('SELECT outcome FROM slice_attempt').fetchall() == [('ACTIVE',)]
                    assert not turn(2, True, prior)  # stop beats even otherwise-valid evidence
                    assert not store.reserve(fallback)
                finally:
                    peer.resume_backend.set()  # deliver pending backend evidence, not a human resume
                status, reply = result.result(timeout=4)
                assert status == 200 and json.loads(reply)['tokens_predicted'] == 8
            assert wait_until(lambda: store.status(peer.key) == 'COMPLETED', 3)
            assert not turn(3, False, peer.key)
            assert store.status(fallback) == 'UNKNOWN'
        assert peer.error is None, repr(peer.error)
        assert FixtureReservation(path).status(peer.key) == 'COMPLETED'


if __name__ == '__main__':
    with MODEL.open('rb') as model:
        assert hashlib.file_digest(model, 'sha256').hexdigest() == MODEL_SHA
    run()
    print('PASS stop denied new turns over actual active CPU work; late exact #333 settlement did not resume')
