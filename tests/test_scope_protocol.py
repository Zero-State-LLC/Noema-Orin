"""Version compatibility is part of strict persistence isolation."""
import unittest
from noema_orin.scope import PersistenceScope


class ScopeProtocolTests(unittest.TestCase):
    def canonical(self):
        return {"world_id": "fixture.world", "genesis_id": "fixture.genesis", "self": "fixture.player"}

    def test_present_protocol_version_must_match_explicit_namespace(self):
        for value in ("2", None, True, 1, " 1", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                PersistenceScope.from_canonical({**self.canonical(), "protocol_version": value},
                    profile="hosted", protocol="1", controller_id="fixture.controller")

    def test_conflicting_protocol_aliases_never_select_a_store(self):
        with self.assertRaises(ValueError):
            PersistenceScope.from_canonical({**self.canonical(), "protocol": "1", "protocol_version": "2"},
                profile="hosted", protocol="1", controller_id="fixture.controller")

    def test_matching_or_absent_version_does_not_invent_authentication(self):
        expected = PersistenceScope.from_canonical(self.canonical(), profile="hosted", protocol="1", controller_id="fixture.controller")
        observed = PersistenceScope.from_canonical({**self.canonical(), "protocol_version": "1"},
                profile="hosted", protocol="1", controller_id="fixture.controller")
        self.assertEqual(expected, observed)
        with self.assertRaises(ValueError):
            PersistenceScope.from_canonical({"protocol_version": "1"}, profile="hosted", protocol="1", controller_id="fixture.controller")
