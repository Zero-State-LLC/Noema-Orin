"""The T-9 window can run a subset of its batch (D-175): one goal re-measure need not stop the fleet for 2 h."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_t9_window import FakeHost, t9  # noqa: E402


class SubsetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        quiet = mock.patch.object(t9, "_say")
        quiet.start()
        self.addCleanup(quiet.stop)

    def test_no_names_is_the_whole_approved_batch(self):
        self.assertEqual(t9.select_runs(None), t9.RUNS)
        self.assertEqual(t9.select_runs(""), t9.RUNS)

    def test_named_runs_keep_the_batch_order_and_an_unknown_name_starts_nothing(self):
        self.assertEqual([r.name for r in t9.select_runs("qwen3-4b,base-fa-on")], ["base-fa-on", "qwen3-4b"])
        with self.assertRaises(t9.WindowError):
            t9.select_runs("base-fa-on,gpt-oss")

    def test_the_limit_is_sized_to_the_runs_and_never_above_the_approved_window(self):
        self.assertEqual(t9.window_limit(t9.RUNS), t9.WINDOW_S)
        one = t9.select_runs("base-fa-on")
        limit = t9.window_limit(one)
        goal_s = t9.MAX_CASES * t9.GOAL_TIMEOUT_S
        self.assertGreater(limit, goal_s + t9.LIVE_TIMEOUT_S + t9.HEALTH_S)
        self.assertLess(limit, t9.WINDOW_S / 2)

    def test_a_subset_is_passed_to_the_unit_with_its_own_limit(self):
        one = t9.select_runs("base-fa-on")
        argv = t9.launch_command(self.run_dir, runs=one)
        self.assertIn(f"RuntimeMaxSec={t9.window_limit(one)}", argv)
        self.assertEqual(argv[-2:], ["--runs", "base-fa-on"])
        whole = t9.launch_command(self.run_dir)
        self.assertIn(f"RuntimeMaxSec={t9.WINDOW_S}", whole)
        self.assertNotIn("--runs", whole)

    def test_the_window_runs_only_the_subset_and_still_closes_with_the_usual_unit(self):
        host, seen = FakeHost(), []
        with mock.patch.object(t9, "run_one", lambda _d, run, **_k: seen.append(run.name)):
            t9.run_window(self.run_dir, sh=host, runs=t9.select_runs("base-fa-on"))
        self.assertEqual(seen, ["base-fa-on"])
        self.assertFalse(any(c.endswith("jetson_clocks") for c in host.calls), "no clocks raised for this subset")

    def test_the_cli_takes_runs_for_start_and_run(self):
        with mock.patch.object(t9, "start", return_value=0) as start:
            self.assertEqual(t9.main(["start", "--runs", "base-fa-on"]), 0)
        self.assertEqual(start.call_args.kwargs["runs"], t9.select_runs("base-fa-on"))
        with mock.patch.object(t9, "run_window") as run:
            self.assertEqual(t9.main(["run", str(self.run_dir), "--runs", "base-fa-on"]), 0)
        self.assertEqual(run.call_args.kwargs["runs"], t9.select_runs("base-fa-on"))
        with mock.patch.object(t9, "run_window") as run:
            t9.main(["run", str(self.run_dir), "--runs", "nope"])
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
