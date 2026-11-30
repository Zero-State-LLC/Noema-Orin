"""Source-only rollout composition tests. No live identity or production state."""
import copy
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_authenticated_observation import (
    IDENTITY_ERRORS, StrictFixtureClient, expected, payload,
)

try:
    from noema_client import NoemaClient
except ImportError:
    NoemaClient = None

READONLY_CAPABILITY = callable(getattr(NoemaClient, 'observe_readonly', None))

try:
    from noema_orin.orin_adapter import OrinAdapter
except ImportError:
    OrinAdapter = None


def prepare(client, adapter, **kwargs):
    from noema_orin import official_client
    # Baseline is the existing strict read with no runtime safety composition.
    compose = getattr(official_client, 'prepare_rollout_runtime', None)
    if compose is None:
        return official_client.read_authenticated_observation(client, expected())
    return compose(client, adapter, expected_scope=expected(), **kwargs)


@contextmanager
def backend(delay=0):
    """Real loopback inference, including threaded-parent exec safety."""
    seen = threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            seen.set()
            time.sleep(delay)
            body = json.dumps({'choices': [{'message': {'content': '{"choice": 1}'}}]}).encode()
            try:
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    # Join accepted handler threads before the next test. A delayed handler
    # otherwise closes an unrelated socket during a later FD-stability sample.
    server.daemon_threads = False
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}', seen
    finally:
        server.shutdown()
        server.server_close()
        thread.join(1)


@unittest.skipUnless(OrinAdapter and READONLY_CAPABILITY,
                     'candidate typed-identity readonly SDK required for composition')
class RolloutRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.host = self.root / 'host'
        self.host.mkdir(mode=0o700)
        self.adapter = OrinAdapter(base_url='http://127.0.0.1:1', model='fixture', brief='fixture')
        self.addCleanup(self.close)
        self.kwargs = dict(root=self.root / 'state', mind=self.root / 'legacy',
                           host_root=self.host, stop=threading.Event(), timeout=0.3,
                           pressure_probe=lambda: {'gpu_load_pct': 0, 'mem_avail_mib': 2048},
                           minimum_available_mib=1024)

    def close(self):
        if self.adapter.phase2_enabled:
            self.adapter._detach_phase2()

    def test_strict_read_composes_bound_runtime_and_leaves_legacy_untouched(self):
        legacy = self.root / 'legacy'
        legacy.mkdir()
        sentinel = legacy / 'private.txt'
        sentinel.write_text('PRIVATE_HISTORY_SENTINEL')
        client = StrictFixtureClient()
        context = prepare(client, self.adapter, **self.kwargs)
        self.assertEqual(client.calls, [(True, expected().genesis_id)])
        self.assertEqual(self.adapter.persistence_scope, expected())
        self.assertEqual(context['canonical']['sequence'], 73)
        self.assertTrue(self.adapter.rollout_runtime is not None)
        self.assertEqual(sentinel.read_text(), 'PRIVATE_HISTORY_SENTINEL')
        self.assertEqual(self.adapter.resource_pressure, None)

    def test_missing_identity_refuses_before_any_store_or_legacy_access(self):
        row = payload()
        del row['genesis_id']
        with self.assertRaises(IDENTITY_ERRORS):
            prepare(StrictFixtureClient(row), self.adapter, **self.kwargs)
        self.assertFalse(self.adapter.phase2_enabled)
        self.assertFalse((self.root / 'state').exists())
        self.assertEqual(list(self.host.iterdir()), [])

    def test_missing_stop_or_invalid_timeout_refuses_before_observation(self):
        for key, value in [('stop', None), ('timeout', True), ('timeout', 90),
                           ('minimum_available_mib', 0), ('pressure_probe', None)]:
            with self.subTest(key=key):
                client = StrictFixtureClient()
                kwargs = {**self.kwargs, key: value}
                with self.assertRaises(ValueError):
                    prepare(client, self.adapter, **kwargs)
                self.assertEqual(client.calls, [])

    def test_runtime_does_not_reinterpret_different_world(self):
        prepare(StrictFixtureClient(), self.adapter, **self.kwargs)
        row = copy.deepcopy(payload())
        row['world_id'] = row['world'] = 'fixture.other'
        row['self'] = row['player_id']
        self.assertFalse(self.adapter._bind_phase2(row))
        self.assertIsNone(self.adapter.persistence_scope)

    def test_unknown_pressure_never_runs_model(self):
        self.kwargs['pressure_probe'] = lambda: {'gpu_load_pct': 'NOT_COMPUTABLE', 'mem_avail_mib': 2048}
        prepare(StrictFixtureClient(), self.adapter, **self.kwargs)
        with patch.object(self.adapter, '_chat_unadmitted', side_effect=AssertionError('backend forbidden')):
            with self.assertRaisesRegex(RuntimeError, 'pressure'):
                self.adapter._chat('private system', 'private user')

    def test_rollout_backend_cannot_outlive_total_deadline_and_releases_both_gates(self):
        # The old callable mock could cross a fork, but cannot cross a safe exec.
        # Exercise actual slow HTTP without changing any deadline/gate assertion.
        with backend(delay=2) as (url, seen), patch.dict('os.environ', {
                'NOEMA_INFERENCE_MODE': 'local_first', 'NOEMA_LOCAL_LLM_BASE': url,
                'MEMORY_SYNC_URL': '', 'NOEMA_DECIDE_LOCAL_FALLBACK': '0'}):
            self.adapter.base_url = url
            # Include fresh-interpreter startup on the Linux bind-mounted
            # source fixture, while retaining the same 1.5s external bound.
            prepare(StrictFixtureClient(), self.adapter, **{**self.kwargs, 'timeout': .8})
            started = time.monotonic()
            with self.assertRaisesRegex(RuntimeError, 'deadline'):
                self.adapter._chat('private system', 'private user')
            self.assertTrue(seen.is_set(), 'actual backend request must have started')
            self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual(self.adapter.inference_admission.telemetry()['active'], 0)
        from noema_orin.host_admission import HostAdmission
        gate = HostAdmission(self.host)
        result = gate.acquire(stop=self.kwargs['stop'])
        self.assertTrue(result.granted)
        self.assertTrue(gate.release(result.lease))

    def test_threaded_parent_uses_actual_exec_backend_and_returns_only_telemetry(self):
        with backend() as (url, seen), patch.dict('os.environ', {
                'NOEMA_INFERENCE_MODE': 'local_first', 'NOEMA_LOCAL_LLM_BASE': url,
                'MEMORY_SYNC_URL': '', 'NOEMA_DECIDE_LOCAL_FALLBACK': '0'}):
            self.adapter.base_url = url
            prepare(StrictFixtureClient(), self.adapter, **{**self.kwargs, 'timeout': 2})
            # Parent monkeypatches and SDK/session objects must not enter worker.
            with patch.object(self.adapter, '_chat_unadmitted', side_effect=AssertionError('parent callable forbidden')):
                self.assertEqual(self.adapter._chat('s', 'u'), {'choice': 1})
            self.assertTrue(seen.is_set())
            self.assertTrue(self.adapter._last_local_s1)
            self.assertFalse(self.adapter._last_remote)
            self.assertEqual(self.adapter.persistence_scope, expected())
            self.assertEqual(self.adapter.inference_admission.telemetry()['active'], 0)

    def test_busy_host_denies_before_any_backend_and_scoped_lease_is_released(self):
        prepare(StrictFixtureClient(), self.adapter, **self.kwargs)
        from noema_orin.host_admission import HostAdmission
        other = HostAdmission(self.host)
        result = other.acquire(stop=self.kwargs['stop'])
        self.assertTrue(result.granted)
        try:
            with patch.object(self.adapter, '_chat_unadmitted', side_effect=AssertionError('backend forbidden')):
                with self.assertRaisesRegex(RuntimeError, 'host_busy'):
                    self.adapter._chat('s', 'u')
            self.assertEqual(self.adapter.inference_admission.telemetry()['active'], 0)
        finally:
            other.release(result.lease)

    def test_existing_bound_runtime_cannot_be_overwritten_by_second_preparation(self):
        prepare(StrictFixtureClient(), self.adapter, **self.kwargs)
        client = StrictFixtureClient()
        with self.assertRaisesRegex(ValueError, 'already'):
            prepare(client, self.adapter, **self.kwargs)
        self.assertEqual(client.calls, [])
        self.assertEqual(self.adapter.persistence_scope, expected())


