import base64
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from noema_orin import token_watch
from noema_orin.token_watch import check


def jwt(claims):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{enc({'alg': 'none'})}.{enc(claims)}.sig"


class TokenWatchTests(unittest.TestCase):
    def test_statuses_and_no_token_in_output(self):
        now = 1_800_000_000
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "a.env").write_text(f"NOEMA_TOKEN={jwt({'sub': 'player.A', 'exp': now + 20 * 86400})}\nNOEMA_SERVER=x\n")
            (p / "b.env").write_text(f"NOEMA_TOKEN={jwt({'sub': 'player.B', 'exp': now + 3 * 86400})}\n")
            (p / "c.env").write_text(f"NOEMA_TOKEN={jwt({'sub': 'player.C', 'exp': now - 10})}\n")
            (p / "memory-sync.env").write_text("MEMORY_SYNC_TOKEN=abc\n")
            code, rows = check(p, 7, now=now)
        self.assertEqual(code, 2)
        self.assertEqual([r["status"] for r in rows], ["OK", "WARN", "EXPIRED"])
        self.assertNotIn("sig", json.dumps(rows))

    def test_rows_carry_the_expiry_time(self):
        # 1_800_000_000 is 2027-01-15T08:00:00Z.
        now = 1_800_000_000
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "a.env").write_text(f"NOEMA_TOKEN={jwt({'sub': 'player.A', 'exp': now + 86400})}\n")
            _, rows = check(p, 7, now=now)
        self.assertEqual(rows[0]["expires_utc"], "2027-01-16T08:00:00Z")

    def test_log_line_says_when_it_was_taken(self):
        # D-193: the daily log line had no time, so a line written before a re-mint
        # read EXPIRED for up to a day after it with nothing to show it was old.
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "a.env").write_text(f"NOEMA_TOKEN={jwt({'sub': 'player.A', 'exp': 1_800_000_000 + 86400})}\n")
            out = io.StringIO()
            with mock.patch.object(token_watch.time, "time", return_value=1_800_000_000), \
                    contextlib.redirect_stdout(out):
                code = token_watch.main(["--dir", d])
        line = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(line["checked_utc"], "2027-01-15T08:00:00Z")
        self.assertEqual(line["exit"], 1)
        self.assertNotIn("sig", out.getvalue())


if __name__ == "__main__":
    unittest.main()
