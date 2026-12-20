"""Outcome reconciliation is settlement-specific, private and replay safe."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS


try:
    from noema_client.types import ActionProposal as SDKProposal, CommandResult, TurnResult
except ImportError:
    SDKProposal = None


def proposal(action="COMMEMORATE", target="lore.a", **arguments):
    return NS(action=action, target_id=target, arguments=arguments)


def turn(p, ok=True, after=None, masked=False):
    return NS(proposal=p, ok=ok, failure=None, reason=None,
              result=NS(observation=after, settled=True, raw={"body": {"ok": False}} if masked else {},
                        error={"code": "DENIED"} if masked else None))


class Memory:
    def __init__(self):
        self.rows = set()

    def remember(self, text, **kw):
        self.rows.add((text, kw["kind"], kw["room"]))


class OutcomeTests(unittest.TestCase):
    def journal(self, mind=None):
        from noema_orin.outcome_memory import OutcomeJournal
        self.assertTrue(callable(OutcomeJournal))
        j = OutcomeJournal(mind)
        j.begin_session()
        return j

    def test_contradictory_observed_identity_never_writes_completion_facts(self):
        for key in ("self", "world", "world_id", "genesis_id", "genesis_hash"):
            with self.subTest(key=key):
                journal, memory, pending = self.journal(), Memory(), proposal()
                journal.note({"sequence": 1, key: "identity.old"}, pending)
                counts = journal.reconcile([turn(pending, after={"sequence": 2, key: "identity.new"})], memory)
                self.assertFalse(memory.rows, "a contradictory canonical identity cannot authorize a fact")
                self.assertEqual(counts["accepted"], 0)
                self.assertEqual(counts["unknown"], 1)
                self.assertEqual(journal.rows[0]["status"], "unknown")

    def test_snapshot_budget_retains_observed_identity_conflict_guard(self):
        journal, memory, pending = self.journal(), Memory(), proposal()
        before = {"sequence": 1, "self": "player.original", "world": "Original Reach",
                  "world_id": "world.original", "genesis_id": "genesis.original",
                  "entities": [{"entity_id": "entity." + str(n),
                                "inventory": [{"item_id": "item." + "x" * 100 + str(k)} for k in range(24)]}
                               for n in range(24)]}
        journal.note(before, pending)
        self.assertTrue(journal.rows[0]["before"]["snapshot_truncated"])
        self.assertEqual(journal.rows[0]["before"].get("self"), "player.original")
        counts = journal.reconcile([turn(pending, after={"sequence": 2, "self": "player.other"})], memory)
        self.assertFalse(memory.rows)
        self.assertEqual(counts["unknown"], 1)

    def test_terminal_accepted_and_duplicate(self):
        j, m, p = self.journal(), Memory(), proposal()
        j.note({"sequence": 1, "location": {"room_id": "room.a"}}, p)
        report = NS(turns=[turn(p, after={"sequence": 2})])
        self.assertEqual(j.reconcile(report, m)["accepted"], 1)
        self.assertIn(("lore.a", "commemorated", "room.a"), m.rows)
        self.assertEqual(j.reconcile(report, m)["duplicate"], 1)
        self.assertEqual(len(m.rows), 1)

    def test_rejected_masked_missing_and_mismatch(self):
        for mode in ("rejected", "masked", "missing", "mismatch"):
            with self.subTest(mode=mode):
                j, m, p = self.journal(), Memory(), proposal(x=1)
                j.note({}, p)
                result = turn(proposal(x=2) if mode == "mismatch" else p,
                              ok=mode != "rejected", masked=mode == "masked")
                counts = j.reconcile(None if mode == "missing" else NS(turns=[result]), m)
                self.assertFalse(m.rows)
                self.assertEqual(counts["rejected"] if mode in ("rejected", "masked") else counts["unknown"], 1)

    def test_already_commemorated_refusal_records_the_world_fact(self):
        """D-162: the world's own "already commemorated here" refusal settles the memory in that room.

        The observation never shows which memory a MONUMENT commemorates, so without this the founder retries the
        same attractor on every visit (27 refusals for m01 in the #355 soak). Other refusals still record nothing.
        """
        from noema_orin.engine_rules import COMMEMORATED_ALREADY
        cases = (
            ("COMMEMORATE", "FORBIDDEN", COMMEMORATED_ALREADY, True),
            ("COMMEMORATE", "FORBIDDEN", "  That memory has  already been commemorated here. ", True),
            ("COMMEMORATE", "BUDGET_EXCEEDED", "You need attention 2 and influence 1 to commemorate.", False),
            ("COMMEMORATE", "NOT_FOUND", "There is no crystallized lore or fossilized scar here to commemorate.", False),
            ("COMMEMORATE", "FORBIDDEN", "This place cannot be commemorated.", False),
            ("BOARD", "FORBIDDEN", COMMEMORATED_ALREADY, False),
        )
        for action, code, message, expect in cases:
            with self.subTest(action=action, code=code, message=message):
                j, m = self.journal(), Memory()
                p = proposal(action, "lore.a", attractor_id="lore.a", text="hello")
                j.note({"sequence": 1, "location": {"room_id": "room.a"}}, p)
                refused = NS(proposal=p, ok=False, failure=None, reason=None,
                             result=NS(observation=None, settled=True, raw={},
                                       error={"code": code, "message": message}))
                counts = j.reconcile(NS(turns=[refused]), m)
                self.assertEqual(counts["rejected"], 1)
                self.assertEqual(("lore.a", "commemorated", "room.a") in m.rows, expect)
                self.assertEqual(counts["markers"], 1 if expect else 0)
                self.assertEqual(j.reconcile(NS(turns=[refused]), m)["duplicate"], 1)
                self.assertEqual(len(m.rows), 1 if expect else 0)

    def test_a_refusal_for_an_unnamed_memory_records_nothing(self):
        """D-163: with no attractor_id or scar_id the engine checked some other memory, so the target is not done."""
        from noema_orin.engine_rules import COMMEMORATED_ALREADY
        j, m = self.journal(), Memory()
        p = proposal("COMMEMORATE", "scar.x", operation="COMMEMORATE", kind="utility")
        j.note({"sequence": 1, "location": {"room_id": "room.a"}}, p)
        refused = NS(proposal=p, ok=False, failure=None, reason=None,
                     result=NS(observation=None, settled=True, raw={},
                               error={"code": "FORBIDDEN", "message": COMMEMORATED_ALREADY}))
        counts = j.reconcile(NS(turns=[refused]), m)
        self.assertEqual(counts["rejected"], 1)
        self.assertFalse(m.rows)
        self.assertEqual(counts["markers"], 0)

    def test_an_unsettled_commemorate_refusal_records_nothing(self):
        """A transport failure carrying the same text is not the world's answer (D-162 keeps _definitive_rejection)."""
        from noema_orin.engine_rules import COMMEMORATED_ALREADY
        j, m, p = self.journal(), Memory(), proposal(attractor_id="lore.a")
        j.note({"sequence": 1, "location": {"room_id": "room.a"}}, p)
        lost = NS(proposal=p, ok=False, failure="RETRYABLE_TRANSPORT", reason=None,
                  result=NS(observation=None, settled=None, raw={},
                            error={"code": "RETRYABLE_TRANSPORT", "message": COMMEMORATED_ALREADY}))
        counts = j.reconcile(NS(turns=[lost]), m)
        self.assertEqual(counts["unknown"], 1)
        self.assertFalse(m.rows)

    def test_restart_never_attributes_previous_session(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            j, p = self.journal(mind), proposal()
            j.note({}, p)
            fresh, m = self.journal(mind), Memory()
            fresh.reconcile(NS(turns=[turn(p)]), m)
            self.assertFalse(m.rows)
            self.assertEqual(fresh.telemetry["abandoned_unknown"], 1)

    def test_no_raw_private_payload_and_bounded_file(self):
        with tempfile.TemporaryDirectory() as d:
            j = self.journal(Path(d))
            j.note({"private_prompt": "CANARY", "messages": [{"text": "CANARY"}],
                    "location": {"room_id": "room.a", "private_prompt": "CANARY"}},
                   proposal("MESSAGE", "player.a", text="CANARY", token="CANARY"))
            file = Path(d) / "outcome-journal.json"
            self.assertNotIn("CANARY", file.read_text())
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
            self.assertLess(file.stat().st_size, 1000000)
            json.loads(file.read_text())

    def test_agenda_after_is_not_before_and_unknown_never_accepted(self):
        calls = []
        agenda = NS(mark_progress=lambda **kw: calls.append(kw))
        j, p = self.journal(), proposal("REPAIR", "entity.a")
        j.note({"sequence": 1}, p)
        j.reconcile(NS(turns=[turn(p, after={"sequence": 2})]), Memory(), agenda)
        self.assertEqual(calls[0]["canonical"]["sequence"], 2)
        self.assertEqual(calls[0]["before"]["sequence"], 1)
        self.assertTrue(calls[0]["evidence_id"])
        j = self.journal()
        j.note({}, p)
        j.note({"sequence": 3}, proposal("WAIT", None))
        counts = j.reconcile(None, Memory(), agenda)
        self.assertEqual(counts["unknown"], 2)
        self.assertEqual(len(calls), 1)

    def test_org_office_act_governance_rule_replaces_nonexistent_verb(self):
        canonical = {"sequence": 1, "location": {"room_id": "room.a", "entities": []}}
        bad = proposal("ORG_GOVERNANCE_RULE", "org.a", rule={"admission_mode": "OPEN_CHARTER"})
        j_bad, m_bad = self.journal(), Memory()
        j_bad.note(canonical, bad)
        self.assertEqual(j_bad.reconcile([turn(bad)], m_bad)["accepted"], 1)
        self.assertEqual(m_bad.rows, set())

        both = proposal(
            "ORG_OFFICE_ACT",
            "org.a",
            org_id="org.a",
            office_id="office.1",
            notice="Open charter notice",
            governance_rule={"admission_mode": "OPEN_CHARTER"},
        )
        j_ok, m_ok = self.journal(), Memory()
        j_ok.note({"sequence": 3, "location": {"room_id": "room.a", "entities": []}}, both)
        self.assertEqual(j_ok.reconcile([turn(both)], m_ok)["accepted"], 1)
        self.assertIn(("open_charter:org.a", "governance_rule", None), m_ok.rows)
        self.assertTrue(any(kind == "noticed" for _, kind, _ in m_ok.rows))

    def test_list_report_all_markers_and_private_snapshot(self):
        cases = [
            (proposal("ORG_OFFICE_ACT", "org.a", org_id="org.a", office_id="office.1",
                      governance_rule={"admission_mode": "OPEN_CHARTER"}),
             ("open_charter:org.a", "governance_rule", None)),
            (proposal("RECONSTRUCT_PUBLISH", "entity.a", subject_ref="entity.a"),
             ("entity.a", "published", None)),
            (proposal("RECONSTRUCT_SUPERSEDE", "entity.a", subject_ref="entity.a"),
             ("revised:entity.a", "published", None)),
            (proposal("AGREEMENT_FORM", "player.a"), ("agreement:player.a", "published", None)),
        ]
        for p, expected in cases:
            with self.subTest(action=p.action):
                j, m = self.journal(), Memory()
                canonical = {"sequence": 1, "location": {"room_id": "room.a", "entities": [
                    {"entity_id": "entity.a", "condition": 45, "private_prompt": "CANARY"}]}}
                j.note(canonical, p)
                canonical["location"]["room_id"] = "room.changed"
                self.assertEqual(j.reconcile([turn(p)], m)["accepted"], 1)
                self.assertIn(expected, m.rows)
                if p.action.startswith("RECONSTRUCT"):
                    self.assertIn(("entity.a|cond=40|scars=0|contests=0", "subject_state", None), m.rows)
                self.assertEqual(j.rows[0]["before"]["location"]["room_id"], "room.a")
                self.assertNotIn("CANARY", json.dumps(j.rows))

    def test_exact_order_stops_at_first_mismatch_and_skips_opening(self):
        j, m = self.journal(), Memory()
        a, b, c = proposal(target="a"), proposal(target="b"), proposal(target="c")
        for p in (a, b, c):
            j.note({}, p)
        report = [NS(proposal=None), turn(a), turn(c), turn(c)]
        result = j.reconcile(report, m)
        self.assertEqual((result["accepted"], result["unknown"], result["mismatch"]), (1, 2, 1))
        self.assertEqual(m.rows, {("a", "commemorated", None)})

    def test_real_memory_deduplicates_crash_before_checkpoint(self):
        from noema_orin.memory import Memory as RealMemory
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            j, p = self.journal(mind), proposal()
            j.note({}, p)
            memory = RealMemory(mind)
            try:
                old_save = j._save
                def fail():
                    raise OSError("simulated crash")
                j._save = fail
                with self.assertRaises(OSError):
                    j.reconcile([turn(p)], memory)
                # Simulate state before checkpoint on same live session. Facts are upserts.
                j.processed.clear()
                j.rows[0]["status"] = "unknown"
                j._save = old_save
                j.reconcile([turn(p)], memory)
                self.assertEqual(memory.db.execute("SELECT count(*) FROM facts WHERE kind='commemorated'").fetchone()[0], 1)
                restarted = self.journal(mind)
                restarted.reconcile([turn(p)], memory)
                self.assertEqual(memory.db.execute("SELECT count(*) FROM facts WHERE kind='commemorated'").fetchone()[0], 1)
            finally:
                memory.close()

    def test_overflow_unknown_is_bounded_and_new_session_can_progress(self):
        from noema_orin.outcome_memory import MAX_PENDING
        with tempfile.TemporaryDirectory() as d:
            j = self.journal(Path(d))
            p = proposal()
            for _ in range(MAX_PENDING + 3):
                j.note({"entities": [{"entity_id": str(i)} for i in range(30)]}, p)
            self.assertEqual(len(j.rows), MAX_PENDING)
            # A long list is never stored whole: only the action's own target could be kept (#355),
            # and "lore.a" is not in it.
            self.assertEqual(j.rows[0]["before"]["entities"], [])
            self.assertEqual(j.rows[0]["before"]["snapshot_filtered"], ["entities"])
            self.assertEqual(j.telemetry["evicted_unknown"], 3)
            summary = j.reconcile(None, Memory())
            self.assertEqual(summary["unknown"], MAX_PENDING + 3)
            self.assertEqual(summary["overflow_unknown"], 3)
            j.begin_session()
            j.note({}, p)
            self.assertEqual(j.reconcile([turn(p)], Memory())["accepted"], 1)
            self.assertLess((Path(d) / "outcome-journal.json").stat().st_size, 700000)

    def test_real_agenda_repair_uses_terminal_after(self):
        from noema_orin.agenda import AgendaManager, AgendaStep
        mgr = AgendaManager(steps=[AgendaStep("REPAIR_INFRA", "room.a", "entity.a", created_seq=1, expires_seq=30)])
        j, p = self.journal(), proposal("REPAIR", "entity.a")
        def canonical(seq, condition):
            return {"sequence": seq, "location": {"room_id": "room.a", "entities": [
                {"entity_id": "entity.a", "condition": condition}]}}
        j.note(canonical(1, 20), p)
        j.reconcile([turn(p, after=canonical(2, 60))], Memory(), mgr)
        self.assertEqual(mgr.steps[0].status, "done")

    def test_explicit_unsettled_acceptance_stays_unknown(self):
        j, m, p = self.journal(), Memory(), proposal()
        j.note({}, p)
        result = turn(p, after={"sequence": 2})
        result.result.settled = False
        self.assertEqual(j.reconcile([result], m)["unknown"], 1)
        self.assertFalse(m.rows)

    def test_missing_command_and_corrupt_disk_fail_closed(self):
        j, m, p = self.journal(), Memory(), proposal()
        j.note({}, p)
        result = turn(p)
        result.result = None
        self.assertEqual(j.reconcile([result], m)["unknown"], 1)
        self.assertFalse(m.rows)
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "outcome-journal.json"
            file.write_text('{"pending":[{}]}')
            fresh = self.journal(Path(d))
            self.assertEqual(fresh.telemetry["corrupt"], 1)
            self.assertEqual(fresh.reconcile([turn(p)], m)["accepted"], 0)

    def test_unreadable_checkpoint_cannot_start_or_overwrite_original(self):
        from noema_orin.outcome_memory import MAX_FILE_BYTES, MAX_PENDING, OutcomeJournal

        writer = self.journal()
        writer.note({}, proposal())
        valid_row = writer.rows[0]
        empty_v1 = {"v": 1, "pending": [], "abandoned": [], "processed": [], "counters": {}}
        invalid = {
            "truncated": b'{"pending":',
            "encoding": b"\xff",
            "missing envelope": b"{}",
            "unknown version": json.dumps({**empty_v1, "v": 2}).encode(),
            "duplicate pending": b'{"v":1,"pending":[{}],"pending":[],"abandoned":[],"processed":[],"counters":{}}',
            "duplicate nested key": json.dumps({**empty_v1, "extra": {"name": "old"}}).replace(
                '"name": "old"', '"name":"old","name":"new"').encode(),
            "nonfinite constant": json.dumps({**empty_v1, "extra": float("nan")}).encode(),
            "nonfinite exponent": json.dumps({**empty_v1, "extra": 1.25}).replace("1.25", "1e400").encode(),
            "bad abandoned row": json.dumps({**empty_v1, "abandoned": [None]}).encode(),
            "bad pending observation": json.dumps({**empty_v1, "pending": [{**valid_row, "before": []}]}).encode(),
            "oversize pending": json.dumps({**empty_v1, "pending": [valid_row] * (MAX_PENDING + 1)}).encode(),
            "oversize bytes": b" " * (MAX_FILE_BYTES + 1),
        }
        for reason, original in invalid.items():
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as d:
                path = Path(d) / "outcome-journal.json"
                path.write_bytes(original)
                journal = OutcomeJournal(path.parent)
                self.assertFalse(journal.has_capacity)
                self.assertIsNone(journal.begin_session())
                self.assertIsNone(journal.note({}, proposal()))
                self.assertEqual(journal.reconcile([turn(proposal())], Memory())["accepted"], 0)
                self.assertIsNone(journal.session)
                self.assertEqual(journal.telemetry["corrupt"], 1)
                self.assertEqual(path.read_bytes(), original)

    def test_existing_checkpoint_cannot_be_treated_as_fresh_if_read_fails(self):
        import os
        from unittest.mock import patch

        from noema_orin.outcome_memory import OutcomeJournal

        with tempfile.TemporaryDirectory() as d:
            journal = self.journal(Path(d))
            original = journal.path.read_bytes()
            native_open = os.open
            for error in (PermissionError("unreadable"), FileNotFoundError("vanished after stat")):
                def fail_checkpoint(path, flags, *, dir_fd=None):
                    if dir_fd is not None:
                        raise error
                    return native_open(path, flags)

                with self.subTest(error=type(error).__name__), patch("noema_orin.outcome_memory.os.open", side_effect=fail_checkpoint):
                    failed = OutcomeJournal(Path(d))
                    self.assertEqual(failed.telemetry["corrupt"], 1)
                    self.assertFalse(failed.has_capacity)
                    self.assertIsNone(failed.begin_session())
                    self.assertIsNone(failed.note({}, proposal()))
                self.assertEqual(journal.path.read_bytes(), original)

    def test_journal_refuses_aliases_to_another_resident_checkpoint(self):
        import os

        from noema_orin.outcome_memory import OutcomeJournal

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            peer = self.journal(root / "peer" / "mind")
            peer.note({}, proposal())
            original = peer.path.read_bytes()
            mine = root / "mine" / "mind"
            mine.mkdir(parents=True)
            path = mine / peer.path.name
            for link in (lambda: path.symlink_to(peer.path), lambda: os.link(peer.path, path)):
                link()
                journal = OutcomeJournal(mine)
                self.assertFalse(journal.has_capacity)
                self.assertIsNone(journal.begin_session())
                self.assertIsNone(journal.note({}, proposal()))
                self.assertEqual(peer.path.read_bytes(), original)
                self.assertEqual(path.read_bytes(), original)
                path.unlink()
            mine.rmdir()
            mine.symlink_to(peer.path.parent, target_is_directory=True)
            journal = OutcomeJournal(mine)
            self.assertFalse(journal.has_capacity)
            self.assertIsNone(journal.begin_session())
            self.assertEqual(peer.path.read_bytes(), original)

    def test_missing_checkpoint_and_readable_legacy_checkpoint_are_admissible(self):
        from noema_orin.outcome_memory import OutcomeJournal

        with tempfile.TemporaryDirectory() as d:
            journal = OutcomeJournal(Path(d))
            self.assertTrue(journal.has_capacity)
            self.assertFalse(journal.path.exists())
            self.assertIsInstance(journal.begin_session(), str)
            self.assertIsNotNone(journal.note({}, proposal()))
            journal.begin_session()
            self.assertIsNotNone(journal.note({}, proposal()))
            state = json.loads(journal.path.read_text())
            # A readable version-1 file predating useful-outcome receipts,
            # formation tracking, and the extra fields on abandoned rows.
            del state["canonical_receipts"]
            del state["formations"]
            state["abandoned"] = [{key: state["abandoned"][0][key] for key in ("id", "identity", "status")}]
            state["counters"]["corrupt"] = 2
            journal.path.write_text(json.dumps(state))
            reopened = OutcomeJournal(Path(d))
            self.assertTrue(reopened.has_capacity)
            self.assertEqual(reopened.telemetry["corrupt"], 2)
            self.assertEqual(reopened.abandoned, state["abandoned"])
            self.assertIsInstance(reopened.begin_session(), str)

    def test_resident_preflight_stops_before_optional_sdk_on_corrupt_checkpoint(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch

        from noema_orin.players import main

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "roles.tsv").write_text("m01\tcustodian\n")
            mind = root / "m01" / "mind"
            mind.mkdir(parents=True)
            path = mind / "outcome-journal.json"
            original = b'{"pending":'
            path.write_bytes(original)
            stdout = StringIO()
            with patch.dict("sys.modules", {"noema_client": None, "noema_client.client": None}), redirect_stdout(stdout):
                result = main(["--root", d, "--member", "m01", "--independent-mode"])
            self.assertEqual(result, 3)
            self.assertEqual(json.loads(stdout.getvalue())["status"], "OUTCOME_JOURNAL_UNAVAILABLE")
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(mind.iterdir()), [path])

    def test_maintenance_preflight_rejects_a_symlinked_member_directory(self):
        from contextlib import redirect_stdout
        from io import StringIO

        from noema_orin.players import main

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "roles.tsv").write_text("maint\tmaintenance\n")
            peer = self.journal(root / "another-resident" / "mind")
            original = peer.path.read_bytes()
            (root / "maint").symlink_to(peer.path.parent.parent, target_is_directory=True)
            stdout = StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(main(["--root", d, "--member", "maint"]), 3)
            self.assertEqual(json.loads(stdout.getvalue())["status"], "OUTCOME_JOURNAL_UNAVAILABLE")
            self.assertEqual(peer.path.read_bytes(), original)

    def test_abandoning_unknown_preserves_the_recorded_namespace(self):
        with tempfile.TemporaryDirectory() as d:
            journal = self.journal(Path(d))
            namespace = {"profile": "hosted", "protocol": "1", "protocol_version": "1",
                         "controller_id": "ctrl.fixture"}
            journal.note(namespace, proposal())
            journal.begin_session()
            self.assertEqual(json.loads(journal.path.read_text())["abandoned"][0]["before"], namespace)

    def test_new_session_write_failure_keeps_previous_evidence_and_blocks_admission(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as d:
            journal = self.journal(Path(d))
            receipt = journal.note({}, proposal())
            checkpoint = journal.path.read_bytes()
            with patch.object(journal, "_save", side_effect=OSError("read-only fixture")):
                self.assertIsNone(journal.begin_session())
            self.assertFalse(journal.has_capacity)
            self.assertIsNone(journal.session)
            self.assertIsNone(journal.note({}, proposal()))
            self.assertEqual(journal.rows[0]["id"], receipt)
            self.assertEqual(journal.path.read_bytes(), checkpoint)

    def test_focus_and_supply_are_receipt_only(self):
        from noema_orin.memory import Memory as RealMemory
        with tempfile.TemporaryDirectory() as d:
            memory = RealMemory(Path(d))
            self.addCleanup(memory.close)
            for accepted in (False, True):
                j = self.journal()
                focus = proposal("FOCUS", None, track="custodian")
                supply = proposal("SUPPLY", "player.peer", player_id="player.peer", amount=3)
                j.note({"sequence": 10}, focus)
                j.note({"sequence": 11}, supply)
                counts = j.reconcile([turn(focus, ok=accepted), turn(supply, ok=accepted)], memory)
                self.assertEqual(counts["confirmed_tracks"], ["custodian"] if accepted else [])
                self.assertEqual(memory.db.execute("SELECT count(*) FROM relations").fetchone()[0], int(accepted))
                j.reconcile([turn(focus, ok=accepted), turn(supply, ok=accepted)], memory)
                self.assertEqual(memory.db.execute("SELECT count(*) FROM relations").fetchone()[0], int(accepted))

    def test_notice_key_is_hash_only_and_written_only_on_settlement(self):
        from noema_orin.outcome_memory import communication_key
        text = "PRIVATE notice text with credential-shaped canary"
        self.assertTrue(callable(communication_key))
        self.assertNotIn("PRIVATE", communication_key(text))
        for action, argument in (("BOARD", "text"), ("ORG_OFFICE_ACT", "notice")):
            for accepted in (False, True):
                j, m = self.journal(), Memory()
                p = proposal(action, None, **{argument: text})
                j.note({}, p)
                self.assertFalse(m.rows)
                self.assertNotIn(text, json.dumps(j.rows))
                j.reconcile([turn(p, ok=accepted)], m)
                self.assertEqual((communication_key(text), "noticed", None) in m.rows, accepted)

    def test_delayed_after_reconciles_once_against_original_goal(self):
        calls = []
        mgr = NS(mark_progress=lambda **kw: calls.append(kw))
        j, p = self.journal(), proposal("REPAIR", "entity.a")
        j.note({"sequence": 1}, p, metadata={"goal_id": "original.goal"})
        j.reconcile([turn(p)], Memory(), mgr)
        self.assertFalse(calls)
        result = turn(p, after={"sequence": 2})
        self.assertEqual(j.reconcile([result], Memory(), mgr)["duplicate"], 1)
        self.assertEqual(calls[0]["step_id"], "original.goal")
        j.reconcile([result], Memory(), mgr)
        self.assertEqual(len(calls), 1)

    def test_late_receipt_completes_only_original_expired_goal(self):
        from noema_orin.agenda import AgendaManager, AgendaStep
        original = AgendaStep("REPAIR_INFRA", "room.a", "entity.a", created_seq=1, expires_seq=8)
        later = AgendaStep("REPAIR_INFRA", "room.a", "entity.a", created_seq=10, expires_seq=50)
        manager = AgendaManager(steps=[original, later])
        def canonical(seq, condition):
            return {"sequence": seq, "location": {"room_id": "room.a", "entities": [
                {"entity_id": "entity.a", "condition": condition}]}}
        j, p = self.journal(), proposal("REPAIR", "entity.a")
        j.note(canonical(2, 20), p, metadata={"goal_id": original.step_id})
        self.assertIs(manager.active_step(12), later)
        self.assertEqual(original.blocked_reason, "expired")
        j.reconcile([turn(p)], Memory(), manager)
        self.assertNotEqual(original.status, "done")
        j.reconcile([turn(p, after=canonical(3, 40))], Memory(), manager)
        self.assertEqual(original.status, "done")
        self.assertNotEqual(later.status, "done")

    def test_next_before_only_corroborates_an_accepted_receipt(self):
        for accepted in (None, False, True):
            calls = []
            j, p = self.journal(), proposal("REPAIR", "entity.a")
            j.note({"sequence": 1}, p, metadata={"goal_id": "goal.original"})
            j.note({"sequence": 2}, proposal("WAIT", None), metadata={"goal_id": "goal.next"})
            report = None if accepted is None else [turn(p, ok=accepted)]
            j.reconcile(report, Memory(), NS(mark_progress=lambda **kw: calls.append(kw)))
            self.assertEqual(len(calls), int(accepted is True))
            if calls:
                self.assertEqual(calls[0]["step_id"], "goal.original")
                self.assertEqual(calls[0]["canonical"]["sequence"], 2)

    def test_explicit_no_original_goal_never_attaches_to_later_goal(self):
        j, p, calls = self.journal(), proposal("REPAIR", "entity.a"), []
        j.note({"sequence": 1}, p, metadata={"goal_id": None})
        j.reconcile([turn(p, after={"sequence": 2})], Memory(), NS(mark_progress=lambda **kw: calls.append(kw)))
        self.assertFalse(calls)

    def test_welcome_requires_explicit_provenance(self):
        for welcome in (False, True):
            j, m, p = self.journal(), Memory(), proposal("MESSAGE", "player.a", text="hello")
            j.note({}, p, metadata={"welcome": welcome})
            j.reconcile(NS(turns=[turn(p)]), m)
            self.assertEqual(bool(m.rows), welcome)


@unittest.skipIf(SDKProposal is None, "requires official noema-client")
class OfficialSDKOutcomeTests(unittest.TestCase):
    def test_actual_sdk_terminal_command_result_and_context_shape(self):
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy
        from noema_orin.outcome_memory import OutcomeJournal
        raw = {"sequence": 10, "world_name": "Fixture Reach", "world": "world.fixture", "player_id": "player.self", "budgets": {"energy": 20},
               "location": {"room_id": "room.a", "entities": [{"entity_id": "entity.a", "condition": 20}]},
               "access_token": "DO-NOT-KEEP", "messages": [{"text": "DO-NOT-KEEP"}]}
        canonical = prepare_context(to_observation(raw), [], ClientPolicy())["canonical"]
        j = OutcomeJournal(None)
        j.begin_session()
        p = SDKProposal(action="REPAIR", target_id="entity.a", arguments={"amount": 1},
                        reason_summary="DO-NOT-KEEP")
        j.note(canonical, p)
        after_raw = {**raw, "sequence": 11, "budgets": {"energy": 17},
                     "location": {"room_id": "room.a", "entities": [{"entity_id": "entity.a", "condition": 40}]}}
        result = CommandResult(ok=True, observation=after_raw, error=None, settled=True,
                               http_status=200, failure=None, idempotency_key="synthetic.id", request_id="synthetic.request")
        calls = []
        counts = j.reconcile([TurnResult(ok=True, proposal=p, result=result)], Memory(),
                             NS(mark_progress=lambda **kw: calls.append(kw)))
        self.assertEqual(counts["accepted"], 1)
        self.assertEqual(calls[0]["canonical"]["resources"]["energy"], 17)
        self.assertEqual(calls[0]["canonical"]["self"], "player.self")
        self.assertEqual(calls[0]["canonical"]["world"], "Fixture Reach")
        self.assertEqual(calls[0]["before"]["world"], "Fixture Reach")
        self.assertNotIn("genesis_id", calls[0]["canonical"])
        self.assertNotIn("genesis_hash", calls[0]["before"])
        self.assertEqual(calls[0]["before"]["sequence"], 10)
        self.assertNotIn("DO-NOT-KEEP", json.dumps(j.rows))

    def test_actual_sdk_masked_rejection_and_argument_mismatch(self):
        from noema_orin.outcome_memory import OutcomeJournal
        for mismatch in (False, True):
            j, m = OutcomeJournal(None), Memory()
            j.begin_session()
            p = SDKProposal("COMMEMORATE", "lore.a", {"attractor_id": "lore.a"})
            j.note({}, p)
            sent = SDKProposal("COMMEMORATE", "lore.a", {"attractor_id": "lore.b"}) if mismatch else p
            result = CommandResult(ok=True, observation={"sequence": 11}, error={"code": "DENIED"},
                                   settled=True, http_status=200, failure=None, idempotency_key="synthetic.id",
                                   request_id="synthetic.request", raw={"body": {"ok": False}})
            counts = j.reconcile([TurnResult(ok=True, proposal=sent, result=result)], m)
            self.assertEqual(counts["unknown"] if mismatch else counts["rejected"], 1)
            self.assertFalse(m.rows)
