"""D-193: the read-only session-start expiry check. It must never print a token."""
import base64
import contextlib
import importlib.util
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("token_expiry", ROOT / "scripts" / "token_expiry.py")
te = importlib.util.module_from_spec(spec)
spec.loader.exec_module(te)

NOW = 1_800_000_000  # 2027-01-15T08:00:00Z
DAY = 86400
SECRET = "SIGNATURE-MUST-NOT-PRINT"


def jwt(claims):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{enc({'alg': 'none'})}.{enc(claims)}.{SECRET}"


def write_env(directory: Path, name: str, exp: float | None, subject: str = "player.A") -> None:
    claims = {"sub": subject} if exp is None else {"sub": subject, "exp": exp}
    (directory / name).write_text(f"NOEMA_SERVER=https://noema.guru\nNOEMA_TOKEN={jwt(claims)}\n")


def orin_reply(rows, code=0, checked=None):
    body = {"token_watch": rows, "exit": code}
    if checked:
        body = {"checked_utc": checked, **body}

    def run(argv, **kwargs):
        run.argv, run.kwargs = argv, kwargs
        return subprocess.CompletedProcess(argv, code, stdout=json.dumps(body) + "\n", stderr="")
    return run


def orin_down(argv, **kwargs):
    return subprocess.CompletedProcess(argv, 255, stdout="", stderr="ssh: Could not resolve hostname orin")


def run_main(args, run=orin_down):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = te.main(args, run=run)
    return code, out.getvalue()


class MacSourceTests(unittest.TestCase):
    def test_days_left_and_expiry_per_file_without_the_token(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            write_env(p, "m01.env", NOW + 20 * DAY, "player.Aphelia-Founder")
            write_env(p, "m02.env", NOW + 3 * DAY, "player.Tallow-Quartermaster")
            (p / "memory-sync.env").write_text("MEMORY_SYNC_TOKEN=abc\n")
            code, out = run_main(["--dir", d, "--source", "mac", "--now", str(NOW)])
            jcode, jout = run_main(["--dir", d, "--source", "mac", "--now", str(NOW), "--json"])
        self.assertEqual((code, jcode), (1, 1))
        self.assertIn("m01.env", out)
        self.assertIn("2027-02-04 08:00 UTC", out)
        self.assertIn("RE-MINT DUE", out)
        self.assertIn("owner's yes", out)
        summary = json.loads(jout)
        self.assertEqual(summary["status"], "WARN")
        self.assertEqual(summary["days_left"], 3.0)
        self.assertEqual(summary["earliest_expires_utc"], "2027-01-18T08:00:00Z")
        self.assertEqual(summary["window_opens_utc"], "2027-01-11T08:00:00Z")
        self.assertEqual([r["file"] for r in summary["readings"]], ["m01.env", "m02.env"])
        for text in (out, jout):
            self.assertNotIn(SECRET, text)
            self.assertNotIn("NOEMA_TOKEN=", text)

    def test_all_fresh_is_ok_and_names_the_window(self):
        with tempfile.TemporaryDirectory() as d:
            write_env(Path(d), "m01.env", NOW + 29 * DAY)
            code, out = run_main(["--dir", d, "--source", "mac", "--now", str(NOW)])
        self.assertEqual(code, 0)
        self.assertIn("OK", out)
        self.assertIn("2027-02-06 08:00 UTC", out)  # 29 - 7 days from NOW

    def test_expired_and_unreadable_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            write_env(Path(d), "m01.env", NOW - 10)
            code, out = run_main(["--dir", d, "--source", "mac", "--now", str(NOW)])
        self.assertEqual(code, 2)
        self.assertIn("EXPIRED", out)
        with tempfile.TemporaryDirectory() as d:
            write_env(Path(d), "m01.env", None)
            code, out = run_main(["--dir", d, "--source", "mac", "--now", str(NOW)])
        self.assertEqual(code, 2)
        self.assertIn("UNREADABLE", out)
        self.assertNotIn(SECRET, out)


class OrinSourceTests(unittest.TestCase):
    def test_runs_the_installed_watchdog_read_only_over_batch_ssh(self):
        run = orin_reply([{"file": "m01.env", "subject": "player.A", "days_left": 29.9, "status": "OK"}])
        with tempfile.TemporaryDirectory() as d:
            code, out = run_main(["--dir", d, "--source", "orin", "--now", str(NOW), "--json"], run=run)
        argv = run.argv
        self.assertEqual(argv[:2], ["ssh", "-4"])
        self.assertIn("BatchMode=yes", argv)
        self.assertEqual(argv[-2], "orin")
        self.assertIn("-m noema_orin.token_watch", argv[-1])
        self.assertIs(run.kwargs.get("stdin"), subprocess.DEVNULL)
        self.assertTrue(run.kwargs.get("timeout"))
        summary = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(summary["sources"]["orin"], "ok")
        self.assertEqual(summary["readings"][0]["source"], "orin")
        self.assertEqual(summary["days_left"], 29.9)

    def test_watchdog_exit_1_is_a_reading_not_a_failure(self):
        run = orin_reply([{"file": "m01.env", "subject": "player.A", "days_left": 5.0, "status": "WARN"}], code=1)
        with tempfile.TemporaryDirectory() as d:
            code, out = run_main(["--dir", d, "--source", "orin", "--now", str(NOW)], run=run)
        self.assertEqual(code, 1)
        self.assertIn("RE-MINT DUE", out)

    def test_unreachable_orin_is_reported_and_does_not_hide_the_mac(self):
        with tempfile.TemporaryDirectory() as d:
            write_env(Path(d), "m01.env", NOW + 20 * DAY)
            code, out = run_main(["--dir", d, "--source", "mac", "--source", "orin", "--now", str(NOW), "--json"])
        summary = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(summary["sources"]["orin"], "ssh exit 255")
        self.assertEqual(summary["sources"]["mac"], "ok")
        self.assertNotIn("Could not resolve", out)  # stderr is never echoed

    def test_timeout_is_a_source_state(self):
        def hang(argv, **kwargs):
            raise subprocess.TimeoutExpired(argv, kwargs.get("timeout"))
        with tempfile.TemporaryDirectory() as d:
            code, out = run_main(["--dir", d, "--source", "orin", "--now", str(NOW), "--json"], run=hang)
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)["sources"]["orin"], "timeout")


