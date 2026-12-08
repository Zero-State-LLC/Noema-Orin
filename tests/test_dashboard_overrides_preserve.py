"""The dashboard's inference-mode toggle must keep the other runtime overrides (D-135 hazard).

`runtime-overrides.env` also carries `NOEMA_TRANSITION_LOG`, `NOEMA_CONSEQUENCE_SHADOW` and, in CW-3,
`NOEMA_CYCLE_WAIT`. Before this fix the toggle rewrote the whole file with only `NOEMA_INFERENCE_MODE`, so one
click silently turned those off at the next restart.
"""

import stat
import tempfile
import unittest
from pathlib import Path

from noema_orin.dashboard.controls import DashboardController


class _NoSystemd:
    def run(self, *args, **kwargs):  # pragma: no cover - never called by set_runtime_mode
        raise AssertionError("set_runtime_mode must not touch systemd")


class RuntimeModeKeepsOtherOverrides(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "players"
        self.cfg = Path(tmp.name) / "cfg"
        self.cfg.mkdir()
        self.path = self.cfg / "runtime-overrides.env"
        self.ctl = DashboardController(root=self.root, config_dir=self.cfg, systemd_runner=_NoSystemd())

    def _keys(self) -> dict[str, str]:
        out = {}
        for line in self.path.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                out[key.strip()] = value.strip()
        return out

    def test_keeps_every_other_key(self):
        self.path.write_text("NOEMA_TRANSITION_LOG=1\nNOEMA_CONSEQUENCE_SHADOW=1\nNOEMA_CYCLE_WAIT=1\n")
        ok, out = self.ctl.set_runtime_mode("local_first")
        self.assertTrue(ok, out)
        self.assertEqual(
            self._keys(),
            {"NOEMA_TRANSITION_LOG": "1", "NOEMA_CONSEQUENCE_SHADOW": "1", "NOEMA_CYCLE_WAIT": "1",
             "NOEMA_INFERENCE_MODE": "local_first"},
        )

    def test_replaces_the_mode_instead_of_adding_a_second_line(self):
        self.path.write_text("NOEMA_INFERENCE_MODE=cloud_first\nNOEMA_TRANSITION_LOG=1\n")
        self.ctl.set_runtime_mode("local_first")
        lines = [l for l in self.path.read_text().splitlines() if l.startswith("NOEMA_INFERENCE_MODE")]
        self.assertEqual(lines, ["NOEMA_INFERENCE_MODE=local_first"])
        self.assertEqual(self._keys()["NOEMA_TRANSITION_LOG"], "1")

    def test_keeps_other_comments_once_and_writes_one_managed_header(self):
        self.path.write_text("# operator note\nNOEMA_TRANSITION_LOG=1\n")
        self.ctl.set_runtime_mode("local_first")
        self.ctl.set_runtime_mode("cloud_first")
        text = self.path.read_text()
        self.assertEqual(text.count("# operator note"), 1)
        self.assertEqual(text.count("Managed by noema-dashboard"), 1)
        self.assertEqual(self._keys()["NOEMA_INFERENCE_MODE"], "cloud_first")

    def test_creates_the_file_when_absent_with_mode_0600(self):
        ok, _ = self.ctl.set_runtime_mode("cloud_first")
        self.assertTrue(ok)
        self.assertEqual(self._keys(), {"NOEMA_INFERENCE_MODE": "cloud_first"})
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_rejects_a_bad_mode_and_leaves_the_file_alone(self):
        self.path.write_text("NOEMA_TRANSITION_LOG=1\n")
        ok, _ = self.ctl.set_runtime_mode("turbo")
        self.assertFalse(ok)
        self.assertEqual(self.path.read_text(), "NOEMA_TRANSITION_LOG=1\n")

    def test_response_and_audit_never_carry_other_values(self):
        self.path.write_text("NOEMA_TRANSITION_LOG=1\nSOME_OTHER=keep-me-private\n")
        ok, out = self.ctl.set_runtime_mode("local_first")
        self.assertTrue(ok)
        self.assertNotIn("keep-me-private", repr(out))
        audit = (self.root / "logs" / "dashboard-audit.jsonl").read_text()
        self.assertNotIn("keep-me-private", audit)
        self.assertIn("keep-me-private", self.path.read_text())


if __name__ == "__main__":
    unittest.main()
