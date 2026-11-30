"""Actual adapter and journal integration, not SDK/live activation qualification."""
import contextlib
import importlib.util
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SDK = importlib.util.find_spec("noema_client") is not None


@unittest.skipUnless(SDK, "official client source integration profile")
class Phase2SharedProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def observation(self, player="fixture.player", sequence=10, condition=20):
        return {"self": player, "world_id": "fixture.world", "genesis_id": "fixture.genesis",
                "sequence": sequence, "cycle": 1,
                "resources": {"energy": 20, "attention": 20, "compute": 20, "storage": 10},
                "organizations": [], "open_contracts": [], "scars": [],
                "location": {"room_id": "fixture.room", "name": "Fixture room", "exits": [], "entities": [
                    {"entity_id": "fixture.target", "entity_type": "INFRASTRUCTURE", "infra_type": "relay",
                     "condition": condition}]},
                "affordances": [
                    {"action": "REPAIR", "target_id": "fixture.target", "available": True, "requires": {"energy": 1}},
                    {"action": "INSPECT", "target_id": "fixture.room", "available": True, "requires": {"energy": 1}},
                    {"action": "WAIT", "available": True, "requires": {}}]}

    def adapter(self, member="m01", role="custodian", root=None):
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        root = self.root if root is None else root
        player = "fixture.player." + member
        mind = root / member / "mind"
        mind.mkdir(parents=True)
        (mind / "charter.json").write_text(json.dumps({
            "schema_version": 1, "charter_version": 1, "enabled": True,
            "role": role, "player_id": player, "world_id": "fixture.world", "genesis_id": "fixture.genesis"}))
        adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture")
        adapter.health.role = "Fixture-" + role
        spec = role_for(role)
        adapter.allowed = frozenset(spec["allow"])
        adapter.verbs = set(spec["verbs"])
        adapter.default_args = dict(spec.get("args") or {})
        adapter.supply = set(spec.get("supply") or ())
        adapter.builds = tuple(spec.get("builds") or ())
        adapter.focus_tracks = tuple(spec.get("focus_tracks") or ())
        adapter.explorer = role == "surveyor"
        adapter.configure_phase2(root=root, mind=mind, controller_id=member, profile="hosted", protocol="1")
        self.addCleanup(adapter._detach_phase2)
        return adapter, self.observation(player=player)

    def decide(self, adapter, observation):
        with patch.object(adapter, "_chat", side_effect=AssertionError("fixture must remain deterministic")), contextlib.redirect_stdout(io.StringIO()):
            return adapter.decide({"canonical": observation})

    def projects(self, adapter):
        self.assertIsNotNone(getattr(adapter, "shared_projects", None),
                             "actual Phase II adapter must attach scoped shared projects")
        return adapter.shared_projects

    def reconcile(self, adapter, report):
        hook = getattr(adapter, "reconcile_phase2", None)
        self.assertTrue(callable(hook), "actual journal reconciliation must publish accepted project benefit")
        return hook(report)

    def report(self, proposal, after, *, ok=True, settled=True):
        from noema_client.types import CommandResult, PlayReport, TurnResult

        result = CommandResult(ok=ok, observation=after, error=None if ok else {"code": "BUDGET_EXCEEDED"},
                               settled=settled, http_status=200 if ok else 400, failure=None,
                               idempotency_key="fixture.key", request_id="fixture.request")
        return PlayReport([TurnResult(ok=ok, proposal=proposal, result=result)])

    def test_callback_storage_failure_retry_never_loses_or_duplicates_contribution(self):
        for failure_point in ("before_commit", "after_commit"):
            with self.subTest(failure_point=failure_point):
                adapter, before = self.adapter(root=self.root / failure_point)
                proposal = self.decide(adapter, before)
                projects = self.projects(adapter)
                after = self.observation(player=before["self"], sequence=11, condition=100)
                report = self.report(proposal, after)
                if failure_point == "before_commit":
                    projects.db.execute("CREATE TRIGGER fail_project BEFORE INSERT ON civic_projects_v1 BEGIN SELECT RAISE(ABORT, 'fixture storage failure'); END")
                    with self.assertRaises(sqlite3.IntegrityError):
                        self.reconcile(adapter, report)
                    projects.db.execute("DROP TRIGGER fail_project")
                    self.assertEqual(projects.snapshot()["contributions"], 0)
                else:
                    original = projects.record_outcome

                    def commit_then_lose_ack(*args, **kwargs):
                        self.assertTrue(original(*args, **kwargs))
                        raise OSError("fixture post-commit acknowledgement loss")

                    with patch.object(projects, "record_outcome", side_effect=commit_then_lose_ack), self.assertRaises(OSError):
                        self.reconcile(adapter, report)
                    self.assertEqual(projects.snapshot()["contributions"], 1)
                self.assertFalse(projects.db.in_transaction)
                retry = self.reconcile(adapter, report)
                self.assertEqual(retry["project_contributions"], int(failure_point == "before_commit"))
                self.assertEqual(adapter.outcome_journal.rows[0]["status"], "accepted")
                self.assertEqual(projects.snapshot()["contributions"], 1)
                self.assertEqual(projects.snapshot()["completed"], 1)
                self.assertEqual(self.reconcile(adapter, report)["project_contributions"], 0)
                self.assertEqual(projects.snapshot()["contributions"], 1)

    def test_remote_public_need_independently_routes_one_legal_move_then_fresh_repair(self):
        surveyor, remote = self.adapter("m01", "surveyor")
        surveyor.health.role = "Perigee-surveyor"
        remote["location"]["room_id"] = "room.remote"
        remote["location"]["exits"] = [{"to_room_id": "room.here", "direction": "west"}]
        remote["affordances"] = [{"action": "INSPECT", "target_id": "room.remote", "available": True,
                                  "requires": {"energy": 1}}, {"action": "WAIT", "available": True}]
        self.decide(surveyor, remote)
        shared_id = self.projects(surveyor).current_rows()[0]["project_id"]
        custodian, here = self.adapter("m02", "custodian")
        here["sequence"] = 11
        here["location"] = {"room_id": "room.here", "name": "Here", "entities": [],
                            "exits": [{"to_room_id": "room.remote", "direction": "east"}]}
        here["affordances"] = [{"action": "MOVE", "target_id": "east", "available": True,
                                "requires": {"energy": 2}}, {"action": "WAIT", "available": True}]
        move = self.decide(custodian, here)
        self.assertEqual(move.action, "MOVE", "remote observed need must permit one current legal routing step")
        self.assertEqual(move.target_id, "east")
        self.assertEqual(len(custodian.outcome_journal.rows), 1)
        self.assertEqual(custodian.outcome_journal.rows[0]["action"], "MOVE")
        self.assertEqual(self.projects(custodian).current_rows()[0]["project_id"], shared_id)
        self.assertEqual(self.projects(custodian).snapshot()["completed"], 0)
        arrival = self.observation(player=here["self"], sequence=12, condition=20)
        arrival["location"]["room_id"] = "room.remote"
        repair = self.decide(custodian, arrival)
        self.assertEqual(repair.action, "REPAIR")
        self.assertEqual(repair.target_id, "fixture.target")
        self.assertEqual(self.projects(custodian).snapshot()["contributions"], 0)

    def test_remote_handoff_requires_current_exit_legal_affordable_move_and_live_need(self):
        for index, blocked in enumerate(("missing_exit", "unavailable_move", "insufficient_energy", "expired_need")):
            with self.subTest(blocked=blocked):
                root = self.root / str(index)
                surveyor, remote = self.adapter("m01", "surveyor", root=root)
                remote["location"]["room_id"] = "room.remote"
                self.decide(surveyor, remote)
                custodian, here = self.adapter("m02", "custodian", root=root)
                here["sequence"] = 200 if blocked == "expired_need" else 11
                here["location"] = {"room_id": "room.here", "entities": [],
                                    "exits": [{"to_room_id": "room.remote", "direction": "east"}]}
                here["affordances"] = [{"action": "MOVE", "target_id": "east", "available": True,
                                        "requires": {"energy": 2}}, {"action": "WAIT", "available": True}]
                self.assertTrue(custodian._bind_phase2(here))
                custodian.world_map.observe("room.here", "Old known edge", 10, ["room.remote"], ["MOVE"])
                if blocked == "missing_exit":
                    here["location"]["exits"] = []
                elif blocked == "unavailable_move":
                    here["affordances"][0]["available"] = False
                elif blocked == "insufficient_energy":
                    here["resources"]["energy"] = 0
                proposal = self.decide(custodian, here)
                self.assertTrue(proposal is None or proposal.action in ("WAIT", "LOOK"))
                self.assertEqual(self.projects(custodian).snapshot()["completed"], 0)
                self.assertEqual(self.projects(custodian).snapshot()["contributions"], 0)

    def test_actual_adapter_cross_role_shared_target_private_store_separation(self):
        surveyor, first = self.adapter("m01", "surveyor")
        self.assertIsNotNone(self.decide(surveyor, first))
        first_projects = self.projects(surveyor)
        self.assertEqual(len(first_projects.current_rows()), 1)
        project_id = first_projects.current_rows()[0]["project_id"]
        surveyor.memory.remember("private surveyor sentinel", kind="fact", room="fixture.room", sequence=10)
        custodian, second = self.adapter("m02", "custodian")
        repair = self.decide(custodian, second)
        self.assertEqual(repair.action, "REPAIR")
        self.assertEqual(repair.target_id, "fixture.target")
        second_projects = self.projects(custodian)
        self.assertEqual(second_projects.current_rows()[0]["project_id"], project_id)
        self.assertEqual(second_projects.current_rows()[0]["roles"], ["custodian", "surveyor"])
        self.assertNotEqual(surveyor.mind_dir, custodian.mind_dir)
        self.assertNotEqual(surveyor.outcome_journal.path, custodian.outcome_journal.path)
        self.assertEqual(custodian.memory.recall("private surveyor sentinel"), [])
        self.assertEqual(second_projects.snapshot()["contributions"], 0)

    def test_actual_accepted_journal_receipt_drives_exact_once_shared_benefit(self):
        adapter, before = self.adapter()
        proposal = self.decide(adapter, before)
        self.assertEqual(proposal.action, "REPAIR")
        projects = self.projects(adapter)
        self.assertEqual(len(adapter.outcome_journal.rows), 1)
        after = self.observation(player=before["self"], sequence=11, condition=100)
        report = self.report(proposal, after)
        peer, peer_observation = self.adapter("m02", "surveyor")
        self.decide(peer, self.observation(player=peer_observation["self"], sequence=11, condition=100))
        self.assertEqual(self.projects(peer).snapshot()["restored_observed"], 1)
        self.assertEqual(self.projects(peer).snapshot()["contributions"], 0)
        counts = self.reconcile(adapter, report)
        self.assertEqual(counts["project_contributions"], 1)
        self.assertEqual(adapter.outcome_journal.rows[0]["status"], "accepted")
        self.assertEqual(projects.snapshot()["contributions"], 1)
        self.assertEqual(projects.snapshot()["completed"], 1)
        self.assertEqual(self.reconcile(adapter, report)["project_contributions"], 0)
        self.assertEqual(projects.snapshot()["contributions"], 1)
        restarted, observation = self.adapter("m03", "surveyor")
        self.decide(restarted, self.observation(player=observation["self"], sequence=12, condition=100))
        self.assertEqual(self.projects(restarted).snapshot()["contributions"], 1)
        self.assertEqual(self.projects(restarted).snapshot()["completed"], 1)

    def test_unknown_rejected_missing_or_wrong_target_evidence_never_completes(self):
        for index, case in enumerate(("unknown", "settled_none", "rejected", "no_benefit", "other_target", "other_player", "missing_genesis", "missing_entity", "wrong_proposal", "stale_sequence")):
            with self.subTest(case=case):
                adapter, before = self.adapter(root=self.root / str(index))
                proposal = self.decide(adapter, before)
                self.assertEqual(proposal.action, "REPAIR")
                projects = self.projects(adapter)
                after = self.observation(player=before["self"], sequence=11, condition=100)
                if case == "no_benefit":
                    after["location"]["entities"][0]["condition"] = 20
                elif case == "other_target":
                    after["location"]["entities"][0]["entity_id"] = "fixture.unrelated"
                elif case == "other_player":
                    after["self"] = "fixture.other.player"
                elif case == "missing_genesis":
                    after.pop("genesis_id")
                elif case == "missing_entity":
                    after["location"]["entities"] = []
                elif case == "wrong_proposal":
                    from noema_client.types import ActionProposal
                    proposal = ActionProposal(action="REPAIR", target_id="fixture.unrelated")
                elif case == "stale_sequence":
                    after["sequence"] = before["sequence"]
                settled = None if case == "settled_none" else case != "unknown"
                report = self.report(proposal, after, ok=case != "rejected", settled=settled)
                self.assertEqual(self.reconcile(adapter, report)["project_contributions"], 0)
                self.assertEqual(projects.snapshot()["contributions"], 0)
                self.assertEqual(projects.snapshot()["completed"], 0)

    def test_missing_scope_or_unapproved_charter_never_publishes_shared_need(self):
        adapter, observation = self.adapter("m01", "custodian")
        missing = {key: value for key, value in observation.items() if key != "genesis_id"}
        self.assertIsNone(self.decide(adapter, missing))
        self.assertIsNone(getattr(adapter, "shared_projects", None))
        self.assertIsNone(adapter.memory)
        (self.root / "m01" / "mind" / "charter.json").unlink()
        self.assertIsNone(self.decide(adapter, observation))
        shared = getattr(adapter, "shared_projects", None)
        if shared is not None:
            self.assertEqual(shared.current_rows(), [])

    def test_later_observation_restoration_alone_does_not_invent_contribution(self):
        adapter, before = self.adapter("m01", "surveyor")
        self.decide(adapter, before)
        projects = self.projects(adapter)
        restored = self.observation(player=before["self"], sequence=11, condition=100)
        self.decide(adapter, restored)
        self.assertEqual(projects.snapshot()["restored_observed"], 1)
        self.assertEqual(projects.snapshot()["contributions"], 0)
        self.assertEqual(projects.snapshot()["completed"], 0)


if __name__ == "__main__":
    unittest.main()
