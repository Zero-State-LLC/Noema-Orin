"""Qualification for the private, source-only Chargeworks decision."""
from contextlib import redirect_stdout
from copy import deepcopy
from dataclasses import asdict, replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

try:
    from noema_client import NoemaClient
    from noema_client.observations import to_observation
    from noema_client.policy import ClientPolicy
    from noema_client.types import CommandResult
except ImportError:
    NoemaClient = None

from noema_orin.institution_demand import propose_chargeworks
from noema_orin.scope import PersistenceScope

SCOPE = PersistenceScope("test.hosted-canonical.receipt-0123456789", "fixture.genesis.institution-e",
                         "hosted", "agent-protocol/v1", "ctrl.fixture.founder", "player.founder")
REQUEST = "Please establish a public charging point here."


def evidence():
    players = ["player.first", "player.second"]
    raw = {
        "identity_schema": "noema.observation-identity/1",
        **asdict(SCOPE),
        "cycle": 2, "sequence": 7, "in_world": True,
        "location": {"room_id": "room.anchor", "name": "Anchor"},
        "players_here": [{"player_id": player} for player in players],
        "affordances": [{"verb": "COMMIT", "operation": "ORG_CREATE", "available": True},
                        *[{"verb": "MESSAGE", "target_id": player, "available": True} for player in players]],
        "messages": [{"sender_id": player, "message_id": f"message.{index}",
                      "delivered_cycle": 2, "text": REQUEST} for index, player in enumerate(players)],
        "organizations": [],
    }
    public = {"watch_live": "watch-live/1.0", "projection": "public", "freshness": "live",
              "world_id": SCOPE.world_id, "cycle": 2, "sequence": 7, "world_status": "ACTIVE",
              "rooms": [{"room_id": "room.anchor"}], "organizations": []}
    return raw, public


class ReadOnlyFixture:
    def __init__(self, raw, policy=None):
        self.raw = raw
        self.policy = policy or ClientPolicy()
        self.reads = 0

    def observe_readonly(self, *, require_identity, expected_genesis_id):
        assert require_identity is True and expected_genesis_id == SCOPE.genesis_id
        self.reads += 1
        return to_observation(self.raw)

    def observe(self):
        raise AssertionError("Legacy auto-enter path invoked")

    def act(self, _):
        raise AssertionError("Decision seam attempted an action")


