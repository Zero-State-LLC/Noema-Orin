"""Tests for the isolated receipt-bound apprenticeship decision."""
from copy import deepcopy
from dataclasses import asdict, replace
import unittest

from noema_orin.artificer_orders import VerifiedOrderCraft, propose_artificer_order
from noema_orin.scope import PersistenceScope

try:
    from noema_client.observations import to_observation
    from noema_client.policy import ClientPolicy
except ImportError:
    ClientPolicy = None

SCOPE = PersistenceScope("test.hosted-canonical.receipt-0123456789", "fixture.genesis.artificer-d",
                         "hosted", "agent-protocol/v1", "ctrl.maker", "player.maker")


def checkpoint():
    raw = {"identity_schema": "noema.observation-identity/1", **asdict(SCOPE), "cycle": 1, "sequence": 8,
           "location": {"room_id": "room.anchor"}, "in_world": True, "inventory": [],
           "budgets": {"energy": 4, "compute": 1},
           "material_lots": [{"material": mat, "amount": 1, "grade": "SOUND"}
                             for mat in ["SILICA_CELL", "SALVAGE_COMPOSITE"]],
           "open_contracts": [], "affordances": [
               {"action": "CRAFT", "verb": "COMMIT", "operation": "CRAFT",
                "recipe_id": "power_cell", "requires": {"energy": 4, "compute": 1}, "available": True}]}
    for contract, org, expires in [("contract.later", "org.second", 4), ("contract.first", "org.first", 3)]:
        raw["open_contracts"].append({"contract_id": contract, "org_id": org, "room_id": "room.anchor",
                                      "kind": "CRAFT_ITEM", "target_item_archetype": "power_cell",
                                      "reward_resource": "influence", "reward_amount": 1, "expires_cycle": expires})
        raw["affordances"].append({"target_id": contract, "org_id": org, "target_item_archetype": "power_cell",
                                   "resource": "influence", "action": "CONTRACT_FULFILL", "verb": "COMMIT",
                                   "operation": "CONTRACT_FULFILL", "available": False})
    frame = {"watch_live": "watch-live/1.0", "projection": "public", "freshness": "live", "world_status": "ACTIVE",
             "world_id": SCOPE.world_id, "cycle": 1, "sequence": 8, "rooms": [{"room_id": "room.anchor"}]}
    return raw, frame


def carrying(raw):
    raw["inventory"] = [{"item_id": "item.cell", "archetype_id": "power_cell", "quality": "STANDARD",
                         "condition": 100, "max_condition": 100, "forged_cycle": 1}]
    raw["affordances"][2]["available"] = True
    return {"event_id": "evt.cell", "event_type": "ENTITY_CREATE", "sequence": 7,
            "payload": {"entity_type": "OBJECT", "entity_id": "item.cell", "owner_id": SCOPE.player_id,
                        "location": {"kind": "CONTAINER", "container_entity_id": SCOPE.player_id},
                        "properties": {"creator_id": SCOPE.player_id, "origin_room_id": "room.anchor",
                                       "archetype": "power_cell", "quality": "STANDARD", "forged_cycle": 1},
                        "state": {"condition": 100, "max_condition": 100, "equipped_slot": None}}}


class Client:
    def __init__(self, raw):
        self.raw = raw
        self.policy = ClientPolicy()
        self.reads = 0

    def observe_readonly(self, **kwargs):
        assert kwargs == {"require_identity": True, "expected_genesis_id": SCOPE.genesis_id}
        self.reads += 1
        return to_observation(self.raw)


@unittest.skipUnless(ClientPolicy is not None, "pinned SDK optional")
class OrderTest(unittest.TestCase):
    def decide(self, raw, frame, witness=None):
        return propose_artificer_order(Client(raw), SCOPE, frame, witness=witness, fixture_opt_in=True)

    def test_craft_is_bound_to_earliest_live_order_and_exact_sdk_arguments(self):
        raw, frame = checkpoint()
        decision = self.decide(raw, frame)
        self.assertEqual((decision.contract_id, decision.org_id), ("contract.first", "org.first"))
        self.assertEqual(decision.proposal.action, "CRAFT")
        self.assertEqual(decision.proposal.arguments, {"recipe_id": "power_cell", "grade": "SOUND"})

    def test_fulfillment_binds_verified_craft_and_exact_carried_item(self):
        raw, frame = checkpoint()
        event = carrying(raw)
        witness = VerifiedOrderCraft(SCOPE, "contract.first", event)
        decision = self.decide(raw, frame, witness)
        self.assertEqual(decision.proposal.action, "CONTRACT_FULFILL")
        self.assertEqual(decision.proposal.arguments, {"contract_id": "contract.first"})
        self.assertIsNone(self.decide(raw, frame, VerifiedOrderCraft(SCOPE, "contract.later", event)))
        self.assertIsNone(self.decide(raw, frame, VerifiedOrderCraft(replace(SCOPE, controller_id="ctrl.foreign"),
                                                                       "contract.first", event)))
        raw["inventory"].append({**raw["inventory"][0], "item_id": "item.other"})
        self.assertIsNone(self.decide(raw, frame, witness))

    def test_rejects_conflicting_offer_or_expired_bound_order(self):
        raw, frame = checkpoint()
        event = carrying(raw)
        witness = VerifiedOrderCraft(SCOPE, "contract.first", event)
        raw["affordances"].append({**raw["affordances"][2], "org_id": "org.other"})
        self.assertIsNone(self.decide(raw, frame, witness))
        raw["affordances"].pop()
        raw["open_contracts"][1]["expires_cycle"] = 0
        self.assertIsNone(self.decide(raw, frame, witness))

    def test_declines_unsafe_scope_head_stale_quote_and_insufficient_typed_lots(self):
        raw, frame = checkpoint()
        client = Client(raw)
        self.assertIsNone(propose_artificer_order(client, SCOPE, frame))
        self.assertIsNone(propose_artificer_order(client, replace(SCOPE, genesis_id="fixture.other"), frame,
                                                fixture_opt_in=True))
        self.assertEqual(client.reads, 0)
        self.assertIsNone(self.decide(raw, {**frame, "sequence": 7}))
        bad = deepcopy(raw)
        bad["material_lots"][0]["grade"] = "WORN"
        self.assertIsNone(self.decide(bad, frame))
        bad = deepcopy(raw)
        bad["affordances"][0]["requires"]["compute"] = True
        self.assertIsNone(self.decide(bad, frame))

    def test_declines_non_owned_forged_or_post_receipt_changed_item(self):
        raw, frame = checkpoint()
        event = carrying(raw)
        for field, changed in [("owner_id", "player.other"), ("entity_type", "INFRASTRUCTURE")]:
            with self.subTest(field=field):
                bad = deepcopy(event)
                bad["payload"][field] = changed
                self.assertIsNone(self.decide(raw, frame, VerifiedOrderCraft(SCOPE, "contract.first", bad)))
        raw["inventory"][0]["condition"] = 99
        self.assertIsNone(self.decide(raw, frame, VerifiedOrderCraft(SCOPE, "contract.first", event)))


@unittest.skipIf(ClientPolicy is not None, "no-SDK compatibility lane")
class NoSdkTest(unittest.TestCase):
    def test_returns_none_before_observation(self):
        _, frame = checkpoint()
        self.assertIsNone(propose_artificer_order(object(), SCOPE, frame, fixture_opt_in=True))
