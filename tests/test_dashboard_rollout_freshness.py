"""Truthfulness checks using real aggregate reader and local HTTP only."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
from unittest.mock import patch

from noema_orin.dashboard.state import DashboardStateReader
from noema_orin.dashboard.server import create_dashboard_server
from noema_orin.dashboard.controls import DashboardController


class Units:
    state = 'active'
    since = '1970-01-01T00:15:00+00:00'

    def unit_statuses(self, units):
        return {u: {'active_state': self.state, 'since': self.since} for u in units}


class FreshnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'logs').mkdir()
        self.units = Units()
        self.reader = DashboardStateReader(root=self.root, config_dir=self.root / 'config',
                                           systemd_runner=self.units)
        self.clock = patch('noema_orin.dashboard.state.time.time', return_value=1000)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def agent(self, turns=()):
        (self.root / 'logs' / 'noema-player@m01.log').write_text(
            ''.join(json.dumps(t) + '\n' for t in turns))
        return next(a for a in self.reader.snapshot()['agents'] if a['member'] == 'm01')

    def test_no_turns_unknown_not_zero_or_activation(self):
        a = self.agent()
        self.assertIsNone(a['role_rate_recent'])
        self.assertEqual(a['freshness']['status'], 'unknown')
        self.assertEqual(a['agency_activation']['status'], 'unsupported')
        self.assertEqual(a['accepted_work']['status'], 'unsupported')
        self.assertIsNone(a['accepted_work']['count'])

    def test_current_stale_prestart_and_bad_time(self):
        for timestamp, expected in [(990, 'current'), (600, 'stale'),
                                    (899, 'stale'), (None, 'unknown'),
                                    (float('nan'), 'unknown'), (1001, 'unknown')]:
            with self.subTest(timestamp=timestamp):
                a = self.agent([{'turn': 1, 'action': 'WAIT', 'time': timestamp}])
                self.assertEqual(a['freshness']['status'], expected)
                self.assertEqual(a['freshness']['max_age_seconds'], 300)

    def test_current_requires_known_process_start(self):
        self.units.since = ''
        a = self.agent([{'turn': 1, 'action': 'WAIT', 'time': 990}])
        self.assertEqual(a['freshness']['status'], 'unknown')

    def test_timestamp_forms_boundaries_and_unknown_process(self):
        self.units.since = 'Thu 1970-01-01 00:11:40 UTC'
        for value in (700, '1970-01-01T00:11:40Z'):
            a = self.agent([{'turn': 1, 'action': 'WAIT', 'time': value}])
            self.assertEqual(a['freshness']['status'], 'current')
        self.units.state = 'unknown'
        self.assertEqual(self.agent([{'turn': 1, 'action': 'WAIT', 'ts': 990}])['freshness']['status'], 'unknown')
        self.units.state = 'inactive'
        self.assertEqual(self.agent([{'turn': 1, 'action': 'WAIT', 'ts': 990}])['freshness']['status'], 'stale')

    def test_sse_connected_does_not_make_turns_current(self):
        self.agent()
        server = create_dashboard_server(port=0, reader=self.reader,
            controller=DashboardController(root=self.root, config_dir=self.root / 'config'))
        # ThreadingHTTPServer defaults to daemon handlers, which server_close
        # does not join. Closing an SSE response only signals disconnect on the
        # next write, so own and reap that handler before later fork-only tests.
        server.daemon_threads = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}/api/stream', timeout=5) as response:
                while True:
                    line = response.readline().decode()
                    if line.startswith('data: '):
                        data = json.loads(line[6:])
                        break
            a = next(a for a in data['agents'] if a['member'] == 'm01')
            self.assertEqual(a['freshness']['status'], 'unknown')
            self.assertEqual(a['agency_activation']['status'], 'unsupported')
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)
            self.assertFalse(thread.is_alive(), 'owned dashboard server must stop')

    def test_http_carries_same_truthful_aggregates(self):
        self.agent()
        server = create_dashboard_server(port=0, reader=self.reader,
            controller=DashboardController(root=self.root, config_dir=self.root / 'config'))
        # ThreadingHTTPServer defaults to daemon handlers, which server_close
        # does not join. Closing an SSE response only signals disconnect on the
        # next write, so own and reap that handler before later fork-only tests.
        server.daemon_threads = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}/api/snapshot', timeout=5) as response:
                data = json.load(response)
            a = next(a for a in data['agents'] if a['member'] == 'm01')
            self.assertEqual(a['freshness']['status'], 'unknown')
            self.assertIsNone(a['role_rate_recent'])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)
            self.assertFalse(thread.is_alive(), 'owned dashboard server must stop')
