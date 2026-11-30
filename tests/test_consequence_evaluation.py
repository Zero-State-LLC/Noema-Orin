import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from noema_orin.consequence_eval import EvaluationTurn, evaluate, load_local

SCOPE = ('hosted', 'world', 'genesis', 'protocol', 'controller', 'player')


def turn(session, ts, index=0, ok=True, verb='WAIT', scope=SCOPE, after=True):
    obs = {'resources': {'energy': 8}, 'location': {'room_id': 'private-room'}}
    nxt = {'resources': {'energy': 7}, 'location': {'room_id': 'private-room'}} if after else None
    return EvaluationTurn(session, index, ts, scope, 1,
                          (obs, {'action': verb, 'arguments': {'secret': 'PRIVATE'}}, nxt,
                           {'ok': ok} if ok is not None else None))


class EvaluationTests(unittest.TestCase):
    def test_actual_model_and_baseline(self):
        report = evaluate([turn('old', 1, i) for i in range(6)] + [turn('new', 10)])
        self.assertEqual(report['status'], 'SCORED')
        self.assertEqual(report['train_turns'], 6)
        self.assertEqual(report['evaluation_turns'], 1)
        self.assertEqual(report['by_verb']['WAIT']['predicted'], 1)
        self.assertAlmostEqual(report['brier'], .125 ** 2)
        self.assertEqual(report['baseline_brier'], 0)
        self.assertEqual(report['budget_mae']['energy'], 0)
        self.assertNotIn('PRIVATE', json.dumps(report))
        self.assertNotIn('private-room', json.dumps(report))

    def test_screen_uses_distinct_scored_sessions_not_all_holdout_sessions(self):
        train = [turn(f'train-{s}', s, i) for s in range(15) for i in range(2)]
        holdout = [turn(f'test-{s}', 100+s, i) for s in range(5) for i in range(6)]
        ready = evaluate(train + holdout)['by_verb']['WAIT']
        self.assertEqual((ready['scored'], ready['scored_sessions'], ready['screening_status']),
                         (30, 5, 'MEETS_EVIDENCE_FLOOR'))
        self.assertGreater(ready['brier'], ready['baseline_brier'])
        # Same number of scored turns, but the fifth session has no known outcome.
        sparse = holdout[:-6] + [turn('test-0', 100, i) for i in range(6, 12)]
        sparse += [turn('test-4', 104, ok=None)]
        not_ready = evaluate(train + sparse)['by_verb']['WAIT']
        self.assertEqual((not_ready['scored'], not_ready['scored_sessions'], not_ready['screening_status']),
                         (30, 4, 'INSUFFICIENT_EVIDENCE'))

    def test_no_future_or_session_overlap(self):
        self.assertEqual(evaluate([turn('one', 1), turn('one', 10, 1)])['status'], 'NOT_COMPUTABLE')
        self.assertEqual(evaluate([turn('a', 1), turn('b', 2), turn('a', 3, 1)])['status'], 'NOT_COMPUTABLE')

    def test_conflicting_duplicate_is_quarantined(self):
        rows = [turn('old', 1, i) for i in range(6)]
        rows += [turn('old', 1, 0, False), turn('new', 10)]
        report = evaluate(rows)
        self.assertEqual(report['quarantined_turns'], 1)
        self.assertEqual(report['train_turns'], 5)

    def test_missing_outcome_abstains_and_unknown_verb_is_redacted(self):
        report = evaluate([turn('old', 1, i, ok=None) for i in range(6)] +
                          [turn('new', 10, verb='PRIVATE_TEXT')])
        self.assertEqual(report['predicted'], 0)
        self.assertEqual(report['brier'], 'NOT_COMPUTABLE')
        self.assertNotIn('PRIVATE_TEXT', json.dumps(report))

    def test_scope_and_version_fail_closed(self):
        for changed in (None, ('other',), SCOPE[:-1] + ('other-player',)):
            report = evaluate([turn('old', 1), turn('new', 10, scope=changed)])
            self.assertEqual(report['status'], 'NOT_COMPUTABLE')
        bad = turn('new', 10)
        bad.version = 2
        self.assertEqual(evaluate([turn('old', 1), bad])['status'], 'NOT_COMPUTABLE')

    def test_duplicate_not_training_weight(self):
        old = turn('old', 1)
        report = evaluate([old] * 20 + [turn('new', 10)])
        self.assertEqual(report['train_turns'], 1)
        self.assertEqual(report['predicted'], 0)

    def test_no_mutation_and_key_bound(self):
        rows = [turn('old', 1, i) for i in range(8)] + [turn('new', 10)]
        before = repr(rows)
        report = evaluate(rows, max_keys=3)
        self.assertLessEqual(report['model_keys'], 3)
        self.assertEqual(before, repr(rows))


    def test_holdout_not_retrained_and_exact_calibration(self):
        rows = [turn('old', 1, i) for i in range(6)]
        rows += [turn('new', 10, i, ok=False) for i in range(6)]
        report = evaluate(rows)
        self.assertEqual(report['predicted'], 6)
        self.assertAlmostEqual(report['brier'], .875 ** 2)
        self.assertEqual(report['baseline_brier'], 1)
        self.assertEqual(report['calibration'], [{'bin': 1, 'count': 6, 'predicted': .125, 'observed': 1}])
        self.assertEqual(report['support_histogram'], {'6': 6})

    def test_per_verb_brier_is_matched_and_coverage_uses_known_labels(self):
        rows = [turn('old', 1, i, verb='WAIT') for i in range(6)]
        rows += [turn('old', 1, i, ok=False, verb='MOVE') for i in range(6, 12)]
        rows += [turn('new', 10), turn('new', 10, 1, verb='MOVE'),
                 turn('new', 10, 2, ok=None), turn('new', 10, 3, verb='HARVEST'),
                 turn('new', 10, 4, ok=None, verb='INSPECT')]
        report = evaluate(rows)
        self.assertEqual(report['brier'], .390625)
        self.assertEqual(report['baseline_brier'], .25)
        self.assertEqual(report['prediction_coverage'], .6)
        self.assertEqual(report['known_outcomes'], 3)
        self.assertEqual(report['known_label_coverage'], 2 / 3)
        wait, move, harvest, inspect = (report['by_verb'][verb] for verb in
                                       ('WAIT', 'MOVE', 'HARVEST', 'INSPECT'))
        self.assertEqual((wait['known_outcomes'], wait['scored'], wait['coverage'],
                          wait['known_label_coverage']), (1, 1, 1, 1))
        self.assertEqual((wait['brier'], wait['baseline_brier']), (.015625, .25))
        self.assertEqual((move['brier'], move['baseline_brier']), (.765625, .25))
        self.assertEqual((harvest['known_outcomes'], harvest['scored'],
                          harvest['known_label_coverage']), (1, 0, 0))
        for bucket in (harvest, inspect):
            self.assertEqual(bucket['brier'], 'NOT_COMPUTABLE')
            self.assertEqual(bucket['baseline_brier'], 'NOT_COMPUTABLE')
        self.assertEqual((inspect['known_outcomes'], inspect['known_label_coverage']),
                         (0, 'NOT_COMPUTABLE'))

    def test_outage_and_missing_followup_not_scored_as_action(self):
        rows = [turn('old', 1, i, after=False) for i in range(6)]
        missing = turn('new', 10, ok=None)
        outage = turn('new', 11, 1, ok=False)
        outage.labelled[3]['code'] = 'STALE_HEAD'
        report = evaluate(rows + [missing, outage])
        self.assertEqual(report['unknown_outcomes'], 2)
        self.assertEqual(report['known_outcomes'], 0)
        self.assertEqual(report['known_label_coverage'], 'NOT_COMPUTABLE')
        self.assertEqual(report['brier'], 'NOT_COMPUTABLE')
        self.assertEqual(report['room_brier'], 'NOT_COMPUTABLE')
        self.assertEqual(report['budget_mae'], {})

    def test_conflicting_timestamp_cannot_shift_holdout(self):
        rows = [turn('a', 1), turn('b', 10), turn('a', 20)]
        self.assertEqual(evaluate(rows)['reason'], 'ambiguous_session_times')

    def test_loader_gzip_duplicate_outcomes_and_legacy_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            first = turn('old', 1)
            metadata = dict(zip(('profile', 'world_id', 'genesis_id', 'protocol_version', 'controller_id', 'self'), SCOPE))
            obs = dict(first.labelled[0], **metadata)
            row = {'v': 1, 'session': 'old', 'turn': 0, 'ts': 1, 'obs': obs, 'action': first.labelled[1]}
            receipt = {'v': 1, 'session': 'old', 'turn': 0, 'kind': 'outcome', 'ok': True}
            with gzip.open(mind / 'transitions-000001.jsonl.gz', 'wt') as stream:
                stream.write(json.dumps(row) + '\n' + json.dumps(receipt) + '\n')
            (mind / 'transitions.jsonl').write_text(json.dumps(dict(receipt, ok=False)) + '\n')
            rows = load_local(mind)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].scope, SCOPE)
            self.assertIsNone(rows[0].labelled[3])
            row['obs'] = first.labelled[0]
            (mind / 'transitions.jsonl').write_text(json.dumps(dict(row, session='new', ts=10)) + '\n')
            self.assertEqual(evaluate(load_local(mind))['status'], 'NOT_COMPUTABLE')

    def test_loader_rejects_unknown_schema_and_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'transitions.jsonl'
            path.write_text('{"v":2}\n')
            with self.assertRaisesRegex(ValueError, 'incompatible_version'):
                load_local(Path(directory))
            path.write_text('{"v":1}\n')
            with patch('noema_orin.consequence_eval.MAX_INPUT_BYTES', 3):
                with self.assertRaisesRegex(ValueError, 'input_bound'):
                    load_local(Path(directory))

    def test_cli_errors_are_sanitized_and_no_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'PRIVATE-MARKER'
            proc = subprocess.run([sys.executable, 'scripts/evaluate-consequence.py', '--mind', str(path)],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stderr, '')
            self.assertNotIn('PRIVATE-MARKER', proc.stdout)
            self.assertEqual(json.loads(proc.stdout)['status'], 'NOT_COMPUTABLE')
            self.assertEqual(list(Path(directory).iterdir()), [])


    def test_cli_success_on_synthetic_existing_format(self):
        with tempfile.TemporaryDirectory() as directory:
            rows = []
            metadata = dict(zip(('profile', 'world_id', 'genesis_id', 'protocol_version', 'controller_id', 'self'), SCOPE))
            for session, timestamp, count in (('old', 1, 6), ('new', 10, 1)):
                for index in range(count):
                    sample = turn(session, timestamp, index)
                    rows.append(dict(v=1, session=session, ts=timestamp, turn=index,
                                     obs=dict(sample.labelled[0], **metadata), action=sample.labelled[1]))
                    rows.append(dict(v=1, session=session, turn=index, kind='outcome', ok=True))
            path = Path(directory) / 'transitions.jsonl'
            path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
            original = path.read_bytes()
            proc = subprocess.run([sys.executable, 'scripts/evaluate-consequence.py', '--mind', directory],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report['train_turns'], 6)
            self.assertEqual(report['evaluation_turns'], 1)
            self.assertEqual(report['brier'], .125 ** 2)
            self.assertEqual(report['by_verb']['WAIT']['coverage'], 1)
            self.assertEqual(report['by_verb']['WAIT']['brier'], .125 ** 2)
            self.assertEqual(report['by_verb']['WAIT']['baseline_brier'], 0)
            self.assertEqual(report['known_label_coverage'], 1)
            for secret in ('private-room', 'PRIVATE', 'genesis', 'player', 'controller'):
                self.assertNotIn(secret, proc.stdout)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(len(list(Path(directory).iterdir())), 1)

    def test_malformed_and_nonfinite_inputs_fail_closed(self):
        for bad in (float('nan'), float('inf'), True, '8'):
            sample = turn('new', 10)
            sample.labelled[0]['resources']['energy'] = bad
            self.assertEqual(evaluate([turn('old', 1), sample])['status'], 'NOT_COMPUTABLE')
        sample = turn('new', 10)
        sample.version = True
        self.assertEqual(evaluate([turn('old', 1), sample])['status'], 'NOT_COMPUTABLE')


    def test_observation_cannot_override_scope(self):
        for field in ('world', 'world_id', 'genesis_id', 'profile', 'protocol_version', 'controller_id', 'self'):
            for index in (0, 2):
                sample = turn('new', 10)
                sample.labelled[index][field] = 'different'
                self.assertEqual(evaluate([turn('old', 1), sample])['status'], 'NOT_COMPUTABLE')


if __name__ == '__main__':
    unittest.main()
