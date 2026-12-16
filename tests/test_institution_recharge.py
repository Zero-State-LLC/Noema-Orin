"""Generator use requires independently scoped, current resident evidence."""
from copy import deepcopy
import unittest

from test_institution_demand import NoemaClient, ReadOnlyFixture, SCOPE, evidence
from noema_orin.institution_demand import propose_public_generator_recharge

GENERATOR = "entity.generator"
CELL = "item.cell"


def checkpoint():
    raw, frame = evidence()
    raw["budgets"] = {"energy": 3}
    raw["location"]["entities"] = [{"entity_id": GENERATOR, "entity_type": "INFRASTRUCTURE", "label": "generator"}]
    frame["rooms"][0]["entities"] = [
        {"label": "generator", "entity_type": "INFRASTRUCTURE", "condition_band": "degraded"},
    ]
    raw["affordances"] = [
        {"action": "RECHARGE", "verb": "COMMIT", "operation": "RECHARGE",
         "target_id": GENERATOR, "target_label": "generator", "available": True},
        {"action": "RECHARGE", "verb": "COMMIT", "operation": "RECHARGE",
         "target_id": CELL, "item_id": CELL, "requires": {"compute": 1}, "available": True},
    ]
    raw["available_actions"] = ["RECHARGE"]
    return raw, frame


@unittest.skipIf(NoemaClient is not None, "pinned SDK installed")
class UnavailableSdkTest(unittest.TestCase):
    def test_recharge_policy_does_not_observe_without_the_optional_sdk(self):
        _, frame = checkpoint()
        self.assertIsNone(propose_public_generator_recharge(object(), SCOPE, frame, fixture_opt_in=True))


@unittest.skipUnless(NoemaClient is not None, "pinned SDK is optional")
class GeneratorRechargeTest(unittest.TestCase):
    def decide(self, raw, frame):
        return propose_public_generator_recharge(ReadOnlyFixture(raw), SCOPE, frame, fixture_opt_in=True)

    def test_low_energy_chooses_infrastructure_and_the_official_sdk_preserves_target(self):
        from noema_client.actions import validate_proposal

        raw, frame = checkpoint()
        client = ReadOnlyFixture(raw)
        proposal = propose_public_generator_recharge(client, SCOPE, frame, fixture_opt_in=True)
        self.assertEqual(client.reads, 1)
        self.assertEqual((proposal.action, proposal.arguments), ("RECHARGE", {"entity_id": GENERATOR}))
        obs = client.observe_readonly(require_identity=True, expected_genesis_id=SCOPE.genesis_id)
        command = validate_proposal(proposal, obs, client.policy)
        self.assertEqual((command.command, command.arguments), ("RECHARGE", {"entity_id": GENERATOR}))

    def test_full_grant_threshold_and_strict_energy(self):
        for energy in (0, 5, 6):
            with self.subTest(energy=energy):
                raw, frame = checkpoint()
                raw["budgets"]["energy"] = energy
                self.assertIsNotNone(self.decide(raw, frame))
        for energy in (7, 10, 99, True, -1, "3", None):
            with self.subTest(energy=energy):
                raw, frame = checkpoint()
                raw["budgets"]["energy"] = energy
                self.assertIsNone(self.decide(raw, frame))

    def test_declines_unavailable_item_or_ambiguous_targets(self):
        for case in ("cooldown", "item only", "wrong type", "duplicate entity", "duplicate offer", "construction"):
            with self.subTest(case=case):
                raw, frame = checkpoint()
                if case == "cooldown":
                    raw["affordances"][0]["available"] = False
                elif case == "item only":
                    raw["affordances"].pop(0)
                elif case == "wrong type":
                    raw["location"]["entities"][0]["entity_type"] = "ITEM"
                elif case == "duplicate entity":
                    raw["location"]["entities"].append(deepcopy(raw["location"]["entities"][0]))
                elif case == "duplicate offer":
                    raw["affordances"].append(deepcopy(raw["affordances"][0]))
                else:
                    raw["location"]["entities"][0]["in_progress"] = True
                self.assertIsNone(self.decide(raw, frame))

    def test_grounding_declines_missing_failed_and_ambiguous_public_matches(self):
        for case in ("absent", "failed", "scaffold", "duplicate public", "duplicate private", "different label"):
            with self.subTest(case=case):
                raw, frame = checkpoint()
                entities = frame["rooms"][0]["entities"]
                if case == "absent":
                    entities.clear()
                elif case == "failed":
                    entities[0]["condition_band"] = "failed"
                elif case == "scaffold":
                    entities[0]["in_progress"] = True
                elif case == "duplicate public":
                    entities.append(deepcopy(entities[0]))
                elif case == "duplicate private":
                    raw["location"]["entities"].append({**raw["location"]["entities"][0], "entity_id": "entity.other"})
                else:
                    raw["affordances"][0]["target_label"] = "another generator"
                self.assertIsNone(self.decide(raw, frame))

    def test_requires_opt_in_actual_policy_and_shared_head(self):
        from noema_client.policy import ClientPolicy

        raw, frame = checkpoint()
        client = ReadOnlyFixture(raw)
        self.assertIsNone(propose_public_generator_recharge(client, SCOPE, frame))
        self.assertEqual(client.reads, 0)
        client = ReadOnlyFixture(raw, ClientPolicy(allowed_actions=["LOOK"]))
        self.assertIsNone(propose_public_generator_recharge(client, SCOPE, frame, fixture_opt_in=True))
        self.assertEqual(client.reads, 0)
        self.assertIsNone(self.decide(raw, {**frame, "sequence": frame["sequence"] + 1}))
        self.assertIsNone(self.decide({**raw, "player_id": "player.other"}, frame))
