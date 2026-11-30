"""Acceptance for the actual-module, credential-free agency evaluator."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "evaluate-agency.py"


def evaluator():
    spec = importlib.util.spec_from_file_location("agency_evaluator", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AgencyEvaluationTests(unittest.TestCase):
    def test_six_roles_actual_modules_and_deterministic_output(self):
        module = evaluator()
        with patch.object(module, "evaluate_strategy", wraps=module.evaluate_strategy) as strategy:
            first = module.evaluate()
        second = module.evaluate()
        self.assertEqual(first, second)
        self.assertEqual(strategy.call_count, 6)
        self.assertEqual(first["evidence_scope"], "LOCAL_SYNTHETIC_ACTUAL_MODULES")
        self.assertEqual(first["live_effectiveness"], "NOT_COMPUTABLE")
        self.assertEqual(first["totals"], {"cases": 48, "passed": 48, "failed": 0})
        self.assertEqual(len(first["roles"]), 6)
        self.assertTrue(all(len(row["scenarios"]) == 8 for row in first["roles"]))

    def test_missing_and_restart_are_not_accepted_or_completed(self):
        report = evaluator().evaluate()
        for role in report["roles"]:
            for row in role["scenarios"]:
                if row["scenario"] in ("missing", "restart", "mismatch"):
                    self.assertEqual(row["observed"]["accepted"], 0)
                    self.assertEqual(row["observed"]["completed"], 0)
                if row["scenario"] == "duplicate":
                    self.assertEqual(row["observed"]["accepted"], 1)
                    self.assertEqual(row["observed"]["duplicate"], 1)

    def test_speaker_accepted_receipt_does_not_invent_goal_evidence(self):
        report = evaluator().evaluate()
        speaker = next(row for row in report["roles"] if row["role"] == "speaker")
        accepted = next(row for row in speaker["scenarios"] if row["scenario"] == "accepted")
        self.assertEqual(accepted["observed"]["accepted"], 1)
        self.assertEqual(accepted["observed"]["completed"], 0)
        self.assertEqual(accepted["observed"]["goal_evidence"], "NOT_COMPUTABLE")

    def test_regression_is_visible_not_hardcoded_pass(self):
        module = evaluator()
        with patch.object(module.AgendaManager, "mark_progress", return_value=None):
            report = module.evaluate()
        self.assertGreater(report["totals"]["failed"], 0)

    def test_cli_json_privacy_and_measurement(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--measure"],
                                text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        data = json.loads(result.stdout)
        self.assertGreater(data["measurement"]["elapsed_ms"], 0)
        self.assertGreater(data["measurement"]["python_peak_bytes"], 0)
        for private in ("PRIVATE_EVALUATION_SENTINEL", "fixture.player", "fixture.world", "fixture.target", "evidence_id", "pending"):
            self.assertNotIn(private, result.stdout)
        self.assertEqual(data["measurement"]["scope"], "LOCAL_EVALUATOR_PROCESS")

    def test_cli_failure_exit_tracks_actual_assertions(self):
        module = evaluator()
        with patch.object(module, "evaluate", return_value={"totals": {"failed": 1}}):
            with patch("builtins.print"):
                self.assertEqual(module.main([]), 1)


if __name__ == "__main__":
    unittest.main()
