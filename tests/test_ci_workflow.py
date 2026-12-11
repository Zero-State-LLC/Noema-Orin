"""CI workflow and client-pin parity guards (D-087, D-126)."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
ROUTE_CANDIDATE = ROOT / ".github" / "workflows" / "route-candidate.yml"
PYPROJECT = ROOT / "pyproject.toml"
PINNED_SHA = "7c9cae9e2bbb62e33d94163f2d048c7e6afe7ad8"
PINNED_VERSION = "0.3.7"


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
    def test_pyproject_declares_noema_client_036_with_py311_marker(self):
        # D-139: 0.3.6 is the first client that carries a MOVE refusal into the next observation (D-104).
        text = PYPROJECT.read_text()
        self.assertIn("noema-client>=0.3.6; python_version >= '3.11'", text)

    def test_ci_unifies_all_client_jobs_on_v037_sha(self):
        text = CI.read_text()
        for stale in (
            "89a1fcac4c7c8ec9da7442e2392af85fac733fd8",
            "91dc935b",
            "207d21149c6406024b2b7d3fafe0bbd666f18ae1",
            "4eb6e93fa732e85c39019c52563320c97f4b5255",
            "f211ef04cfd68e43bf4e5609e691ec7a38bdf12a",
        ):
            self.assertNotIn(stale, text)
        refs = re.findall(r"ref:\s*([0-9a-f]{40})", text)
        self.assertEqual(len(refs), 3)
        self.assertEqual(set(refs), {PINNED_SHA})

    def test_ci_version_asserts_match_the_pinned_release(self):
        text = CI.read_text()
        asserted = re.findall(r"__version__ == '([0-9.]+)'", text)
        self.assertEqual(len(asserted), 2)
        self.assertEqual(set(asserted), {PINNED_VERSION})

    def test_route_candidate_gate_uses_the_same_client_as_ci(self):
        # D-159: the route-candidate gate stayed on v0.3.6 (f211ef04) after the Orin moved to 0.3.7 (D-152),
        # so it qualified candidates on a client production no longer ran. Both workflows now share one pin.
        text = ROUTE_CANDIDATE.read_text()
        self.assertNotIn("f211ef04cfd68e43bf4e5609e691ec7a38bdf12a", text)
        refs = re.findall(r"ref:\s*([0-9a-f]{40})", text)
        checked = re.findall(r"rev-parse HEAD\)\"\s*=\s*([0-9a-f]{40})", text)
        self.assertEqual(len(refs), 2)
        self.assertEqual(len(checked), 2)
        self.assertEqual(set(refs) | set(checked), {PINNED_SHA})
        self.assertEqual(set(re.findall(r"__version__ == '([0-9.]+)'", text)), {PINNED_VERSION})

    def test_supported_client_versions_match_032_through_037(self):
        from noema_orin.official_client import SUPPORTED_CLIENT_VERSIONS as LOOPBACK_VERSIONS
        from noema_orin.official_isolated import SUPPORTED_CLIENT_VERSIONS as ISOLATED_VERSIONS

        expected = frozenset({"0.3.2", "0.3.3", "0.3.4", "0.3.5", "0.3.6", "0.3.7"})
        self.assertEqual(LOOPBACK_VERSIONS, expected)
        self.assertEqual(ISOLATED_VERSIONS, expected)


if __name__ == "__main__":
    unittest.main()
