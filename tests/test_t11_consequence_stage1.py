"""T-11 (#404): the D-121 Stage 1 report on real rows, free pre-flight labels and per-verb confusion.

Rows here are synthetic and carry marker strings in every field the report must never print.
"""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from noema_orin.consequence import ConsequenceModel, REJECT_AT, features
from noema_orin.consequence_eval import (
    UNOBSERVED, EvaluationTurn, combine_reports, evaluate, free_labels, load_observed, log_summary, model_view)

SELF, WORLD = 'p-self-MARKER', 'w-world-MARKER'
SCOPE = (UNOBSERVED, WORLD, UNOBSERVED, UNOBSERVED, UNOBSERVED, SELF)
PRIVATE = ('MARKER', 'OtherHandle', 'p-other', 'room-private', 'label text', 'says hello', 'Not enough')


def aff(action, available=True, requires=None, target_id=None, **extra):
    out = {'action': action, 'verb': action.lower(), 'available': available, 'kind': 'primary',
           'label': 'label text', 'cmd': f'{action.lower()} OtherHandle', 'target_label': 'label text'}
    if requires is not None:
        out['requires'] = requires
    if target_id is not None:
        out['target_id'] = target_id
    if not available:
        out['reason'] = 'Not enough attention'
    out.update(extra)
    return out


def obs(*affs, energy=8, attention=4, room='room-private', entities=('e-1',)):
    return {
        'world': WORLD, 'self': SELF, 'cycle': 7, 'sequence': 100,
        'resources': {'energy': energy, 'attention': attention, 'compute': 2, 'storage': 3, 'influence': 0},
        'location': {'room_id': room, 'name': 'room-private name', 'description': 'label text',
                     'entities': [{'entity_id': e, 'label': 'label text', 'entity_type': 'NODE'} for e in entities],
                     'exits': [{'direction': 'north', 'to_room_id': 'room-private-2', 'to_room_name': 'label text'}]},
        'affordances': list(affs),
        'players_here': [{'player_id': 'p-other', 'handle': 'OtherHandle',
                          'public_practice_lines': ['OtherHandle says hello']}],
        'play_text': 'OtherHandle says hello', 'channel_lines': ['OtherHandle: says hello'],
    }


def act(verb, target=None):
    return {'action': verb, 'target_id': target, 'arguments': {'notice': 'says hello'}}


def turn(session, ts, index, o, action, outcome, after=None, scope=SCOPE):
    return EvaluationTurn(session, index, ts, scope, 1, (o, action, after, outcome))


OK = {'ok': True}
NO = {'ok': False, 'code': 'FORBIDDEN', 'failure': 'ACTION_REJECTED'}


class FreeLabelTests(unittest.TestCase):
    def test_blocked_affordances_become_labelled_refusals(self):
        o = obs(aff('HARVEST', target_id='e-1'),
                aff('CRAFT', False, {'attention': 6}),
                aff('BUILD', False, {'attention': 1}),
                aff('CONTEST_DECLARE', False, {'influence': 1}, target={'kind': 'AGENT', 'player_id': 'p-other'}),
                aff('MOVE', True, target_id='x-1'), aff('MOVE', False, {'energy': 1}, target_id='x-1'),
                aff('REPAIR', False, {'energy': 99}, target_id='e-1'))
        labels = free_labels(o)
        self.assertEqual([(a['action'], a['target_id'], out['code']) for a, out in labels],
                         [('CRAFT', None, 'BUDGET_EXCEEDED'), ('BUILD', None, 'INVALID_PROPOSAL'),
                          ('REPAIR', 'e-1', 'BUDGET_EXCEEDED')])
        for action, outcome in labels:
            self.assertEqual(outcome['ok'], False)
            self.assertEqual(outcome['failure'], 'PREFLIGHT_BLOCK')
            self.assertEqual(features(o, action['action'], action['target_id'])[1], 'unavailable')

    def test_each_resource_offer_is_its_own_label(self):
        # The engine lists SUPPLY energy before SUPPLY storage for the same Player. A blocked storage
        # offer is not shadowed by the energy one, and each label carries the resource that keys it.
        o = obs(aff('SUPPLY', True, target_id='p-other', resource='energy', acting_for='org-1'),
                aff('SUPPLY', False, target_id='p-other', resource='storage', acting_for='org-1'))
        labels = free_labels(o)
        self.assertEqual([(a['action'], a['target_id'], a['arguments']) for a, _ in labels],
                         [('SUPPLY', 'p-other', {'resource': 'storage', 'acting_for': 'org-1'})])
        action = labels[0][0]
        self.assertEqual(features(o, action['action'], action['target_id'], action['arguments'])[1], 'unavailable')

    def test_no_labels_from_a_malformed_observation(self):
        self.assertEqual(free_labels({}), [])
        self.assertEqual(free_labels({'affordances': 'x'}), [])
        self.assertEqual(free_labels({'affordances': [None, 3, {'available': False}]}), [])


