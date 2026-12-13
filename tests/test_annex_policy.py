"""Agency contract checks over bounded observations, without transport."""
import importlib.util
import json
import unittest


def packet(role):
    return {"world_id": "test.reach", "genesis_id": "genesis.1", "role": role, "observation": {
        "player_id": "player.arc", "in_world": True, "sequence": 3, "cycle": 0,
        "location": {"room_id": "room.hub", "exits": [], "entities": [
            {"entity_id": "entity.cache", "label": "Cache", "stock_resource": "materials",
             "stock_amount": 5.2, "harvestable": True}]},
        "budgets": {"energy": 80, "compute": 64, "storage": 16}, "material_lots": [],
        "trades": [], "affordances": [{"action": "HARVEST", "verb": "COMMIT", "operation": "HARVEST",
            "requires": {"energy": 2, "compute": 1}, "available": True, "target_id": "entity.cache"}]}}


def survey(data):
    offers = data["observation"]["affordances"]
    offers.append({"action": "BUILD", "verb": "BUILD", "operation": "SURVEY_SITE",
                   "target_id": "site.public", "target_label": "Workshop Annex", "direction": "up",
                   "requires": {"energy": 1, "compute": 1}, "available": True})
    for name in ("relay", "generator", "storage_bay", "route_link", "archive_annex", "production_node"):
        offers.append({"action": "BUILD", "verb": "BUILD", "operation": "CONSTRUCT",
                       "class": name, "requires": {"storage": 4}, "available": False})


