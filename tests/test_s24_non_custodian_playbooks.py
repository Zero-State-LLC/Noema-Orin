"""Slice S24 (#355) regression tests for non-custodian playbook and adapter traps."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

from noema_orin.memory import Memory, WorldMap
from noema_orin.orin_adapter import OrinAdapter, _can_supply, _offered_here
from noema_orin.playbooks.common import PlaybookContext
from noema_orin.playbooks.founder import run_founder_playbook
from noema_orin.playbooks.quartermaster import run_quartermaster_playbook
from noema_orin.roles import role_for

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
ORG = "org.fixture.compact"
FIXTURE_WORLD = "world.s24-fixture"


def _make_adapter(role: str, tmp: str, *, self_id: str) -> OrinAdapter:
    spec = role_for(role)
    ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief=str(spec["brief"]))
    ad.allowed = frozenset(spec["allow"])
    ad.verbs = set(spec["verbs"])
    ad.supply = tuple(spec.get("supply") or ())
    ad.builds = tuple(spec.get("builds") or ())
    ad.default_args = dict(spec.get("args") or {})
    ad.explorer = role == "surveyor"
    ad.self_id = self_id
    ad.health.role = f"m-{role}"
    ad.memory = Memory(Path(tmp) / role / "mind")
    ad.world_map = WorldMap(Path(tmp) / role / "map")
    return ad


class S24AdapterGuardUnitTests(unittest.TestCase):
    """Pure unit tests for _offered_here hidden-verb filtering and _can_supply budget checks."""

    def test_offered_here_skips_hidden_verbs(self):
        canonical = {
            "affordances": [
                {"action": "TRADE", "operation": "TRADE", "available": True},
                {"action": "SANCTION", "operation": "SANCTION", "available": False, "reason": "Insufficient energy"},
            ]
        }
        self.assertTrue(_offered_here(canonical, {"TRADE", "SANCTION"}))
        self.assertFalse(_offered_here(canonical, {"TRADE", "SANCTION"}, hidden={"TRADE", "SANCTION"}))

        with_harvest = {
            "affordances": [
                *canonical["affordances"],
                {"action": "HARVEST", "operation": "HARVEST", "available": False, "reason": "Insufficient energy"},
            ]
        }
        self.assertTrue(_offered_here(with_harvest, {"TRADE", "SANCTION", "HARVEST"}, hidden={"TRADE", "SANCTION"}))

    def test_can_supply_enforces_actor_compute_and_recipient_free_storage(self):
        opt = {"action": "SUPPLY", "target_id": "player.Rivet-Custodian", "raw": {"resource": "storage"}}
        base_canon = {
            "self": "player.Tallow-Quartermaster",
            "resources": {"energy": 10, "attention": 8, "compute": 4, "storage": 16},
            "players_here": [{"player_id": "player.Rivet-Custodian", "handle": "Rivet-Custodian"}],
            "organizations": [
                {
                    "org_id": ORG,
                    "treasury": {"storage": 10},
                    "offices": [
                        {
                            "office_id": "office.qm",
                            "authority_profile": "OPERATE_RESOURCE_ACCOUNT",
                            "status": "OCCUPIED",
                            "holder_id": "player.Tallow-Quartermaster",
                            "holder_handle": "Tallow-Quartermaster",
                        }
                    ],
                }
            ],
        }

        # Actor compute < 1 -> rejected before sending BUDGET_EXCEEDED SUPPLY.
        no_compute = {**base_canon, "resources": {**base_canon["resources"], "compute": 0}}
        self.assertEqual(_can_supply(opt, no_compute), (False, 0))

        # Recipient free_storage == 0 in players_here -> rejected.
        full_peer = {
            **base_canon,
            "players_here": [{"player_id": "player.Rivet-Custodian", "handle": "Rivet-Custodian", "free_storage": 0}],
        }
        self.assertEqual(_can_supply(opt, full_peer), (False, 0))

        # Recipient free_storage == 2 in players_here -> clamped to 2 (free_storage >= amount).
        partial_peer = {
            **base_canon,
            "players_here": [{"player_id": "player.Rivet-Custodian", "handle": "Rivet-Custodian", "free_storage": 2}],
        }
        self.assertEqual(_can_supply(opt, partial_peer), (True, 2))

        # Recipient free_storage from shared world_map.position(pid).
        with tempfile.TemporaryDirectory() as d:
            wm = WorldMap(Path(d) / "map")
            try:
                wm.locate("player.Rivet-Custodian", "room.relay", energy=8, free_storage=0, sequence=50)
                self.assertEqual(_can_supply(opt, base_canon, world_map=wm), (False, 0))

                wm.locate("player.Rivet-Custodian", "room.relay", energy=8, free_storage=1, sequence=51)
                self.assertEqual(_can_supply(opt, base_canon, world_map=wm), (True, 1))

                wm.locate("player.Rivet-Custodian", "room.relay", energy=8, free_storage=12, sequence=52)
                self.assertEqual(_can_supply(opt, base_canon, world_map=wm), (True, 3))
            finally:
                wm.close()


@unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
class S24PlaybookAndAdapterRegressionTests(unittest.TestCase):
    """End-to-end regression tests for all three S24 non-custodian traps."""

    def test_surveyor_idle_skip_not_suppressed_by_hidden_trade_and_sanction(self):
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        policy = build_policy("surveyor")
        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("surveyor", d, self_id="player.fixture.surveyor")
            # Disable playbook routing so we directly exercise decide()'s idle_skip path.
            ad._plan = lambda context, options: None

            def _fail_if_asked(*_args, **_kwargs):
                raise AssertionError("_ask must not be called when only hidden verbs (TRADE/SANCTION) are offered")

            ad._ask = _fail_if_asked
            try:
                ad.world_map.observe("room.exchange", "Civic Exchange", 50, ["room.edge"], ["TRADE", "SANCTION", "WAIT"])
                ad.world_map.observe("room.edge", "Edge Node", 10, ["room.exchange"], ["HARVEST", "WAIT"])

                raw = {
                    "sequence": 60,
                    "cycle": 15,
                    "player_id": "player.fixture.surveyor",
                    "world": FIXTURE_WORLD,
                    "location": {
                        "room_id": "room.exchange",
                        "name": "Civic Exchange",
                        "entities": [{"entity_id": "entity.stall-1", "entity_type": "INFRASTRUCTURE", "condition": 90}],
                        "exits": [{"direction": "east", "to_room_id": "room.edge"}],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 6, "storage": 16},
                    "affordances": [
                        {"action": "TRADE", "operation": "TRADE", "verb": "COMMIT", "target_id": "listing.1", "available": True},
                        {"action": "SANCTION", "operation": "SANCTION", "verb": "COMMIT", "target_id": "player.other", "available": True},
                        {"action": "INSPECT", "target_id": "entity.stall-1", "available": True},
                        {"action": "LOOK", "available": True},
                        {"action": "MOVE", "target_id": "east", "direction": "east", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs = to_observation(raw)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertEqual(ad.stats.get("idle_skip"), 1)
                self.assertEqual(ad.stats.get("fallback"), 0)
                self.assertEqual((prop.action, prop.target_id), ("MOVE", "east"))
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_quartermaster_runs_contract_fulfill_craft_and_trade_with_ready_barter_stall(self):
        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("quartermaster", d, self_id="player.Tallow-Quartermaster")
            try:
                base_canon = {
                    "self": "player.Tallow-Quartermaster",
                    "sequence": 70,
                    "resources": {"energy": 12, "attention": 8, "compute": 6, "storage": 12},
                    "location": {
                        "room_id": "room.civic-exchange",
                        "name": "Civic Exchange",
                        "entities": [
                            {
                                "entity_id": "entity.stall-1",
                                "entity_type": "INFRASTRUCTURE",
                                "infra_type": "barter_stall",
                                "condition": 90,
                                "in_progress": False,
                                "owner_org_id": ORG,
                            }
                        ],
                        "exits": [],
                    },
                    "organizations": [{"org_id": ORG, "my_role": "member", "treasury": {"storage": 20, "energy": 12}}],
                    # Listings already present so plan_quartermaster_shop returns None.
                    "stall_listings": [
                        {"listing_id": "list.own.1", "org_id": ORG, "fills_remaining": 2, "offer_json": '{"material": "ore"}'},
                        {"listing_id": "list.own.2", "org_id": ORG, "fills_remaining": 2, "offer_json": '{"item": "power_cell"}'},
                    ],
                    "inventory": [],
                }

                # 1. CONTRACT_FULFILL executes even with ready barter_stall in room.
                opts_cf = [
                    {
                        "action": "CONTRACT_FULFILL",
                        "target_id": "contract.qm.1",
                        "raw": {"operation": "CONTRACT_FULFILL", "contract_id": "contract.qm.1", "available": True},
                    },
                    {"action": "WAIT", "raw": {"action": "WAIT", "available": True}},
                ]
                res_cf = run_quartermaster_playbook(
                    PlaybookContext(ad, base_canon, opts_cf, "quartermaster", "room.civic-exchange", 70, {}, {})
                )
                self.assertIsNotNone(res_cf)
                self.assertEqual(res_cf.state, "QUARTERMASTER_CONTRACT_FULFILL")
                self.assertEqual(res_cf.proposal.action, "CONTRACT_FULFILL")
                self.assertEqual((res_cf.proposal.arguments or {}).get("contract_id"), "contract.qm.1")

                # 2. CRAFT executes even with ready barter_stall in room.
                craft_canon = {
                    **base_canon,
                    "cargo_lots": [{"material": "refined_alloy", "quantity": 2}],
                }
                opts_craft = [
                    {
                        "action": "CRAFT",
                        "target_id": "recipe.tool",
                        "raw": {
                            "operation": "CRAFT",
                            "recipe_id": "recipe.tool",
                            "ingredients": [{"material": "refined_alloy", "quantity": 1}],
                            "available": True,
                        },
                    },
                    {"action": "WAIT", "raw": {"action": "WAIT", "available": True}},
                ]
                res_craft = run_quartermaster_playbook(
                    PlaybookContext(ad, craft_canon, opts_craft, "quartermaster", "room.civic-exchange", 71, {}, {})
                )
                self.assertIsNotNone(res_craft)
                self.assertEqual(res_craft.state, "QUARTERMASTER_CRAFT")
                self.assertEqual(res_craft.proposal.action, "CRAFT")

                # 3. TRADE fulfill (external listing) executes even with ready barter_stall in room.
                trade_canon = {
                    **base_canon,
                    "shop_listings": [
                        {
                            "listing_id": "list.ext.1",
                            "owner_id": "org.other",
                            "fills_remaining": 1,
                            "offer_asset": {"kind": "ITEM", "archetype": "power_cell"},
                            "ask_asset": {"kind": "RESOURCE", "resource": "energy", "amount": 2},
                        },
                    ],
                }
                opts_trade = [
                    {
                        "action": "TRADE",
                        "target_id": "list.ext.1",
                        "raw": {
                            "operation": "TRADE",
                            "phase": "fulfill",
                            "listing_id": "list.ext.1",
                            "available": True,
                        },
                    },
                    {"action": "WAIT", "raw": {"action": "WAIT", "available": True}},
                ]
                res_trade = run_quartermaster_playbook(
                    PlaybookContext(ad, trade_canon, opts_trade, "quartermaster", "room.civic-exchange", 72, {}, {})
                )
                self.assertIsNotNone(res_trade)
                self.assertEqual(res_trade.state, "QUARTERMASTER_TRADE_FULFILL")
                self.assertEqual(res_trade.proposal.action, "TRADE")
                self.assertEqual((res_trade.proposal.arguments or {}).get("listing_id"), "list.ext.1")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_quartermaster_skips_supply_when_compute_zero_or_recipient_hold_full(self):
        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("quartermaster", d, self_id="player.Tallow-Quartermaster")
            ad.role_handles = {"custodian": "Rivet-Custodian"}
            try:
                ad.world_map.locate("player.Rivet-Custodian", "room.relay", energy=8, free_storage=0, sequence=80)
                opts = [
                    {
                        "action": "SUPPLY",
                        "target_id": "player.Rivet-Custodian",
                        "raw": {"operation": "SUPPLY", "player_id": "player.Rivet-Custodian", "resource": "storage"},
                    },
                    {"action": "WAIT", "raw": {"action": "WAIT", "available": True}},
                ]
                canon_full_recipient = {
                    "self": "player.Tallow-Quartermaster",
                    "sequence": 81,
                    "resources": {"energy": 10, "attention": 8, "compute": 4, "storage": 16},
                    "players_here": [{"player_id": "player.Rivet-Custodian", "handle": "Rivet-Custodian"}],
                    "location": {"room_id": "room.relay", "name": "Relay", "entities": [], "exits": []},
                    "organizations": [
                        {
                            "org_id": ORG,
                            "treasury": {"storage": 15},
                            "offices": [
                                {
                                    "office_id": "office.qm",
                                    "authority_profile": "OPERATE_RESOURCE_ACCOUNT",
                                    "status": "OCCUPIED",
                                    "holder_id": "player.Tallow-Quartermaster",
                                    "holder_handle": "Tallow-Quartermaster",
                                }
                            ],
                        }
                    ],
                }
                res = run_quartermaster_playbook(
                    PlaybookContext(ad, canon_full_recipient, opts, "quartermaster", "room.relay", 81, {}, {})
                )
                self.assertFalse(res is not None and res.state == "SUPPLY_PEER")

                # Even when recipient has free storage, compute == 0 must skip SUPPLY_PEER.
                ad.world_map.locate("player.Rivet-Custodian", "room.relay", energy=8, free_storage=16, sequence=82)
                canon_no_compute = {
                    **canon_full_recipient,
                    "resources": {"energy": 10, "attention": 8, "compute": 0, "storage": 16},
                }
                res2 = run_quartermaster_playbook(
                    PlaybookContext(ad, canon_no_compute, opts, "quartermaster", "room.relay", 82, {}, {})
                )
                self.assertFalse(res2 is not None and res2.state == "SUPPLY_PEER")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_founder_does_not_ping_pong_out_of_civic_exchange_for_contract_post(self):
        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("founder", d, self_id="player.Aphelia-Founder")
            try:
                ad.world_map.observe("room.civic-exchange", "Civic Exchange", 50, ["room.relay"], ["CONTRACT_POST", "WAIT"])
                ad.world_map.observe("room.relay", "Relay", 49, ["room.civic-exchange"], ["CONTRACT_POST", "WAIT"])

                opts = [
                    {"action": "MOVE", "target_id": "north", "raw": {"action": "MOVE", "direction": "north", "available": True}},
                    {"action": "WAIT", "raw": {"action": "WAIT", "available": True}},
                ]
                base_exchange = {
                    "self": "player.Aphelia-Founder",
                    "sequence": 90,
                    "resources": {"energy": 10, "attention": 8, "compute": 6, "storage": 16},
                    "location": {
                        "room_id": "room.civic-exchange",
                        "name": "Civic Exchange",
                        "entities": [],
                        "exits": [{"direction": "north", "to_room_id": "room.relay"}],
                    },
                    "organizations": [{"org_id": ORG, "my_role": "founder", "treasury": {"energy": 12, "storage": 10}}],
                    "open_contracts": [
                        {"contract_id": "c.1", "org_id": ORG, "status": "OPEN", "kind": "REPAIR_TARGET"},
                        {"contract_id": "c.2", "org_id": ORG, "status": "OPEN", "kind": "ATTEST_ROOM"},
                    ],
                }

                # Case A: in civic-exchange with saturated open_contracts (>= 2) -> must NOT leave for CONTRACT_POST.
                res_sat = run_founder_playbook(
                    PlaybookContext(ad, base_exchange, opts, "founder", "room.civic-exchange", 90, {}, {})
                )
                self.assertIsNone(res_sat)

                # Case B: in civic-exchange with 1 open CRAFT_ITEM and storage-funded (energy < 6) treasury:
                # plan_civic_contract returns None while founder_needs_exchange_visit would pull m01 back if it
                # left -> must NOT leave solely for CONTRACT_POST.
                unsat_exchange = {
                    **base_exchange,
                    "organizations": [{"org_id": ORG, "my_role": "founder", "treasury": {"energy": 2, "storage": 10}}],
                    "open_contracts": [
                        {"contract_id": "c.craft", "org_id": ORG, "status": "OPEN", "kind": "CRAFT_ITEM"},
                    ],
                }
                res_unsat = run_founder_playbook(
                    PlaybookContext(ad, unsat_exchange, opts, "founder", "room.civic-exchange", 91, {}, {})
                )
                self.assertIsNone(res_unsat)

                # Case C: in civic-exchange with unfunded treasury -> must NOT leave for CONTRACT_POST.
                unfunded_exchange = {
                    **base_exchange,
                    "open_contracts": [],
                    "organizations": [{"org_id": ORG, "my_role": "founder", "treasury": {"energy": 1, "storage": 1}}],
                }
                res_unfunded = run_founder_playbook(
                    PlaybookContext(ad, unfunded_exchange, opts, "founder", "room.civic-exchange", 92, {}, {})
                )
                self.assertIsNone(res_unfunded)

                # Case D: outside civic-exchange with saturated open_contracts (>= 2) -> must NOT chase CONTRACT_POST.
                sat_relay = {
                    **base_exchange,
                    "location": {
                        "room_id": "room.relay",
                        "name": "Relay",
                        "entities": [],
                        "exits": [{"direction": "south", "to_room_id": "room.civic-exchange"}],
                    },
                }
                opts_south = [
                    {"action": "MOVE", "target_id": "south", "raw": {"action": "MOVE", "direction": "south", "available": True}},
                    {"action": "WAIT", "raw": {"action": "WAIT", "available": True}},
                ]
                res_sat_relay = run_founder_playbook(
                    PlaybookContext(ad, sat_relay, opts_south, "founder", "room.relay", 93, {}, {})
                )
                self.assertIsNone(res_sat_relay)

                # Case E: in civic-exchange when neighbor advertises genuine CONTRACT_FULFILL -> DOES seek civic work.
                ad.world_map.observe("room.relay", "Relay", 55, ["room.civic-exchange"], ["CONTRACT_FULFILL", "WAIT"])
                res_work = run_founder_playbook(
                    PlaybookContext(ad, base_exchange, opts, "founder", "room.civic-exchange", 94, {}, {})
                )
                self.assertIsNotNone(res_work)
                self.assertEqual(res_work.state, "FOUNDER_SEEK_CIVIC_WORK")
                self.assertEqual((res_work.proposal.action, res_work.proposal.target_id), ("MOVE", "north"))
            finally:
                ad.memory.close()
                ad.world_map.close()


if __name__ == "__main__":
    unittest.main()
