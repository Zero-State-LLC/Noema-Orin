"""Source-only identity compatibility. No credentials, stores or network access."""
import copy
import unittest

from noema_orin import official_client
from noema_orin.scope import PersistenceScope

try:
    from noema_client.observations import to_observation
    from noema_client.policy import ClientPolicy
    from noema_client import NoemaClient
    from noema_client.errors import NoemaProtocolError
except ImportError:
    to_observation = None
    NoemaProtocolError = ValueError

IDENTITY_ERRORS = (ValueError, NoemaProtocolError)


def payload():
    return {
        "identity_schema": "noema.observation-identity/1",
        "world_id": "test.hosted-canonical.civilization",
        "world_name": "Fixture Frontier",
        "genesis_id": "genesis.fixture",
        "player_id": "player.fixture",
        "controller_id": "controller.fixture",
        "profile": "hosted",
        "protocol": "agent-protocol/v1",
        "cycle": 12, "sequence": 73,
        "location": {"room_id": "room.fixture", "name": "Fixture room"},
    }


def expected():
    row = payload()
    return PersistenceScope(*(row[key] for key in (
        "world_id", "genesis_id", "profile", "protocol", "controller_id", "player_id")))


class StrictFixtureClient:
    def __init__(self, row=None, error=None):
        self.row = copy.deepcopy(payload() if row is None else row)
        self.error = error
        self.calls = []
        self.policy = ClientPolicy()

    def observe(self):
        raise AssertionError("legacy observe may enter and must never be used")

    def ensure_in_world(self):
        raise AssertionError("qualification must never enter")

    def observe_readonly(self, *, require_identity=False, expected_genesis_id=None):
        self.calls.append((require_identity, expected_genesis_id))
        if self.error:
            raise self.error
        return to_observation(self.row)


def read(client, scope=None):
    # Baseline follows the old public observation route, reproducing the unsafe
    # behavior by assertion instead of a missing-symbol import failure.
    reader = getattr(official_client, "read_authenticated_observation",
                     lambda client, expected_scope: client.observe())
    return reader(client, expected() if scope is None else scope)


@unittest.skipUnless(to_observation, "official client is optional")
class AuthenticatedObservationCompatibilityTests(unittest.TestCase):
    def test_valid_read_only_observation_preserves_canonical_scope(self):
        if not hasattr(NoemaClient, "observe_readonly"):
            self.skipTest("candidate typed-identity SDK required for positive projection")
        client = StrictFixtureClient()
        context = read(client)
        self.assertEqual(client.calls, [(True, "genesis.fixture")])
        self.assertEqual(context["canonical"]["world"], expected().world_id)
        self.assertEqual(context["canonical"]["world_id"], expected().world_id)
        self.assertEqual(context["canonical"]["genesis_id"], expected().genesis_id)
        self.assertEqual(context["canonical"]["self"], expected().player_id)
        self.assertEqual(context["canonical"]["sequence"], 73)

    def test_old_sdk_capability_never_falls_back_to_observe(self):
        class Legacy:
            def observe(self):
                raise AssertionError("unsafe legacy route called")
        with self.assertRaisesRegex(ValueError, "read.only|read_only|capability"):
            read(Legacy())

    def test_expected_scope_is_not_a_source_of_missing_identity(self):
        for key in ("identity_schema", "world_id", "genesis_id", "player_id",
                    "controller_id", "profile", "protocol"):
            with self.subTest(missing=key):
                row = payload()
                del row[key]
                with self.assertRaises(IDENTITY_ERRORS):
                    read(StrictFixtureClient(row))

    def test_each_scope_component_must_match_observed_evidence(self):
        for key in ("world_id", "genesis_id", "player_id", "controller_id",
                    "profile", "protocol", "identity_schema"):
            with self.subTest(conflict=key):
                row = payload()
                row[key] += ".other"
                with self.assertRaises(IDENTITY_ERRORS):
                    read(StrictFixtureClient(row))

    def test_snapshot_coordinates_are_nonnegative_integers_not_bools(self):
        for key in ("cycle", "sequence"):
            for value in (None, True, -1, 1.5, "73"):
                with self.subTest(key=key, value=value):
                    row = payload()
                    row[key] = value
                    with self.assertRaises(IDENTITY_ERRORS):
                        read(StrictFixtureClient(row))

    def test_identity_alias_conflicts_are_not_lost_in_projection(self):
        for key, value in (("world", "world.other"), ("self", "player.other"),
                           ("genesis_hash", "genesis.other"),
                           ("protocol_version", "protocol.other")):
            with self.subTest(alias=key):
                row = payload()
                row[key] = value
                with self.assertRaises(IDENTITY_ERRORS):
                    read(StrictFixtureClient(row))

    def test_transport_failure_propagates_without_fallback(self):
        client = StrictFixtureClient(error=OSError("fixture unavailable"))
        with self.assertRaises(OSError):
            read(client)
        self.assertEqual(client.calls, [(True, "genesis.fixture")])

    def test_invalid_expected_scope_is_rejected_before_read(self):
        client = StrictFixtureClient()
        reader = getattr(official_client, "read_authenticated_observation",
                         lambda client, expected_scope: client.observe())
        with self.assertRaises(IDENTITY_ERRORS):
            reader(client, {"world_id": "configured-only"})
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
