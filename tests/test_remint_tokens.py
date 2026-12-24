import importlib.util
import os
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("remint_tokens", ROOT / "deploy" / "remint-tokens.py")
remint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(remint)

NEW = "new.header.signature-NEW"
ORIN_ENV = (
    "NOEMA_INFERENCE_MODE=local_first\n"
    "NOEMA_TOKEN=old.header.signature-OLD\n"
    "NOEMA_SERVER=https://noema.guru\n"
    "NOEMA_LOCAL_LLM_BASE=http://127.0.0.1:8081/v1\n"
    "NOEMA_TRT_EMBED_URL=http://127.0.0.1:8082/v1\n"
)


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


class ReplaceTokenLineTests(unittest.TestCase):
    def test_keeps_every_other_line_in_place(self):
        out = remint.replace_token_line(ORIN_ENV, NEW)
        old_lines, new_lines = ORIN_ENV.splitlines(), out.splitlines()
        self.assertEqual(len(old_lines), len(new_lines))
        self.assertEqual(new_lines[1], "NOEMA_TOKEN=" + NEW)
        self.assertEqual([l for i, l in enumerate(new_lines) if i != 1], [l for i, l in enumerate(old_lines) if i != 1])
        self.assertTrue(out.endswith("\n"))

    def test_refuses_zero_or_two_token_lines_and_bad_tokens(self):
        with self.assertRaises(ValueError):
            remint.replace_token_line("NOEMA_SERVER=x\n", NEW)
        with self.assertRaises(ValueError):
            remint.replace_token_line("NOEMA_TOKEN=a\nNOEMA_TOKEN=b\n", NEW)
        for bad in ("", "a\nNOEMA_INFERENCE_MODE=cloud"):
            with self.assertRaises(ValueError):
                remint.replace_token_line(ORIN_ENV, bad)


class RemotePatchTests(unittest.TestCase):
    """REMOTE_PATCH is what runs on the Orin; run it here against a scratch HOME."""

    def run_patch(self, home: Path, name: str, token: str):
        env = {"HOME": str(home), "PATH": os.environ.get("PATH", "")}
        return subprocess.run([sys.executable, "-I", "-c", remint.REMOTE_PATCH, name], input=token + "\n",
                              text=True, capture_output=True, env=env, timeout=60)

    def test_patches_in_place_keeps_orin_lines_and_backs_up(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            conf = home / ".config" / "noema-orin"
            conf.mkdir(parents=True)
            target = conf / "m01.env"
            target.write_text(ORIN_ENV)
            os.chmod(target, 0o600)
            proc = self.run_patch(home, "m01.env", NEW)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(target.read_text(), remint.replace_token_line(ORIN_ENV, NEW))
            self.assertEqual(mode(target), 0o600)
            backups = list((home / "backups").glob("m01.env.*.pre-remint"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(), ORIN_ENV)
            self.assertEqual(mode(backups[0]), 0o600)
            self.assertNotIn("NEW", proc.stdout + proc.stderr)
            self.assertNotIn("OLD", proc.stdout + proc.stderr)
            self.assertFalse((conf / "m01.env.tmp").exists())

    def test_refuses_without_touching_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            conf = home / ".config" / "noema-orin"
            conf.mkdir(parents=True)
            target = conf / "m02.env"
            target.write_text("NOEMA_TOKEN=a\nNOEMA_TOKEN=b\n")
            for name, token in (("m02.env", NEW), ("m02.env", ""), ("../m02.env", NEW), ("m02", NEW)):
                proc = self.run_patch(home, name, token)
                self.assertNotEqual(proc.returncode, 0, name)
            self.assertEqual(target.read_text(), "NOEMA_TOKEN=a\nNOEMA_TOKEN=b\n")
            self.assertFalse((home / "backups").exists() and any((home / "backups").iterdir()))

    def test_ssh_argv_carries_no_token_and_round_trips(self):
        argv = remint.remote_patch_argv("orin", "m01.env")
        self.assertEqual(argv[:2], ["ssh", "-4"])
        self.assertIn("BatchMode=yes", argv)
        self.assertNotIn(NEW, " ".join(argv))
        self.assertEqual(shlex.split(argv[-1]), ["python3", "-I", "-c", remint.REMOTE_PATCH, "m01.env"])


class MintRequestTests(unittest.TestCase):
    def test_sends_its_own_user_agent(self):
        # Cloudflare answers Python's default User-Agent with 403 (error 1010).
        seen = {}

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return b'{"access_token": "new-token"}'

        def fake_urlopen(req, timeout):
            seen["ua"] = req.get_header("User-agent")
            seen["auth"] = req.get_header("Authorization")
            return Response()

        with mock.patch.object(remint.urllib.request, "urlopen", fake_urlopen):
            self.assertEqual(remint.mint("admin-jwt", "Aphelia-Founder", 30), "new-token")
        self.assertEqual(seen["ua"], remint.USER_AGENT)
        self.assertFalse(seen["ua"].startswith("Python-urllib"))
        self.assertEqual(seen["auth"], "Bearer admin-jwt")


class ApplyOrderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conf = Path(self.tmp.name)
        (self.conf / "admin.jwt").write_text("admin")
        import base64, json
        claims = base64.urlsafe_b64encode(json.dumps({"sub": "player.Aphelia-Founder"}).encode()).decode().rstrip("=")
        self.mac_text = f"NOEMA_TOKEN=h.{claims}.s\nNOEMA_SERVER=https://noema.guru\n"
        (self.conf / "m01.env").write_text(self.mac_text)

    def tearDown(self):
        self.tmp.cleanup()

    def test_orin_is_patched_before_the_mac_copy(self):
        calls = []
        with mock.patch.object(remint, "CONF", self.conf), \
                mock.patch.object(remint, "mint", return_value=NEW), \
                mock.patch.object(remint, "patch_remote", side_effect=lambda h, n, t: calls.append((h, n, t)) or "ok"), \
                mock.patch.object(sys, "argv", ["remint-tokens.py", "--apply", "--only", "m01"]):
            self.assertEqual(remint.main(), 0)
        self.assertEqual(calls, [("orin", "m01.env", NEW)])
        self.assertEqual((self.conf / "m01.env").read_text().splitlines()[0], "NOEMA_TOKEN=" + NEW)
        self.assertEqual(mode(self.conf / "m01.env"), 0o600)

    def test_failed_orin_patch_leaves_the_mac_copy(self):
        with mock.patch.object(remint, "CONF", self.conf), \
                mock.patch.object(remint, "mint", return_value=NEW), \
                mock.patch.object(remint, "patch_remote", side_effect=RuntimeError("no route")), \
                mock.patch.object(sys, "argv", ["remint-tokens.py", "--apply", "--only", "m01"]):
            with self.assertRaises(RuntimeError):
                remint.main()
        self.assertEqual((self.conf / "m01.env").read_text(), self.mac_text)


if __name__ == "__main__":
    unittest.main()
