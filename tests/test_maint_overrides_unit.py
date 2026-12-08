"""CW-3 (#425): `maint` gets its own optional overrides file (D-133).

The residents read `runtime-overrides.env`, which the dashboard also writes (D-077). `maint` must not read that file
(OPERATIONS.md keeps its settings apart), but the cycle-wait rule and the transition log need a path to it.
"""

import pathlib
import unittest

UNITS = pathlib.Path(__file__).resolve().parents[1] / "deploy" / "systemd"


def _env_files(unit: str) -> list[str]:
    lines = (UNITS / unit).read_text().splitlines()
    return [line.split("=", 1)[1] for line in lines if line.startswith("EnvironmentFile=")]


class MaintOverridesUnit(unittest.TestCase):
    def test_maint_loads_its_own_optional_overrides_last(self):
        files = _env_files("noema-maint-patrol.service")
        self.assertEqual(files[-1], "-%h/.config/noema-orin/maint-overrides.env")

    def test_maint_keeps_its_credential_file_required(self):
        self.assertIn("%h/.config/noema-orin/maint.env", _env_files("noema-maint-patrol.service"))

    def test_maint_never_reads_the_resident_overrides(self):
        files = _env_files("noema-maint-patrol.service")
        self.assertFalse(any("runtime-overrides.env" in f for f in files))

    def test_residents_never_read_the_maint_overrides(self):
        for unit in ("noema-player@.service", "noema-dashboard.service"):
            self.assertFalse(any("maint-overrides.env" in f for f in _env_files(unit)), unit)


if __name__ == "__main__":
    unittest.main()
