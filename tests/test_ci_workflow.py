"""CI workflow and client-pin parity guards (D-087, D-126)."""
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
PIN_CURRENCY = ROOT / ".github" / "workflows" / "pin-currency.yml"
PIN_FILE = ROOT / "client-pin.json"
PYPROJECT = ROOT / "pyproject.toml"
ROUTE = ROOT / ".github" / "workflows" / "route-candidate.yml"


def _pin():
    pin = json.loads(PIN_FILE.read_text())
    assert re.fullmatch(r"[0-9a-f]{40}", pin["commit"]), "client-pin.json commit must be a full SHA"
    assert pin["version"], "client-pin.json version must be set"
    return pin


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

    def test_ci_jobs_read_the_client_pin_job_outputs(self):
        text = CI.read_text()
        for stale in ("89a1fcac4c7c8ec9da7442e2392af85fac733fd8", "91dc935b",
                      "207d21149c6406024b2b7d3fafe0bbd666f18ae1"):
            self.assertNotIn(stale, text)
        self.assertIn("needs: [dispatch-source, client-pin]", text)
        self.assertEqual(text.count("ref: ${{ needs.client-pin.outputs.commit }}"), 3)
        self.assertNotIn(_pin()["commit"], text)
        self.assertIn("${{ needs.client-pin.outputs.version }}", text)

    def test_supported_client_versions_are_one_constant(self):
        from noema_orin.client_compat import SUPPORTED_CLIENT_VERSIONS as SHARED
        from noema_orin.official_client import SUPPORTED_CLIENT_VERSIONS as LOOPBACK_VERSIONS
        from noema_orin.official_isolated import SUPPORTED_CLIENT_VERSIONS as ISOLATED_VERSIONS

        self.assertIs(LOOPBACK_VERSIONS, SHARED)
        self.assertIs(ISOLATED_VERSIONS, SHARED)
        self.assertEqual(SHARED, frozenset({"0.3.2", "0.3.3", "0.3.5"}))
        self.assertIn(_pin()["version"], SHARED)

    def test_client_pin_has_one_source(self):
        pin = _pin()
        scanned = [PIN_CURRENCY]
        scanned.extend(sorted((ROOT / ".github/workflows").glob("*.yml")))
        scanned.extend(sorted((ROOT / "tests").glob("*.py")))
        scanned.extend(sorted((ROOT / "tests_optional").glob("*.py")))
        for path in scanned:
            if path.resolve() == ROUTE.resolve():
                continue
            if path.resolve() == PIN_FILE.resolve():
                continue
            text = path.read_text()
            self.assertNotIn(
                pin["commit"], text,
                f"{path.relative_to(ROOT)} copies the client pin; read client-pin.json",
            )

    def test_pin_currency_workflow_watches_client_pin(self):
        text = PIN_CURRENCY.read_text()
        self.assertIn('paths:', text)
        self.assertIn("client-pin.json", text)
        self.assertIn("client-pin.json names version", text)


if __name__ == "__main__":
    unittest.main()