@unittest.skipUnless(NoemaClient is not None, "pinned SDK is an optional fixture dependency")
class InstitutionDemandTest(unittest.TestCase):
    def decide(self, raw, public, scope=SCOPE, **kwargs):
        return propose_chargeworks(ReadOnlyFixture(raw), scope, public, fixture_opt_in=True, **kwargs)

    def test_two_distinct_current_local_requests_only_propose_the_existing_action(self):
        raw, public = evidence()
        before = deepcopy(raw)
        client = ReadOnlyFixture(raw)
        output = StringIO()
        with redirect_stdout(output), patch("noema_client.observations.prepare_context", side_effect=AssertionError):
            proposal = propose_chargeworks(client, SCOPE, public, fixture_opt_in=True)
        self.assertEqual(asdict(proposal), {
            "action": "ORG_CREATE", "target_id": None, "reason_summary": None,
            "arguments": {"name": "Chargeworks", "charter": "Provide public energy at the landing."},
        })
        self.assertEqual(client.reads, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(raw, before)

    def test_pinned_sdk_method_sends_only_a_strict_observe_on_the_injected_gateway(self):
        raw, public = evidence()
        calls = []

        class Gateway:
            def send_command(self, verb, args, *, retries):
                calls.append((verb, args, retries))
                return CommandResult(True, raw, None, None, 200, None, "fixture-read", "fixture-read")

        def no_network(*args, **kwargs):
            raise AssertionError("The injected gateway must not use the network")

        with TemporaryDirectory() as directory:
            with patch.dict("os.environ", {}, clear=True):
                client = NoemaClient(server="https://fixture.invalid", world_id=SCOPE.world_id, config_home=Path(directory),
                                     transport="http", http=no_network)
            client.session.connected = True
            client.session.player_id = SCOPE.player_id
            client.session.controller_id = SCOPE.controller_id
            with patch.object(client, "_require_gateway", return_value=Gateway()) as bound:
                proposal = propose_chargeworks(client, SCOPE, public, fixture_opt_in=True)
            self.assertIsNotNone(proposal)
            bound.assert_called_once_with(persist_resume=False)
            self.assertEqual(calls, [("OBSERVE", {"observation_schema": "noema.hosted-observation/1"}, 0)])
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_read_failure_abstains_without_using_the_legacy_path(self):
        raw, public = evidence()
        client = ReadOnlyFixture(raw)
        with patch.object(client, "observe_readonly", side_effect=OSError("fixture read failed")) as observe:
            self.assertIsNone(propose_chargeworks(client, SCOPE, public, fixture_opt_in=True))
        observe.assert_called_once_with(require_identity=True, expected_genesis_id=SCOPE.genesis_id)

    def test_read_only_missing_on_older_client_abstains(self):
        _, public = evidence()
        client = ReadOnlyFixture({})
        with patch.object(client, "observe_readonly", None):
            self.assertIsNone(propose_chargeworks(client, SCOPE, public, fixture_opt_in=True))
        self.assertEqual(client.reads, 0)

    def test_disabled_foreign_fixture_and_client_policy_never_read(self):
        raw, public = evidence()
        client = ReadOnlyFixture(raw)
        self.assertIsNone(propose_chargeworks(client, SCOPE, public))
        self.assertIsNone(propose_chargeworks(client, SCOPE, public, fixture_opt_in=1))
        for scope in (replace(SCOPE, world_id="world.production"),
                      replace(SCOPE, genesis_id="genesis.other"),
                      replace(SCOPE, profile="offline-spark")):
            self.assertIsNone(propose_chargeworks(client, scope, public, fixture_opt_in=True))
        self.assertEqual(client.reads, 0)
        policy = ReadOnlyFixture(raw, ClientPolicy(denied_actions=["ORG_CREATE"]))
        self.assertIsNone(propose_chargeworks(policy, SCOPE, public, fixture_opt_in=True))
        self.assertEqual(policy.reads, 0)

    def test_absent_one_duplicate_message_or_repeated_sender_abstain(self):
        for case in ("empty", "one", "repeat_message", "repeat_sender", "conflicting_message"):
            with self.subTest(case=case):
                raw, public = evidence()
                first, second = raw["messages"]
                raw["messages"] = {
                    "empty": [], "one": [first], "repeat_message": [first, first],
                    "repeat_sender": [first, {**second, "sender_id": first["sender_id"]}],
                    "conflicting_message": [first, {**second, "message_id": first["message_id"]}],
                }[case]
                self.assertIsNone(self.decide(raw, public))
        raw, public = evidence()
        raw["messages"].append(raw["messages"][0].copy())
        self.assertIsNotNone(self.decide(raw, public))

    def test_inbox_requires_current_delivery_actual_colocation_and_scoped_message_offer(self):
        for case in ("old_delivery", "future_delivery", "inexact_phrase", "self", "player_moved",
                     "no_message_offer", "unavailable_message_offer"):
            with self.subTest(case=case):
                raw, public = evidence()
                second = raw["messages"][1]
                if case == "old_delivery":
                    second["delivered_cycle"] -= 1
                elif case == "future_delivery":
                    second["delivered_cycle"] += 1
                elif case == "inexact_phrase":
                    second["text"] += " Now."
                elif case == "self":
                    second["sender_id"] = SCOPE.player_id
                elif case == "player_moved":
                    raw["players_here"].pop()
                elif case == "no_message_offer":
                    raw["affordances"].pop()
                else:
                    raw["affordances"][-1]["available"] = False
                self.assertIsNone(self.decide(raw, public))

    def test_abstain_without_exact_available_create_or_when_served(self):
        for case in ("no_offer", "unavailable", "fake_offer", "ambiguous", "existing_chargeworks",
                     "private_existing_chargeworks", "existing_membership", "recharge", "already_left"):
            with self.subTest(case=case):
                raw, public = evidence()
                if case == "no_offer":
                    raw["affordances"].pop(0)
                elif case == "unavailable":
                    raw["affordances"][0]["available"] = False
                elif case == "fake_offer":
                    raw["affordances"][0]["verb"] = "MESSAGE"
                elif case == "ambiguous":
                    raw["affordances"].append(raw["affordances"][0])
                elif case == "existing_chargeworks":
                    public["organizations"] = [{"name": "Chargeworks"}]
                elif case == "private_existing_chargeworks":
                    raw["organizations"] = [{"name": "Chargeworks", "my_role": None}]
                elif case == "existing_membership":
                    raw["organizations"] = [{"name": "Another institution", "my_role": "member"}]
                elif case == "recharge":
                    raw["affordances"].append({"verb": "COMMIT", "operation": "RECHARGE", "available": False})
                else:
                    raw["in_world"] = False
                self.assertIsNone(self.decide(raw, public))

    def test_scope_aliases_and_public_head_must_match(self):
        for key in ("world_id", "genesis_id", "player_id", "controller_id", "profile", "protocol",
                    "identity_schema", "world", "self", "genesis_hash"):
            with self.subTest(raw=key):
                raw, public = evidence()
                raw[key] = "conflicting"
                self.assertIsNone(self.decide(raw, public))
        for key, value in (("world_id", "test.wrong"), ("watch_live", "unknown"),
                           ("projection", "private"), ("sequence", 6), ("sequence", 8),
                           ("cycle", 3), ("freshness", "stale"), ("rooms", []),
                           ("rooms", [{"room_id": "room.anchor", "hidden": True}])):
            with self.subTest(public=key, value=value):
                raw, public = evidence()
                public[key] = value
                self.assertIsNone(self.decide(raw, public))

    def test_public_snapshot_must_explicitly_be_active(self):
        raw, public = evidence()
        del public["world_status"]
        self.assertIsNone(self.decide(raw, public))
        public["world_status"] = "DEMO_SEED"
        self.assertIsNone(self.decide(raw, public))

    def test_malformed_inbox_coordinates_people_and_offers_abstain(self):
        for key, value in (("sender_id", None), ("delivered_cycle", True), ("delivered_cycle", "2"),
                           ("message_id", ""), ("text", ["untrusted"])):
            with self.subTest(message=key, value=value):
                raw, public = evidence()
                raw["messages"][1][key] = value
                self.assertIsNone(self.decide(raw, public))
        for key, value in (("sequence", False), ("cycle", "2"), ("messages", 1), ("players_here", [None]),
                           ("affordances", [None]), ("organizations", [{"my_role": 1}]),
                           ("location", {"room_id": "room.other"})):
            with self.subTest(raw=key, value=value):
                raw, public = evidence()
                raw[key] = value
                self.assertIsNone(self.decide(raw, public))


if __name__ == "__main__":
    unittest.main()