def add_exit(obs):
    obs["location"]["exits"].append({"direction": "up", "to_room_id": "room.deck",
                                    "to_room_name": "Workshop Annex", "two_way": True})
    obs["affordances"].append({"action": "BUILD", "verb": "BUILD", "operation": "CONSTRUCT",
                              "class": "production_node", "available": False, "requires": {
                                  "energy": 7, "compute": 3, "storage": 4, "influence": 0}})
    obs["affordances"].append({"action": "MOVE", "verb": "MOVE", "target_id": "up",
                              "requires": {"energy": 2}, "available": True})


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires official SDK")
class AnnexTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.annex_policy import decide
        self.decide = decide

    def test_architect_needs_candidate_sdk_and_sufficient_visible_benefit(self):
        p = packet("architect")
        survey(p)
        offers = p["observation"]["affordances"]
        production = offers.pop()
        self.assertIsNone(self.decide(p)["proposal"])
        offers.append(production)
        first = self.decide(p)
        if first["proposal"] is None:
            from noema_client.actions import validate_proposal
            from noema_client.types import ActionProposal
            from noema_client.observations import to_observation
            from noema_client.policy import ClientPolicy
            from noema_client.errors import NoemaError
            with self.assertRaises(NoemaError):
                validate_proposal(ActionProposal(action="SURVEY_SITE", target_id="site.public"),
                                  to_observation(p["observation"]), ClientPolicy(allowed_actions=["SURVEY_SITE"]))
            self.skipTest("candidate SDK required for survey")
        self.assertEqual(first["proposal"], {"command": "BUILD", "arguments": {
            "operation": "SURVEY_SITE", "entity_id": "site.public"}})
        self.assertEqual(self.decide(p), first)
        obs = p["observation"]
        obs.update(sequence=5, budgets={"energy": 79, "compute": 63, "storage": 16})
        offers[1].update(operation="EXTEND", requires={"energy": 6, "compute": 3, "storage": 5}, available=False)
        result = {"ok": True, "settled": True, "request_id": first["request_id"], "events": [
            {"event_type": "BUDGET_CONSUMED", "sequence": 4, "payload": {
                "player_id": "player.arc", "reason": "SURVEY_SITE", "cost_paid": {"energy": 1, "compute": 1}}},
            {"event_type": "SITE_SURVEYED", "sequence": 5, "payload": {
                "site_id": "site.public", "room_id": "room.hub", "direction": "up", "actor_id": "player.arc"}}],
            "observation": obs, "provenance": {"player_id": "player.arc"}}
        resumed = dict(p, memory=first["memory"])
        self.assertIsNone(self.decide(resumed)["proposal"])
        second = self.decide(dict(resumed, outcome=result))
        self.assertEqual(second["proposal"]["arguments"], {"operation": "HARVEST", "amount": 5, "entity_id": "entity.cache"})
        for invalid in (dict(result, settled=False), dict(result, request_id="stale"), dict(result, events=[])):
            self.assertEqual(self.decide(dict(resumed, outcome=invalid))["memory"], first["memory"])
        result["events"][-1]["payload"]["site_id"] = "site.other"
        self.assertIsNone(self.decide(dict(resumed, outcome=result))["proposal"])

    def test_builder_only_harvests_for_one_visible_gantry(self):
        p = packet("builder")
        obs = p["observation"]
        obs["affordances"].append({"action": "BUILD", "verb": "BUILD", "operation": "BUILD_CONTRIBUTE",
            "target_id": "entity.frame", "direction": "up", "target_label": "annex gantry",
            "requires": {"energy": 2, "compute": 1, "storage": 1}, "available": False})
        self.assertIsNone(self.decide(p)["proposal"])
        obs["location"]["entities"].append({"entity_id": "entity.frame", "label": "annex gantry",
                                            "entity_type": "PROJECT", "creator_id": "player.design"})
        first = self.decide(p)
        self.assertEqual(first["proposal"]["arguments"]["amount"], 1)
        obs["affordances"].append(obs["affordances"][-1])
        self.assertIsNone(self.decide(p)["proposal"])

    def test_operator_waits_for_reversible_access(self):
        p = packet("operator")
        self.assertIsNone(self.decide(p)["proposal"])
        add_exit(p["observation"])
        self.assertEqual(self.decide(p)["proposal"]["arguments"]["amount"], 3)
        p["observation"]["affordances"][-2]["requires"]["storage"] = 3
        self.assertIsNone(self.decide(p)["proposal"])
        p["observation"]["affordances"][-2]["requires"]["storage"] = 4
        edge = p["observation"]["location"]["exits"][0]
        edge["two_way"] = False
        self.assertIsNone(self.decide(p)["proposal"])

    def test_scope_and_rejection_survive_restart(self):
        p = packet("operator")
        add_exit(p["observation"])
        first = self.decide(p)
        p["memory"] = json.loads(json.dumps(first["memory"]))
        for patch in ({"genesis_id": "other"}, {"world_id": "other"}, {"role": "builder"}):
            self.assertIsNone(self.decide({**p, **patch})["proposal"])
        refused = self.decide(dict(p, outcome={"ok": False, "request_id": first["request_id"]}))
        self.assertEqual(refused["reason"], "rejected")
        self.assertIsNone(self.decide(dict(p, memory=refused["memory"]))["proposal"])

    def test_commission_requires_link_and_other_sponsor(self):
        p = packet("builder")
        obs = p["observation"]
        obs["budgets"]["storage"] = 15
        obs["material_lots"] = [{"amount": 1}]
        obs["location"]["entities"].append({"entity_id": "entity.frame", "label": "annex gantry",
                                            "entity_type": "PROJECT"})
        obs["affordances"].append({"action": "BUILD", "verb": "BUILD", "operation": "BUILD_CONTRIBUTE",
            "target_id": "entity.frame", "direction": "up", "target_label": "annex gantry",
            "player_id": "player.arc", "requires": {"energy": 2, "compute": 1, "storage": 1}, "available": True})
        p["memory"] = {"version": 1, "scope": ["test.reach", "genesis.1", "player.arc", "builder"],
                       "origin": "room.hub", "sequence": 3, "phase": "observe", "loaded": 1,
                       "project": "entity.frame"}
        self.assertIsNone(self.decide(p)["proposal"])
        obs["affordances"][-1]["player_id"] = "player.design"
        first = self.decide(p)
        self.assertEqual(first["proposal"]["arguments"]["operation"], "BUILD_CONTRIBUTE")
        p["memory"] = first["memory"]
        obs.update(sequence=6, budgets={"energy": 78, "compute": 63, "storage": 16}, material_lots=[])
        p["outcome"] = {"ok": True, "settled": True, "request_id": first["request_id"], "events": [
            {"event_type": "BUDGET_CONSUMED", "sequence": 4, "payload": {
                "player_id": "player.arc", "reason": "BUILD_CONTRIBUTE", "cost_paid": {
                    "energy": 2, "compute": 1, "storage": 1}}},
            {"event_type": "ENTITY_UPDATE", "sequence": 5, "payload": {
                "operation": "BUILD_CONTRIBUTE", "room_id": "room.hub", "actor_id": "player.arc",
                "entity_id": "entity.frame", "completed": True, "set": {"in_progress": False}}},
            {"event_type": "ROOM_COMMISSIONED", "sequence": 6, "payload": {
                "parent_room_id": "room.hub", "direction": "up", "actor_id": "player.arc",
                "project_id": "entity.frame", "room_id": "room.deck"}}],
            "observation": obs, "provenance": {"player_id": "player.arc"}}
        self.assertEqual(self.decide(p)["memory"], first["memory"])
        add_exit(obs)
        self.assertEqual(self.decide(p)["reason"], "commissioned")
        p["outcome"]["events"][-1]["payload"]["project_id"] = "entity.other"
        self.assertEqual(self.decide(p)["memory"], first["memory"])

    def test_operator_checks_actual_discount_and_returns_only_after_settlement(self):
        p = packet("operator")
        obs = p["observation"]
        p["memory"] = {"version": 1, "scope": ["test.reach", "genesis.1", "player.arc", "operator"],
                       "origin": "room.hub", "sequence": 3, "phase": "inside", "loaded": 3,
                       "annex": "room.deck", "origin_quote": 4}
        obs["location"] = {"room_id": "room.deck", "entities": [
            {"entity_id": "entity.shop", "label": "workshop", "entity_type": "INFRASTRUCTURE"}],
            "exits": [{"direction": "down", "to_room_id": "room.hub", "two_way": True}]}
        obs["material_lots"] = [{"amount": 3}]
        obs["budgets"]["storage"] = 13
        price = {"energy": 7, "compute": 3, "storage": 4, "influence": 0}
        obs["affordances"] = [{"action": "MOVE", "verb": "MOVE", "target_id": "down", "available": True,
                               "requires": {"energy": 1}},
                              {"action": "BUILD", "verb": "BUILD", "operation": "CONSTRUCT",
                               "class": "production_node", "available": True, "requires": price}]
        self.assertIsNone(self.decide(p)["proposal"])
        price["storage"] = 3
        first = self.decide(p)
        self.assertEqual(first["proposal"]["arguments"], {"operation": "CONSTRUCT", "class": "production_node"})
        p["memory"] = first["memory"]
        obs.update(sequence=5, budgets={"energy": 73, "compute": 61, "storage": 16}, material_lots=[])
        p["outcome"] = {"ok": True, "settled": True, "request_id": first["request_id"], "events": [
            {"event_type": "BUDGET_CONSUMED", "sequence": 4, "payload": {
                "player_id": "player.arc", "reason": "CONSTRUCT", "cost_paid": price, "class": "production_node"}},
            {"event_type": "ENTITY_CREATE", "sequence": 5, "payload": {
                "room_id": "room.deck", "owner_id": "player.arc", "entity_id": "entity.node",
                "entity_type": "INFRASTRUCTURE", "properties": {
                    "creator_id": "player.arc", "infra_type": "production_node", "in_progress": True}}}],
            "observation": obs, "provenance": {"player_id": "player.arc"}}
        second = self.decide(p)
        self.assertEqual(second["proposal"], {"command": "MOVE", "arguments": {"direction": "down"}})
        self.assertEqual(second["memory"]["paid"]["storage"], 3)
        price["storage"] = 4
        self.assertIsNone(self.decide(p)["proposal"])