class RecordTests(unittest.TestCase):
    def record(self, d, expires):
        path = Path(d) / "token-expiry.json"
        path.write_text(json.dumps({"expires_utc": expires, "decision": "D-191", "files": 8}))
        return path

    def test_record_alone_works_anywhere(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.record(d, "2027-01-20T08:00:00Z")
            code, out = run_main(["--dir", d, "--record", str(path), "--source", "record", "--now", str(NOW)])
        self.assertEqual(code, 1)
        self.assertIn("record only", out)
        self.assertIn("5.0", out)

    def test_nothing_readable_exits_3(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = run_main(["--dir", d, "--record", str(Path(d) / "missing.json"), "--now", str(NOW)])
        self.assertEqual(code, 3)
        self.assertIn("NOT_COMPUTABLE", out)

    def test_live_sources_win_over_the_record_and_drift_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            write_env(Path(d), "m01.env", NOW + 29 * DAY)
            path = self.record(d, "2027-01-17T08:00:00Z")  # 2 days: the record is stale
            code, out = run_main(["--dir", d, "--record", str(path), "--source", "mac", "--source", "record",
                                  "--now", str(NOW), "--json"])
        summary = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(summary["status"], "OK")
        self.assertTrue(any("record" in line for line in summary["drift"]))

    def test_orin_and_mac_disagreeing_is_drift(self):
        run = orin_reply([{"file": "m01.env", "subject": "player.A", "days_left": 2.0, "status": "WARN"}], code=1)
        with tempfile.TemporaryDirectory() as d:
            write_env(Path(d), "m01.env", NOW + 29 * DAY)
            code, out = run_main(["--dir", d, "--source", "mac", "--source", "orin", "--now", str(NOW), "--json"],
                                 run=run)
        summary = json.loads(out)
        self.assertEqual(code, 1)  # the Orin's file is what runs, so the worst reading counts
        self.assertTrue(any("m01.env" in line for line in summary["drift"]))

    def test_write_record_keeps_only_the_earliest_expiry(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            write_env(p, "m01.env", NOW + 30 * DAY)
            write_env(p, "m02.env", NOW + 30 * DAY - 4)
            path = p / "token-expiry.json"
            code, _ = run_main(["--dir", d, "--record", str(path), "--write-record", "--decision", "D-999",
                                "--now", str(NOW)])
            text = path.read_text()
        self.assertEqual(code, 0)
        record = json.loads(text)
        self.assertEqual(record["expires_utc"], "2027-02-14T07:59:56Z")
        self.assertEqual(record["decision"], "D-999")
        self.assertEqual(record["files"], 2)
        self.assertNotIn(SECRET, text)

    def test_write_record_refuses_without_mac_copies_or_decision(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "token-expiry.json"
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(run_main(["--dir", d, "--record", str(path), "--write-record", "--decision", "D-1",
                                           "--now", str(NOW)])[0], 2)
                with self.assertRaises(SystemExit):
                    run_main(["--dir", d, "--record", str(path), "--write-record"])
            self.assertFalse(path.exists())

    def test_committed_record_is_readable(self):
        record = json.loads((ROOT / "deploy" / "token-expiry.json").read_text())
        te.parse_iso(record["expires_utc"])
        self.assertRegex(record["decision"], r"^D-\d{3}$")
        self.assertNotIn("NOEMA_TOKEN", json.dumps(record))


if __name__ == "__main__":
    unittest.main()
