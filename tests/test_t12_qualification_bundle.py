"""T-12 (#405, v1 SPEC R13): the v1 hardware qualification bundle stays honest as it fills in.

Each item is OBSERVED with evidence, NOT_COMPUTABLE with a cause, or OWNER_GATED with the gate named. PENDING is
allowed only while the bundle is a DRAFT. Every cited file exists, the work order's §6 items are all present, and
the Markdown table shows each item with the status the JSON receipt gives it.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "docs" / "evidence" / "v1-hardware-qualification.json"
BUNDLE = ROOT / "docs" / "evidence" / "V1-HARDWARE-QUALIFICATION.md"
STATUSES = {"OBSERVED", "NOT_COMPUTABLE", "OWNER_GATED", "PENDING"}
# Work order §6: #355, #336, #337, #194, #310, then the bake-off, profile, memory and power, and fairness receipts.
REQUIRED_ISSUES = {355, 336, 337, 194, 310}
REQUIRED_IDS = {"bakeoff-winner", "nsight-profile", "memory-power-budget", "scheduler-fairness"}


class BundleReceiptTests(unittest.TestCase):
    def setUp(self):
        self.receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
        self.items = self.receipt["items"]

    def test_the_receipt_names_its_class_and_state(self):
        self.assertEqual(self.receipt["evidence_class"], "PHYSICAL_HARDWARE_QUALIFICATION")
        self.assertIn(self.receipt["bundle_status"], {"DRAFT", "COMPLETE"})

    def test_every_item_has_one_honest_status(self):
        ids = [item["id"] for item in self.items]
        self.assertEqual(len(ids), len(set(ids)))
        for item in self.items:
            with self.subTest(item=item["id"]):
                self.assertIn(item["status"], STATUSES)
                if item["status"] == "OBSERVED":
                    self.assertTrue(item.get("evidence"), "OBSERVED needs evidence")
                if item["status"] == "NOT_COMPUTABLE":
                    self.assertTrue(str(item.get("cause") or "").strip(), "NOT_COMPUTABLE needs a cause")
                if item["status"] == "OWNER_GATED":
                    self.assertTrue(str(item.get("gate") or "").strip(), "OWNER_GATED names its gate")

    def test_a_complete_bundle_has_nothing_pending(self):
        if self.receipt["bundle_status"] == "COMPLETE":
            self.assertNotIn("PENDING", {item["status"] for item in self.items})

    def test_every_cited_file_exists(self):
        for item in self.items:
            for path in item.get("evidence") or []:
                with self.subTest(item=item["id"], path=path):
                    self.assertTrue((ROOT / path).is_file(), path)

    def test_the_work_order_items_are_all_present(self):
        self.assertLessEqual(REQUIRED_ISSUES, {item["issue"] for item in self.items})
        self.assertLessEqual(REQUIRED_IDS, {item["id"] for item in self.items})

    def test_the_bundle_table_matches_the_receipt(self):
        text = BUNDLE.read_text(encoding="utf-8")
        self.assertIn(f"**Bundle status:** `{self.receipt['bundle_status']}`", text)
        rows = [line for line in text.splitlines() if line.startswith("| `")]
        for item in self.items:
            with self.subTest(item=item["id"]):
                row = [line for line in rows if line.startswith(f"| `{item['id']}` |")]
                self.assertEqual(len(row), 1, item["id"])
                self.assertIn(f"`{item['status']}`", row[0])


if __name__ == "__main__":
    unittest.main()
