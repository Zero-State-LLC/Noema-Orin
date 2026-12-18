import importlib.util
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/evaluate-route-replanning.py"


def evaluator():
    spec = importlib.util.spec_from_file_location("route_replanning_evaluator", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RouteReplanningEvaluationTests(unittest.TestCase):
    def test_report_is_seeded_and_covers_every_scenario_and_policy(self):
        module = evaluator()
        first, second = module.evaluate(), module.evaluate()
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "PASS", first["checks"])
        self.assertEqual(len(first["per_seed"]), 5 * 5 * 2)
        self.assertEqual(first["seed_count"], 5)
        self.assertEqual(first["scenario_count"], 5)
        self.assertTrue(all(row["deterministic_cost_units"] >= row["decision_calls"]
                            for row in first["per_seed"]))

    def test_denials_are_counted_and_not_misreported_as_progress(self):
        rows = [row for row in evaluator().evaluate()["per_seed"]
                if row["scenario"] == "denied_then_recovered" and row["policy"] == "existing_route"]
        self.assertTrue(all(row["rejected_actions"] >= 2 for row in rows))
        self.assertTrue(all(row["repeated_rejections_without_observation_change"] >= 1 for row in rows))
        self.assertTrue(all(row["success"] and row["recovered"] for row in rows))

    def test_unsolvable_goal_remains_uncompleted_for_both_policies(self):
        rows = [row for row in evaluator().evaluate()["per_seed"] if row["scenario"] == "unsolvable"]
        self.assertEqual(len(rows), 10)
        self.assertTrue(all(not row["success"] and row["progress"] == 0 for row in rows))

    def test_current_route_beats_fixed_destination_on_replanning_cases(self):
        rows = {(row["seed"], row["scenario"], row["policy"]): row
                for row in evaluator().evaluate()["per_seed"]}
        for seed in evaluator().SEEDS:
            self.assertEqual(rows[(seed, "multi_step", "existing_route")]["progress"], 2)
            self.assertEqual(rows[(seed, "multi_step", "fixed_destination")]["progress"], 1)
            self.assertEqual(rows[(seed, "changed_precondition", "existing_route")]["progress"], 1)
            self.assertEqual(rows[(seed, "changed_precondition", "fixed_destination")]["progress"], 0)
            self.assertEqual(rows[(seed, "collaborator_unavailable", "existing_route")]["progress"], 1)
            self.assertEqual(rows[(seed, "collaborator_unavailable", "fixed_destination")]["progress"], 0)

    def test_main_prints_json_and_returns_success(self):
        import contextlib
        import io
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = evaluator().main([])
        self.assertEqual(result, 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(len(report["per_seed"]), 50)

    def test_claimed_target_is_avoided_and_missing_claim_filter_fails(self):
        module = evaluator()
        report = module.evaluate()
        self.assertEqual(report["status"], "PASS", report["checks"])
        claimed_rows = [
            row for row in report["per_seed"]
            if row["scenario"] == "collaborator_unavailable"
            and row["policy"] == "existing_route"
        ]
        self.assertTrue(all(row["claimed_route_avoids_target"] for row in claimed_rows))

        actual_route = module.route

        def route_without_claims(observation, world_map, *args, **kwargs):
            with patch.object(world_map, "active_claims", return_value={}):
                return actual_route(observation, world_map, *args, **kwargs)

        with patch.object(module, "route", side_effect=route_without_claims):
            regressed = module.evaluate()
        self.assertEqual(regressed["status"], "FAIL")
        self.assertFalse(regressed["checks"]["existing_route_avoids_claimed_peer_work"])

    def test_real_route_regression_fails_the_evaluation(self):
        module = evaluator()
        with patch.object(module, "route", return_value=None):
            report = module.evaluate()
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["checks"]["existing_route_completes_multistep"])

    def test_report_discloses_limits_and_uses_no_network(self):
        module = evaluator()
        with tempfile.TemporaryDirectory() as directory:
            sentinel = Path(directory) / "untouched"
            sentinel.write_text("PRIVATE_FIXTURE_SENTINEL")
            with patch.object(tempfile, "tempdir", directory), patch.object(
                socket.socket, "connect", side_effect=AssertionError("network prohibited")
            ):
                report = module.evaluate()
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(list(Path(directory).iterdir()), [sentinel])
            self.assertEqual(sentinel.read_text(), "PRIVATE_FIXTURE_SENTINEL")
        encoded = json.dumps(report, sort_keys=True, allow_nan=False)
        for private in ("PRIVATE_FIXTURE_SENTINEL", "fixture-resident", "fixture-peer",
                        "fixture-world", "fixture-genesis", "room-isolated"):
            self.assertNotIn(private, encoded)
        self.assertEqual(report["live_world_effectiveness"], "NOT_COMPUTABLE")
        self.assertEqual(report["model_inference"], "NOT_RUN")
        self.assertEqual(report["hardware_performance"], "NOT_MEASURED")


if __name__ == "__main__":
    unittest.main()
