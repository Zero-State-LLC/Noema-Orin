"""Player session boundary, synthetic policy and no network."""
from contextlib import ExitStack, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from noema_orin import players


HAS_CLIENT = importlib.util.find_spec('noema_client') is not None


class OutboxTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "m01"
        self.home.mkdir(mode=0o700)
        self.box = self.home / "wait-outbox"
        stack.enter_context(patch.dict(os.environ, {"NOEMA_GUARD_WAIT": "1", "NOEMA_WAIT_OUTBOX": "1"}, clear=True))
        self.sdk = SimpleNamespace(ClientPolicy=SimpleNamespace)
        self.runner = SimpleNamespace(recover_wait=lambda: None)
        stack.enter_context(patch.dict(sys.modules, {
            "noema_client.policy": self.sdk, "noema_client.runner": SimpleNamespace(Runner=self.runner),
        }))

    def test_explicit_per_player_http_only(self):
        for member in ("m01", "m02"):
            home = self.home.parent / member
            home.mkdir(mode=0o700, exist_ok=True)
            for role, independent in (("custodian", False), ("quartermaster", True), ("maintenance", True)):
                policy = players.build_policy(role, independent_mode=independent, config_home=home)
                self.assertIs(policy.guard_wait, True)
                self.assertEqual(policy.wait_outbox, str(home / "wait-outbox"))
                client = players._player_client(SimpleNamespace, home, policy)
                self.assertEqual(client.transport, "http")
                self.assertIs(client.policy, policy)
                self.assertEqual(client.config_home, home)

    def test_default_preserves_transport_and_legacy_sdk(self):
        os.environ.clear()
        policy = players.build_policy("custodian", config_home=self.home)
        self.assertFalse(hasattr(policy, "wait_outbox"))
        self.assertFalse(hasattr(players._player_client(SimpleNamespace, self.home, policy), "transport"))
        self.assertFalse(self.box.exists())

    def test_requires_guard_and_explicit_boolean(self):
        for flag, value in (("NOEMA_GUARD_WAIT", "0"), ("NOEMA_WAIT_OUTBOX", "/tmp"), ("NOEMA_WAIT_OUTBOX", "")):
            with patch.dict(os.environ, {flag: value}), self.assertRaises(ValueError):
                players.build_policy("custodian", config_home=self.home)

    def test_missing_posix_ownership_fails_before_sdk_or_journal_creation(self):
        with patch.object(os, "getuid", None, create=True), self.assertRaisesRegex(RuntimeError, "POSIX"):
            players.build_policy("custodian", config_home=self.home)
        self.assertFalse(self.box.exists())
        with patch.dict(os.environ, {"NOEMA_WAIT_OUTBOX": "0", "NOEMA_GUARD_WAIT": "0"}):
            with patch.object(os, "getuid", None, create=True):
                policy = players.build_policy("custodian", config_home=self.home)
            self.assertFalse(hasattr(policy, "wait_outbox"))

    def test_refuses_unsupported_sdk(self):
        def old(**kwargs):
            if "wait_outbox" in kwargs:
                raise TypeError
            return SimpleNamespace(**kwargs)
        for factory in (old, lambda **kwargs: SimpleNamespace(guard_wait=True)):
            self.sdk.ClientPolicy = factory
            with self.assertRaisesRegex(RuntimeError, "wait_outbox"):
                players.build_policy("custodian", config_home=self.home)

    def test_incomplete_upgrade_with_policy_but_no_recovery(self):
        self.runner.recover_wait = None
        with self.assertRaisesRegex(RuntimeError, "recover_wait"):
            players.build_policy("custodian", config_home=self.home)

    def test_requires_private_owned_absolute_home_without_aliases(self):
        link = self.home.parent / "link"
        link.symlink_to(self.home)
        for home in (None, Path("m01"), link, self.home / ".." / "m01", self.home.parent / "missing"):
            with self.assertRaises(ValueError):
                players.build_policy("custodian", config_home=home)
        with patch.object(os, "getuid", return_value=os.getuid() + 1), self.assertRaises(ValueError):
            players.build_policy("custodian", config_home=self.home)
        self.home.chmod(0o755)
        with self.assertRaises(ValueError):
            players.build_policy("custodian", config_home=self.home)

    def test_unsafe_existing_leaf(self):
        self.box.symlink_to(self.home)
        with self.assertRaises(ValueError):
            players.build_policy("custodian", config_home=self.home)
        self.box.unlink()
        self.box.mkdir(mode=0o755)
        self.box.chmod(0o755)
        with self.assertRaises(ValueError):
            players.build_policy("custodian", config_home=self.home)

    def test_no_silent_opt_out_after_restart(self):
        self.box.mkdir(mode=0o700)
        for filename in ("wait.tmp", "wait.json"):
            (self.box / filename).touch()
            for guard in ("0", "1"):
                with patch.dict(os.environ, {"NOEMA_WAIT_OUTBOX": "0", "NOEMA_GUARD_WAIT": guard}):
                    with self.assertRaisesRegex(RuntimeError, "wait-outbox"):
                        players.build_policy("custodian", config_home=self.home)

    def test_supervisor_does_not_retry_unresolved_votes(self):
        units = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
        for name in ("noema-player@.service", "noema-maint-patrol.service"):
            service = (units / name).read_text().splitlines()
            self.assertIn("RestartPreventExitStatus=3 5", service)

    def test_only_explicit_recovery_turns_bypass_session_scoring(self):
        for status in ("WAIT_OUTBOX_RECOVERED", "WAIT_OUTBOX_CURRENT", "WAIT_OUTBOX_BLOCKED"):
            self.assertEqual(players._outbox_status([SimpleNamespace(reason=status)]), status)
        class OpeningBlocked(list):
            detail = "WAIT_OUTBOX_BLOCKED"

        self.assertEqual(players._outbox_status(OpeningBlocked()), "WAIT_OUTBOX_BLOCKED")
        self.assertIsNone(players._outbox_status([]))
        self.assertIsNone(players._outbox_status([SimpleNamespace(reason="ordinary")]))


    @unittest.skipUnless(HAS_CLIENT, "player loop imports the official SDK")
    def test_recovered_turn_restarts_session_and_blocked_turn_stops_without_scoring(self):
        from noema_orin import planner

        root = self.home.parent
        (root / "roles.tsv").write_text("m01\tcustodian\n")
        statuses = iter(["WAIT_OUTBOX_RECOVERED", "WAIT_OUTBOX_CURRENT", "WAIT_OUTBOX_BLOCKED"])
        sessions = []
        opening = []

        class Client:
            _credential = True

            def __init__(self, **kwargs):
                sessions.append(kwargs)

            def play(self, **kwargs):
                opening.append(kwargs.get('enter', True))
                return [SimpleNamespace(reason=next(statuses), proposal=None)]

        output = io.StringIO()
        with patch.dict(sys.modules, {"noema_client.client": SimpleNamespace(NoemaClient=Client)}), \
                patch.object(players.signal, "signal"), patch.object(planner, "PINNED_HOME", None), \
                patch.object(players.StopFlag, "wait", return_value=False) as wait, redirect_stdout(output):
            code = players.main(["--member", "m01", "--root", str(root), "--independent-mode",
                                 "--cooldown", "0", "--turn-gap", "0"])
        self.assertEqual(code, 5)
        self.assertEqual(len(sessions), 3)
        self.assertEqual(opening, [True, False, False])
        self.assertEqual([call.args[0] for call in wait.call_args_list], [0, 1, 1])
        for session in sessions:
            self.assertEqual(session["transport"], "http")
            self.assertEqual(session["policy"].wait_outbox, str(self.box))
        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([row["status"] for row in rows if "status" in row],
                         ["WAIT_OUTBOX_RECOVERED", "WAIT_OUTBOX_CURRENT", "WAIT_OUTBOX_BLOCKED"])
        self.assertFalse(any("rsi" in row or "reflection" in row for row in rows))


