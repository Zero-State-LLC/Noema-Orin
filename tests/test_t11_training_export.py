"""T-11 (#404): the off-device training export strips other Players' text and identities (D-079, O-2).

Every field that can carry another Player's words or identity holds a string containing "canary".
The test fails if any such string, or any part of it, survives in the export.
"""
import gzip
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

from noema_orin.consequence import features
from noema_orin.training_export import export_accepted

SELF = 'pl-canary-self'
OTHER = 'pl-canary-other'
LATE = 'pl-canary-late'


def observation(*, room='room-1', energy=8, late_entity=False, players=(OTHER,)):
    entities = [{'entity_id': 'ent-1', 'entity_type': 'NODE', 'label': 'Canary entity label', 'condition': 40,
                 'harvestable': True, 'repairable': False, 'stock_resource': 'energy', 'stock_amount': 3.0}]
    if late_entity:
        entities.append({'entity_id': f'struct-{LATE}-forge', 'entity_type': 'PRODUCTION', 'label': 'x'})
    return {
        'world': 'world-1', 'self': SELF, 'cycle': 24670, 'sequence': 900, 'in_world': True,
        'resources': {'energy': energy, 'attention': 4, 'compute': 2, 'storage': 3, 'influence': 1},
        'location': {
            'room_id': room, 'name': 'Canary room name', 'description': 'canary description',
            'condition': 'canary condition', 'entities': entities,
            'exits': [{'direction': 'north', 'to_room_id': 'room-2', 'to_room_name': 'Canary exit name',
                       'two_way': True}],
            'traces': [{'kind': 'mark', 'text': f'{OTHER} was canary here', 'visibility': 'public'}],
            'genesis_evolutions': [{'details': 'canary details', 'lineage_id': 'canary-lineage'}],
        },
        'entities': entities,
        'material_lots': [{'material': 'SILICA_CELL', 'grade': 'SOUND', 'amount': 2, 'origin_room_id': 'room-2'}],
        'players_here': [{'player_id': p, 'handle': 'CanaryHandle',
                          'public_practice_lines': ['CanaryHandle practises canary craft']} for p in players],
        'organizations': [{'org_id': 'org-canary', 'name': 'Canary Guild', 'charter': 'canary charter',
                           'creator_id': 'pl-canary-creator', 'public_notice': 'canary notice',
                           'members': [{'agent_id': 'pl-canary-member', 'role': 'member'}],
                           'offices': [{'office_id': 'off-canary', 'holder_handle': 'CanaryHolder',
                                        'holder_player_id': 'pl-canary-holder', 'successor_handle': 'CanaryHeir',
                                        'display_name': 'Canary Steward'}]}],
        'affordances': [
            {'action': 'HARVEST', 'verb': 'harvest', 'kind': 'resource', 'available': True,
             'requires': {'energy': 1}, 'target_id': 'ent-1', 'label': 'canary label', 'cmd': 'harvest ent-1',
             'target_label': 'Canary entity label'},
            {'action': 'MOVE', 'verb': 'move', 'kind': 'move', 'available': True, 'requires': {'energy': 1},
             'target_id': 'exit-1', 'label': 'Canary exit name', 'cmd': 'go north'},
            {'action': 'SUPPLY', 'verb': 'supply', 'kind': 'social', 'available': True, 'requires': {'compute': 1},
             'target_id': OTHER, 'player_id': OTHER, 'agent_id': OTHER, 'target_label': 'CanaryHandle',
             'display_name': 'CanaryHandle', 'cmd': 'supply CanaryHandle', 'reason': 'canary reason'},
            {'action': 'CONTEST_DECLARE', 'verb': 'contest_declare', 'kind': 'social', 'available': False,
             'requires': {'influence': 5}, 'target': {'kind': 'AGENT', 'player_id': 'pl-canary-rival'},
             'reason': 'CanaryHandle holds it', 'future_field': 'canary future'},
            {'action': 'ORG_OFFICE_ACT', 'verb': 'org_office_act', 'kind': 'org', 'available': True,
             'target_id': 'off-canary', 'org_id': 'org-canary', 'office_id': 'off-canary'},
        ],
        'board_lines': ['CanaryHandle: canary board'], 'channel_lines': ['canary channel'],
        'shout_lines': ['canary shout'], 'rumor_lines': ['canary rumor'], 'notice_lines': ['canary'],
        'social_memory_lines': ['canary memory'], 'trade_notice_lines': ['canary trade'],
        'office_lines': ['CanaryHolder holds canary'], 'culture_lines': ['canary culture'],
        'report_lines': ['canary report'], 'unclaimed_lines': ['canary'], 'reconstruction_lines': ['canary'],
        'play_text': 'CanaryHandle says canary words', 'last_consequence': 'CanaryHandle took canary',
        'contests': [{'challenger_id': 'pl-canary-challenger', 'text': 'canary contest'}],
        'trades': [{'seller_id': 'pl-canary-seller', 'note': 'canary trade'}],
        'open_contracts': [{'poster_handle': 'CanaryPoster', 'terms': 'canary terms'}],
        'shop_listings': [{'owner_id': 'pl-canary-owner', 'title': 'canary shop'}],
        'services': [{'display_name': 'Canary Service', 'line': 'canary line'}],
        'situation': {'place': 'canary place'}, 'drift_alerts': ['canary drift'],
        'future_field': {'nested': ['canary future'], 'deeper': {'player_id': 'pl-canary-future'}},
    }