class ModelViewTests(unittest.TestCase):
    def rows(self):
        o1 = obs(aff('HARVEST', target_id='e-1', requires={'energy': 2}), aff('CRAFT', False, {'attention': 6}),
                 aff('MOVE', target_id='x-1'), aff('SUPPLY', False, {'compute': 1}, target_id='p-other'))
        o2 = obs(aff('HARVEST', target_id='e-1', requires={'energy': 2}), aff('MOVE', target_id='x-1'),
                 energy=6, room='room-private-2')
        return [(o1, act('HARVEST', 'e-1'), o2, OK), (o2, act('MOVE', 'x-1'), o1, NO),
                (o1, act('CRAFT'), None, NO), (o2, act('WAIT'), o1, OK), (o1, act('SUPPLY', 'p-other'), o2, NO)]

    def test_view_keeps_every_model_input(self):
        for o, a, _after, _out in self.rows():
            view = model_view(o, a)
            self.assertEqual(features(view, a['action'], a['target_id']), features(o, a['action'], a['target_id']))
            self.assertEqual([features(view, x['action'], x['target_id']) for x, _ in free_labels(view)],
                             [features(o, x['action'], x['target_id']) for x, _ in free_labels(o)])

    def test_view_keeps_the_offer_keys_that_tell_offers_apart(self):
        o = obs(aff('SUPPLY', False, target_id='p-other', resource='energy'),
                aff('SUPPLY', True, target_id='p-other', resource='storage'))
        a = {'action': 'SUPPLY', 'target_id': 'p-other', 'arguments': {'resource': 'storage'}}
        view = model_view(o, a)
        self.assertEqual(features(view, 'SUPPLY', 'p-other', a['arguments'])[1], 'available')
        self.assertEqual(features(view, 'SUPPLY', 'p-other', a['arguments']), features(o, 'SUPPLY', 'p-other', a['arguments']))

    def test_model_fitted_on_views_predicts_like_the_full_model(self):
        rows = self.rows() * 6
        full = ConsequenceModel.fit(rows, min_support=2)
        lean = ConsequenceModel.fit(((model_view(o, a), a, model_view(n) if n else None, out)
                                     for o, a, n, out in rows), min_support=2)
        for o, a, _n, _out in self.rows():
            self.assertEqual(lean.predict(model_view(o, a), a), full.predict(o, a))

    def test_view_drops_text_and_other_players(self):
        for o, a, _after, _out in self.rows():
            text = json.dumps(model_view(o, a))
            for marker in ('OtherHandle', 'label text', 'says hello', 'Not enough', 'room-private name'):
                self.assertNotIn(marker, text)
            self.assertNotIn('players_here', text)


