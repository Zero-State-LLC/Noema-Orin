"""A refused journal admission cannot commit local proposal-side effects."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from noema_orin.memory import WorldMap, claim_scope
from noema_orin.outcome_memory import OutcomeJournal

try:
    from noema_client.runner import Runner
    from noema_client.types import ActionProposal
except ImportError:
    Runner = None


CANONICAL = {
    "self": "player.worker", "sequence": 50, "cycle": 4,
    "world": "world.fixture", "world_id": "world.fixture", "genesis_id": "genesis.fixture",
    "identity_schema": "noema.observation-identity/1", "profile": "hosted", "protocol": "agent-protocol/v1",
    "player_id": "player.worker", "controller_id": "ctrl.worker",
    "location": {"room_id": "room.fixture", "exits": [],
                 "entities": [{"entity_id": "infra.target", "condition": 20}]},
    "resources": {"energy": 50, "attention": 8, "compute": 40, "storage": 10},
    "available_actions": ["LOOK", "WAIT", "REPAIR"],
}


class RejectCommit:
    def __init__(self, db):
        self.db = db

    def __getattr__(self, name):
        return getattr(self.db, name)

    def __enter__(self):
        return self.db.__enter__()

    def __exit__(self, *args):
        return self.db.__exit__(*args)

    def commit(self):
        raise sqlite3.OperationalError("injected claim commit failure")


@unittest.skipIf(Runner is None, "needs the official noema-client Runner")
class JournalAdmissionFenceTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.orin_adapter import CycleWait, OrinAdapter

        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.mind = Path(scratch.name)
        self.adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture")
        self.adapter.cycle_wait = CycleWait(False, 0, 0)
        self.journal = self.adapter.outcome_journal = OutcomeJournal(self.mind)
        self.journal.begin_session()
        self.map = self.adapter.world_map = WorldMap(self.mind)
        self.addCleanup(self.map.close)
        self.peer = WorldMap(self.mind)
        self.addCleanup(self.peer.close)
        self.gateway = Mock()
        self.gateway.send_command.return_value = SimpleNamespace(
            ok=True, error=None, failure=None, observation=CANONICAL, world_status="ACTIVE",
        )
        self.runner = Runner(self.gateway, self.adapter)
        self.runner.ingest(CANONICAL, world_status="ACTIVE")

    def run_turn(self, proposal):
        with patch.object(self.adapter, "_menu", return_value=[]), \
                patch.object(self.adapter, "_plan", return_value=proposal), redirect_stdout(StringIO()):
            return self.runner.turn()

    def claims(self):
        return self.peer.db.execute(
            "SELECT scope, target_id, member, action, claimed_seq, expires_seq "
            "FROM scoped_cohort_claims ORDER BY scope, target_id"
        ).fetchall()

    def test_late_refusal_does_not_spend_forced_wait_or_turn_credit(self):
        from noema_orin.orin_adapter import CycleWait

        self.adapter.cycle_wait = CycleWait(True, 0, 0)
        with patch.object(self.journal, "note", return_value=None) as note:
            stopped = self.run_turn(ActionProposal(action="LOOK"))
        self.assertEqual((stopped.stopped, stopped.reason), (True, "no_proposal"))
        self.assertEqual(note.call_args.args[1].action, "WAIT")
        self.assertEqual((self.adapter._cw_turns, self.adapter._cw_forced), (0, 0))
        self.assertEqual(self.adapter.stats_cycle_wait, {})
        self.assertIsNone(self.adapter._cw_sent)
        self.assertTrue(self.adapter.outcome_capacity_declined)
        self.gateway.send_command.assert_not_called()

        sent = self.run_turn(ActionProposal(action="LOOK"))
        self.assertTrue(sent.ok)
        self.assertEqual((self.adapter._cw_turns, self.adapter._cw_forced), (1, 1))
        self.assertEqual(self.adapter.stats_cycle_wait, {"forced": 1})
        self.assertFalse(self.adapter.outcome_capacity_declined)
        self.gateway.send_command.assert_called_once_with("WAIT", {})

    def test_corrupt_checkpoint_stops_sdk_before_planning_or_a_fallback_wait(self):
        original = b'{"pending":'
        self.journal.path.write_bytes(original)
        self.adapter.outcome_journal = OutcomeJournal(self.mind)
        self.adapter.outcome_journal.begin_session()
        with patch.object(self.adapter, "_plan", return_value=ActionProposal(action="REPAIR", target_id="infra.target")) as plan, \
                redirect_stdout(StringIO()):
            stopped = self.runner.turn()
        self.assertEqual((stopped.stopped, stopped.reason), (True, "no_proposal"))
        self.assertTrue(self.adapter.outcome_capacity_declined)
        plan.assert_not_called()
        self.gateway.send_command.assert_not_called()
        self.assertEqual(self.journal.path.read_bytes(), original)

    def test_phase2_preflight_leaves_other_scoped_stores_untouched_if_journal_is_unreadable(self):
        from noema_orin.scope import PersistenceScope

        scope = PersistenceScope.from_canonical(
            CANONICAL, profile="hosted", protocol="agent-protocol/v1", controller_id="ctrl.worker",
        )
        mind = scope.private_path(self.mind)
        mind.mkdir(parents=True)
        original = b'{"pending":'
        path = mind / "outcome-journal.json"
        path.write_bytes(original)
        self.adapter.configure_phase2(root=self.mind, mind=self.mind, controller_id=scope.controller_id,
                                      profile=scope.profile, protocol=scope.protocol)
        with redirect_stdout(StringIO()):
            stopped = self.runner.turn()
        self.assertEqual((stopped.stopped, stopped.reason), (True, "no_proposal"))
        self.assertEqual(self.adapter.phase2_state, "persistence_unavailable")
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(mind.iterdir()), [path])
        self.gateway.send_command.assert_not_called()

    def test_phase2_refuses_copied_checkpoint_with_contrary_resident_identity(self):
        from noema_orin.scope import PersistenceScope

        scope = PersistenceScope.from_canonical(
            CANONICAL, profile="hosted", protocol="agent-protocol/v1", controller_id="ctrl.worker",
        )
        foreign = {**CANONICAL, "self": "player.other", "player_id": "player.other"}
        foreign_scope = PersistenceScope.from_canonical(
            foreign, profile=scope.profile, protocol=scope.protocol, controller_id=scope.controller_id,
        )
        other = OutcomeJournal(foreign_scope.private_path(self.mind))
        other.begin_session()
        other.note(foreign, ActionProposal(action="REPAIR", target_id="infra.target"))
        raw = other.path.read_bytes()
        mind = scope.private_path(self.mind)
        mind.mkdir(parents=True)
        path = mind / other.path.name
        path.write_bytes(raw)
        self.adapter.configure_phase2(root=self.mind, mind=self.mind, controller_id=scope.controller_id,
                                      profile=scope.profile, protocol=scope.protocol)
        with redirect_stdout(StringIO()):
            stopped = self.runner.turn()
        self.assertEqual((stopped.stopped, stopped.reason), (True, "no_proposal"))
        self.assertEqual(self.adapter.phase2_state, "persistence_unavailable")
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(list(mind.iterdir()), [path])
        self.gateway.send_command.assert_not_called()

    def test_phase2_checks_explicit_namespace_conflicts_before_rolling_the_checkpoint(self):
        from noema_orin.scope import PersistenceScope

        scope = PersistenceScope.from_canonical(
            CANONICAL, profile="hosted", protocol="agent-protocol/v1", controller_id="ctrl.worker",
        )
        namespace_fields = ("controller_id", "profile", "protocol", "protocol_version")
        current = {k: v for k, v in CANONICAL.items() if k not in namespace_fields}
        for field in namespace_fields:
            for abandoned in (False, True):
                with self.subTest(field=field, abandoned=abandoned):
                    root = self.mind / field / str(abandoned)
                    mind = scope.private_path(root)
                    journal = OutcomeJournal(mind)
                    journal.begin_session()
                    journal.note({**current, field: "different"}, ActionProposal(action="REPAIR", target_id="infra.target"))
                    if abandoned:
                        journal.begin_session()
                    checkpoint = journal.path.read_bytes()
                    self.adapter.configure_phase2(root=root, mind=root, controller_id=scope.controller_id,
                                                  profile=scope.profile, protocol=scope.protocol)
                    with redirect_stdout(StringIO()):
                        self.assertFalse(self.adapter._bind_phase2(current))
                    self.assertEqual(self.adapter.phase2_state, "persistence_unavailable")
                    self.assertEqual(journal.path.read_bytes(), checkpoint)
                    self.assertEqual(list(mind.iterdir()), [journal.path])

    def test_phase2_cannot_bind_when_the_session_checkpoint_write_fails(self):
        from noema_orin.scope import PersistenceScope

        scope = PersistenceScope.from_canonical(
            CANONICAL, profile="hosted", protocol="agent-protocol/v1", controller_id="ctrl.worker",
        )
        journal = OutcomeJournal(scope.private_path(self.mind))
        journal.begin_session()
        journal.note(CANONICAL, ActionProposal(action="REPAIR", target_id="infra.target"))
        checkpoint = journal.path.read_bytes()
        self.adapter.configure_phase2(root=self.mind, mind=self.mind, controller_id=scope.controller_id,
                                      profile=scope.profile, protocol=scope.protocol)
        with patch.object(OutcomeJournal, "_save", side_effect=OSError("read-only fixture")):
            self.assertFalse(self.adapter._bind_phase2(CANONICAL))
        self.assertIsNone(self.adapter.persistence_scope)
        self.assertEqual(self.adapter.phase2_state, "persistence_unavailable")
        self.assertEqual(journal.path.read_bytes(), checkpoint)

    def test_resident_and_maintenance_stop_without_play_if_the_new_session_cannot_be_written(self):
        import errno
        import json
        import tempfile

        from noema_orin.players import main

        native_mkstemp = tempfile.mkstemp

        def readonly_checkpoint(*args, **kwargs):
            if kwargs.get("prefix") == ".outcomes-":
                raise OSError(errno.EROFS, "read-only fixture")
            return native_mkstemp(*args, **kwargs)

        for member, role in (("m01", "custodian"), ("maint", "maintenance")):
            with self.subTest(member=member), TemporaryDirectory() as scratch:
                root = Path(scratch)
                (root / "roles.tsv").write_text(f"{member}\t{role}\n")
                journal = OutcomeJournal(root / member / "mind")
                journal.begin_session()
                journal.note(CANONICAL, ActionProposal(action="REPAIR", target_id="infra.target"))
                checkpoint = journal.path.read_bytes()
                client = Mock()
                client._credential = object()
                log = StringIO()
                with patch("noema_client.client.NoemaClient", return_value=client), \
                        patch("noema_orin.embedder.default_embedder", return_value=None), \
                        patch("noema_orin.outcome_memory.tempfile.mkstemp", side_effect=readonly_checkpoint), \
                        patch("signal.signal"), redirect_stdout(log):
                    self.assertEqual(main(["--root", scratch, "--member", member]), 3)
                client.play.assert_not_called()
                client.close.assert_called_once_with()
                self.assertEqual(json.loads(log.getvalue().splitlines()[-1])["status"], "OUTCOME_JOURNAL_UNAVAILABLE")
                self.assertEqual(journal.path.read_bytes(), checkpoint)

    def test_refused_reservation_preserves_fresh_owned_and_expired_peer_lease_rows(self):
        namespace = claim_scope(CANONICAL)
        proposal = ActionProposal(action="REPAIR", target_id="infra.target")
        for owner, ttl in [(None, 0), ("player.worker", 80), ("player.peer", 5)]:
            with self.subTest(prior_owner=owner):
                self.map.release_claim("infra.target", scope=namespace)
                if owner:
                    self.assertTrue(self.map.claim_target(
                        "infra.target", owner, "RESTORE", 11, ttl=ttl, scope=namespace,
                    ))
                before = self.claims()
                seen_at_reservation = []

                def refuse(*_args, **_kwargs):
                    seen_at_reservation.append(self.claims())
                    return None

                with patch.object(self.journal, "note", side_effect=refuse) as note:
                    stopped = self.run_turn(proposal)
                self.assertEqual((stopped.stopped, stopped.reason), (True, "no_proposal"))
                self.assertEqual(note.call_args.args[1].action, "REPAIR")
                self.assertEqual(seen_at_reservation, [before])
                self.assertEqual(self.claims(), before)
        self.gateway.send_command.assert_not_called()

    def test_peer_owned_current_lease_selects_and_journals_wait(self):
        namespace = claim_scope(CANONICAL)
        self.assertTrue(self.map.claim_target("infra.target", "player.peer", "RESTORE", 45, ttl=8, scope=namespace))
        before = self.claims()
        result = self.run_turn(ActionProposal(action="REPAIR", target_id="infra.target"))
        self.assertTrue(result.ok)
        self.gateway.send_command.assert_called_once_with("WAIT", {})
        self.assertEqual(self.claims(), before)
        self.assertEqual([row["action"] for row in self.journal.rows], ["WAIT"])

    def test_commit_failure_after_durable_receipt_refuses_send_and_preserves_unknown(self):
        namespace = claim_scope(CANONICAL)
        self.assertTrue(self.map.claim_target(
            "infra.target", "player.worker", "RESTORE", 40, ttl=20, scope=namespace,
        ))
        before = self.claims()
        self.map.db = RejectCommit(self.map.db)
        with self.assertRaisesRegex(sqlite3.OperationalError, "injected claim commit failure"):
            self.run_turn(ActionProposal(action="REPAIR", target_id="infra.target"))
        self.gateway.send_command.assert_not_called()
        self.assertEqual(self.claims(), before)
        restored, = OutcomeJournal(self.mind).rows
        self.assertEqual((restored["action"], restored["target_id"], restored["status"]),
                         ("REPAIR", "infra.target", "unknown"))
        self.assertEqual(self.adapter.turn_log, [])
