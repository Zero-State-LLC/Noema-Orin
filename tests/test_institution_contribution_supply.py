"""Qualification for one personal harvest before scaffold contribution."""
from copy import deepcopy
import unittest

from test_institution_completion import SCAFFOLD, construction
from test_institution_demand import NoemaClient, ReadOnlyFixture, SCOPE

from noema_orin.institution_demand import VerifiedConstructionWitness, propose_chargeworks_completion


NODE = "entity.acceptance-source"


def supply_checkpoint():
    raw, public, event = construction()
    raw["budgets"] = {"energy": 4, "compute": 2, "storage": 16}
    raw["equipment"] = {}
    raw["location"]["entities"].append({
        "entity_id": NODE, "entity_type": "NODE", "label": "parts-cache",
        "stock_resource": "materials", "stock_amount": 3,
    })
    raw["affordances"][0].update(available=False, requires={"energy": 2, "compute": 1, "storage": 1})
    raw["affordances"].append({
        "action": "HARVEST", "verb": "COMMIT", "operation": "HARVEST", "available": True,
        "target_id": NODE, "target_label": "parts-cache", "requires": {"energy": 2, "compute": 1},
    })
    return raw, public, VerifiedConstructionWitness(SCOPE, event)


@unittest.skipIf(NoemaClient is not None, "pinned SDK installed")
class SupplyWithoutSdkTest(unittest.TestCase):
    def test_abstains_before_sdk_read(self):
        raw, public, witness = supply_checkpoint()
        self.assertIsNone(propose_chargeworks_completion(
            object(), SCOPE, public, witness=witness, fixture_opt_in=True, supply_fixture_opt_in=True,
        ))


@unittest.skipUnless(NoemaClient is not None, "pinned SDK is optional")
class ContributionSupplyTest(unittest.TestCase):
    def test_harvest_then_contribute_only_on_fresh_available_offer(self):
        from noema_client.actions import validate_proposal

        raw, public, witness = supply_checkpoint()
        client = ReadOnlyFixture(raw)
        action = propose_chargeworks_completion(
            client, SCOPE, public, witness=witness, fixture_opt_in=True, supply_fixture_opt_in=True,
        )
        self.assertEqual(client.reads, 1)
        self.assertEqual(action.action, "HARVEST")
        self.assertEqual(action.arguments, {"entity_id": NODE, "amount": 1})
        obs = client.observe_readonly(require_identity=True, expected_genesis_id=SCOPE.genesis_id)
        wire = validate_proposal(action, obs, client.policy)
        self.assertEqual(wire.command, "COMMIT")
        self.assertEqual(wire.arguments, {"operation": "HARVEST", "entity_id": NODE, "amount": 1})

        raw["sequence"] += 1
        raw["budgets"].update(energy=2, compute=1, storage=15)
        raw["location"]["entities"][-1]["stock_amount"] -= 1
        raw["affordances"][0]["available"] = True
        self.assertIsNone(propose_chargeworks_completion(
            client, SCOPE, public, witness=witness, fixture_opt_in=True, supply_fixture_opt_in=True,
        ))
        public["sequence"] = raw["sequence"]
        action = propose_chargeworks_completion(
            client, SCOPE, public, witness=witness, fixture_opt_in=True, supply_fixture_opt_in=True,
        )
        self.assertEqual(action.action, "BUILD_CONTRIBUTE")
        self.assertEqual(action.arguments, {"entity_id": SCAFFOLD})
        obs = client.observe_readonly(require_identity=True, expected_genesis_id=SCOPE.genesis_id)
        wire = validate_proposal(action, obs, client.policy)
        self.assertEqual(wire.command, "BUILD")
        self.assertEqual(wire.arguments, {"operation": "BUILD_CONTRIBUTE", "entity_id": SCAFFOLD})

    def test_requires_both_opt_ins_and_harvest_policy(self):
        from noema_client.policy import ClientPolicy

        raw, public, witness = supply_checkpoint()
        client = ReadOnlyFixture(raw)
        self.assertIsNone(propose_chargeworks_completion(
            client, SCOPE, public, witness=witness, supply_fixture_opt_in=True,
        ))
        self.assertEqual(client.reads, 0)
        for flag in (False, 1):
            self.assertIsNone(propose_chargeworks_completion(
                client, SCOPE, public, witness=witness, fixture_opt_in=True, supply_fixture_opt_in=flag,
            ))
        client = ReadOnlyFixture(raw, ClientPolicy(allowed_actions=["BUILD_CONTRIBUTE"]))
        self.assertIsNone(propose_chargeworks_completion(
            client, SCOPE, public, witness=witness, fixture_opt_in=True, supply_fixture_opt_in=True,
        ))

    def test_guarded_fallback_rejects_malformed_or_unaffordable_evidence(self):
        for case in (
            "available missing", "missing contribution", "duplicate contribution", "wrong scaffold",
            "institution contribution", "unquoted cargo", "no free storage", "possible reserved cargo",
            "unknown equipment", "equipment", "energy", "compute", "private identity", "stale public",
            "institution harvest", "no availability", "bad fuel", "wrong label", "wrong resource",
            "manufactured stock", "depleted stock", "not local", "duplicate harvest", "second local source",
        ):
            with self.subTest(case=case):
                raw, public, witness = supply_checkpoint()
                contribution, harvest = raw["affordances"]
                node = raw["location"]["entities"][-1]
                if case == "available missing":
                    del contribution["available"]
                elif case == "missing contribution":
                    raw["affordances"].remove(contribution)
                elif case == "duplicate contribution":
                    raw["affordances"].append(deepcopy(contribution))
                elif case == "wrong scaffold":
                    contribution["target_id"] = "entity.other-scaffold"
                elif case == "institution contribution":
                    contribution["acting_for"] = "org.other"
                elif case == "unquoted cargo":
                    del contribution["requires"]["storage"]
                elif case == "no free storage":
                    raw["budgets"]["storage"] = 0
                elif case == "possible reserved cargo":
                    raw["budgets"]["storage"] = 15
                elif case == "unknown equipment":
                    del raw["equipment"]
                elif case == "equipment":
                    raw["equipment"]["UTILITY_SLOT"] = {"archetype_id": "cargo_rig"}
                elif case == "energy":
                    raw["budgets"]["energy"] = 3
                elif case == "compute":
                    raw["budgets"]["compute"] = 1
                elif case == "private identity":
                    raw["player_id"] = "player.other"
                elif case == "stale public":
                    public["sequence"] -= 1
                elif case == "institution harvest":
                    harvest["office_id"] = "office.only"
                elif case == "no availability":
                    harvest["available"] = False
                elif case == "bad fuel":
                    harvest["requires"]["energy"] = True
                elif case == "wrong label":
                    harvest["target_label"] = "other-cache"
                elif case == "wrong resource":
                    node["stock_resource"] = "energy"
                elif case == "manufactured stock":
                    node["entity_type"] = "INFRASTRUCTURE"
                elif case == "depleted stock":
                    node["stock_amount"] = 0
                elif case == "not local":
                    raw["location"]["entities"].remove(node)
                elif case == "duplicate harvest":
                    raw["affordances"].append(deepcopy(harvest))
                else:
                    raw["location"]["entities"].append({**node, "entity_id": "entity.second"})
                    raw["affordances"].append({**harvest, "target_id": "entity.second"})
                self.assertIsNone(propose_chargeworks_completion(
                    ReadOnlyFixture(raw), SCOPE, public, witness=witness,
                    fixture_opt_in=True, supply_fixture_opt_in=True,
                ))
