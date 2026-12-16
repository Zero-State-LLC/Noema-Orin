import unittest

from noema_orin.shop_planner import plan_equipment_step


def observation(*, available=True, inventory=None):
    return {
        "location": {
            "room_id": "room.workshop",
            "entities": [{"entity_id": "entity.workshop", "infra_type": "workshop", "condition": 100}],
        },
        "resources": {"energy": 4, "compute": 1},
        "material_lots": [{"material": "SILICA_CELL", "amount": 1}, {"material": "SALVAGE_COMPOSITE", "amount": 1}],
        "inventory": inventory or [],
        "affordances": [{
            "action": "CRAFT", "verb": "COMMIT", "operation": "CRAFT", "recipe_id": "power_cell",
            "requires": {"energy": 4, "compute": 1}, "available": available,
        }],
    }


class CraftQuoteTests(unittest.TestCase):
    def plan(self, canonical):
        return plan_equipment_step("custodian", canonical, allowed_actions={"CRAFT"})

    def test_use_available_worker_quote_at_exact_budget(self):
        proposal = self.plan(observation())
        self.assertIsNotNone(proposal)
        self.assertEqual(proposal.action if hasattr(proposal, "action") else proposal["action"], "CRAFT")
        arguments = proposal.arguments if hasattr(proposal, "arguments") else proposal["arguments"]
        self.assertEqual(arguments, {"recipe_id": "power_cell"})

    def test_refuse_unavailable_or_missing_quote_despite_old_local_recipe(self):
        for quote in ("false", "missing availability", "missing row"):
            with self.subTest(quote=quote):
                obs = observation(available=False)
                obs["resources"] = {"energy": 12, "compute": 6}
                obs["material_lots"] = [{"material": "SILICA_CELL", "amount": 2}]
                if quote == "missing availability":
                    del obs["affordances"][0]["available"]
                elif quote == "missing row":
                    del obs["affordances"]
                self.assertIsNone(self.plan(obs))

    def test_wire_power_cell_counts_towards_battery_reserve(self):
        obs = observation(inventory=[{"item_id": "item.cell", "archetype_id": "power_cell", "condition": 100}])
        obs["resources"]["compute"] = 6
        obs["material_lots"] = [{"material": "SILICA_CELL", "amount": 2}, {"material": "SALVAGE_COMPOSITE", "amount": 1}]
        self.assertIsNone(self.plan(obs))

    def test_generator_only_quote_does_not_require_local_workshop(self):
        obs = observation()
        obs["location"]["entities"] = [{"infra_type": "generator", "condition": 100}]
        self.assertIsNotNone(self.plan(obs))

    def test_role_cannot_bypass_local_action_policy(self):
        self.assertIsNone(plan_equipment_step("custodian", observation(), allowed_actions={"OBSERVE"}))
