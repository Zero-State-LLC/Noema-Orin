"""Crafting proposals use the current Worker recipe offer when present."""
from importlib.util import find_spec
import unittest

from noema_orin.shop_planner import craft_option_has_materials, plan_equipment_step


def lots(**materials):
    return [{"material": material, "grade": "SOUND", "amount": amount}
            for material, amount in materials.items()]


def offer(recipe, *, available=True, compute=1):
    return {"action": "CRAFT", "verb": "COMMIT", "operation": "CRAFT", "recipe_id": recipe,
            "available": available, "requires": {"energy": 4, "compute": compute},
            "cmd": "craft " + recipe, "label": "Craft " + recipe}


def context(materials, *, carrying_welder=True, **extras):
    inventory = [{"archetype": "arc_welder", "item_id": "item.welder",
                  "condition": 100, "equipped_slot": "TOOL_SLOT"}] if carrying_welder else []
    return {"location": {"room_id": "room.shop",
                         "entities": [{"infra_type": "workshop", "condition": 90}]},
            "resources": {"energy": 10, "compute": 5}, "material_lots": materials,
            "inventory": inventory, **extras}


def args(proposal):
    return proposal.arguments if hasattr(proposal, "arguments") else proposal["arguments"]


class CraftOfferParityTest(unittest.TestCase):
    def test_generator_only_uses_current_quoted_recipe(self):
        c = context(lots(SILICA_CELL=1, SALVAGE_COMPOSITE=1), affordances=[offer("power_cell")])
        c["location"]["entities"] = [{"infra_type": "generator", "condition": 100}]
        c["resources"] = {"energy": 4, "compute": 1}
        proposal = plan_equipment_step("custodian", c, allowed_actions={"CRAFT"})
        self.assertIsNotNone(proposal)
        self.assertEqual(args(proposal), {"recipe_id": "power_cell"})
        self.assertIsNone(plan_equipment_step("custodian", c, allowed_actions=set()))

    def test_generator_only_requires_an_exact_current_quote(self):
        c = context(lots(SILICA_CELL=1, SALVAGE_COMPOSITE=1))
        c["location"]["entities"] = [{"infra_type": "generator", "condition": 100}]
        valid = offer("power_cell")
        unquoted = {k: v for k, v in valid.items() if k != "requires"}
        for menu in (None, [unquoted], [], [offer("power_cell", available=False)], [valid, valid],
                     [{**valid, "verb": "BUILD"}], [{**valid, "requires": {"energy": 4}}]):
            with self.subTest(menu=menu):
                self.assertIsNone(plan_equipment_step("custodian", {**c, "affordances": menu},
                                                      allowed_actions={"CRAFT"}))

    def test_wire_archetype_id_counts_existing_power_cell(self):
        c = context(lots(SILICA_CELL=1, SALVAGE_COMPOSITE=1), affordances=[offer("power_cell")])
        c["inventory"].append({"archetype_id": "power_cell", "item_id": "item.cell",
                               "condition": 100})
        self.assertIsNone(plan_equipment_step("custodian", c, allowed_actions={"CRAFT"}))

    def test_wire_archetype_id_prevents_duplicate_tool(self):
        c = context(lots(SILICA_CELL=1, FERROUS_ORE=2), carrying_welder=False,
                    affordances=[offer("arc_welder")])
        c["inventory"].append({"archetype_id": "arc_welder", "item_id": "item.welder",
                               "condition": 100, "equipped_slot": "TOOL_SLOT"})
        self.assertIsNone(plan_equipment_step("custodian", c, allowed_actions={"CRAFT"}))

    def test_existing_archetype_takes_precedence_over_wire_alias(self):
        c = context(lots(SILICA_CELL=1, SALVAGE_COMPOSITE=1), affordances=[offer("power_cell")])
        c["inventory"].append({"archetype": "power_cell", "archetype_id": "arc_welder",
                               "item_id": "item.cell", "condition": 100})
        self.assertIsNone(plan_equipment_step("custodian", c, allowed_actions={"CRAFT"}))

    def test_required_legacy_lots_match_current_catalogue(self):
        material = lots(SILICA_CELL=2)
        self.assertIsNone(plan_equipment_step("custodian", context(material), allowed_actions={"CRAFT"}))
        material = lots(SILICA_CELL=1, SALVAGE_COMPOSITE=1)
        self.assertEqual(args(plan_equipment_step("custodian", context(material), allowed_actions={"CRAFT"})),
                         {"recipe_id": "power_cell"})
        material = lots(FERROUS_ORE=2, SILICA_CELL=1)
        self.assertEqual(args(plan_equipment_step("custodian", context(material, carrying_welder=False),
                                                   allowed_actions={"CRAFT"})), {"recipe_id": "arc_welder"})

    def test_authoritative_missing_denied_or_ambiguous_never_falls_back(self):
        material = lots(SILICA_CELL=2, SALVAGE_COMPOSITE=2)
        for menu in ([], [offer("power_cell", available=False)], [offer("power_cell"), offer("power_cell")],
                     [{**offer("power_cell"), "verb": "BUILD"}]):
            with self.subTest(menu=menu):
                c = context(material, affordances=menu)
                self.assertIsNone(plan_equipment_step("custodian", c, allowed_actions={"CRAFT"}))
        c = context(material, affordances=[offer("power_cell", available=False)])
        self.assertFalse(craft_option_has_materials({"raw": c["affordances"][0]}, c))

    def test_unquoted_advertisement_checks_legacy_materials(self):
        row = offer("power_cell")
        del row["requires"]
        for materials in (lots(SILICA_CELL=2), lots(SALVAGE_COMPOSITE=2), []):
            with self.subTest(materials=materials):
                c = context(materials, affordances=[row])
                self.assertFalse(craft_option_has_materials({"raw": row}, c))
                self.assertIsNone(plan_equipment_step("custodian", c, allowed_actions={"CRAFT"}))
        c = context(lots(SILICA_CELL=1, SALVAGE_COMPOSITE=1), affordances=[row])
        self.assertTrue(craft_option_has_materials({"raw": row}, c))
        self.assertEqual(args(plan_equipment_step("custodian", c, allowed_actions={"CRAFT"})),
                         {"recipe_id": "power_cell"})
        for resources in ({"energy": 2, "compute": 3}, {"energy": 5, "compute": 1}):
            with self.subTest(resources=resources):
                low = {**c, "resources": resources}
                self.assertIsNone(plan_equipment_step("custodian", low, allowed_actions={"CRAFT"}))

    def test_malformed_and_conflicting_quotes_do_not_authorize_craft(self):
        material = lots(SILICA_CELL=2, SALVAGE_COMPOSITE=2)
        valid = offer("power_cell")
        malformed_costs = (None, {}, {"energy": 4}, {"energy": 4, "compute": True},
                           {"energy": 4, "compute": "1"}, {"energy": 4, "compute": -1})
        for cost in malformed_costs:
            with self.subTest(cost=cost):
                row = {**valid, "requires": cost}
                c = context(material, affordances=[row])
                self.assertFalse(craft_option_has_materials({"raw": row}, c))
                self.assertIsNone(plan_equipment_step("custodian", c, allowed_actions={"CRAFT"}))
        conflicting = offer("power_cell", compute=2)
        c = context(material, affordances=[conflicting])
        self.assertFalse(craft_option_has_materials({"raw": valid}, c))

    def test_authoritative_offer_preserves_disabled_role_and_battery_target(self):
        c = context(lots(SILICA_CELL=1, SALVAGE_COMPOSITE=1), affordances=[offer("power_cell")])
        self.assertIsNone(plan_equipment_step("maintenance", c, allowed_actions={"CRAFT"}))
        self.assertIsNone(plan_equipment_step("quartermaster", c, allowed_actions={"CRAFT"}))
        self.assertIsNone(plan_equipment_step("custodian", c, allowed_actions=set()))
        self.assertIsNone(plan_equipment_step("custodian", c, {"battery_reserve_target": 0},
                                              allowed_actions={"CRAFT"}))

    @unittest.skipUnless(find_spec("noema_client"), "pinned SDK optional")
    def test_actual_sdk_canonical_offer_selects_power_cell_at_one_compute(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy

        raw = context(lots(SILICA_CELL=1, SALVAGE_COMPOSITE=1), affordances=[offer("power_cell")])
        raw.update(budgets={"energy": 4, "compute": 1, "storage": 14}, available_actions=["CRAFT"])
        raw["inventory"][0]["archetype_id"] = "arc_welder"
        observation = to_observation(raw)
        policy = ClientPolicy(allowed_actions=["CRAFT"])
        canonical = prepare_context(observation, [], policy)["canonical"]
        proposal = plan_equipment_step("custodian", canonical, allowed_actions={"CRAFT"})
        self.assertEqual(args(proposal), {"recipe_id": "power_cell"})
        checked = validate_proposal(proposal, observation, policy)
        self.assertEqual((checked.command, checked.arguments),
                         ("COMMIT", {"operation": "CRAFT", "recipe_id": "power_cell"}))
        self.assertTrue(craft_option_has_materials({"raw": canonical["affordances"][0]},
                                                  {**canonical, "material_lots": []}))
