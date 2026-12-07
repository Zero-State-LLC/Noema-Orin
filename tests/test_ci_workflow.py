"""CI workflow and client-pin parity guards (D-087, D-126)."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
PYPROJECT = ROOT / "pyproject.toml"
PINNED_SHA = "f211ef04cfd68e43bf4e5609e691ec7a38bdf12a"


class WorkflowShell(unittest.TestCase):
    def test_default_shell_sets_pipefail(self):
        text = CI.read_text()
        m = re.search(r"^defaults:\n  run:\n    shell: (.+)$", text, re.M)
        self.assertIsNotNone(m, "ci.yml must set defaults.run.shell")
        self.assertIn("pipefail", m.group(1))

    def test_no_step_overrides_the_shell_without_pipefail(self):
        for line in CI.read_text().splitlines():
            s = line.strip()
            if s.startswith("shell:") and "bash" in s:
                self.assertIn("pipefail", s, line)


class ClientPinParity(unittest.TestCase):
    def test_pyproject_declares_noema_client_032_with_py311_marker(self):
        text = PYPROJECT.read_text()
        self.assertIn("noema-client>=0.3.2; python_version >= '3.11'", text)

    def test_ci_unifies_all_client_jobs_on_v036_sha(self):
        text = CI.read_text()
        for stale in (
            "89a1fcac4c7c8ec9da7442e2392af85fac733fd8",
            "91dc935b",
            "207d21149c6406024b2b7d3fafe0bbd666f18ae1",
            "4eb6e93fa732e85c39019c52563320c97f4b5255",
        ):
            self.assertNotIn(stale, text)
        refs = re.findall(r"ref:\s*([0-9a-f]{40})", text)
        self.assertEqual(len(refs), 3)
        self.assertEqual(set(refs), {PINNED_SHA})

    def test_supported_client_versions_match_032_through_036(self):
        from noema_orin.official_client import SUPPORTED_CLIENT_VERSIONS as LOOPBACK_VERSIONS
        from noema_orin.official_isolated import SUPPORTED_CLIENT_VERSIONS as ISOLATED_VERSIONS

        self.assertEqual(LOOPBACK_VERSIONS, frozenset({"0.3.2", "0.3.3", "0.3.4", "0.3.5", "0.3.6"}))
        self.assertEqual(ISOLATED_VERSIONS, frozenset({"0.3.2", "0.3.3", "0.3.4", "0.3.5", "0.3.6"}))


if __name__ == "__main__":
    unittest.main()