ROWS = [
    # (observation, action, outcome); one session, then a second
    (observation(players=(OTHER, LATE)), {'action': 'MOVE', 'target_id': 'exit-1', 'arguments': {'kind': 'move'}},
     {'ok': True}),
    (observation(room='room-2', energy=7),
     {'action': 'SUPPLY', 'target_id': OTHER,
      'arguments': {'kind': 'supply', 'amount': 2, 'resource': 'compute', 'player_id': OTHER,
                    'acting_for': 'pl-canary-acting', 'office_id': 'off-canary', 'notice': 'canary words for you'}},
     {'ok': True}),
    (observation(room='room-2', energy=6), {'action': 'HARVEST', 'target_id': 'ent-1', 'arguments': {'amount': 1}},
     {'ok': False, 'code': 'FORBIDDEN', 'failure': 'ACTION_REJECTED'}),
    (observation(room='room-2', energy=6), {'action': 'WAIT', 'target_id': None, 'arguments': {}},
     {'ok': False, 'code': 'STALE_HEAD'}),
    (observation(room='room-2', energy=6), {'action': 'INSPECT', 'target_id': 'ent-1', 'arguments': {}}, None),
    (observation(room='room-2', energy=6, late_entity=True),
     {'action': 'HARVEST', 'target_id': f'struct-{LATE}-forge', 'arguments': {'amount': 1, 'kind': 'harvest'}},
     {'ok': True}),
]


