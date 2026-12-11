"""#355: the founder and the speaker post civic contracts from a treasury only the quartermaster can see.

On the Orin (2026-12-10/11), the engine showed the home org's treasury to m02 (a member, vault 8..64
storage) but never to m01 (its founder) or m05 (its notice holder). The engine lets both of them post a
contract escrowed from that treasury, yet the contract planner read the missing treasury as empty, so
neither had ever attempted a CONTRACT_POST.
"""
import tempfile
import unittest
from pathlib import Path

from noema_orin.memory import WorldMap
from noema_orin.shop_planner import (ORG_VAULT_MAX_AGE, founder_needs_exchange_visit, org_treasury,
                                     plan_civic_contract)

ORG = "org.compact.1"


def seen_by_quartermaster(seq, storage=10, energy=0):
    return {"self": "player.Ledger-Quartermaster", "sequence": seq,
            "organizations": [{"org_id": ORG, "my_role": "member",
                               "treasury": {"storage": storage, "energy": energy}}]}


def founder_view(seq, room="room.relay-quarter", entities=None):
    # The founder sees its org, but no treasury key at all.
    return {"self": "player.Aphelia-Founder", "sequence": seq,
            "resources": {"compute": 5, "energy": 3},
            "location": {"room_id": room, "entities": entities or []},
            "organizations": [{"org_id": ORG, "my_role": "founder"}],
            "open_contracts": []}


def args(p):
    """Without noema-client, _proposal returns a plain dict (synthetic tests run both ways)."""
    return p.arguments if hasattr(p, "arguments") else p["arguments"]


DAMAGED = [{"entity_id": "entity.relay-7", "entity_type": "INFRASTRUCTURE", "infra_type": "relay", "condition": 45}]


class SharedVaultTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.world = WorldMap(Path(tmp.name))
        self.addCleanup(self.world.close)

    def test_visible_treasury_is_shared_and_ages_out(self):
        self.assertEqual(self.world.observe_org_vaults("player.q", seen_by_quartermaster(100, storage=12)), 1)
        self.assertEqual(self.world.org_vault(ORG, 100 + ORG_VAULT_MAX_AGE), {"storage": 12, "energy": 0})
        self.assertIsNone(self.world.org_vault(ORG, 101 + ORG_VAULT_MAX_AGE))
        self.assertIsNone(self.world.org_vault("org.other", 100))
        self.assertIsNone(self.world.org_vault(ORG, None))

    def test_an_older_observation_never_replaces_a_newer_one(self):
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(200, storage=4))
        self.world.observe_org_vaults("player.late", seen_by_quartermaster(150, storage=60))
        self.assertEqual(self.world.org_vault(ORG, 200)["storage"], 4)

    def test_a_view_without_a_treasury_records_nothing(self):
        self.assertEqual(self.world.observe_org_vaults("player.f", founder_view(100)), 0)
        self.assertEqual(self.world.observe_org_vaults("player.f", {"organizations": []}), 0)
        self.assertIsNone(self.world.org_vault(ORG, 100))

    def test_own_view_wins_over_the_shared_level(self):
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(100, storage=40))
        own = seen_by_quartermaster(101, storage=2)
        self.assertEqual(org_treasury(own, ORG, self.world), {"storage": 2, "energy": 0})
        self.assertEqual(org_treasury(founder_view(101), ORG, self.world), {"storage": 40, "energy": 0})
        self.assertEqual(org_treasury(founder_view(101), ORG, None), {})


class FounderContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.world = WorldMap(Path(tmp.name))
        self.addCleanup(self.world.close)

    def test_founder_posts_repair_contract_from_the_shared_level(self):
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(300, storage=10))
        p = plan_civic_contract("founder", founder_view(310, entities=DAMAGED), ORG, world_map=self.world)
        self.assertIsNotNone(p)
        self.assertEqual(args(p)["contract_kind"], "REPAIR_TARGET")
        self.assertEqual(args(p)["reward_amount"], 3)

    def test_speaker_posts_too(self):
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(300, storage=10))
        view = founder_view(305, entities=DAMAGED)
        view["organizations"][0]["my_role"] = "member"
        self.assertEqual(args(plan_civic_contract("speaker", view, ORG, world_map=self.world))["contract_kind"],
                         "REPAIR_TARGET")

    def test_unknown_or_stale_treasury_still_posts_nothing(self):
        view = founder_view(300, entities=DAMAGED)
        self.assertIsNone(plan_civic_contract("founder", view, ORG, world_map=self.world))
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(100, storage=10))
        self.assertIsNone(plan_civic_contract("founder", view, ORG, world_map=self.world))

    def test_a_shared_level_too_low_for_the_reward_posts_nothing(self):
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(300, storage=2))
        self.assertIsNone(plan_civic_contract("founder", founder_view(301, entities=DAMAGED), ORG,
                                              world_map=self.world))


class ExchangeVisitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.world = WorldMap(Path(tmp.name))
        self.addCleanup(self.world.close)

    def test_a_funded_treasury_alone_does_not_pull_the_founder_back(self):
        # The exchange already lists a power cell and no cohort loadout is missing, so a storage-funded
        # treasury gives it nothing to post: returning would only turn around and leave again.
        self.world.observe_market_and_equipment("room.civic-exchange", "player.q", {
            "sequence": 299, "location": {"room_id": "room.civic-exchange", "entities": []},
            "shop_listings": [{"listing_id": "listing.1", "stall_id": "stall.1", "fills_remaining": 2,
                               "offer_asset": {"item_archetype": "power_cell"}}]})
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(300, storage=40, energy=0))
        self.assertFalse(founder_needs_exchange_visit(founder_view(301), ORG, self.world))
        # Before this fix any storage >= 4 pulled it back; the same view with the listing gone does return.
        self.world.observe_market_and_equipment("room.civic-exchange", "player.q", {
            "sequence": 302, "location": {"room_id": "room.civic-exchange", "entities": []}, "shop_listings": []})
        self.assertTrue(founder_needs_exchange_visit(founder_view(303), ORG, self.world))

    def test_return_when_the_exchange_would_post_a_delivery(self):
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(300, storage=0, energy=8))
        self.assertTrue(founder_needs_exchange_visit(founder_view(301), ORG, self.world))

    def test_return_when_the_exchange_would_post_a_craft_order(self):
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(300, storage=10))
        self.world.locate("player.Vellum-Archivist", "room.archive", 300, 16, 5)
        self.assertTrue(founder_needs_exchange_visit(founder_view(301), ORG, self.world))

    def test_no_return_from_inside_the_exchange_or_when_saturated(self):
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(300, storage=0, energy=8))
        self.assertFalse(founder_needs_exchange_visit(founder_view(301, room="room.civic-exchange"), ORG, self.world))
        full = founder_view(301)
        full["open_contracts"] = [{"contract_id": f"c.{i}", "org_id": ORG, "kind": "ATTEST_ROOM"} for i in range(2)]
        self.assertFalse(founder_needs_exchange_visit(full, ORG, self.world))


if __name__ == "__main__":
    unittest.main()


class SharedOpenContractTests(unittest.TestCase):
    """An observation lists only the current room's open contracts, but the engine caps an org at 3 across
    all rooms. Without a fleet-wide count, the founder and speaker would each post into an empty-looking room
    and then retry a refused 4th post every turn (a refusal releases the one-shot)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.world = WorldMap(Path(tmp.name))
        self.addCleanup(self.world.close)
        self.world.observe_org_vaults("player.q", seen_by_quartermaster(300, storage=20))

    def seen_in(self, room, contracts, seq=300, cycle=10):
        return {"sequence": seq, "cycle": cycle, "location": {"room_id": room},
                "open_contracts": [{"contract_id": c, "org_id": ORG, "room_id": room, "kind": k,
                                    "expires_cycle": exp} for c, k, exp in contracts]}

    def test_contracts_seen_anywhere_count_toward_the_org(self):
        self.world.observe_org_contracts("room.a", self.seen_in("room.a", [("c.1", "ATTEST_ROOM", 30)]))
        self.world.observe_org_contracts("room.b", self.seen_in("room.b", [("c.2", "REPAIR_TARGET", 30)]))
        self.assertEqual(sorted(c["contract_id"] for c in self.world.open_org_contracts(ORG, 10)), ["c.1", "c.2"])
        view = founder_view(301, entities=DAMAGED)
        view["cycle"] = 10
        self.assertIsNone(plan_civic_contract("founder", view, ORG, world_map=self.world))

    def test_a_kind_open_elsewhere_is_not_posted_twice(self):
        self.world.observe_org_contracts("room.a", self.seen_in("room.a", [("c.1", "REPAIR_TARGET", 30)]))
        view = founder_view(301, entities=DAMAGED)
        view.update(cycle=10, scars=[{"scar_id": "scar.1", "strength": 0.4}])
        self.assertEqual(args(plan_civic_contract("founder", view, ORG, world_map=self.world))["contract_kind"],
                         "ATTEST_ROOM")

    def test_revisiting_a_room_clears_contracts_gone_from_it(self):
        self.world.observe_org_contracts("room.a", self.seen_in("room.a", [("c.1", "ATTEST_ROOM", 30)]))
        self.world.observe_org_contracts("room.a", self.seen_in("room.a", [], seq=320))
        self.assertEqual(self.world.open_org_contracts(ORG, 10), [])

    def test_expired_contracts_stop_counting(self):
        self.world.observe_org_contracts("room.a", self.seen_in("room.a", [("c.1", "ATTEST_ROOM", 12)]))
        self.assertEqual(len(self.world.open_org_contracts(ORG, 11)), 1)
        self.assertEqual(self.world.open_org_contracts(ORG, 12), [])

    def test_a_view_without_the_contract_list_changes_nothing(self):
        self.world.observe_org_contracts("room.a", self.seen_in("room.a", [("c.1", "ATTEST_ROOM", 30)]))
        self.world.observe_org_contracts("room.a", {"sequence": 330, "location": {"room_id": "room.a"}})
        self.assertEqual(len(self.world.open_org_contracts(ORG, 10)), 1)
