"""Forced-output polarity controls for the scorecard rubric (#344 N2).

Correct and incorrect forced outputs must land on opposite sides of the
rubric, and a correct answer without a `COMPLETED` receipt is not useful.
This checks rubric polarity only, not model cognition.
"""
import unittest

from scorecard_rubric import output_matches, useful
from scorecard_tasks import TASKS


class RubricPolarity(unittest.TestCase):
    def test_forced_correct_outputs_match_and_count_as_useful(self):
        for name, _, expected in TASKS:
            with self.subTest(name):
                self.assertTrue(output_matches(expected, expected))
                self.assertTrue(output_matches(f'  {expected.upper()}\n', expected))
                self.assertTrue(useful(expected, expected, 'COMPLETED'))

    def test_forced_incorrect_outputs_never_match(self):
        wrong = {'extract': 'red', 'compare': '2', 'constraint': 'red'}
        for name, _, expected in TASKS:
            with self.subTest(name):
                for content in (wrong[name], f'{expected} door', f'{expected}.', '', None, 5, [expected]):
                    self.assertFalse(output_matches(content, expected), content)
                    self.assertFalse(useful(content, expected, 'COMPLETED'), content)

    def test_correct_answer_without_completed_receipt_is_not_useful(self):
        for receipt in ('RUNNING', 'RESERVED', 'NEVER_STARTED', 'CANCELLED_EXECUTION_ENDED', 'FAILED', 'UNKNOWN',
                        None):
            with self.subTest(receipt=receipt):
                self.assertFalse(useful('green', 'green', receipt))


if __name__ == '__main__':
    unittest.main()
