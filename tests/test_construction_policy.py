"""Public observations in, constrained proposals out. No credentials or network."""
import importlib.util
import json
import subprocess
import sys
import unittest


def request(seq=4, targets=("entity.workshop",)):
    return {"world_id": "test.reach", "genesis_id": "genesis.1", "role": "custodian",
            "observation": {
                "player_id": "player.rivet", "sequence": seq, "cycle": 2, "in_world": True,
                "location": {"room_id": "room.hub", "entities": [
                    {"entity_id": target, "entity_type": "INFRASTRUCTURE", "label": "Workshop"}
                    for target in targets]},
                "budgets": {"energy": 6, "compute": 4, "storage": 15},
                "affordances": [
                    {"action": "BUILD", "verb": "BUILD", "operation": "BUILD_CONTRIBUTE",
                     "available": True, "target_id": target, "requires": {"energy": 2, "compute": 1, "storage": 1}}
                    for target in targets]}}


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires official SDK")
class ConstructionPolicyTests(unittest.TestCase):
    def test_offer_becomes_only_the_exact_validated_wire_command(self):
        result = subprocess.run([sys.executable, "-m", "noema_orin.construction_policy"],
                                input=json.dumps(request()), text=True, check=True, capture_output=True)
        decision = json.loads(result.stdout)
        self.assertEqual(decision["proposal"], {"command": "BUILD", "arguments": {
            "operation": "BUILD_CONTRIBUTE", "entity_id": "entity.workshop"}})
        self.assertTrue(decision["request_id"])

    def test_restart_waits_for_attributable_settlement(self):
        from noema_orin.construction_policy import decide
        first = decide(request())
        resumed = dict(request(8), memory=json.loads(json.dumps(first["memory"])))
        self.assertEqual(decide(resumed)["reason"], "pending")
        result = {"request_id": first["request_id"], "ok": True, "settled": True,
                  "provenance": {"player_id": "player.rivet"},
                  "events": [{"event_type": "BUDGET_CONSUMED", "sequence": 6,
                              "payload": {"player_id": "player.rivet", "reason": "BUILD_CONTRIBUTE",
                                          "cost_paid": {"energy": 2, "compute": 1, "storage": 1}}},
                             {"event_type": "ENTITY_UPDATE", "sequence": 7,
                              "payload": {"operation": "BUILD_CONTRIBUTE", "entity_id": "entity.workshop",
                                          "actor_id": "player.rivet", "room_id": "room.hub", "completed": True,
                                          "set": {"in_progress": False}}}]}
        for invalid in (dict(result, settled=False), dict(result, request_id="wrong"),
                        dict(result, events=[]), dict(result, events=result["events"][1:]),
                        dict(result, events=[result["events"][0], *result["events"]]), dict(result, provenance={"player_id": "player.other"})):
            decision = decide(dict(resumed, outcome=invalid))
            self.assertIsNone(decision["proposal"])
            self.assertEqual(decision["memory"], first["memory"])
        settled = decide(dict(resumed, outcome=result))
        self.assertIsNone(settled["proposal"])
        self.assertEqual(settled["memory"]["history"][-1]["status"], "completed")

    def test_budget_rejection_selects_alternative_and_stops_repeated_failures(self):
        from noema_orin.construction_policy import decide
        first = decide(request())
        def reject(previous, seq, *sites):
            return decide(dict(request(seq, sites or ("entity.workshop",)), memory=previous["memory"],
                               outcome={"request_id": previous["request_id"], "ok": False,
                                        "error": {"code": "BUDGET_EXCEEDED"}}))
        alt = reject(first, 4, "entity.workshop", "entity.yard")
        self.assertEqual(alt["proposal"]["arguments"]["entity_id"], "entity.yard")
        waiting = reject(alt, 4)
        self.assertIsNone(waiting["proposal"])
        for seq in (8, 16):
            retry = decide(dict(request(seq), memory=waiting["memory"]))
            waiting = reject(retry, seq)
        self.assertIsNone(decide(dict(request(200), memory=waiting["memory"]))["proposal"])

    def test_unknown_target_and_permission_failures_never_retry(self):
        from noema_orin.construction_policy import decide
        first = decide(request())
        for code in ("NOT_FOUND", "NOT_AUTHORIZED", "INCIDENT", "SEAL_MISMATCH"):
            rejected = {"request_id": first["request_id"], "ok": False, "error": {"code": code}}
            nxt = decide(dict(request(99), outcome=rejected, memory=first["memory"]))
            self.assertIsNone(nxt["proposal"])
            self.assertIsNone(decide(dict(request(100), memory=nxt["memory"]))["proposal"])

    def test_scope_replay_and_malformed_inputs_fail_closed(self):
        from noema_orin.construction_policy import decide
        first = decide(request())
        for invalid in (dict(request(), role="founder"), dict(request(3), memory=first["memory"]),
                        dict(request(), genesis_id="genesis.2", memory=first["memory"]),
                        dict(request(), memory={}), dict(request(), memory=None), []):
            self.assertIsNone(decide(invalid)["proposal"])
        for field, value in (("available", False), ("available", 1), ("target_id", "entity.other"),
                             ("requires", {"energy": 2, "compute": 1, "storage": True}),
                             ("operation", "CONSTRUCT"), ("acting_for", "org.other")):
            case = request()
            case["observation"]["affordances"][0][field] = value
            self.assertIsNone(decide(case)["proposal"])
        for key, value in (("energy", 1), ("storage", -1), ("compute", True)):
            case = request()
            case["observation"]["budgets"][key] = value
            self.assertIsNone(decide(case)["proposal"])
        case = request()
        case["observation"]["affordances"] *= 2
        self.assertIsNone(decide(case)["proposal"])

    def test_retention_bounds_and_private_text(self):
        from noema_orin.construction_policy import decide
        case = request()
        case["observation"]["messages"] = [{"text": "PRIVATE MESSAGE"}]
        case["observation"]["affordances"][0]["cmd"] = "PRIVATE COMMAND"
        first = decide(case)
        self.assertNotIn("PRIVATE", json.dumps(first))
        for i in range(48):
            rejected = {"request_id": first["request_id"], "ok": False,
                        "error": {"code": "NOT_FOUND", "message": "PRIVATE FAILURE"}}
            first = decide(dict(request(5+i, (f"entity.site.{i}",)), memory=first["memory"], outcome=rejected))
            self.assertNotIn("PRIVATE", json.dumps(first))
            self.assertLessEqual(len(first["memory"]["history"]), 32)