class RolloutCapabilityRefusalTests(unittest.TestCase):
    def test_legacy_sdk_capability_refuses_before_stores_or_backend(self):
        # Always runs, including no-SDK and production 0.2.0 profiles. The
        # installed old client is used when available, not given fake identity.
        from noema_orin.rollout_runtime import prepare as compose
        class LegacyClient:
            def observe(self):
                raise AssertionError('legacy observation forbidden')
            def ensure_in_world(self):
                raise AssertionError('world entry forbidden')
        client = (NoemaClient.__new__(NoemaClient)
                  if NoemaClient is not None and not READONLY_CAPABILITY else LegacyClient())
        class Adapter:
            phase2_enabled = False
            rollout_runtime = None
            def _chat(self, *args, **kwargs):
                raise AssertionError('backend forbidden')
            def _chat_unadmitted(self, *args, **kwargs):
                raise AssertionError('backend forbidden')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            host = root / 'host'
            host.mkdir(mode=0o700)
            adapter = Adapter()
            with self.assertRaisesRegex(ValueError, 'read.only|read_only|capability'):
                compose(client, adapter, expected_scope=expected(), root=root / 'state',
                        mind=root / 'legacy', host_root=host, stop=threading.Event(),
                        timeout=.3, pressure_probe=lambda: {'gpu_load_pct': 0, 'mem_avail_mib': 2048},
                        minimum_available_mib=1024)
            self.assertFalse(adapter.phase2_enabled)
            self.assertIsNone(adapter.rollout_runtime)
            self.assertFalse((root / 'state').exists())
            self.assertFalse((root / 'legacy').exists())
            self.assertEqual(list(host.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
