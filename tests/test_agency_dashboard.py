"""Public agency telemetry never copies private controller state."""
import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import threading
import urllib.request
import sqlite3

from noema_orin.dashboard.state import DashboardStateReader
from noema_orin.dashboard.controls import DashboardController
from noema_orin.dashboard.server import create_dashboard_server

from noema_orin.dashboard.agency import agency_summary


class AgencySummaryTests(unittest.TestCase):
    def test_missing_invalid_and_legacy(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            for raw in (None, '{', '[]', '{"held_track":"secret"}'):
                if raw is not None:
                    (mind / 'agenda.json').write_text(raw)
                result = agency_summary(mind, role='founder')
                self.assertEqual(result['settlement'], 'unknown')
                self.assertEqual(result['useful_outcomes']['status'], 'NOT_COMPUTABLE')
                self.assertEqual(result['goals'], [])

    def test_allowlist_private_state(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            secret = '<script>PRIVATE_SECRET</script>'
            (mind / 'agenda.json').write_text(json.dumps({'steps': [
                {'goal_kind': 'repair', 'status': 'blocked', 'target_id': secret,
                 'arguments': secret, 'evidence': {'sequence': 12, 'label': 'OBSERVED', 'reason': secret}},
                {'goal_kind': secret, 'status': secret, 'evidence': secret}]}))
            (mind / 'outcome-journal.json').write_text(json.dumps({'pending': [{'status': 'unknown', 'arguments': secret}], 'counters': {'accepted': 2, secret: secret}}))
            (mind / 'charter.json').write_text(json.dumps({'enabled': True, 'role': 'founder', 'persistent_mission': secret}))
            result = agency_summary(mind, role='founder')
            self.assertNotIn(secret, json.dumps(result))
            self.assertEqual(result['blocked_count'], 1)
            self.assertEqual(result['settlement'], 'unknown')
            self.assertNotEqual(result['charter']['status'], 'active')


    def test_invalid_journal_and_symlink_remain_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            for raw in ('{', '[]', '{}', '{"v":1,"pending":["private"],"abandoned":[],"counters":{}}'):
                (mind / 'outcome-journal.json').write_text(raw)
                self.assertEqual(agency_summary(mind, role='founder')['settlement'], 'unknown')
            (mind / 'outcome-journal.json').unlink()
            (mind / 'private.json').write_text('{"v":1,"pending":[],"abandoned":[],"counters":{}}')
            (mind / 'outcome-journal.json').symlink_to(mind / 'private.json')
            self.assertEqual(agency_summary(mind, role='founder')['settlement'], 'unknown')
            app = (Path(__file__).parents[1] / 'src/noema_orin/dashboard/static/app.js').read_text()
            self.assertIn('setText(c.agency,', app)
            self.assertNotIn('c.agency.innerHTML', app)

    def test_settlement_and_verified_sequence(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            (mind / 'agenda.json').write_text(json.dumps({'steps': [
                {'goal_kind': 'REPAIR_INFRA', 'status': 'done', 'evidence': {'label': 'OBSERVED', 'sequence': 44}},
                {'goal_kind': 'SUPPLY_PEER', 'status': 'pending', 'evidence': {'label': 'INFERRED', 'sequence': 999}}]}))
            journal = {'v': 1, 'pending': [], 'abandoned': [], 'counters': {'accepted': 3}}
            (mind / 'outcome-journal.json').write_text(json.dumps(journal))
            result = agency_summary(mind, role='custodian')
            self.assertEqual(result['last_verified_sequence'], 44)
            self.assertEqual(result['pending_count'], 1)
            self.assertEqual(result['settlement'], 'idle')
            self.assertEqual(result['outcomes']['accepted'], 3)
            self.assertIsNone(result['useful_outcomes']['count'])
            journal['pending'] = [{'status': 'accepted'}, {'status': 'rejected'}]
            (mind / 'outcome-journal.json').write_text(json.dumps(journal))
            result = agency_summary(mind, role='custodian')
            self.assertEqual(result['settlement'], 'idle')
            self.assertEqual(result['pending_unknown_count'], 0)
            journal['pending'].append({'status': 'unknown', 'proposal': {'arguments': 'private'}})
            (mind / 'outcome-journal.json').write_text(json.dumps(journal))
            result = agency_summary(mind, role='custodian')
            self.assertEqual(result['settlement'], 'unknown')
            self.assertEqual(result['pending_unknown_count'], 1)

    def test_missing_agenda_and_journal_differ_from_empty_and_zero_useful(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            (mind / 'agenda.json').write_text('{"steps":["malformed"]}')
            result = agency_summary(mind, role='founder')
            self.assertEqual(result['agenda_state'], 'unknown')
            self.assertIsNone(result['pending_count'])
            self.assertIsNone(result['blocked_count'])
            self.assertIsNone(result['pending_unknown_count'])
            self.assertIsNone(result['retained_unknown_count'])
            self.assertEqual(result['useful_outcomes']['status'], 'NOT_COMPUTABLE')

            (mind / 'agenda.json').write_text('{"steps":[{"status":"done"}]}')
            self.assertEqual(agency_summary(mind, role='founder')['agenda_state'], 'unknown')

            (mind / 'agenda.json').write_text('{"steps":[]}')
            (mind / 'outcome-journal.json').write_text(json.dumps({
                'v': 1, 'pending': [], 'abandoned': [], 'counters': {},
                'canonical_receipts': [{'id': '0' * 64, 'useful': False, 'kind': None}],
            }))
            result = agency_summary(mind, role='founder')
            self.assertEqual(result['agenda_state'], 'idle')
            self.assertEqual(result['pending_count'], 0)
            self.assertEqual(result['blocked_count'], 0)
            self.assertEqual(result['pending_unknown_count'], 0)
            self.assertEqual(result['retained_unknown_count'], 0)
            self.assertEqual(result['useful_outcomes']['status'], 'OBSERVED')
            self.assertEqual(result['useful_outcomes']['numerator'], 0)
            self.assertEqual(result['useful_outcomes']['denominator'], 1)

    def test_charter_requires_independent_complete_binding(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            binding = dict(player_id='player.example', world_id='world.example', genesis_id='genesis.example')
            config = dict(schema_version=1, charter_version=1, enabled=True, role='founder', **binding)
            (mind / 'charter.json').write_text(json.dumps(config))
            self.assertEqual(agency_summary(mind, role='founder')['charter']['status'], 'configured_not_active')
            # Hosted canonical world is a string, with no genesis evidence.
            hosted_binding = {'player_id': binding['player_id'], 'world_id': binding['world_id']}
            self.assertEqual(agency_summary(mind, role='founder', live_binding=hosted_binding)['charter']['status'], 'configured_not_active')
            self.assertEqual(agency_summary(mind, role='founder', live_binding={**hosted_binding, 'genesis_id': None})['charter']['status'], 'configured_not_active')
            self.assertEqual(agency_summary(mind, role='founder', live_binding=binding)['charter']['status'], 'active')
            for key in binding:
                mismatch = {**binding, key: 'different'}
                self.assertEqual(agency_summary(mind, role='founder', live_binding=mismatch)['charter']['status'], 'configured_not_active')
            config['enabled'] = False
            (mind / 'charter.json').write_text(json.dumps(config))
            self.assertNotEqual(agency_summary(mind, role='founder', live_binding=binding)['charter']['status'], 'active')

    def test_snapshot_api_and_sse_do_not_copy_private_agency_state(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            mind = root / 'm01' / 'mind'
            mind.mkdir(parents=True)
            secret = '<script>PRIVATE_STATE_SECRET</script>'
            (mind / 'persona.json').write_text(json.dumps({'name': 'Example', 'version': 1, 'lessons': [secret]}))
            (mind / 'quarantine.jsonl').write_text(json.dumps({'reason': secret}) + '\n')
            (mind / 'rsi_state.json').write_text(json.dumps({'reasoning': secret}))
            (mind / 'policy_knobs.json').write_text(json.dumps({'private_prompt': secret}))
            with contextlib.closing(sqlite3.connect(mind / 'memory.db')) as db, db:
                db.execute('CREATE TABLE facts (text TEXT, stale INTEGER)')
                db.execute('INSERT INTO facts VALUES (?, 0)', (secret,))
                db.execute('CREATE TABLE relations (note TEXT)')
                db.execute('INSERT INTO relations VALUES (?)', (secret,))
            (mind / 'agenda.json').write_text(json.dumps({'epoch': secret, 'steps': [
                {'goal_kind': 'REPAIR_INFRA', 'status': 'active', 'target_id': secret,
                 'reasoning': secret, 'arguments': secret, 'evidence': {'label': secret}}]}))
            (mind / 'outcome-journal.json').write_text(json.dumps({'pending': [{'arguments': secret}]}))
            (mind / 'charter.json').write_text(json.dumps({'enabled': True, 'ambition': secret}))
            reader = DashboardStateReader(root=root, config_dir=root / 'config')
            server = create_dashboard_server(port=0, reader=reader,
                controller=DashboardController(root=root, config_dir=root / 'config'))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            with patch('noema_orin.dashboard.state.fetch_llama_metrics', return_value={}):
                thread.start()
                try:
                    base = f'http://127.0.0.1:{server.server_port}'
                    for route in ('/api/snapshot', '/api/agent/m01'):
                        with urllib.request.urlopen(base + route, timeout=5) as response:
                            payload = response.read().decode()
                        self.assertNotIn(secret, payload)
                        self.assertIn('configured_not_active', payload)
                    with urllib.request.urlopen(base + '/api/stream', timeout=5) as response:
                        lines = []
                        while True:
                            line = response.readline().decode()
                            lines.append(line)
                            if line == '\n' and any(s.startswith('data: ') for s in lines):
                                break
                        payload = ''.join(lines)
                        self.assertIn('agency', payload)
                        self.assertNotIn(secret, payload)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
