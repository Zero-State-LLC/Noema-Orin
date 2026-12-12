"""Keep owner decisions on issue disposition independent from PR wording."""
from pathlib import Path
import runpy
import unittest


class IssueReferences(unittest.TestCase):
    def setUp(self):
        self.guard = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check_issue_references.py"))

    def test_all_closing_forms_and_reference_styles_are_rejected(self):
        for verb in "close closes closed fix fixes fixed resolve resolves resolved".split():
            for ref in ("#33", "Zero-State-LLC/Noema-Orin#33", "https://github.com/Zero-State-LLC/Noema-Orin/issues/33"):
                with self.subTest(verb=verb, ref=ref):
                    self.assertTrue(self.guard["closes_issue"](f"Do not {verb.upper()}: {ref}."))

    def test_refs_and_ordinary_prose_are_allowed(self):
        for text in ("Refs Zero-State-LLC/Noema-Orin#33", "#33 was closed", "The prefix #33", "close this gap"):
            self.assertFalse(self.guard["closes_issue"](text))

    def test_checks_each_pr_field_and_each_commit(self):
        inspect = self.guard["inspect_messages"]
        pr = {"title": "Readiness", "body": None}
        self.assertEqual(inspect(pr, ["a", "b"]), [])
        for field in pr:
            self.assertEqual(inspect(pr | {field: "fixes: #33"}, []), [field])
        self.assertEqual(inspect(pr, ["a", "b\n\nresolves #33"]), ["commit 2"])