def write_mind(mind):
    lines = []
    for index, (o, a, outcome) in enumerate(ROWS):
        session, turn = ('canarysession1', index) if index < 3 else ('canarysession2', index - 3)
        lines.append({'v': 1, 'label': 'TELEMETRY', 'session': session, 'turn': turn, 'ts': 1000 + index,
                      'cycle': 24670, 'seq': 900 + index, 'source': 'planner', 'obs': o, 'action': a})
        if outcome is not None:
            lines.append({'v': 1, 'kind': 'outcome', 'label': 'TELEMETRY', 'session': session, 'turn': turn,
                          **outcome})
    with gzip.open(mind / 'transitions-000001.jsonl.gz', 'wt') as stream:
        stream.write(''.join(json.dumps(r) + '\n' for r in lines[:4]))
    (mind / 'transitions.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in lines[4:]))


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.mind = self.root / 'mind'
        self.mind.mkdir()
        write_mind(self.mind)
        self.out = self.root / 'export' / 'm01.jsonl.gz'
        self.out.parent.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def exported(self):
        with gzip.open(self.out, 'rt') as stream:
            return stream.read()

    def test_no_third_party_content_survives(self):
        export_accepted(self.mind, self.out)
        text = self.exported()
        self.assertNotIn('canary', text.lower())
        self.assertNotIn('CanaryHandle'.lower(), text.lower())

    def test_only_accepted_outcomes_are_exported_with_counts(self):
        counts = export_accepted(self.mind, self.out)
        rows = [json.loads(line) for line in self.exported().splitlines()]
        self.assertEqual([r['action']['action'] for r in rows], ['MOVE', 'SUPPLY', 'HARVEST'])
        self.assertTrue(all(r['outcome'] == {'ok': True} for r in rows))
        self.assertEqual(counts, {'label': 'TELEMETRY', 'kind': 'accepted_transition_export', 'turns': 6,
                                  'exported': 3, 'excluded_refused': 1, 'excluded_world': 1, 'excluded_unknown': 1})

    def test_world_structure_survives_and_identities_become_categories(self):
        export_accepted(self.mind, self.out)
        move, supply, harvest = (json.loads(line) for line in self.exported().splitlines())
        self.assertEqual(move['action'], {'action': 'MOVE', 'target_id': 'exit-1', 'arguments': {'kind': 'move'},
                                          'argument_keys': ['kind']})
        self.assertEqual(move['obs']['self'], 'SELF')
        self.assertEqual(move['obs']['resources'], {'energy': 8, 'attention': 4, 'compute': 2, 'storage': 3,
                                                    'influence': 1})
        self.assertEqual(move['obs']['location']['room_id'], 'room-1')
        self.assertEqual(move['obs']['location']['exits'], [{'direction': 'north', 'to_room_id': 'room-2'}])
        self.assertEqual(move['obs']['location']['entities'][0]['entity_id'], 'ent-1')
        self.assertEqual(move['next_obs']['location']['room_id'], 'room-2')
        self.assertEqual(move['obs']['material_lots'],
                         [{'material': 'SILICA_CELL', 'grade': 'SOUND', 'amount': 2, 'origin_room_id': 'room-2'}])
        self.assertEqual(supply['action']['target_id'], 'PLAYER')
        self.assertEqual(supply['action']['arguments']['player_id'], 'PLAYER')
        self.assertIn(supply['action']['arguments']['acting_for'], ('PLAYER', 'OTHER'))
        self.assertEqual(supply['action']['arguments']['office_id'], 'OTHER')
        self.assertEqual(supply['action']['arguments']['amount'], 2)
        self.assertNotIn('notice', supply['action']['arguments'])
        self.assertIn('notice', supply['action']['argument_keys'])
        affs = {a['action']: a for a in supply['obs']['affordances']}
        self.assertEqual(affs['SUPPLY']['target_id'], 'PLAYER')
        self.assertEqual(affs['HARVEST']['target_id'], 'ent-1')
        self.assertEqual(affs['CONTEST_DECLARE']['available'], False)
        self.assertEqual(affs['CONTEST_DECLARE']['requires'], {'influence': 5})
        self.assertEqual(affs['ORG_OFFICE_ACT']['target_id'], 'OTHER')
        # An identity seen only in an earlier row is still stripped from an entity id that embeds it.
        self.assertEqual(harvest['action']['target_id'], 'OTHER')
        self.assertIsNone(harvest['next_obs'])

    def test_the_model_key_is_computed_on_the_raw_row(self):
        export_accepted(self.mind, self.out)
        move = json.loads(self.exported().splitlines()[0])
        o, a, _ = ROWS[0]
        self.assertEqual(move['key'], list(features(o, a['action'], a['target_id'])))

    def test_sessions_are_renumbered(self):
        export_accepted(self.mind, self.out)
        rows = [json.loads(line) for line in self.exported().splitlines()]
        self.assertEqual([(r['session'], r['turn']) for r in rows], [('s000001', 0), ('s000001', 1), ('s000002', 2)])

    def test_output_is_private_new_and_deterministic_and_input_untouched(self):
        before = sorted((p.name, p.read_bytes()) for p in self.mind.iterdir())
        export_accepted(self.mind, self.out)
        self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), 0o600)
        first = self.out.read_bytes()
        with self.assertRaisesRegex(ValueError, 'output_exists'):
            export_accepted(self.mind, self.out)
        self.out.unlink()
        export_accepted(self.mind, self.out)
        self.assertEqual(self.out.read_bytes(), first)
        self.assertEqual(sorted((p.name, p.read_bytes()) for p in self.mind.iterdir()), before)
        with self.assertRaisesRegex(ValueError, 'output_inside_mind'):
            export_accepted(self.mind, self.mind / 'export.jsonl.gz')

    def test_supply_pair_keeps_its_next_observation(self):
        # Turn 1 (SUPPLY) is followed by turn 2 in the same session, so its next observation is kept.
        export_accepted(self.mind, self.out)
        supply = json.loads(self.exported().splitlines()[1])
        self.assertIsNotNone(supply['next_obs'])
        self.assertEqual(supply['next_obs']['resources']['energy'], 6)

    def test_cli_prints_counts_only(self):
        proc = subprocess.run([sys.executable, 'scripts/export-training-transitions.py', '--mind', str(self.mind),
                               '--out', str(self.out)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)['exported'], 3)
        self.assertNotIn('canary', proc.stdout.lower())
        proc = subprocess.run([sys.executable, 'scripts/export-training-transitions.py', '--mind', str(self.mind),
                               '--out', str(self.out)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stderr, '')
        self.assertNotIn('canary', proc.stdout.lower())


if __name__ == '__main__':
    unittest.main()
