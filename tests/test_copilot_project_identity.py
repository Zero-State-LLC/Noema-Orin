"""Project identity normalization is shape validation, not authentication."""
import copy
import unittest

from noema_orin.institutional import propose_projects


def snapshot(**identity):
    return {"sequence": 10, "world_id": "world.1", "genesis_id": "genesis.1",
            "self": "player.1", "resources": {"energy": 10, "compute": 10, "storage": 0},
            "location": {"room_id": "room.1", "exits": [], "entities": []}, **identity}


def projects(state):
    return propose_projects(state, "surveyor", options=[
        {"action": "INSPECT", "target_id": "room.1", "raw": {"requires": {"energy": 1}}}])


def identity(state):
    return projects(state)[0]["project_id"]


class CopilotProjectIdentityTests(unittest.TestCase):
    def test_alias_only_identity_changes_do_not_collide(self):
        state = snapshot()
        for primary, alias in (("world_id", "world"), ("genesis_id", "genesis_hash"), ("self", "player_id")):
            with self.subTest(alias=alias):
                alias_state = copy.deepcopy(state)
                alias_state[alias] = alias_state.pop(primary)
                changed = {**alias_state, alias: "different"}
                self.assertNotEqual(identity(alias_state), identity(changed))

    def test_equivalent_aliases_and_refresh_keep_identity(self):
        state = snapshot()
        aliases = {"world": state.pop("world_id"), "genesis_hash": state.pop("genesis_id"),
                   "player_id": state.pop("self")}
        self.assertEqual(identity(snapshot()), identity({**state, **aliases}))
        self.assertEqual(identity(snapshot()), identity({**snapshot(), **aliases, "sequence": 99}))

    def test_conflicting_or_invalid_aliases_fail_closed(self):
        for key, value in (("world", "other"), ("genesis_hash", "other"), ("player_id", "other"),
                           ("world", None), ("self", " player.1"), ("genesis_id", "g\n")):
            with self.subTest(key=key, value=value):
                self.assertEqual(projects(snapshot(**{key: value})), [])

    def test_scope_identity_accepts_same_strings_as_persistence_scope(self):
        # These are valid scope strings, not institutional target identifiers.
        self.assertNotEqual(identity(snapshot(world_id="world / one")), identity(snapshot(world_id="world / two")))
        self.assertNotEqual(identity(snapshot(self="p" * 200)), identity(snapshot(self="q" * 200)))

    def test_observed_local_namespace_fields_separate_projects(self):
        for key in ("profile", "protocol", "controller_id"):
            with self.subTest(key=key):
                self.assertNotEqual(identity(snapshot(**{key: "one"})), identity(snapshot(**{key: "two"})))
        self.assertEqual(identity(snapshot(protocol="v1")), identity(snapshot(protocol_version="v1")))
        self.assertEqual(identity(snapshot(protocol="v1")), identity(snapshot(protocol="v1", protocol_version="v1")))
        self.assertEqual(projects(snapshot(protocol="v1", protocol_version="v2")), [])

    def test_missing_identity_retains_blocked_diagnostic_shape_only(self):
        for key in ("self", "world_id", "genesis_id"):
            state = snapshot()
            del state[key]
            with self.subTest(key=key):
                row = projects(state)[0]
                self.assertEqual(row["blocked_reason"], "MISSING_PROJECT_IDENTITY")
                self.assertEqual(row["goals"][0]["status"], "blocked")
                self.assertEqual(row["feasibility"], "BLOCKED")

    def test_primary_identity_changes_do_not_collide(self):
        for key in ("world_id", "genesis_id", "self"):
            with self.subTest(key=key):
                self.assertNotEqual(identity(snapshot()), identity(snapshot(**{key: "changed"})))

    def test_identity_boundary_validation_matches_scope(self):
        for key in ("world_id", "genesis_id", "self", "profile", "protocol", "controller_id"):
            for value in ("", 12, True, "x" * 257, "invalid\x7f", "\tinvalid", " trailing "):
                with self.subTest(key=key, value=value):
                    self.assertEqual(projects(snapshot(**{key: value})), [])

    def test_missing_identity_keeps_existing_safety_blocks(self):
        state = snapshot()
        for key in ("self", "world_id", "genesis_id"):
            del state[key]
        rows = propose_projects(state, "surveyor")
        self.assertEqual(rows[0]["blocked_reason"], "NO_AUTHORIZED_OFFER")
        self.assertEqual(rows[0]["goals"][0]["status"], "blocked")
        self.assertEqual(projects(state)[0]["blocked_reason"], "MISSING_PROJECT_IDENTITY")
        self.assertNotEqual(identity(state), identity(snapshot()))

    def test_inputs_are_not_mutated(self):
        state = snapshot(world="world.1", protocol_version="v1")
        original = copy.deepcopy(state)
        projects(state)
        self.assertEqual(state, original)
