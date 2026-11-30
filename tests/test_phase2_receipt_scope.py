"""Raw official-client receipt scope must be checked before durable effects."""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SDK = importlib.util.find_spec("noema_client") is not None


@unittest.skipUnless(SDK, "official client source integration profile")
class ReceiptScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.serial = 0

    def observation(self, sequence=10, condition=20):
        return {"self": "fixture.player", "world_id": "fixture.world", "genesis_id": "fixture.genesis",
                "sequence": sequence, "cycle": 1,
                "resources": {"energy": 20, "attention": 20, "compute": 20, "storage": 10},
                "organizations": [], "open_contracts": [], "scars": [],
                "location": {"room_id": "fixture.room", "name": "Fixture room", "exits": [], "entities": [
                    {"entity_id": "fixture.target", "entity_type": "INFRASTRUCTURE", "infra_type": "relay", "condition": condition}]},
                "affordances": [{"action": "REPAIR", "target_id": "fixture.target", "available": True, "requires": {"energy": 1}},
                                {"action": "WAIT", "available": True, "requires": {}}]}

    def adapter(self):
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for
        self.serial += 1
        root = self.root / str(self.serial)
        mind = root / "mind"
        mind.mkdir(parents=True)
        (mind / "charter.json").write_text(json.dumps({"schema_version": 1, "charter_version": 1,
            "enabled": True, "role": "custodian", "player_id": "fixture.player",
            "world_id": "fixture.world", "genesis_id": "fixture.genesis"}))
        adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture")
        adapter.health.role = "Fixture-custodian"
        spec = role_for("custodian")
        adapter.allowed = frozenset(spec["allow"])
        adapter.verbs = set(spec["verbs"])
        adapter.default_args = dict(spec.get("args") or {})
        adapter.supply = set(spec.get("supply") or ())
        adapter.builds = tuple(spec.get("builds") or ())
        adapter.focus_tracks = tuple(spec.get("focus_tracks") or ())
        adapter.explorer = False
        adapter.configure_phase2(root=root, mind=mind, controller_id="fixture.controller", profile="hosted", protocol="1")
        self.addCleanup(adapter._detach_phase2)
        with patch.object(adapter, "_chat", side_effect=AssertionError("deterministic fixture")), contextlib.redirect_stdout(io.StringIO()):
            proposal = adapter.decide({"canonical": self.observation()})
        self.assertEqual(proposal.action, "REPAIR")
        return adapter, proposal

    def report(self, proposal, after):
        from noema_client.types import CommandResult, PlayReport, TurnResult
        result = CommandResult(ok=True, observation=after, error=None, settled=True, http_status=200,
                               failure=None, idempotency_key="fixture.key", request_id="fixture.request")
        return PlayReport([TurnResult(ok=True, proposal=proposal, result=result)])

    def assert_rejected_then_correct(self, changes):
        adapter, proposal = self.adapter()
        journal = adapter.outcome_journal
        projects = adapter.shared_projects
        after = self.observation(11, 100)
        after.update(changes)
        with patch.object(adapter.memory, "remember", wraps=adapter.memory.remember) as remember, \
                patch.object(adapter.agenda_manager, "mark_progress", wraps=adapter.agenda_manager.mark_progress) as progress:
            counts = adapter.reconcile_phase2(self.report(proposal, after))
            self.assertEqual(counts["project_contributions"], 0, changes)
            self.assertEqual(projects.snapshot()["contributions"], 0)
            self.assertEqual(projects.snapshot()["completed"], 0)
            self.assertEqual(journal.rows[0]["status"], "unknown")
            self.assertEqual(journal.processed, [])
            self.assertEqual(journal.counters["accepted"], 0)
            remember.assert_not_called()
            progress.assert_not_called()
            self.assertFalse(any(step.status == "done" for step in
                                 adapter.agenda_manager.steps + adapter.agenda_manager.receipt_steps))
            persisted = json.loads(journal.path.read_text())
            self.assertEqual(persisted["pending"][0]["status"], "unknown")
            self.assertEqual(persisted["processed"], [])
        correct = self.report(proposal, self.observation(11, 100))
        self.assertEqual(adapter.reconcile_phase2(correct)["project_contributions"], 1)
        self.assertEqual(journal.rows[0]["status"], "accepted")
        self.assertEqual(adapter.reconcile_phase2(correct)["project_contributions"], 0)
        self.assertEqual(projects.snapshot()["contributions"], 1)
        self.assertEqual(projects.snapshot()["completed"], 1)

    def test_each_explicit_local_namespace_conflict_is_not_substituted(self):
        for field, value in (("profile", "offline-spark"), ("protocol", "2"),
                             ("protocol_version", "2"), ("controller_id", "fixture.other")):
            with self.subTest(field=field):
                self.assert_rejected_then_correct({field: value})

    def test_explicit_invalid_namespace_types_are_not_absence(self):
        for field in ("profile", "protocol", "protocol_version", "controller_id"):
            for value in (None, True, 1, [], {}):
                with self.subTest(field=field, value=value):
                    self.assert_rejected_then_correct({field: value})

    def test_all_observed_identity_alias_conflicts_are_rejected(self):
        for field in ("world_id", "world", "genesis_id", "genesis_hash", "self", "player_id"):
            with self.subTest(field=field):
                self.assert_rejected_then_correct({field: "fixture.other"})

    def test_next_journal_before_fallback_retains_explicit_scope_conflicts(self):
        from noema_client.types import ActionProposal
        for field, value in (("profile", "offline-spark"), ("protocol", "2"),
                             ("protocol_version", "2"), ("controller_id", "fixture.other")):
            with self.subTest(field=field):
                adapter, proposal = self.adapter()
                later = self.observation(11, 100)
                later[field] = value
                adapter.outcome_journal.note(later, ActionProposal(action="WAIT"))
                with patch.object(adapter.agenda_manager, "mark_progress") as progress:
                    counts = adapter.reconcile_phase2(self.report(proposal, None))
                    self.assertEqual(counts["project_contributions"], 0)
                    self.assertEqual(adapter.outcome_journal.rows[0]["status"], "unknown")
                    self.assertEqual(adapter.outcome_journal.processed, [])
                    self.assertEqual(adapter.shared_projects.snapshot()["completed"], 0)
                    progress.assert_not_called()
                correct = self.report(proposal, self.observation(11, 100))
                self.assertEqual(adapter.reconcile_phase2(correct)["project_contributions"], 1)
                self.assertEqual(adapter.reconcile_phase2(correct)["project_contributions"], 0)

    def test_rejected_raw_scope_cannot_write_semantic_welcome_marker(self):
        from noema_client.types import ActionProposal
        adapter, _ = self.adapter()
        journal = adapter.outcome_journal
        journal.begin_session()
        proposal = ActionProposal(action="MESSAGE", target_id="fixture.newcomer",
                                  arguments={"recipient_id": "fixture.newcomer", "text": "Welcome"})
        journal.note(self.observation(), proposal, metadata={"welcome": True})
        self.assertEqual(journal.rows[0]["markers"], [["fixture.newcomer", "welcomed", None]])
        after = self.observation(11)
        after["profile"] = "offline-spark"
        report = self.report(proposal, after)
        self.assertEqual(adapter.reconcile_phase2(report)["accepted"], 0)
        self.assertEqual(adapter.memory.db.execute("SELECT count(*) FROM facts WHERE kind='welcomed'").fetchone()[0], 0)
        self.assertEqual(journal.rows[0]["status"], "unknown")
        correct = self.report(proposal, self.observation(11))
        self.assertEqual(adapter.reconcile_phase2(correct)["markers"], 1)
        self.assertEqual(adapter.reconcile_phase2(correct)["markers"], 0)
        self.assertEqual(adapter.memory.db.execute("SELECT count(*) FROM facts WHERE kind='welcomed'").fetchone()[0], 1)

    def test_conflicting_raw_scope_never_labels_transition_accepted(self):
        adapter, proposal = self.adapter()
        transition_log = Mock()
        after = self.observation(11, 100)
        after["protocol_version"] = "2"
        with patch.object(adapter, "transition_log", transition_log):
            rejected = adapter.reconcile_phase2(self.report(proposal, after))
            self.assertEqual(rejected["accepted"], 0)
            transition_log.record_outcomes.assert_not_called()
            self.assertEqual(adapter.outcome_journal.processed, [])
            correct = self.report(proposal, self.observation(11, 100))
            self.assertEqual(adapter.reconcile_phase2(correct)["project_contributions"], 1)
            transition_log.record_outcomes.assert_called_once_with(correct, validated_turns=frozenset({0}))
            self.assertEqual(adapter.reconcile_phase2(correct)["project_contributions"], 0)
            self.assertEqual(adapter.outcome_journal.counters["accepted"], 1)
            self.assertEqual(adapter.shared_projects.snapshot()["contributions"], 1)

    def test_absent_or_matching_local_metadata_remains_compatible(self):
        for metadata in ({}, {"profile": "hosted", "protocol": "1", "protocol_version": "1",
                              "controller_id": "fixture.controller"}):
            with self.subTest(metadata=metadata):
                adapter, proposal = self.adapter()
                after = self.observation(11, 100)
                after.update(metadata)
                self.assertEqual(adapter.reconcile_phase2(self.report(proposal, after))["project_contributions"], 1)
                self.assertEqual(adapter.shared_projects.snapshot()["completed"], 1)


if __name__ == "__main__":
    unittest.main()
