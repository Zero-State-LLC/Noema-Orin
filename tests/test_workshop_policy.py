"""Run the isolated maker policy through the same decision boundary as the Worker."""
import importlib.util
import unittest


def observation(held=1):
    return {"world_id": "test.frontier", "genesis_id": "genesis.1", "role": "custodian",
            "observation": {"player_id": "player.builder", "sequence": 33, "cycle": 12, "in_world": True,
                "location": {"room_id": "room.harbor", "entities": [
                    {"entity_id": "entity.ore", "stock_resource": "materials",
                     "stock_amount": 8, "harvestable": True, "label": "ore"}]},
                "budgets": {"energy": 15, "compute": 5, "storage": 16 - held},
                "material_lots": [{"amount": held, "grade": "SOUND"}],
                "affordances": [
                    {"action": "HARVEST", "verb": "COMMIT", "operation": "HARVEST", "target_id": "entity.ore",
                     "requires": {"energy": 2, "compute": 1}, "available": True},
                    *[{"action": "BUILD", "verb": "BUILD", "operation": "CONSTRUCT", "class": name,
                       "available": held >= 5, "requires": {"energy": 6, "compute": 3, "storage": 5, "influence": 0}}
                      for name in ("workshop", "relay", "generator", "storage_bay", "archive_annex", "route_link",
                                   "production_node")]]}}


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires official SDK")
class MakerTests(unittest.TestCase):
    def test_only_gather_missing_materials_then_use_fresh_affordable_build(self):
        from noema_orin.workshop_policy import decide
        first = decide(observation())
        self.assertEqual(first["proposal"], {"command": "COMMIT", "arguments":
                         {"operation": "HARVEST", "entity_id": "entity.ore", "amount": 4}})
        self.assertEqual(decide(observation())["request_id"], first["request_id"])
        second = decide(observation(5))
        self.assertEqual(second["proposal"], {"command": "BUILD", "arguments":
                         {"operation": "CONSTRUCT", "class": "workshop"}})

    def test_wait_for_other_work_or_insufficient_benefit(self):
        from noema_orin.workshop_policy import decide
        case = observation()
        offers = case["observation"]["affordances"]
        offers.append({"operation": "BUILD_CONTRIBUTE", "available": False})
        self.assertEqual(decide(case)["reason"], "finish_existing_site")
        offers.pop()
        offers.pop()
        self.assertEqual(decide(case)["reason"], "insufficient_potential_savings")

    def test_no_expansion_of_authority_or_excess_gathering(self):
        from noema_orin.workshop_policy import decide
        case = observation(5)
        case["observation"]["affordances"][1]["available"] = False
        self.assertIsNone(decide(case)["proposal"])
        case = observation()
        case["observation"]["affordances"][0]["acting_for"] = "org.other"
        self.assertIsNone(decide(case)["proposal"])
        case = observation()
        case["observation"]["budgets"]["energy"] = 7
        self.assertIsNone(decide(case)["proposal"])
        case = observation()
        case["observation"]["affordances"][0]["requires"]["energy"] = 0
        self.assertIsNone(decide(case)["proposal"])

    def test_insufficient_material_supply_does_not_strand_resources(self):
        from noema_orin.workshop_policy import decide
        case = observation()
        case["observation"]["location"]["entities"][0]["stock_amount"] = 2
        self.assertIsNone(decide(case)["proposal"])
