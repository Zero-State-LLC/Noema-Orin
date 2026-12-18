"""Scoped reconciliation of current treasury and personal construction offers."""
from copy import deepcopy
import unittest

from test_institution_demand import NoemaClient, ReadOnlyFixture, SCOPE, evidence
from noema_orin.institution_demand import propose_chargeworks_service

ORG, OFFICE, NODE = "org.actual", "office.actual", "entity.real"
FUEL = {"energy": 8, "compute": 3, "influence": 0}


def checkpoint():
    raw, frame = evidence()
    raw["location"]["entities"] = [{"entity_id": NODE, "stock_resource": "materials", "stock_amount": 12}]
    raw["budgets"] = {"energy": 15, "compute": 10, "influence": 2}
    raw["organizations"] = [{
        "org_id": ORG, "name": "Chargeworks", "charter": "Provide public energy at the landing.",
        "status": "ACTIVE", "my_role": "MEMBER", "treasury": {"storage": 0},
        "offices": [{"office_id": OFFICE, "display_name": "Quartermaster", "status": "OCCUPIED",
                     "holder_player_id": SCOPE.player_id, "authority_profile": "OPERATE_RESOURCE_ACCOUNT"}],
    }]
    frame["organizations"] = [{"org_id": ORG, "name": "Chargeworks"}]
    raw["affordances"] = [
        {"verb": "BUILD", "operation": "CONSTRUCT", "class": "generator",
         "requires": {**FUEL, "storage": 5}, "available": False},
        {"verb": "BUILD", "operation": "CONSTRUCT", "class": "generator", "acting_for": ORG,
         "office_id": OFFICE, "requires": dict(FUEL), "available": False},
        {"verb": "COMMIT", "operation": "HARVEST", "target_id": NODE, "acting_for": ORG,
         "office_id": OFFICE, "requires": {"energy": 2, "compute": 1}, "available": True},
    ]
    return raw, frame


@unittest.skipUnless(NoemaClient is not None, "pinned SDK is optional")
class ServiceTest(unittest.TestCase):
    def decide(self, raw, frame):
        return propose_chargeworks_service(ReadOnlyFixture(raw), SCOPE, frame, fixture_opt_in=True)

    def test_exact_deficit_respects_discount_treasury_and_natural_stock(self):
        for quote, treasury, stock, amount in [(5, 0, 12, 5), (4, 1, 12, 3), (3, 1, 1, 1)]:
            with self.subTest(quote=quote, treasury=treasury, stock=stock):
                raw, frame = checkpoint()
                raw["affordances"][0]["requires"]["storage"] = quote
                raw["organizations"][0]["treasury"]["storage"] = treasury
                raw["location"]["entities"][0]["stock_amount"] = stock
                action = self.decide(raw, frame)
                self.assertEqual(action.action, "HARVEST")
                self.assertEqual(action.arguments, {"entity_id": NODE, "amount": amount, "acting_for": ORG,
                                                    "office_id": OFFICE})

    def test_funded_uses_matching_available_office_construction(self):
        raw, frame = checkpoint()
        raw["organizations"][0]["treasury"]["storage"] = 5
        raw["affordances"][1]["available"] = True
        action = self.decide(raw, frame)
        self.assertEqual(action.action, "CONSTRUCT")
        self.assertEqual(action.arguments, {"class": "generator", "acting_for": ORG, "office_id": OFFICE})

    def test_real_sdk_normalizes_only_the_existing_commands_and_preserves_operands(self):
        from noema_client.actions import validate_proposal

        raw, frame = checkpoint()
        client = ReadOnlyFixture(raw)
        for action_name, command in (("HARVEST", "COMMIT"), ("CONSTRUCT", "BUILD")):
            if action_name == "CONSTRUCT":
                raw["organizations"][0]["treasury"]["storage"] = 5
                raw["affordances"][1]["available"] = True
            proposal = propose_chargeworks_service(client, SCOPE, frame, fixture_opt_in=True)
            obs = client.observe_readonly(require_identity=True, expected_genesis_id=SCOPE.genesis_id)
            normalized = validate_proposal(proposal, obs, client.policy)
            self.assertEqual(normalized.command, command)
            self.assertTrue(normalized.mutating)
            self.assertEqual(normalized.arguments, {"operation": action_name, **proposal.arguments})

    def test_scaffold_only_observation_abstains_without_guessing_owner_or_class(self):
        raw, frame = checkpoint()
        raw["affordances"] = [{
            "verb": "BUILD", "operation": "BUILD_CONTRIBUTE", "target_id": "entity.scaffold",
            "available": True,
        }, raw["affordances"][2]]
        self.assertIsNone(self.decide(raw, frame))

    def test_admission_scope_and_current_public_head(self):
        raw, frame = checkpoint()
        client = ReadOnlyFixture(raw)
        self.assertIsNone(propose_chargeworks_service(client, SCOPE, frame))
        self.assertEqual(client.reads, 0)
        self.assertIsNone(self.decide(raw, {**frame, "sequence": frame["sequence"] + 1}))
        self.assertIsNone(self.decide(raw, {**frame, "organizations": []}))
        self.assertIsNone(self.decide({**raw, "controller_id": "ctrl.other"}, frame))

    def test_malformed_unbound_or_unaffordable_inputs_abstain(self):
        for name in ("duplicate quote", "no cargo quote", "invalid cargo quote", "wrong fuel",
                     "wrong holder", "wrong office", "wrong stock", "low budget", "treasury unavailable",
                     "contradictory availability", "served", "different mission"):
            with self.subTest(name=name):
                raw, frame = checkpoint()
                org = raw["organizations"][0]
                personal, treasury, harvest = raw["affordances"]
                if name == "duplicate quote":
                    raw["affordances"].append(deepcopy(personal))
                elif name == "no cargo quote":
                    del personal["requires"]["storage"]
                elif name == "invalid cargo quote":
                    personal["requires"]["storage"] = True
                elif name == "wrong fuel":
                    treasury["requires"]["energy"] += 1
                elif name == "wrong holder":
                    org["offices"][0]["holder_player_id"] = "player.other"
                elif name == "wrong office":
                    harvest["office_id"] = "office.other"
                elif name == "wrong stock":
                    raw["location"]["entities"][0]["stock_resource"] = "energy"
                elif name == "low budget":
                    raw["budgets"]["energy"] = FUEL["energy"]
                elif name == "treasury unavailable":
                    del org["treasury"]
                elif name == "contradictory availability":
                    treasury["available"] = True
                elif name == "served":
                    raw["affordances"].append({"verb": "RECHARGE", "available": False})
                elif name == "different mission":
                    org["charter"] = "Another purpose."
                self.assertIsNone(self.decide(raw, frame))
