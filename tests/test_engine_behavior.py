"""D-160: compare Orin's real menu and the pinned external engine, without a live session."""
import copy
import json
import pathlib
import runpy
import unittest

from noema_orin.engine_rules import ENGINE_PIN

ROOT = pathlib.Path(__file__).resolve().parents[1]


class EngineBehavior(unittest.TestCase):
    def setUp(self):
        self.probe = runpy.run_path(str(ROOT / "scripts/check_engine_behavior.py"))
        self.record = json.loads((ROOT / "fixtures/engine-behavior.json").read_bytes())
        self.cases = self.record["cases"]

    def test_fixture_is_bound_to_the_reviewed_commit_and_digest(self):
        self.assertEqual(self.record["engine"], ENGINE_PIN)
        self.assertEqual(self.probe["record"](self.cases), self.record)
        self.assertEqual(self.probe["differences"](self.record, self.cases), [])

    def test_new_candidate_commit_with_identical_outcomes_does_not_change_the_fixture(self):
        cloned = dict(reversed(list(self.cases.items())))
        self.assertEqual(self.probe["record"](cloned), self.record)
        self.assertEqual(self.probe["differences"](self.record, cloned), [])

    def test_wrong_engine_revision_is_rejected(self):
        invalid = dict(self.record, engine="0" * 40)
        self.assertIn("engine", self.probe["differences"](invalid, self.cases))

    def test_wrong_digest_is_rejected_even_with_unchanged_cases(self):
        invalid = dict(self.record, sha256="0" * 64)
        self.assertIn("sha256", self.probe["differences"](invalid, self.cases))

    def test_missing_extra_and_changed_outcomes_are_identified_by_name(self):
        actual = copy.deepcopy(self.cases)
        actual["unexpected"] = actual.pop("sound_pair")
        actual["mixed"]["ok"] = True
        self.assertEqual(self.probe["differences"](self.record, actual), ["mixed", "sound_pair", "unexpected"])

    def test_empty_or_duplicate_observations_cannot_pass(self):
        for rows in ([], [{"case": "same"}, {"case": "same"}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.probe["summarize"](rows)

    def test_unreviewed_revision_names_are_refused_before_running_node(self):
        for ref in ("", "HEAD", "origin/main", ENGINE_PIN[:8], "z" * 40, "--help"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.probe["run_engine"](ROOT, ref)

    def test_public_availability_and_the_actual_menu_agree_with_the_command(self):
        for name, row in self.cases.items():
            if row["command"] == "REFINE":
                with self.subTest(name=name):
                    self.assertIs(row["offered"], row["ok"])
                    self.assertIs(row["menu"], row["ok"])

    def test_sound_pair_preserves_existing_refined_units(self):
        self.assertTrue(self.cases["sound_pair"]["ok"])
        self.assertEqual(self.cases["sound_pair"]["after"], {"REFINED": 1})
        self.assertEqual(self.cases["preserve"]["after"], {"REFINED": 4})

    def test_other_grades_shortfall_and_unpayable_material_are_refused(self):
        for name in ("refined_only", "mixed", "worn", "trim", "low_energy", "no_compute"):
            with self.subTest(name=name):
                row = self.cases[name]
                self.assertFalse(row["ok"])
                self.assertTrue(row["unchanged"])
                self.assertEqual(row["error"], "BUDGET_EXCEEDED")
                self.assertIsNone(row["holdings"])

    def test_failed_inspect_preserves_all_four_holding_fields(self):
        row = self.cases["missing_entity"]
        self.assertFalse(row["ok"])
        self.assertTrue(row["unchanged"])
        self.assertEqual(row["holdings"], ["equipment", "inventory", "lot_lines", "material_lots"])

    def test_rejected_move_omits_holdings_but_has_an_observation(self):
        row = self.cases["missing_exit"]
        self.assertFalse(row["ok"])
        self.assertTrue(row["unchanged"])
        self.assertEqual(row["holdings"], [])

    def test_controller_menu_is_evaluated_instead_of_echoing_engine_availability(self):
        from unittest.mock import patch
        with patch("noema_orin.orin_adapter._options", return_value=[]) as menu:
            result = self.probe["in_menu"]({"affordances": [{"action": "REFINE", "available": True}]})
            self.assertFalse(result)
            menu.assert_called_once()

    def test_ci_runs_pinned_engine_only(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertIn('python scripts/check_engine_behavior.py "$engine"', workflow)
        self.assertNotIn("--candidate", workflow)
        self.assertNotIn("--write", workflow)