@unittest.skipUnless(HAS_CLIENT, "requires official SDK")
class OutboxSdkTests(unittest.TestCase):
    def test_lost_receipt_recovers_once_then_wakes_without_entering(self):
        import secrets
        from unittest.mock import Mock

        from noema_client.client import NoemaClient
        from noema_client.runner import Runner
        from noema_client.transport import HttpGateway
        from noema_client.types import ActionProposal

        if not callable(getattr(Runner, "recover_wait", None)):
            self.skipTest("requires SDK with guarded WAIT recovery")
        calls = []
        token = SimpleNamespace(reveal=Mock(return_value=secrets.token_hex()))
        seen = {"player_id": "test.player", "cycle": 42, "sequence": 11}

        def http(method, url, body, *args, **kwargs):
            calls.append(body)
            if len(calls) == 1:
                raise TimeoutError
            if body["command"] == "OBSERVE":
                return {"ok": True, "request_id": body["request_id"], "observation": seen}
            self.assertEqual(calls[0], body)
            return {
                "ok": True, "settled": True, "request_id": body["request_id"], "observation": seen,
                "events": [{"event_type": "WAIT", "payload": {
                    "player_id": seen["player_id"], "cycle_committed": False, "cycles": 1,
                    "wait_until_cycle": 43, "world_cycle": 42,
                }}],
            }

        def gateway():
            return HttpGateway("https://example.invalid", token, http=http)

        with tempfile.TemporaryDirectory() as path, patch.dict(os.environ, {
            "NOEMA_GUARD_WAIT": "1", "NOEMA_WAIT_OUTBOX": "1",
        }, clear=True):
            home = Path(path).resolve()
            adapter = SimpleNamespace(decide=Mock(return_value=ActionProposal("WAIT")))
            first = Runner(gateway(), adapter, players.build_policy("custodian", config_home=home))
            first.ingest({**seen, "sequence": 10})
            self.assertEqual(first.turn().reason, "WAIT_OUTBOX_BLOCKED")
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["command"], "WAIT_IF_CURRENT")
            self.assertEqual(calls[0]["arguments"], {"expected_cycle": 42})

            def play(enter):
                policy = players.build_policy("custodian", config_home=home)
                client = players._player_client(NoemaClient, home, policy)
                self.assertEqual(client.transport_pref, "http")
                client._gateway = gateway()
                return client.play(max_actions=1, adapter=adapter, enter=enter)

            self.assertEqual(players._outbox_status(play(True)), "WAIT_OUTBOX_RECOVERED")
            self.assertEqual(calls, [calls[0], calls[0]])
            self.assertEqual(adapter.decide.call_count, 1)
            current = play(False)
            self.assertEqual(players._outbox_status(current), "WAIT_OUTBOX_CURRENT")
            self.assertEqual((current.attempted, current.rejected), (0, 0))
            self.assertEqual([body["command"] for body in calls], ["WAIT_IF_CURRENT", "WAIT_IF_CURRENT", "OBSERVE"])
