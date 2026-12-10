"""Step 3's #355 soak: useful outcomes per role counted from a journal mark, never from receipt times."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import unittest

from noema_orin.outcome_memory import MAX_PROCESSED
from noema_orin.soak_outcomes import main, report_since, take_mark


def _rid(n: int) -> str:
    return f"{n:064x}"


def _write(root: Path, member: str, receipts, accepted: int, rejected: int = 0) -> None:
    mind = root / member / "mind"
    mind.mkdir(parents=True, exist_ok=True)
    (mind / "outcome-journal.json").write_text(json.dumps({
        "v": 1, "pending": [], "abandoned": [], "processed": [],
        "counters": {"accepted": accepted, "rejected": rejected, "abandoned_unknown": 0,
                     "evicted_unknown": 0, "corrupt": 0, "formation_fence_full": 0},
        "canonical_receipts": receipts, "formations": []}), encoding="utf-8")


def _r(n: int, useful: bool, kind=None) -> dict:
    return {"id": _rid(n), "useful": useful, "kind": kind}


def _member(report: dict, member: str) -> dict:
    return next(row for row in report["members"] if row["member"] == member)


class SoakOutcomeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_counts_only_receipts_added_since_the_mark_per_role(self):
        _write(self.root, "m03", [_r(1, True, "infra_repaired"), _r(2, False)], accepted=2)
        mark = take_mark(self.root)
        _write(self.root, "m03", [_r(1, True, "infra_repaired"), _r(2, False),
                                  _r(3, True, "infra_repaired"), _r(4, True, "infra_repaired"),
                                  _r(5, False)], accepted=4, rejected=1)
        report, _ = report_since(self.root, mark)
        m03 = _member(report, "m03")
        self.assertEqual(m03["role"], "custodian")
        self.assertEqual(m03["status"], "OBSERVED")
        self.assertEqual((m03["new_receipts"], m03["useful"]), (3, 2))
        self.assertEqual(m03["kinds"], {"infra_repaired": 2})
        self.assertEqual(m03["count"], "EXACT")
        self.assertEqual(m03["processed_delta"], 3)
        self.assertEqual(report["roles"]["custodian"], "AT_LEAST_ONE")
        self.assertEqual(report["claim_label"], "TELEMETRY")

    def test_a_zero_is_exact_only_when_no_new_receipt_can_have_left_the_ring(self):
        full = [_r(n, False) for n in range(MAX_PROCESSED)]
        _write(self.root, "m01", full, accepted=MAX_PROCESSED)
        _write(self.root, "m02", full, accepted=MAX_PROCESSED)
        mark = take_mark(self.root)
        # m01 settled exactly as many rows as the ring holds: nothing new can have been evicted.
        _write(self.root, "m01", [_r(n, False) for n in range(MAX_PROCESSED, 2 * MAX_PROCESSED)],
               accepted=2 * MAX_PROCESSED)
        # m02 settled one more than that: a useful receipt could have come and gone.
        _write(self.root, "m02", [_r(n, False) for n in range(MAX_PROCESSED + 1, 2 * MAX_PROCESSED + 1)],
               accepted=2 * MAX_PROCESSED + 1)
        report, _ = report_since(self.root, mark)
        self.assertEqual(_member(report, "m01")["count"], "EXACT")
        self.assertEqual(report["roles"]["founder"], "ZERO")
        self.assertEqual(_member(report, "m02")["count"], "LOWER_BOUND")
        self.assertEqual(report["roles"]["quartermaster"], "UNKNOWN")

    def test_a_lower_bound_still_proves_at_least_one(self):
        _write(self.root, "m04", [], accepted=0)
        mark = take_mark(self.root)
        _write(self.root, "m04", [_r(n, n == 7, "infra_repaired" if n == 7 else None)
                                  for n in range(MAX_PROCESSED)], accepted=MAX_PROCESSED + 40)
        report, _ = report_since(self.root, mark)
        self.assertEqual(_member(report, "m04")["count"], "LOWER_BOUND")
        self.assertEqual(report["roles"]["archivist"], "AT_LEAST_ONE")

    def test_a_reset_or_unreadable_journal_is_not_computable(self):
        _write(self.root, "m05", [_r(1, True, "infra_repaired")], accepted=10)
        _write(self.root, "m06", [_r(2, False)], accepted=3)
        mark = take_mark(self.root)
        _write(self.root, "m05", [_r(9, True, "infra_repaired")], accepted=1)  # counters went back
        (self.root / "m06" / "mind" / "outcome-journal.json").write_text("{not json", encoding="utf-8")
        report, _ = report_since(self.root, mark)
        for member, role in (("m05", "speaker"), ("m06", "surveyor")):
            row = _member(report, member)
            self.assertEqual(row["status"], "NOT_COMPUTABLE", member)
            self.assertIsNone(row["useful"], member)
            self.assertEqual(report["roles"][role], "UNKNOWN", member)
        self.assertIn("reset", _member(report, "m05")["reason"])

    def test_a_journal_missing_now_is_not_computable_and_one_created_after_the_mark_counts_from_empty(self):
        _write(self.root, "m01", [_r(1, False)], accepted=1)
        mark = take_mark(self.root)  # m02 has no journal yet
        (self.root / "m01" / "mind" / "outcome-journal.json").unlink()
        _write(self.root, "m02", [_r(5, True, "trade_completed")], accepted=1)
        report, _ = report_since(self.root, mark)
        self.assertEqual(_member(report, "m01")["status"], "NOT_COMPUTABLE")
        m02 = _member(report, "m02")
        self.assertEqual((m02["status"], m02["new_receipts"], m02["useful"]), ("OBSERVED", 1, 1))
        self.assertEqual(report["roles"]["quartermaster"], "AT_LEAST_ONE")

    def test_a_receipt_scored_again_after_the_mark_is_not_new(self):
        _write(self.root, "m03", [_r(1, True, "infra_repaired"), _r(2, False)], accepted=2)
        mark = take_mark(self.root)
        _write(self.root, "m03", [_r(2, False), _r(1, True, "infra_repaired")], accepted=3)
        report, _ = report_since(self.root, mark)
        m03 = _member(report, "m03")
        self.assertEqual((m03["new_receipts"], m03["useful"]), (0, 0))

    def test_the_next_mark_chains_readings_without_a_gap(self):
        _write(self.root, "m03", [_r(1, False)], accepted=1)
        first = take_mark(self.root)
        _write(self.root, "m03", [_r(1, False), _r(2, True, "infra_repaired")], accepted=2)
        report, second = report_since(self.root, first)
        self.assertEqual(_member(report, "m03")["useful"], 1)
        _write(self.root, "m03", [_r(1, False), _r(2, True, "infra_repaired"), _r(3, True, "infra_repaired")],
               accepted=3)
        later, _ = report_since(self.root, second)
        self.assertEqual((_member(later, "m03")["new_receipts"], _member(later, "m03")["useful"]), (1, 1))


class SoakOutcomeCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "players"
        self.out = Path(self._tmp.name) / "marks"
        self.out.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(list(argv))
        return code, buf.getvalue()

    def test_mark_and_report_print_aggregates_never_receipt_ids(self):
        _write(self.root, "m03", [_r(0xABC, True, "infra_repaired")], accepted=1)
        mark = self.out / "mark-1.json"
        code, printed = self._run("mark", "--root", str(self.root), "--out", str(mark))
        self.assertEqual(code, 0)
        _write(self.root, "m03", [_r(0xABC, True, "infra_repaired"), _r(0xDEF, True, "infra_repaired")],
               accepted=2)
        code2, printed2 = self._run("report", "--root", str(self.root), "--mark", str(mark),
                                    "--next-mark", str(self.out / "mark-2.json"))
        self.assertEqual(code2, 0)
        for text in (printed, printed2):
            self.assertIsNone(re.search(r"[0-9a-f]{64}", text))
        self.assertEqual(_member(json.loads(printed2), "m03")["useful"], 1)
        self.assertTrue((self.out / "mark-2.json").exists())

    def test_a_mark_is_private_and_never_overwritten(self):
        _write(self.root, "m03", [_r(1, False)], accepted=1)
        mark = self.out / "mark.json"
        self.assertEqual(self._run("mark", "--root", str(self.root), "--out", str(mark))[0], 0)
        self.assertEqual(stat.S_IMODE(os.stat(mark).st_mode), 0o600)
        before = mark.read_bytes()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            self._run("mark", "--root", str(self.root), "--out", str(mark))
        self.assertNotEqual(caught.exception.code, 0)
        self.assertEqual(mark.read_bytes(), before)

    def test_a_malformed_mark_is_refused(self):
        bad = self.out / "bad.json"
        bad.write_text(json.dumps({"v": 1, "members": {"m03": {"ids": "nope"}}}), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            self._run("report", "--root", str(self.root), "--mark", str(bad))
        self.assertNotEqual(caught.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
