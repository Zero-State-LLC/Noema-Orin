"""Read-only retained-log report contract, using synthetic fixtures only."""
import gzip
import importlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    report = importlib.import_module("noema_orin.postdeploy")
except ModuleNotFoundError as exc:
    if exc.name != "noema_orin.postdeploy":
        raise
    report = None


class PostdeployReportTests(unittest.TestCase):
    def setUp(self):
        for name in ("summarize_member", "summarize_fleet", "main"):
            self.assertTrue(callable(getattr(report, name, None)), name + " must be implemented")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.mind = self.root / "m01" / "mind"
        self.mind.mkdir(parents=True)

    def turn(self, n, ts=100, session="s", **extra):
        return {"v": 1, "label": "TELEMETRY", "session": session, "turn": n,
                "ts": ts, "obs": {"private": "OBS_SENTINEL"},
                "action": {"action": "WAIT", "arguments": {"x": "ARGS_SENTINEL"}}, **extra}

    def outcome(self, n, ok=True, session="s", **extra):
        return {"v": 1, "kind": "outcome", "label": "TELEMETRY", "session": session,
                "turn": n, "ok": ok, **extra}

    def write_rows(self, rows, name="transitions.jsonl", mind=None):
        path = (mind or self.mind) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "".join(json.dumps(row) + "\n" for row in rows)
        if name.endswith(".gz"):
            with gzip.open(path, "wt") as stream:
                stream.write(text)
        else:
            path.write_text(text)
        return path

    def counts(self, value, turns, labelled, accepted, refused, unknown):
        self.assertEqual({k: value[k] for k in ("turns", "labelled", "accepted", "refused", "unknown")},
                         dict(turns=turns, labelled=labelled, accepted=accepted, refused=refused, unknown=unknown))

    def test_rotated_tail_join_session_dedup_and_window(self):
        duplicate = self.turn(0, 100)
        self.write_rows([self.turn(9, 99), duplicate, self.turn(1, 101)], "transitions-000001.jsonl.gz")
        self.write_rows([self.outcome(0), self.turn(0, 102, "other"), self.outcome(0, False, "other", code="BUSY")], "transitions-000002.jsonl.gz")
        self.write_rows([duplicate, self.outcome(0), self.outcome(1, False, code="STALE_HEAD"), self.turn(2, 103), self.outcome(2)])
        out = report.summarize_member(self.mind, 100, 103)
        self.assertEqual(out["status"], "OK")
        self.counts(out, 3, 3, 1, 2, 0)
        self.assertEqual(out["refusals"], {"BUSY": 1, "STALE_HEAD": 1})
        self.assertEqual((out["first_ts"], out["last_ts"]), (100, 102))

    def test_missing_invalid_contradictory_and_conflicting_rows_unknown(self):
        rows = [self.turn(n, 100 + n) for n in range(6)]
        rows += [self.outcome(1, "true"), self.outcome(2), self.outcome(2, False, code="BUSY"),
                 self.turn(3, 103, obs={"different": True}), self.outcome(3),
                 self.outcome(4, True, code="BUSY"), self.outcome(5, False, code="BUSY")]
        self.write_rows(rows)
        out = report.summarize_member(self.mind, 0)
        self.counts(out, 6, 1, 0, 1, 5)
        self.assertEqual(out["refusals"], {"BUSY": 1})

    def test_refusal_codes_and_private_values_never_leak(self):
        codes = ["BUSY", "busy", "bad message PRIVATE_SENTINEL", "A" * 65, "", None]
        rows = []
        for n, code in enumerate(codes):
            rows += [self.turn(n), self.outcome(n, False, code=code,
                     error="ERROR_SENTINEL", consequence="CONSEQUENCE_SENTINEL")]
        self.write_rows(rows)
        out = report.summarize_member(self.mind, 0)
        self.counts(out, 6, 6, 0, 6, 0)
        self.assertEqual(out["refusals"], {"BUSY": 1, "OTHER": 5})
        self.assert_no_leaks(json.dumps(out))

    def assert_no_leaks(self, text):
        for marker in ("OBS_SENTINEL", "ARGS_SENTINEL", "PRIVATE_SENTINEL", "ERROR_SENTINEL", "CONSEQUENCE_SENTINEL"):
            self.assertNotIn(marker, text)

    def test_missing_logs_and_empty_window_are_not_accepted(self):
        missing = report.summarize_member(self.mind, 0)
        self.assertEqual(missing["status"], "NO_LOGS")
        self.counts(missing, 0, 0, 0, 0, 0)
        self.assertIsNone(missing["first_ts"])
        self.assertIsNone(missing["last_ts"])
        self.write_rows([self.turn(0), self.outcome(0)])
        out = report.summarize_member(self.mind, 200)
        self.counts(out, 0, 0, 0, 0, 0)

    def test_corrupt_gzip_reports_read_error_without_trusting_acceptance(self):
        self.write_rows([self.turn(0), self.outcome(0)])
        (self.mind / "transitions-000001.jsonl.gz").write_bytes(b"corruptgzip")
        out = report.summarize_member(self.mind, 0)
        self.assertEqual(out["status"], "READ_ERROR")
        self.assertEqual(out["accepted"], 0)
        self.assert_no_leaks(json.dumps(out))

    def test_window_validation_member_and_fleet(self):
        for since, until in [(True, None), (False, 10), (math.nan, None), (math.inf, None),
                             (-math.inf, None), (0, True), (0, math.nan), (0, math.inf), (2, 2), (3, 2)]:
            with self.subTest(since=since, until=until):
                with self.assertRaises(ValueError):
                    report.summarize_member(self.mind, since, until)
                with self.assertRaises(ValueError):
                    report.summarize_fleet(self.root, since, until)

    def test_fleet_defaults_totals_labels_and_read_only(self):
        path = self.write_rows([self.turn(0), self.outcome(0)])
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        out = report.summarize_fleet(self.root, 0)
        self.assertEqual(out["claim_label"], "TELEMETRY")
        self.assertEqual(out["evidence_scope"], "RETAINED_CONTROLLER_LOGS")
        self.assertIsInstance(out["members"], list)
        self.assertEqual(len(out["members"]), 7)
        self.counts(out["totals"], 1, 1, 1, 0, 0)
        self.assertEqual(sum(m["status"] == "NO_LOGS" for m in out["members"]), 6)
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.assertTrue(path.exists())

    def cli(self, *args):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        return subprocess.run([sys.executable, "-m", "noema_orin.postdeploy", *args],
                              text=True, capture_output=True, env=env, timeout=10)

    def test_cli_json_selected_member_no_leaks_and_read_error_exit(self):
        self.write_rows([self.turn(0), self.outcome(0, False, code="BUSY", error="ERROR_SENTINEL")])
        args = ("--root", str(self.root), "--since", "0", "--until", "200", "--member", "m01")
        result = self.cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual(len(out["members"]), 1)
        self.assertEqual(out["claim_label"], "TELEMETRY")
        self.counts(out["totals"], 1, 1, 0, 1, 0)
        self.assert_no_leaks(result.stdout + result.stderr)
        (self.mind / "transitions-000001.jsonl.gz").write_bytes(b"corruptgzip")
        result = self.cli(*args)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["members"][0]["status"], "READ_ERROR")
        self.assert_no_leaks(result.stdout + result.stderr)

    def test_older_segments_are_not_limited_to_recent_tail(self):
        for n in range(1, 7):
            self.write_rows([self.turn(n, 100 + n), self.outcome(n)],
                            f"transitions-{n:06d}.jsonl.gz")
        self.counts(report.summarize_member(self.mind, 0), 6, 6, 6, 0, 0)

    def test_window_conflict_is_unknown_even_if_duplicate_is_outside_window(self):
        self.write_rows([self.turn(0, 99), self.turn(0, 101), self.outcome(0)])
        self.counts(report.summarize_member(self.mind, 100, 102), 1, 0, 0, 0, 1)

    def test_cli_rejects_nonfinite_or_reversed_windows(self):
        for bounds in [("nan", None), ("inf", None), ("0", "inf"), ("2", "1")]:
            args = ["--root", str(self.root), "--since", bounds[0]]
            if bounds[1] is not None:
                args += ["--until", bounds[1]]
            with self.subTest(bounds=bounds):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")

    def test_cli_rejects_missing_arguments_and_unapproved_member(self):
        for args in [(), ("--root", str(self.root)),
                     ("--root", str(self.root), "--since", "0", "--member", "arbitrary")]:
            with self.subTest(args=args):
                self.assertNotEqual(self.cli(*args).returncode, 0)


if __name__ == "__main__":
    unittest.main()
