import json
import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from noema_orin.goal_outcome_eval import evaluate_minds_root, evaluate_records


RID_USEFUL = "a" * 64
RID_NOT_USEFUL = "b" * 64
PRIVATE = "private-target-must-never-appear-in-output"


def accepted(step_id="step-1", goal="REPAIR_INFRA"):
    return {"decision": "accepted", "step_id": step_id, "goal_id": goal, "target_id": PRIVATE}


def journal_row(rid, step_id="step-1", status="accepted"):
    return {"id": rid, "goal_bound": True, "goal_id": step_id, "status": status}


def canonical(*receipts):
    return {"canonical_receipts": list(receipts)}


def receipt(rid, useful=True, kind="infra_repaired"):
    return {"id": rid, "useful": useful, "kind": kind}


class GoalOutcomeEvaluationTests(unittest.TestCase):
    def test_same_session_uses_exact_step_and_receipt_identity(self):
        report = evaluate_records(
            [accepted()],
            {"pending": [journal_row(RID_USEFUL)], **canonical(receipt(RID_USEFUL))},
            {"receipt_steps": []},
            role="custodian",
        )
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["accepted_proposals"], 1)
        self.assertEqual(row["goals_with_settled_receipt"], 1)
        self.assertEqual(row["goals_with_useful_receipt"], 1)
        self.assertEqual(row["useful_receipts"], 1)
        self.assertEqual(report["causal_effect"]["status"], "NOT_COMPUTABLE")

    def test_restart_recovers_only_through_persisted_agenda_evidence_id(self):
        agenda = {"receipt_steps": [{"step_id": "step-1", "status": "done",
                                     "goal_kind": "REPAIR_INFRA",
                                     "evidence": {"label": "OBSERVED", "evidence_id": RID_USEFUL}}]}
        report = evaluate_records([accepted()], {"pending": [], **canonical(receipt(RID_USEFUL))}, agenda,
                                  role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["goals_with_useful_receipt"], 1)
        self.assertEqual(row["unmatched_goals"], 0)

    def test_goal_can_have_multiple_exact_action_receipts_across_paths(self):
        agenda = {"receipt_steps": [{"step_id": "step-1", "status": "done",
                                     "evidence": {"label": "OBSERVED", "evidence_id": "c" * 64}}]}
        journal = {"pending": [journal_row(RID_USEFUL), journal_row("c" * 64)],
                   **canonical(receipt(RID_USEFUL), receipt("c" * 64, False, None))}
        report = evaluate_records([accepted()], journal, agenda, role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["goals_with_useful_receipt"], 1)
        self.assertEqual(row["useful_receipts"], 1)
        self.assertEqual(row["non_useful_receipts"], 1)

    def test_conflicting_duplicate_agenda_identity_is_unknown(self):
        agenda = {"receipt_steps": [
            {"step_id": "step-1", "status": "done", "evidence": {"label": "OBSERVED", "evidence_id": RID_USEFUL}},
            {"step_id": "step-1", "status": "done", "evidence": {"label": "OBSERVED", "evidence_id": RID_NOT_USEFUL}},
        ]}
        report = evaluate_records([accepted()], {"pending": [], **canonical(receipt(RID_USEFUL))}, agenda,
                                  role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["goals_with_useful_receipt"], 0)
        self.assertEqual(row["identity_conflicts"], 1)

    def test_restart_evidence_without_retained_canonical_receipt_is_unknown(self):
        agenda = {"receipt_steps": [{"step_id": "step-1", "status": "done",
                                     "evidence": {"label": "OBSERVED", "evidence_id": RID_USEFUL}}]}
        report = evaluate_records([accepted()], {"pending": [], "canonical_receipts": []}, agenda,
                                  role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["unknown_actions"], 1)
        self.assertEqual(row["missing_canonical_receipts"], 1)
        self.assertEqual(row["unsettled_actions"], 0)

    def test_restart_receipt_id_cannot_be_reused_by_distinct_agenda_steps(self):
        proposals = [accepted("step-a"), accepted("step-b")]
        agenda = {"receipt_steps": [
            {"step_id": "step-a", "status": "done", "goal_kind": "REPAIR_INFRA",
             "evidence": {"label": "OBSERVED", "evidence_id": RID_USEFUL}},
            {"step_id": "step-b", "status": "done", "goal_kind": "REPAIR_INFRA",
             "evidence": {"label": "OBSERVED", "evidence_id": RID_USEFUL}},
        ]}
        report = evaluate_records(proposals, {"pending": [], **canonical(receipt(RID_USEFUL))}, agenda,
                                  role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["useful_receipts"], 0)
        self.assertEqual(row["goals_with_useful_receipt"], 0)
        self.assertEqual(row["identity_conflicts"], 2)

    def test_journal_and_agenda_receipt_owners_must_match(self):
        proposals = [accepted("step-a"), accepted("step-b")]
        agenda = {"receipt_steps": [
            {"step_id": "step-b", "status": "done", "goal_kind": "REPAIR_INFRA",
             "evidence": {"label": "OBSERVED", "evidence_id": RID_USEFUL}},
        ]}
        journal = {"pending": [journal_row(RID_USEFUL, "step-a")], **canonical(receipt(RID_USEFUL))}
        report = evaluate_records(proposals, journal, agenda, role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["useful_receipts"], 0)
        self.assertEqual(row["goals_with_useful_receipt"], 0)
        self.assertEqual(row["identity_conflicts"], 2)

    def test_refused_unknown_and_unsettled_actions_are_not_useful(self):
        proposals = [accepted("step-1"), accepted("step-2"), accepted("step-3")]
        journal = {"pending": [journal_row(RID_USEFUL, "step-1", "rejected"),
                               journal_row(RID_NOT_USEFUL, "step-2", "unknown"),
                               journal_row("c" * 64, "step-3", "accepted")],
                   **canonical()}
        report = evaluate_records(proposals, journal, {"receipt_steps": []}, role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["useful_receipts"], 0)
        self.assertEqual(row["refused_actions"], 1)
        self.assertEqual(row["unknown_actions"], 1)
        self.assertEqual(row["unsettled_actions"], 1)

    def test_matching_malformed_canonical_receipt_is_unknown_not_unsettled(self):
        malformed = {"id": RID_USEFUL, "useful": True, "kind": "unrecognized"}
        report = evaluate_records([accepted()],
                                  {"pending": [journal_row(RID_USEFUL)], **canonical(malformed)},
                                  {"receipt_steps": []}, role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["useful_receipts"], 0)
        self.assertEqual(row["unknown_actions"], 1)
        self.assertEqual(row["unsettled_actions"], 0)
        self.assertEqual(row["malformed_records"], 1)

    def test_matching_malformed_canonical_receipt_overrides_refusal_classification(self):
        malformed = {"id": RID_USEFUL, "useful": True, "kind": "unrecognized"}
        report = evaluate_records([accepted()],
                                  {"pending": [journal_row(RID_USEFUL, status="rejected")],
                                   **canonical(malformed)},
                                  {"receipt_steps": []}, role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["refused_actions"], 0)
        self.assertEqual(row["unknown_actions"], 1)
        self.assertEqual(row["malformed_records"], 1)

    def test_mismatched_goal_id_is_not_joined_by_kind_or_target(self):
        report = evaluate_records([accepted("wanted-step")],
                                  {"pending": [journal_row(RID_USEFUL, "other-step")],
                                   **canonical(receipt(RID_USEFUL))},
                                  {"receipt_steps": []}, role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["goals_with_useful_receipt"], 0)
        self.assertEqual(row["unmatched_goals"], 1)

    def test_duplicate_identities_and_malformed_rows_fail_closed(self):
        journal = {"pending": [journal_row(RID_USEFUL), journal_row(RID_USEFUL)],
                   **canonical(receipt(RID_USEFUL), receipt(RID_USEFUL))}
        report = evaluate_records([accepted(), accepted()], journal, {"receipt_steps": []}, role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["useful_receipts"], 0)
        self.assertGreater(row["identity_conflicts"], 0)
        self.assertGreater(row["malformed_records"], 0)

    def test_no_receipts_is_not_computable_and_private_fields_are_redacted(self):
        report = evaluate_records([accepted()], {"pending": [], "canonical_receipts": []},
                                  {"receipt_steps": []}, role="custodian")
        encoded = json.dumps(report, sort_keys=True)
        self.assertNotIn(PRIVATE, encoded)
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["useful_rate"]["status"], "NOT_COMPUTABLE")
        self.assertEqual(row["unmatched_goals"], 1)
        self.assertEqual(row["no_settled_receipt"], 1)

    def test_root_loader_rejects_symlinked_resident_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "minds"
            root.mkdir()
            outside = Path(tmp) / "outside"
            (outside / "mind").mkdir(parents=True)
            (root / "m01").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValueError):
                evaluate_minds_root(root, roles={"m01": "custodian"})

    def test_multi_resident_results_aggregate_without_member_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for member, step_id in (("m01", "step-a"), ("m02", "step-b")):
                mind = root / member / "mind"
                mind.mkdir(parents=True)
                (mind / "goal_proposals.jsonl").write_text(json.dumps(accepted(step_id)) + "\n")
                (mind / "outcome-journal.json").write_text(json.dumps({"pending": [], "canonical_receipts": []}))
                (mind / "agenda.json").write_text(json.dumps({"receipt_steps": []}))
            report = evaluate_minds_root(root, roles={"m01": "custodian", "m02": "custodian"})
            payload = json.dumps(report, sort_keys=True)
            row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
            self.assertEqual(row["accepted_proposals"], 2)
            self.assertNotIn("m01", payload)
            self.assertNotIn("m02", payload)

    def test_non_goal_bound_actions_are_ignored_not_counted_as_corruption(self):
        report = evaluate_records([accepted()],
                                  {"pending": [{"id": RID_USEFUL, "goal_bound": False, "goal_id": None}],
                                   **canonical()},
                                  {"receipt_steps": []}, role="custodian")
        row = report["by_role"]["custodian"]["by_goal"]["REPAIR_INFRA"]
        self.assertEqual(row["malformed_records"], 0)
        self.assertEqual(row["unmatched_goals"], 1)

    def test_loader_is_repeatable_and_counts_truncated_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mind = root / "m01" / "mind"
            mind.mkdir(parents=True)
            (mind / "goal_proposals.jsonl").write_text(json.dumps(accepted()) + "\n{truncated\n")
            (mind / "outcome-journal.json").write_text(json.dumps({"pending": [], "canonical_receipts": []}))
            (mind / "agenda.json").write_text(json.dumps({"receipt_steps": []}))
            first = evaluate_minds_root(root, roles={"m01": "custodian"})
            second = evaluate_minds_root(root, roles={"m01": "custodian"})
            self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
            self.assertEqual(first["by_role"]["custodian"]["malformed_proposal_rows"], 1)

    def test_missing_input_files_are_explicit_not_a_valid_empty_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "m01" / "mind").mkdir(parents=True)
            report = evaluate_minds_root(root, roles={"m01": "custodian"})
            self.assertEqual(report["input_files_expected"], 3)
            self.assertEqual(report["input_files_present"], 0)
            self.assertEqual(report["missing_input_files"], 3)

    def test_cli_is_local_aggregate_only_and_has_no_endpoint_option(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "evaluate-goal-outcomes.py"
        spec = importlib.util.spec_from_file_location("goal_outcome_cli", script)
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mind = root / "m01" / "mind"
            mind.mkdir(parents=True)
            (mind / "goal_proposals.jsonl").write_text(json.dumps(accepted()) + "\n")
            (mind / "outcome-journal.json").write_text(json.dumps({"pending": [], "canonical_receipts": []}))
            (mind / "agenda.json").write_text(json.dumps({"receipt_steps": []}))
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(cli.main(["--minds-root", str(root), "--roles", "m01=custodian"]), 0)
            report = json.loads(output.getvalue())
            self.assertEqual(report["evidence_scope"], "OFFLINE_GOAL_OUTCOMES")
            self.assertEqual(report["claim_label"], "INFERRED")
            self.assertNotIn(PRIVATE, output.getvalue())
            with self.assertRaises(SystemExit):
                cli.main(["--minds-root", str(root), "--roles", "m01=custodian", "--endpoint", "http://localhost"])


if __name__ == "__main__":
    unittest.main()
