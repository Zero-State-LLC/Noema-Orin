"""Session entry and scope-change gates through real Controller interfaces."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import noema_client.client
except ImportError:
    CLIENT_AVAILABLE = False
else:
    CLIENT_AVAILABLE = True


@unittest.skipUnless(CLIENT_AVAILABLE, "official client required")
class Phase2SessionTests(unittest.TestCase):
    def test_mid_session_scope_change_stops_before_rebinding_report_owner(self):
        from noema_orin.orin_adapter import OrinAdapter
        from noema_client.types import ActionProposal, CommandResult, PlayReport, TurnResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mind = root / "m01" / "mind"
            mind.mkdir(parents=True)
            (mind / "charter.json").write_text(json.dumps({
                "schema_version": 1, "charter_version": 1, "enabled": True,
                "role": "custodian", "player_id": "fixture.player",
                "world_id": "fixture.world", "genesis_id": "fixture.genesis"}))
            adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture")
            adapter.health.role = "Fixture-custodian"
            adapter.allowed = frozenset({"WAIT", "LOOK"})
            adapter.verbs = {"REPAIR"}
            adapter.configure_phase2(root=root, mind=mind, controller_id="m01", profile="hosted", protocol="1")
            old = {"world_id": "fixture.world", "genesis_id": "fixture.genesis", "self": "fixture.player",
                   "sequence": 1, "cycle": 1,
                   "resources": {"energy": 20, "attention": 20, "compute": 20, "storage": 10},
                   "location": {"room_id": "fixture.room", "exits": []},
                   "affordances": [{"action": "WAIT", "available": True}]}
            self.assertTrue(adapter._bind_phase2(old))
            adapter._update_charter(old, "custodian")
            self.assertIsNotNone(adapter.active_charter, "fixture must carry a matching approved charter")
            self.addCleanup(adapter._detach_phase2)
            old_journal, old_memory = adapter.outcome_journal, adapter.memory
            old_scope, old_path = adapter.persistence_scope, adapter.mind_dir
            begin = getattr(adapter, "begin_phase2_session", None)
            self.assertTrue(callable(begin), "Phase II must pin a report owner before client.play")
            begin()
            with patch.object(adapter, "_plan", return_value=ActionProposal(action="WAIT")), patch.object(adapter, "_chat", side_effect=AssertionError("fixture must not infer")), contextlib.redirect_stdout(io.StringIO()):
                action = adapter.decide({"canonical": old})
            self.assertIsNotNone(action, "first actual turn establishes the report owner's scope")
            self.assertEqual(action.action, "WAIT")
            self.assertEqual(len(old_journal.rows), 1)
            after = {**old, "sequence": 2}
            report = PlayReport([TurnResult(ok=True, proposal=action, result=CommandResult(
                ok=True, observation=after, error=None, settled=True, http_status=200,
                failure=None, idempotency_key="fixture.key", request_id="fixture.request"))])
            observations = [
                {**old, "genesis_id": "fixture.other-genesis", "sequence": 2},
                {**old, "world_id": "fixture.other-world", "sequence": 2},
                {**old, "self": "fixture.other-player", "sequence": 2},
                {key: value for key, value in old.items() if key != "genesis_id"},
            ]
            for observation in observations:
                with self.subTest(observation=observation), patch.object(adapter, "_chat", side_effect=AssertionError("scope change must abstain")):
                    proposal = adapter.decide({"canonical": observation})
                    self.assertIsNone(proposal)
                    self.assertIs(adapter.outcome_journal, old_journal, "old report must never target a new-world journal")
                    self.assertIs(adapter.memory, old_memory)
                    self.assertEqual(adapter.persistence_scope, old_scope)
                    self.assertEqual(adapter.mind_dir, old_path)
            self.assertEqual(list((root / "scoped" / "v1").iterdir()), [old_path.parents[1]])
            with patch.object(old_journal, "reconcile", wraps=old_journal.reconcile) as reconcile:
                result = adapter.outcome_journal.reconcile(report, adapter.memory, adapter.agenda_manager)
                reconcile.assert_called_once()
                self.assertEqual(result["accepted"], 1)
                self.assertEqual(old_journal.rows[0]["status"], "accepted")

    def test_cli_gate_does_not_require_roles_or_create_any_state(self):
        from noema_orin import players

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with contextlib.redirect_stdout(io.StringIO()) as output:
                result = players.main(["--member", "m01", "--root", str(root), "--agency-phase2"])
            self.assertEqual(result, 4)
            self.assertIn("AUTHENTICATED_SCOPE_CLIENT_CONTRACT_REQUIRED", output.getvalue())
            self.assertEqual(list(root.iterdir()), [])

    def test_cli_missing_genesis_returns_four_before_play_or_legacy_cognition(self):
        from noema_orin import players

        class Client:
            _credential = object()
            observed = 0
            played = 0

            def __init__(self, **kwargs):
                raise AssertionError("unqualified CLI must not construct the official client")

            def observe(self):
                type(self).observed += 1
                return {"world": "fixture.world", "self": "fixture.player", "sequence": 1}

            def play(self, **kwargs):
                type(self).played += 1
                raise AssertionError("missing genesis must not reach play or automatic ENTER")

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "roles.tsv").write_text("m01\tcustodian\n")
            mind = root / "m01" / "mind"
            mind.mkdir(parents=True)
            persona = mind / "persona.json"
            persona.write_bytes(b'{"private":"historical persona sentinel"}')
            before = persona.read_bytes()
            output = io.StringIO()
            with patch("noema_client.client.NoemaClient", Client), patch("noema_orin.orin_adapter.from_env", side_effect=AssertionError("blocked CLI must not initialize adapter")), patch("signal.signal"), contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                try:
                    result = players.main(["--member", "m01", "--root", str(root), "--agency-phase2", "--turn-gap", "0"])
                except SystemExit as exc:
                    result = exc.code
            self.assertEqual(result, 4, "Phase II preflight must fail closed, not reject the CLI flag")
            self.assertEqual(Client.observed, 0)
            self.assertEqual(Client.played, 0)
            self.assertIn("AUTHENTICATED_SCOPE_CLIENT_CONTRACT_REQUIRED", output.getvalue())
            mind = root / "m01" / "mind"
            for name in ("memory.db", "agenda.json", "knobs.json", "rsi_state.json", "outcomes.json", "transitions.jsonl"):
                self.assertFalse((mind / name).exists(), f"preflight wrote legacy cognition: {name}")
            self.assertFalse((root / "shared" / "map.db").exists())
            self.assertEqual(persona.read_bytes(), before)
            self.assertEqual(sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()),
                             ["m01/mind/persona.json", "roles.tsv"], "blocked preflight must create no cognition files anywhere")


if __name__ == "__main__":
    unittest.main()