def shortage():
    packet = request()
    obs = packet["observation"]
    obs["budgets"]["storage"] = 16
    obs["material_lots"] = []
    obs["location"]["entities"].append({"entity_id": "entity.mine", "stock_resource": "materials",
                                        "stock_amount": 3, "harvestable": True})
    obs["affordances"][0].update(available=False, reason="You do not have materials in hold.")
    obs["affordances"].append({"action": "HARVEST", "operation": "HARVEST", "verb": "COMMIT",
                               "target_id": "entity.mine", "available": True,
                               "requires": {"energy": 2, "compute": 1}})
    return packet


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires official SDK")
class HelperGatherTests(unittest.TestCase):
    def test_one_material_then_contribute_only_after_matching_settlement(self):
        from noema_orin.construction_policy import decide
        gather = decide(shortage())
        self.assertEqual(gather["proposal"], {"command": "COMMIT", "arguments": {
            "operation": "HARVEST", "entity_id": "entity.mine", "amount": 1}})
        resumed = dict(request(7), memory=gather["memory"])
        self.assertEqual(decide(resumed)["reason"], "pending")
        result = {"ok": True, "settled": True, "request_id": gather["request_id"],
                  "provenance": {"player_id": "player.rivet"},
                  "events": [{"event_type": "BUDGET_CONSUMED", "sequence": 5,
                              "payload": {"player_id": "player.rivet", "reason": "HARVEST",
                                          "cost_paid": {"energy": 2, "compute": 1}}},
                             {"event_type": "RESOURCE_TRANSFER", "sequence": 6, "payload": {
                      "kind": "harvest", "from_id": "entity.mine", "to_id": "player.rivet",
                      "amount": 1, "resource": "materials"}}]}
        choice = decide(dict(resumed, outcome=result))
        self.assertEqual(choice["proposal"]["arguments"]["operation"], "BUILD_CONTRIBUTE")
        self.assertEqual(choice["memory"]["history"][0]["status"], "gathered")
        result["events"][1]["payload"]["from_id"] = "entity.unrelated"
        self.assertIsNone(decide(dict(resumed, outcome=result))["proposal"])

    def test_no_harvest_on_ambiguous_or_insufficient_supply(self):
        from noema_orin.construction_policy import decide
        for key, value in (("material_lots", None), ("material_lots", [{"amount": 1}]),
                           ("budgets", {"energy": 3, "compute": 1, "storage": 16})):
            case = shortage()
            case["observation"][key] = value
            self.assertIsNone(decide(case)["proposal"])
        case = shortage()
        case["observation"]["affordances"][0]["reason"] = "Not authorized"
        self.assertIsNone(decide(case)["proposal"])

    def test_ready_site_wins_and_bad_receipt_keeps_the_validated_reservation(self):
        from noema_orin.construction_policy import decide
        case = shortage()
        ready = request(4, ("entity.annex",))["observation"]
        case["observation"]["location"]["entities"].extend(ready["location"]["entities"])
        case["observation"]["affordances"].extend(ready["affordances"])
        first = decide(case)
        self.assertEqual(first["proposal"]["arguments"]["entity_id"], "entity.annex")
        invalid = {"request_id": first["request_id"], "ok": True, "settled": True,
                   "provenance": {"player_id": "player.rivet"}, "events": [None]}
        resumed = decide(dict(case, memory=first["memory"], outcome=invalid))
        self.assertIsNone(resumed["proposal"])
        self.assertEqual(resumed["memory"], first["memory"])
