"""Decision contract tests for the isolated power delivery project."""
import importlib.util
import json
import unittest


def request(role="engineer"):
    return {"world_id": "test.reach", "genesis_id": "genesis.1", "role": role,
            "partner_id": "player.b", "observation": {
                "player_id": "player.a", "sequence": 2, "cycle": 0, "in_world": True,
                "location": {"room_id": "room.hub", "entities": [
                    {"entity_id": "entity.ore", "label": "ore", "stock_resource": "materials",
                     "harvestable": True, "stock_amount": 9}],
                    "exits": [{"direction": "north", "to_room_id": "room.site", "two_way": True}]},
                "budgets": {"energy": 80, "compute": 64, "storage": 16}, "material_lots": [],
                "trades": [], "affordances": [
                    {"action": "HARVEST", "verb": "COMMIT", "operation": "HARVEST",
                     "target_id": "entity.ore", "requires": {"energy": 2, "compute": 1}, "available": True},
                    {"action": "MOVE", "verb": "MOVE", "target_id": "north",
                     "requires": {"energy": 2}, "available": True}]}}


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires official SDK")
class SupplyTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.supply_policy import decide
        self.decide = decide

    def test_different_roles_reserve_distinct_lots(self):
        for role, amount in (("engineer", 5), ("courier", 4)):
            packet = request(role)
            first = self.decide(packet)
            self.assertEqual(first["proposal"], {"command": "COMMIT", "arguments": {
                "operation": "HARVEST", "entity_id": "entity.ore", "amount": amount}})
            self.assertEqual(first, self.decide(packet))
            packet["memory"] = json.loads(json.dumps(first["memory"]))
            self.assertEqual(self.decide(packet)["reason"], "pending")
            for field in ("genesis_id", "partner_id", "role", "world_id"):
                self.assertIsNone(self.decide({**packet, field: "other"})["proposal"])

    def test_supply_requires_viable_transport(self):
        for field, value in (("exits", []), ("entities", [])):
            packet = request()
            packet["observation"]["location"][field] = value
            self.assertIsNone(self.decide(packet)["proposal"])
        packet = request()
        packet["observation"]["location"]["exits"] *= 2
        self.assertIsNone(self.decide(packet)["proposal"])

    def test_rejected_command_is_quarantined(self):
        packet = request()
        choice = self.decide(packet)
        rejected = self.decide(dict(packet, memory=choice["memory"], outcome={
            "request_id": choice["request_id"], "ok": False, "error": {"code": "NOT_FOUND"}}))
        self.assertEqual(rejected["reason"], "rejected")
        self.assertIsNone(self.decide(dict(packet, memory=rejected["memory"]))["proposal"])

    def test_missing_or_mismatched_effect_preserves_pending(self):
        packet = request()
        choice = self.decide(packet)
        result = {"request_id": choice["request_id"], "ok": True, "settled": True,
                  "provenance": {"player_id": "player.a"}, "events": []}
        for invalid in (result, dict(result, request_id="wrong"), dict(result, settled=False)):
            decision = self.decide(dict(packet, memory=choice["memory"], outcome=invalid))
            self.assertIsNone(decision["proposal"])
            self.assertEqual(decision["memory"], choice["memory"])

    def site_packet(self, role, phase):
        packet = request(role)
        obs = packet["observation"]
        obs["location"] = {"room_id": "room.site", "entities": [
            {"entity_type": "INFRASTRUCTURE", "entity_id": "entity.gen", "condition": 100, "label": "generator"}]}
        obs["budgets"]["energy"] = 68
        obs["affordances"] = [
            {"action": "TRADE", "verb": "TRADE", "target_id": "player.b", "available": True, "requires": {"compute": 1}},
            {"action": "CONVERT", "operation": "CONVERT", "verb": "COMMIT", "convert_mode": "power",
             "available": True, "requires": {"compute": 1}}]
        packet["memory"] = {"version": 1, "sequence": 2, "phase": phase, "site": "room.site",
                            "scope": ["test.reach", "genesis.1", "player.a", "player.b", role]}
        if role == "engineer":
            packet["memory"]["generator"] = "entity.gen"
        return packet

    def test_late_courier_skips_completed_work_and_never_reoffers(self):
        packet = self.site_packet("courier", "assist")
        obs = packet["observation"]
        obs["material_lots"] = [{"material": "SALVAGE_COMPOSITE", "amount": 4}]
        obs["budgets"]["storage"] = 12
        choice = self.decide(packet)
        self.assertEqual(choice["reason"], "sell")
        self.assertEqual(choice["proposal"]["arguments"]["offered"], {"storage": 3})
        obs["sequence"] += 1
        outcome = {"request_id": choice["request_id"], "ok": True, "settled": True,
                   "provenance": {"player_id": "player.a"}, "events": [
                       {"event_type": "TRADE_PROPOSED", "sequence": 3, "payload": {
                           "trade_id": "trade.1", "proposer_id": "player.a", "counterparty_id": "player.b",
                           "offered": {"storage": 3}, "requested": {"compute": 1}, "cost_paid": {"compute": 1}}}]}
        next_choice = self.decide(dict(packet, memory=choice["memory"], outcome=outcome))
        self.assertEqual(next_choice["reason"], "offered")
        self.assertEqual(next_choice["memory"]["trade_id"], "trade.1")
        self.assertIsNone(self.decide(dict(packet, memory=next_choice["memory"]))["proposal"])

    def test_trade_only_with_named_partner_at_exact_terms(self):
        packet = self.site_packet("engineer", "buy")
        obs = packet["observation"]
        obs["affordances"].append({"action": "TRADE_ACCEPT", "verb": "TRADE", "target_id": "trade.1",
                                    "requires": {"compute": 1}, "available": True})
        offer = {"trade_id": "trade.1", "proposer_id": "player.b", "counterparty_id": "player.a",
                 "requested": {"compute": 1}, "offered": {"storage": 3}, "role": "counterparty", "status": "OPEN"}
        for invalid in (dict(offer, proposer_id="player.other"), dict(offer, requested={"compute": True}),
                        dict(offer, requested={"compute": 2}), dict(offer, offered={"storage": 2})):
            obs["trades"] = [invalid]
            self.assertIsNone(self.decide(packet)["proposal"])
        obs["trades"] = [offer]
        choice = self.decide(packet)
        self.assertEqual(choice["proposal"], {"command": "TRADE", "arguments": {
            "phase": "accept", "trade_id": "trade.1"}})

    def test_power_requires_amount_storage_and_wear_to_agree(self):
        packet = self.site_packet("engineer", "convert")
        obs = packet["observation"]
        obs["budgets"]["storage"] = 13
        choice = self.decide(packet)
        obs["sequence"] = 5
        result = {"request_id": choice["request_id"], "ok": True, "settled": True,
                  "provenance": {"player_id": "player.a"}, "observation": {"budgets": {"storage": 16, "energy": 74}},
                  "events": [{"event_type": "BUDGET_CONSUMED", "sequence": 3, "payload": {
                      "player_id": "player.a", "reason": "CONVERT", "cost_paid": {"compute": 1}}},
                      {"event_type": "RESOURCE_TRANSFER", "sequence": 4, "payload": {
                          "from_id": "entity.gen", "to_id": "player.a", "resource": "energy", "amount": 6}},
                      {"event_type": "ENTITY_UPDATE", "sequence": 5, "payload": {
                          "entity_id": "entity.gen", "set": {"condition": 99}}}]}
        for invalid in (dict(result, events=result["events"][:-1]),
                        dict(result, observation={"budgets": {"storage": 16, "energy": 75}})):
            self.assertEqual(self.decide(dict(packet, memory=choice["memory"], outcome=invalid))["memory"],
                             choice["memory"])
        credited = self.decide(dict(packet, memory=choice["memory"], outcome=result))
        self.assertEqual(credited["reason"], "powered")
        self.assertEqual(credited["memory"]["energy_delivered"], 6)
        self.assertIsNone(self.decide(dict(packet, memory=credited["memory"]))["proposal"])

    def offer(self, cargo=3):
        packet = self.site_packet("courier", "sell")
        packet["memory"].update(generator="entity.gen", loaded=cargo)
        obs = packet["observation"]
        obs["material_lots"] = [{"material": "SALVAGE_COMPOSITE", "amount": cargo}]
        obs["budgets"]["storage"] = 16 - cargo
        choice = self.decide(packet)
        packet["memory"] = choice["memory"]
        packet["outcome"] = {"request_id": choice["request_id"], "ok": True, "settled": True,
                             "provenance": {"player_id": "player.a"}, "events": [
                                 {"event_type": "TRADE_PROPOSED", "sequence": 3, "payload": {
                                     "trade_id": "trade.1", "proposer_id": "player.a", "counterparty_id": "player.b",
                                     "offered": {"storage": 3}, "requested": {"compute": 1}, "cost_paid": {"compute": 1}}}]}
        self.record = dict(trade_id="trade.1", proposer_id="player.a", counterparty_id="player.b",
                           offered={"storage": 3}, requested={"compute": 1}, sequence=6, cycle=0)
        obs.update(sequence=7, trade_deliveries=[self.record],
                   material_lots=[] if cargo == 3 else [{"amount": 1}])
        obs["budgets"]["storage"] = 16 - (cargo - 3)
        return packet

    def test_courier_retains_exact_delivery_through_restart_and_eviction(self):
        for cargo in (3, 4):
            packet = self.offer(cargo)
            result = self.decide(packet)
            self.assertEqual(result["reason"], "delivered")
            memory = result["memory"]
            self.assertEqual(memory["offered_sequence"], 3)
            self.assertEqual(memory["offered_cycle"], 0)
            self.assertEqual(memory["loaded"], cargo - 3)
            self.assertEqual(memory["delivery"], self.record)
            self.assertIsNone(result["proposal"])
            self.record["offered"]["storage"] = 0
            self.assertEqual(memory["delivery"]["offered"], {"storage": 3})
            packet["observation"].update(sequence=19, trade_deliveries=[])
            del packet["outcome"]
            packet["memory"] = json.loads(json.dumps(memory))
            again = self.decide(packet)
            self.assertIsNone(again["proposal"])
            self.assertEqual(again["memory"]["delivery"], memory["delivery"])

    def test_unverified_closures_stay_offered(self):
        packet = self.offer()
        obs, r = packet["observation"], self.record
        for records in [[], [r, r], [r, dict(r, counterparty_id="player.c")],
                        [dict(r, trade_id=f"trade.{i}") for i in range(9)],
                        *[[dict(r, **fields)] for fields in [
                            dict(proposer_id="player.d"), dict(counterparty_id="player.c"),
                            dict(trade_id="trade.2"), dict(sequence=3), dict(sequence=8),
                            dict(sequence=6.0), dict(cycle=1), dict(cycle=False), dict(acting_for="org.1"),
                            dict(requested={"compute": True}), dict(offered={"storage": 3.0}),
                            dict(offered={"storage": 3, "energy": 1})]]]:
            obs["trade_deliveries"] = records
            result = self.decide(packet)
            self.assertIsNone(result["proposal"])
            self.assertEqual(result["memory"]["phase"], "offered")
        obs.update(trade_deliveries=[r], trades=[{"trade_id": r["trade_id"]}])
        self.assertEqual(self.decide(packet)["reason"], "offered")
        del obs["trade_deliveries"]
        obs["trades"] = []
        result = self.decide(packet)
        self.assertEqual(result["reason"], "offered")
        packet["memory"] = result["memory"]
        del packet["outcome"]
        obs.update(sequence=8, trade_deliveries=[r])
        self.assertEqual(self.decide(packet)["reason"], "delivered")

    def test_assist_spends_one_and_only_paid_delivery_clears_remaining_three(self):
        packet = self.site_packet("courier", "assist")
        obs = packet["observation"]
        packet["memory"]["loaded"] = 4
        obs["material_lots"] = [{"amount": 4}]
        obs["budgets"]["storage"] = 12
        cost = {"energy": 2, "compute": 1, "storage": 1}
        obs["affordances"].append(dict(action="BUILD", verb="BUILD", operation="BUILD_CONTRIBUTE",
                                       target_id="entity.gen", available=True, requires=cost))
        assist = self.decide(packet)
        self.assertEqual(assist["reason"], "assist")
        obs["sequence"] = 4
        obs["material_lots"] = [{"amount": 3}]
        obs["budgets"]["storage"] = 13
        events = [dict(event_type="BUDGET_CONSUMED", sequence=3, payload=dict(
                       player_id="player.a", reason="BUILD_CONTRIBUTE", cost_paid=cost)),
                  dict(event_type="ENTITY_UPDATE", sequence=4, payload=dict(
                       operation="BUILD_CONTRIBUTE", actor_id="player.a", entity_id="entity.gen",
                       room_id="room.site", completed=True, set={"in_progress": False}))]
        result = dict(request_id=assist["request_id"], ok=True, settled=True, events=events,
                      provenance={"player_id": "player.a"})
        sell = self.decide(dict(packet, memory=assist["memory"], outcome=result))
        self.assertEqual(sell["reason"], "sell")
        self.assertEqual(sell["memory"]["loaded"], 3)
        trade = self.offer()
        outcome = trade["outcome"]
        outcome["request_id"] = sell["request_id"]
        outcome["events"][0]["sequence"] = 5
        obs.update(sequence=8, trade_deliveries=[dict(self.record, sequence=8)])
        held = self.decide(dict(packet, memory=sell["memory"], outcome=outcome))
        self.assertEqual(held["reason"], "offered")
        obs.update(material_lots=[])
        obs["budgets"]["storage"] = 16
        paid = self.decide(dict(packet, memory=sell["memory"], outcome=outcome))
        self.assertEqual(paid["reason"], "delivered")
        self.assertEqual(paid["memory"]["loaded"], 0)
        self.assertIsNone(paid["proposal"])

    def test_legacy_offer_and_stale_observation_cannot_claim_delivery(self):
        packet = self.offer()
        paid = self.decide(packet)
        del packet["outcome"]
        legacy = dict(paid["memory"], phase="offered", loaded=4)
        for name in ("delivery", "offered_sequence", "offered_cycle"):
            del legacy[name]
        self.assertEqual(self.decide(dict(packet, memory=legacy))["reason"], "offered")
        packet["observation"]["sequence"] -= 1
        self.assertEqual(self.decide(dict(packet, memory=paid["memory"]))["memory"], paid["memory"])

    def test_marked_engineer_loaded_tracks_post_payment_lots(self):
        for step, amount, events in [
            ("build", 0, [
                ("BUDGET_CONSUMED", dict(player_id="player.a", reason="CONSTRUCT",
                                         cost_paid=dict(energy=8, compute=3, storage=5, influence=0))),
                ("ENTITY_CREATE", dict(room_id="room.site", owner_id="player.a", entity_id="entity.gen",
                                       entity_type="INFRASTRUCTURE",
                                       properties=dict(infra_type="generator", creator_id="player.a")))]),
            ("buy", 3, [
                ("TRADE_ACCEPTED", dict(trade_id="trade.1", accepted_by="player.a", acting_for=None)),
                ("RESOURCE_TRANSFER", dict(trade_id="trade.1", from_id="player.a", to_id="player.b",
                                           leg="requested", resources={"compute": 1})),
                ("RESOURCE_TRANSFER", dict(trade_id="trade.1", from_id="player.b", to_id="player.a",
                                           leg="offered", resources={"storage": 3}))]),
            ("convert", 0, [
                ("BUDGET_CONSUMED", dict(player_id="player.a", reason="CONVERT", cost_paid={"compute": 1})),
                ("RESOURCE_TRANSFER", dict(from_id="entity.gen", to_id="player.a", resource="energy", amount=6)),
                ("ENTITY_UPDATE", dict(entity_id="entity.gen", set={"condition": 99}))])
        ]:
            packet = self.site_packet("engineer", step)
            packet["memory"].update(loaded=5, pending=dict(step=step, id="supply.1",
                args=dict(operation=step.upper() if step!="build" else "CONSTRUCT", trade_id="trade.1"),
                energy=68, storage=13, condition=100))
            obs = packet["observation"]
            obs.update(trade_deliveries=[], sequence=2+len(events),
                       material_lots=[dict(amount=amount)] if amount else [])
            obs["budgets"].update(storage=16-amount, energy=74)
            packet["outcome"] = dict(ok=True, settled=True, provenance=dict(player_id="player.a"),
                request_id="supply.1", observation=obs, events=[
                    dict(sequence=i, event_type=t, payload=p) for i,(t,p) in enumerate(events,3)])
            self.assertEqual(self.decide(packet)["memory"]["loaded"], amount)
            obs["material_lots"] = [dict(amount=1)]
            self.assertEqual(self.decide(packet)["memory"], packet["memory"])