class FreeLabelEvaluationTests(unittest.TestCase):
    def rows(self):
        blocked = aff('CRAFT', False, {'attention': 6})
        train = [turn('old', 1, i, obs(blocked), act('WAIT'), OK) for i in range(6)]
        test = [turn('new', 10, 0, obs(blocked, aff('REPAIR', False, {'energy': 99})), act('CRAFT'),
                     {'ok': False, 'code': 'BUDGET_EXCEEDED', 'failure': 'ACTION_REJECTED'}),
                turn('new', 10, 1, obs(blocked), act('WAIT'), OK),
                turn('new', 10, 2, obs(aff('CRAFT', True, {'attention': 1})), act('CRAFT'), OK)]
        return train + test

    def test_free_labels_change_only_unavailable_keys(self):
        plain = evaluate(self.rows())
        free = evaluate(self.rows(), free_labels=True)
        self.assertEqual(plain['by_verb']['CRAFT']['predicted'], 0)
        self.assertEqual((free['by_verb']['CRAFT']['predicted'], free['by_verb']['CRAFT']['tp']), (1, 1))
        self.assertEqual(free['by_verb']['CRAFT']['abstained'], 1)  # the available CRAFT is not polluted
        # The baseline is still the real-label prevalence; only the matched subset it is scored on grows.
        self.assertEqual(free['training_labelled'], plain['training_labelled'])
        self.assertEqual(free['by_verb']['WAIT']['baseline_brier'], plain['by_verb']['WAIT']['baseline_brier'])
        self.assertEqual(free['evaluation_turns'], plain['evaluation_turns'])
        self.assertEqual(free['free_labels'], {'enabled': True, 'training_labels': 6,
                                               'by_code': {'BUDGET_EXCEEDED': 6}, 'by_verb': {'CRAFT': 6}})
        self.assertEqual(plain['free_labels'], {'enabled': False, 'training_labels': 0, 'by_code': {}, 'by_verb': {}})

    def test_holdout_observations_never_feed_free_labels(self):
        report = evaluate(self.rows(), free_labels=True)
        self.assertNotIn('REPAIR', report['free_labels']['by_verb'])


class ConfusionTests(unittest.TestCase):
    def test_confusion_at_the_shadow_threshold(self):
        o = obs()
        rows = [turn('old', 1, i, o, act('MOVE', 'x-1'), NO) for i in range(6)]
        rows += [turn('old', 1, i, o, act('WAIT'), OK) for i in range(6, 12)]
        stale = {'ok': False, 'code': 'STALE_HEAD'}
        rows += [turn('new', 10, 0, o, act('MOVE', 'x-1'), NO), turn('new', 10, 1, o, act('MOVE', 'x-1'), OK),
                 turn('new', 10, 2, o, act('WAIT'), NO), turn('new', 10, 3, o, act('WAIT'), OK),
                 turn('new', 10, 4, o, act('HARVEST', 'e-1'), NO), turn('new', 10, 5, o, act('INSPECT', 'e-1'), None),
                 turn('new', 10, 6, o, act('MOVE', 'x-1'), stale)]
        report = evaluate(rows)
        self.assertEqual(REJECT_AT, .5)
        c = report['confusion']
        self.assertEqual((c['reject_at'], c['tp'], c['fp'], c['fn'], c['tn']), (.5, 1, 1, 1, 1))
        self.assertEqual((c['precision'], c['recall']), (.5, .5))
        self.assertEqual((c['refused_known'], c['refused_abstained'], c['accepted_known']), (3, 1, 2))
        self.assertEqual((c['preventable_share'], c['false_veto_share']), (1 / 3, .5))
        move, wait, harvest = (report['by_verb'][v] for v in ('MOVE', 'WAIT', 'HARVEST'))
        self.assertEqual((move['tp'], move['fp'], move['precision'], move['recall'], move['preventable_share']),
                         (1, 1, .5, 1.0, 1.0))
        self.assertEqual((wait['fn'], wait['tn'], wait['precision'], wait['recall']), (1, 1, 'NOT_COMPUTABLE', 0.0))
        self.assertEqual((harvest['refused_known'], harvest['refused_abstained'], harvest['precision'],
                          harvest['recall'], harvest['preventable_share']),
                         (1, 1, 'NOT_COMPUTABLE', 'NOT_COMPUTABLE', 0.0))

    def test_no_refusals_is_not_computable_not_zero(self):
        o = obs()
        rows = [turn('old', 1, i, o, act('WAIT'), OK) for i in range(6)] + [turn('new', 10, 0, o, act('WAIT'), OK)]
        c = evaluate(rows)['confusion']
        self.assertEqual((c['precision'], c['recall'], c['preventable_share']), ('NOT_COMPUTABLE',) * 3)
        self.assertEqual(c['false_veto_share'], 0.0)

    def test_engine_verbs_are_reported_by_name(self):
        o = obs()
        rows = [turn('old', 1, i, o, act('SUPPLY', 'p-other'), OK) for i in range(6)]
        rows += [turn('new', 10, 0, o, act('SUPPLY', 'p-other'), NO), turn('new', 10, 1, o, act('PRIVATE_TEXT'), OK)]
        report = evaluate(rows)
        self.assertIn('SUPPLY', report['by_verb'])
        self.assertNotIn('PRIVATE_TEXT', json.dumps(report))


def write_mind(mind, sessions, *, scope_fields=None, duplicate=None):
    """sessions: [(session, ts, [(obs, action, outcome), ...])]. Half the rows go to a gzip segment."""
    lines = []
    for session, ts, turns in sessions:
        for index, (o, a, outcome) in enumerate(turns):
            o = dict(o, **(scope_fields or {}))
            lines.append({'v': 1, 'label': 'TELEMETRY', 'session': session, 'turn': index, 'ts': ts,
                          'source': 'planner', 'obs': o, 'action': a})
            if outcome is not None:
                lines.append({'v': 1, 'kind': 'outcome', 'label': 'TELEMETRY', 'session': session,
                              'turn': index, **outcome})
    if duplicate:
        lines.append({'v': 1, 'kind': 'outcome', 'session': duplicate[0], 'turn': duplicate[1], 'ok': True})
    half = len(lines) // 2
    with gzip.open(mind / 'transitions-000001.jsonl.gz', 'wt') as stream:
        stream.write(''.join(json.dumps(r) + '\n' for r in lines[:half]))
    (mind / 'transitions.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in lines[half:]) + '{"torn')


def fleet_sessions():
    o = obs(aff('MOVE', target_id='x-1'), aff('CRAFT', False, {'attention': 6}))
    old = [(o, act('MOVE', 'x-1'), NO)] * 6 + [(o, act('WAIT'), OK)] * 6
    new = [(o, act('MOVE', 'x-1'), NO), (o, act('WAIT'), OK), (o, act('CRAFT'), NO)]
    return [('a' * 12, 1, old), ('b' * 12, 10, new)]


class LoadObservedTests(unittest.TestCase):
    def test_legacy_rows_get_an_observed_scope_and_lean_views(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            write_mind(mind, fleet_sessions(), duplicate=('b' * 12, 1))
            rows = load_observed(mind)
            self.assertEqual(len(rows), 15)
            self.assertEqual({r.scope for r in rows}, {SCOPE})
            first = rows[0]
            self.assertEqual(first.labelled[1], {'action': 'MOVE', 'target_id': 'x-1'})
            self.assertEqual(first.labelled[3], {'ok': False, 'code': 'FORBIDDEN', 'failure': 'ACTION_REJECTED'})
            self.assertNotIn('players_here', first.labelled[0])
            self.assertEqual(first.labelled[2]['resources'], first.labelled[0]['resources'])
            self.assertIsNone(rows[11].labelled[2])  # a session's last turn has no next observation
            self.assertIsNone(rows[13].labelled[3])  # two receipts for one turn: unknown, never guessed

    def test_a_logged_command_keeps_its_offer_keys_and_no_other_argument(self):
        # 2026-12-09: the reader kept action and target only, so the report keyed m02's SUPPLY storage
        # by the energy offer listed before it, whatever the model's matcher did.
        o = obs(aff('SUPPLY', False, target_id='p-other', resource='energy'),
                aff('SUPPLY', True, target_id='p-other', resource='storage'), entities=('p-other',))
        a = {'action': 'SUPPLY', 'target_id': 'p-other', 'arguments': {'resource': 'storage', 'notice': 'says hello'}}
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            write_mind(mind, [('c' * 12, 1, [(o, a, OK), (o, a, NO)])])
            rows = load_observed(mind)
        self.assertEqual(rows[0].labelled[1], {'action': 'SUPPLY', 'target_id': 'p-other',
                                               'arguments': {'resource': 'storage'}})
        self.assertEqual(log_summary(rows)['chosen_advertised'], {'available': 2})

    def test_report_on_views_equals_report_on_full_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            write_mind(mind, fleet_sessions())
            full = []
            for session, ts, turns in fleet_sessions():
                for index, (o, a, outcome) in enumerate(turns):
                    after = turns[index + 1][0] if index + 1 < len(turns) else None
                    full.append(turn(session, ts, index, o, {'action': a['action'], 'target_id': a['target_id']},
                                     outcome, after))
            for flag in (False, True):
                self.assertEqual(evaluate(load_observed(mind), free_labels=flag), evaluate(full, free_labels=flag))
            self.assertEqual(evaluate(load_observed(mind))['status'], 'SCORED')

    def test_missing_or_changing_identity_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            sessions = fleet_sessions()
            no_self = [(s, ts, [(dict(o, self=None), a, out) for o, a, out in turns]) for s, ts, turns in sessions]
            write_mind(mind, no_self)
            self.assertEqual(evaluate(load_observed(mind))['status'], 'NOT_COMPUTABLE')
            changed = [sessions[0], (sessions[1][0], 10, [(dict(o, self='p-new'), a, out)
                                                           for o, a, out in sessions[1][2]])]
            write_mind(mind, changed)
            self.assertEqual(evaluate(load_observed(mind))['reason'], 'scope_mismatch')

    def test_full_scope_metadata_is_used_as_written(self):
        fields = dict(zip(('profile', 'world_id', 'genesis_id', 'protocol_version', 'controller_id', 'self'),
                          ('hosted', 'w1', 'g1', 'p1', 'c1', SELF)))
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            write_mind(mind, fleet_sessions(), scope_fields=fields)
            rows = load_observed(mind)
            self.assertEqual(rows[0].scope, ('hosted', 'w1', 'g1', 'p1', 'c1', SELF))

    def test_identical_affordance_lists_are_held_once(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            write_mind(mind, fleet_sessions())
            rows = load_observed(mind)
            self.assertIs(rows[0].labelled[0]['affordances'], rows[1].labelled[0]['affordances'])
            self.assertIs(rows[0].labelled[0]['location']['entities'], rows[1].labelled[0]['location']['entities'])

    def test_bounds_and_newest_segments(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            write_mind(mind, fleet_sessions())
            with self.assertRaisesRegex(ValueError, 'input_bound'):
                load_observed(mind, max_rows=3)
            self.assertLess(len(load_observed(mind, newest_segments=0)), 15)


class CombineTests(unittest.TestCase):
    def test_fleet_totals_and_pooled_brier(self):
        o = obs()
        def member(refused):
            rows = [turn('old', 1, i, o, act('MOVE', 'x-1'), NO) for i in range(6)]
            rows += [turn('new', 10, i, o, act('MOVE', 'x-1'), NO if i < refused else OK) for i in range(4)]
            return evaluate(rows)
        a, b = member(4), member(1)
        fleet = combine_reports({'m01': a, 'm02': b, 'm03': {'status': 'NOT_COMPUTABLE', 'reason': 'input_bound'}})
        self.assertEqual(fleet['members_scored'], ['m01', 'm02'])
        self.assertEqual(fleet['members_not_computable'], {'m03': 'input_bound'})
        self.assertEqual(fleet['scored'], 8)
        self.assertAlmostEqual(fleet['brier'], (a['brier'] * 4 + b['brier'] * 4) / 8)
        self.assertAlmostEqual(fleet['baseline_brier'], (a['baseline_brier'] * 4 + b['baseline_brier'] * 4) / 8)
        c = fleet['confusion']
        self.assertEqual((c['tp'], c['fp'], c['fn'], c['tn']), (5, 3, 0, 0))
        self.assertEqual((c['precision'], c['recall'], c['preventable_share']), (5 / 8, 1.0, 1.0))
        self.assertEqual(fleet['by_verb']['MOVE']['tp'], 5)
        self.assertAlmostEqual(fleet['by_verb']['MOVE']['brier'], fleet['brier'])


class CliTests(unittest.TestCase):
    def test_cli_prints_aggregates_only_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            write_mind(mind, fleet_sessions())
            before = sorted((p.name, p.read_bytes()) for p in mind.iterdir())
            proc = subprocess.run([sys.executable, 'scripts/consequence-stage1-report.py', '--mind', directory],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report['scope_basis'], 'observed_world_and_self')
            self.assertEqual(report['turns_loaded'], 15)
            self.assertEqual(report['chosen_only']['status'], 'SCORED')
            self.assertTrue(report['with_free_labels']['free_labels']['enabled'])
            log = report['log']
            self.assertEqual((log['turns'], log['accepted'], log['refused'], log['world_failure'], log['unknown']),
                             (15, 7, 8, 0, 0))
            self.assertEqual(log['refusals_by_verb'], {'CRAFT': {'FORBIDDEN': 1}, 'MOVE': {'FORBIDDEN': 7}})
            self.assertEqual(log['chosen_advertised'], {'available': 7, 'unadvertised': 7, 'unavailable': 1})
            self.assertEqual(log['refused_by_advertised'], {'available': 7, 'unavailable': 1})
            self.assertEqual(log['free_labels_in_observations'], {'BUDGET_EXCEEDED': 15})
            self.assertEqual((report['window'], report['sessions']), ({'first_ts': 1, 'last_ts': 10}, 2))
            for marker in PRIVATE + ('aaaaaaaaaaaa', 'bbbbbbbbbbbb', directory):
                self.assertNotIn(marker, proc.stdout)
            self.assertEqual(sorted((p.name, p.read_bytes()) for p in mind.iterdir()), before)

    def test_cli_sensitivity_holdout(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory) / 'mind'
            mind.mkdir()
            write_mind(mind, fleet_sessions())
            proc = subprocess.run([sys.executable, 'scripts/consequence-stage1-report.py', '--mind', str(mind),
                                   '--sensitivity-holdout', '.5'], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report['sensitivity']['holdout_fraction'], .5)
            self.assertEqual(report['sensitivity']['chosen_only']['status'], 'SCORED')
            self.assertTrue(report['sensitivity']['with_free_labels']['free_labels']['enabled'])
            path = Path(directory) / 'm01.json'
            path.write_text(proc.stdout)
            fleet = json.loads(subprocess.run([sys.executable, 'scripts/consequence-stage1-report.py', '--combine',
                                               str(path)], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(fleet['sensitivity']['chosen_only']['members_scored'], ['m01'])

    def test_cli_errors_are_sanitized(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = str(Path(directory) / 'PRIVATE-MARKER')
            proc = subprocess.run([sys.executable, 'scripts/consequence-stage1-report.py', '--mind', missing],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stderr, '')
            self.assertNotIn('PRIVATE-MARKER', proc.stdout)

    def test_cli_combines_member_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory) / 'mind'
            mind.mkdir()
            write_mind(mind, fleet_sessions())
            one = subprocess.run([sys.executable, 'scripts/consequence-stage1-report.py', '--mind', str(mind)],
                                 capture_output=True, text=True, check=True).stdout
            path = Path(directory) / 'm01.json'
            path.write_text(one)
            proc = subprocess.run([sys.executable, 'scripts/consequence-stage1-report.py', '--combine', str(path)],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            fleet = json.loads(proc.stdout)
            self.assertEqual(fleet['chosen_only']['members_scored'], ['m01'])
            self.assertEqual(fleet['with_free_labels']['members_scored'], ['m01'])


if __name__ == '__main__':
    unittest.main()
