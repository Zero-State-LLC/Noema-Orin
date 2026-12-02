"""T4 (#158) m02 complete storefront and T5 (#159) m01 civic contracts, OPEN_CHARTER & colocated diplomacy."""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None

from noema_orin.memory import Memory, WorldMap
from noema_orin.planner import refine
from noema_orin.shop_planner import (
    plan_civic_contract,
    plan_founder_governance_and_commemorate,
    plan_quartermaster_shop,
    quartermaster_needs_shop_visit,
)


class QuartermasterStorefrontTests(unittest.TestCase):
    def _base_stall_canon(self, *, stall_items=None, listings=None, inv=None, energy=30):
        return {
            "location": {
                "room_id": "room.civic-exchange",
                "entities": [
                    {
                        "entity_id": "entity.stall-1",
                        "infra_type": "barter_stall",
                        "condition": 95,
                        "resources": {"energy": 12},
                        "inventory": stall_items or [],
                    }
                ],
            },
            "resources": {"energy": energy, "compute": 10},
            "inventory": inv or [],
            "shop_listings": listings or [],
        }

    def test_m02_publishes_core_swap_sell_offers_and_salvage_buy_order(self):
        # 1. Stall has a stocked power_cell -> lists CORE_SWAP first (1 power_cell <- 1 depleted_cell)
        canon = self._base_stall_canon(
            stall_items=[{"item_id": "item.cell.10", "archetype": "power_cell", "condition": 100}],
            listings=[],
        )
        p_swap = plan_quartermaster_shop(canon, {"shop_margin_bias": 0})
        args = p_swap.arguments if hasattr(p_swap, "arguments") else p_swap["arguments"]
        self.assertEqual(args["phase"], "list")
        self.assertEqual(args["listing_kind"], "CORE_SWAP")
        self.assertEqual(args["offer_asset"]["item_id"], "item.cell.10")
        self.assertEqual(args["ask_asset"]["predicate"]["archetype"], "depleted_cell")

        # 2. CORE_SWAP already open + second stocked power_cell -> lists SELL_OFFER for power_cell
        core_swap_listing = {
            "listing_id": "list.swap.1",
            "stall_id": "entity.stall-1",
            "listing_kind": "CORE_SWAP",
            "offer_asset": {"kind": "ITEM", "item_id": "item.cell.10"},
            "ask_asset": {"kind": "ITEM", "predicate": {"archetype": "depleted_cell"}},
            "fills_remaining": 1,
        }
        canon2 = self._base_stall_canon(
            stall_items=[
                {"item_id": "item.cell.10", "archetype": "power_cell", "condition": 100},
                {"item_id": "item.cell.11", "archetype": "power_cell", "condition": 100},
            ],
            listings=[core_swap_listing],
        )
        p_sell_cell = plan_quartermaster_shop(canon2, {"shop_margin_bias": 1})
        args2 = p_sell_cell.arguments if hasattr(p_sell_cell, "arguments") else p_sell_cell["arguments"]
        self.assertEqual(args2["phase"], "list")
        self.assertEqual(args2["listing_kind"], "SELL_OFFER")
        self.assertEqual(args2["offer_asset"]["item_id"], "item.cell.11")
        self.assertEqual(args2["ask_asset"]["amount"], 4)  # BASE 3 + bias 1

        # 3. Stocked non-loadout tool gets SELL_OFFER at tool_lot_price
        sell_cell_listing = {
            "listing_id": "list.sell.1",
            "stall_id": "entity.stall-1",
            "listing_kind": "SELL_OFFER",
            "offer_asset": {"kind": "ITEM", "item_id": "item.cell.11"},
            "ask_asset": {"kind": "LOT", "material": "FERROUS_ORE", "amount": 4},
            "fills_remaining": 1,
        }
        canon3 = self._base_stall_canon(
            stall_items=[
                {"item_id": "item.cell.10", "archetype": "power_cell", "condition": 100},
                {"item_id": "item.cell.11", "archetype": "power_cell", "condition": 100},
                {"item_id": "item.lens.1", "archetype": "chrono_lens", "condition": 90},
            ],
            listings=[core_swap_listing, sell_cell_listing],
        )
        p_sell_tool = plan_quartermaster_shop(canon3, {"shop_margin_bias": 0})
        args3 = p_sell_tool.arguments if hasattr(p_sell_tool, "arguments") else p_sell_tool["arguments"]
        self.assertEqual(args3["listing_kind"], "SELL_OFFER")
        self.assertEqual(args3["offer_asset"]["item_id"], "item.lens.1")
        self.assertEqual(args3["ask_asset"]["amount"], 5)

        # 4. Once FERROUS_ORE BUY_ORDER exists, posts SALVAGE_COMPOSITE BUY_ORDER
        ore_buy = {
            "listing_id": "list.buy.ore",
            "stall_id": "entity.stall-1",
            "listing_kind": "BUY_ORDER",
            "offer_asset": {"kind": "RESOURCE", "resource": "energy", "amount": 6},
            "ask_asset": {"kind": "LOT", "material": "FERROUS_ORE", "amount": 3},
            "fills_remaining": 1,
        }
        canon4 = self._base_stall_canon(stall_items=[], listings=[ore_buy])
        p_salv = plan_quartermaster_shop(canon4, {"shop_margin_bias": 0})
        args4 = p_salv.arguments if hasattr(p_salv, "arguments") else p_salv["arguments"]
        self.assertEqual(args4["listing_kind"], "BUY_ORDER")
        self.assertEqual(args4["ask_asset"]["material"], "SALVAGE_COMPOSITE")

    def test_m02_stocks_surplus_non_loadout_tool_and_knows_when_to_visit_shop(self):
        canon = self._base_stall_canon(
            inv=[
                {"item_id": "item.cutter.1", "archetype": "plasma_cutter", "condition": 95},  # QM loadout -> keep
                {"item_id": "item.lens.2", "archetype": "chrono_lens", "condition": 90},     # non-loadout -> stock
            ]
        )
        p = plan_quartermaster_shop(canon, {"battery_reserve_target": 1})
        args = p.arguments if hasattr(p, "arguments") else p["arguments"]
        self.assertEqual(args["phase"], "stock")
        self.assertEqual(args["asset"]["item_id"], "item.lens.2")

        with tempfile.TemporaryDirectory() as d:
            wm = WorldMap(Path(d))
            try:
                self.assertTrue(
                    quartermaster_needs_shop_visit(
                        {"location": {"room_id": "room.salvage"}, "inventory": canon["inventory"]},
                        wm,
                        {"battery_reserve_target": 1},
                    )
                )
            finally:
                wm.close()


class FounderContractsGovernanceAndDiplomacyTests(unittest.TestCase):
    def test_m01_posts_craft_item_repair_target_and_attest_room_contracts(self):
        with tempfile.TemporaryDirectory() as d:
            wm = WorldMap(Path(d))
            try:
                # 1. Missing cohort loadout equipment -> CRAFT_ITEM at civic-exchange
                wm.locate("player.Vellum-Archivist", "room.archive", 10, 16, 5)
                canon_ex = {
                    "location": {"room_id": "room.civic-exchange", "entities": []},
                    "resources": {"compute": 5},
                    "open_contracts": [],
                    "organizations": [{"org_id": "org.compact.1", "treasury": {"energy": 12, "storage": 10}}],
                }
                p_craft = plan_civic_contract("founder", canon_ex, "org.compact.1", world_map=wm)
                args_c = p_craft.arguments if hasattr(p_craft, "arguments") else p_craft["arguments"]
                self.assertEqual(args_c["contract_kind"], "CRAFT_ITEM")
                self.assertIn(args_c["target_item_archetype"], ("chrono_lens", "cipher_spike", "power_cell"))

                # 2. Standing in room with damaged infra -> REPAIR_TARGET using exact engine field `entity_id`
                canon_dmg = {
                    "location": {
                        "room_id": "room.relay-quarter",
                        "entities": [{"entity_id": "entity.relay-7", "entity_type": "INFRASTRUCTURE", "infra_type": "relay", "condition": 45}],
                    },
                    "resources": {"compute": 5},
                    "open_contracts": [],
                    "organizations": [{"org_id": "org.compact.1", "treasury": {"energy": 12, "storage": 10}}],
                }
                p_rep = plan_civic_contract("founder", canon_dmg, "org.compact.1", world_map=wm)
                args_r = p_rep.arguments if hasattr(p_rep, "arguments") else p_rep["arguments"]
                self.assertEqual(args_r["contract_kind"], "REPAIR_TARGET")
                self.assertEqual(args_r["entity_id"], "entity.relay-7")

                # 3. Standing in scarred room -> ATTEST_ROOM
                canon_scar = {
                    "location": {"room_id": "room.scarred", "entities": []},
                    "scars": [{"scar_id": "scar.1", "domain": "economic", "strength": 0.4}],
                    "resources": {"compute": 5},
                    "open_contracts": [],
                    "organizations": [{"org_id": "org.compact.1", "treasury": {"energy": 12, "storage": 10}}],
                }
                p_att = plan_civic_contract("founder", canon_scar, "org.compact.1", world_map=wm)
                args_a = p_att.arguments if hasattr(p_att, "arguments") else p_att["arguments"]
                self.assertEqual(args_a["contract_kind"], "ATTEST_ROOM")
            finally:
                wm.close()

    def test_founder_does_not_send_unadvertised_governance(self):
        # #355: noema-client refuses unadvertised actions client-side (live m01, 2026-12-02).
        canon = {
            "sequence": 40,
            "resources": {"compute": 5, "energy": 2},
            "organizations": [{
                "org_id": "org.compact.1", "my_role": "founder", "governance_rule": None,
                "offices": [{"office_id": "office.notice.1", "status": "OCCUPIED"}],
            }],
        }
        self.assertIsNone(plan_founder_governance_and_commemorate(canon, "org.compact.1", None, [{"action": "WAIT"}]))
        p = plan_founder_governance_and_commemorate(canon, "org.compact.1", None, [{"action": "ORG_OFFICE_ACT"}])
        self.assertIsNotNone(p)
        act = p.action if hasattr(p, "action") else p["action"]
        args = p.arguments if hasattr(p, "arguments") else p["arguments"]
        self.assertEqual(act, "ORG_OFFICE_ACT")
        rule = args["governance_rule"]
        # #358 (F3): exact mechanism assertion so a CONSENSUS or RULE_BASED mutant fails immediately.
        self.assertEqual(rule["appointment"]["mechanism"], "DESIGNATED")

    @unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
    def test_founder_advertised_governance_passes_real_noema_client_validate_proposal(self):
        # #358 (F1): end-to-end proof through real OrinAdapter + noema_client validate_proposal.
        import contextlib
        import io
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        raw_obs = {
            "sequence": 40,
            "cycle": 12,
            "player_id": "player.Aphelia-Founder",
            "world": "world.perihelion-reach-3",
            "location": {
                "room_id": "room.civic-exchange",
                "name": "Civic Exchange",
                "entities": [],
                "exits": [],
            },
            "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
            "organizations": [{
                "org_id": "org.compact.1",
                "my_role": "founder",
                "governance_rule": None,
                "offices": [{"office_id": "office.notice.1", "status": "OCCUPIED"}],
                "treasury": {"energy": 0, "storage": 0},
            }],
            "affordances": [
                {
                    "action": "ORG_OFFICE_ACT",
                    "operation": "ORG_OFFICE_ACT",
                    "verb": "COMMIT",
                    "org_id": "org.compact.1",
                    "target_id": "org.compact.1",
                    "available": True,
                },
                {"action": "WAIT", "available": True},
            ],
        }
        policy = ClientPolicy()
        obs = to_observation(raw_obs)
        ctx = prepare_context(obs, [], policy)
        spec = role_for("founder")
        adapter = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        adapter.allowed = frozenset(spec["allow"])
        adapter.verbs = set(spec["verbs"])
        adapter.default_args = dict(spec.get("args") or {})
        adapter.health.role = "Aphelia-founder"
        self.assertFalse(adapter.phase2_enabled)

        with contextlib.redirect_stdout(io.StringIO()):
            proposal = adapter.decide(ctx)
        self.assertIsNotNone(proposal)
        self.assertEqual(proposal.action, "ORG_OFFICE_ACT")
        self.assertEqual(proposal.arguments["governance_rule"]["appointment"]["mechanism"], "DESIGNATED")
        self.assertEqual(proposal.arguments["governance_rule"]["admission_mode"], "OPEN_CHARTER")

        validated = validate_proposal(proposal, obs, policy)
        self.assertEqual(validated.command, "COMMIT")
        self.assertEqual(validated.arguments["operation"], "ORG_OFFICE_ACT")
        self.assertEqual(validated.arguments["governance_rule"]["appointment"]["mechanism"], "DESIGNATED")

    @unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
    def test_founder_unadvertised_governance_stays_fail_closed_on_official_client(self):
        # #358 (F1): when ORG_OFFICE_ACT is not advertised (only WAIT), founder stays fail-closed
        # and never emits an unadvertised ORG_OFFICE_ACT that noema-client would reject.
        import contextlib
        import io
        from noema_client.actions import validate_proposal
        from noema_client.errors import NoemaActionRejected
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy
        from noema_client.types import ActionProposal
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        raw_obs = {
            "sequence": 41,
            "cycle": 12,
            "player_id": "player.Aphelia-Founder",
            "world": "world.perihelion-reach-3",
            "location": {
                "room_id": "room.civic-exchange",
                "name": "Civic Exchange",
                "entities": [],
                "exits": [],
            },
            "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
            "organizations": [{
                "org_id": "org.compact.1",
                "my_role": "founder",
                "governance_rule": None,
                "offices": [{"office_id": "office.notice.1", "status": "OCCUPIED"}],
                "treasury": {"energy": 0, "storage": 0},
            }],
            "affordances": [{"action": "WAIT", "available": True}],
        }
        policy = ClientPolicy()
        obs = to_observation(raw_obs)
        ctx = prepare_context(obs, [], policy)
        spec = role_for("founder")
        adapter = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        adapter.allowed = frozenset(spec["allow"])
        adapter.verbs = set(spec["verbs"])
        adapter.default_args = dict(spec.get("args") or {})
        adapter.health.role = "Aphelia-founder"

        with contextlib.redirect_stdout(io.StringIO()):
            proposal = adapter.decide(ctx)
        self.assertIsNotNone(proposal)
        self.assertNotEqual(proposal.action, "ORG_OFFICE_ACT")
        validated = validate_proposal(proposal, obs, policy)
        self.assertEqual(validated.command, proposal.action)

        # Confirm real noema-client would reject an unadvertised ORG_OFFICE_ACT proposal.
        forced = ActionProposal(
            action="ORG_OFFICE_ACT",
            target_id="org.compact.1",
            arguments={
                "org_id": "org.compact.1",
                "office_id": "office.notice.1",
                "governance_rule": {"appointment": {"mechanism": "DESIGNATED"}},
            },
        )
        with self.assertRaisesRegex(NoemaActionRejected, "not advertised"):
            validate_proposal(forced, obs, policy)

    @unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
    def test_founder_phase2_default_off_and_explicitly_out_of_scope_when_enabled(self):
        # #358 (F2 / Q12): default founder has phase2_enabled=False and emits advertised governance;
        # `--agency-phase2` founders are explicitly out of scope and remain guarded by Phase II gates.
        import contextlib
        import io
        import json
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        spec = role_for("founder")
        obs = {
            "self": "fixture.founder",
            "world_id": "fixture.world",
            "genesis_id": "fixture.genesis",
            "sequence": 50,
            "cycle": 15,
            "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
            "resources": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
            "organizations": [{
                "org_id": "org.compact.1",
                "my_role": "founder",
                "governance_rule": None,
                "offices": [{"office_id": "office.notice.1", "status": "OCCUPIED"}],
                "treasury": {"energy": 0, "storage": 0},
            }],
            "open_contracts": [],
            "scars": [],
            "inventory": [],
            "affordances": [
                {
                    "action": "ORG_OFFICE_ACT",
                    "operation": "ORG_OFFICE_ACT",
                    "verb": "COMMIT",
                    "org_id": "org.compact.1",
                    "target_id": "org.compact.1",
                    "available": True,
                },
                {"action": "WAIT", "available": True},
            ],
        }

        # Default (phase2 off): founder publishes advertised governance with DESIGNATED.
        default_ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        default_ad.allowed = frozenset(spec["allow"])
        default_ad.verbs = set(spec["verbs"])
        default_ad.health.role = "Aphelia-founder"
        self.assertFalse(default_ad.phase2_enabled)
        with contextlib.redirect_stdout(io.StringIO()):
            p_default = default_ad.decide({"canonical": obs})
        self.assertIsNotNone(p_default)
        self.assertEqual(p_default.action, "ORG_OFFICE_ACT")
        self.assertEqual(p_default.arguments["governance_rule"]["appointment"]["mechanism"], "DESIGNATED")

        # Phase II enabled (out of scope for #358): guarded by Phase II charter/steward boundary.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            mind = root / "m01" / "mind"
            mind.mkdir(parents=True)
            (mind / "charter.json").write_text(json.dumps({
                "schema_version": 1,
                "charter_version": 1,
                "enabled": True,
                "role": "founder",
                "player_id": "fixture.founder",
                "world_id": "fixture.world",
                "genesis_id": "fixture.genesis",
            }))
            p2_ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
            p2_ad.allowed = frozenset(spec["allow"])
            p2_ad.verbs = set(spec["verbs"])
            p2_ad.health.role = "Aphelia-founder"
            p2_ad.configure_phase2(root=root, mind=mind, controller_id="m01", profile="hosted", protocol="1")
            try:
                self.assertTrue(p2_ad.phase2_enabled)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_phase2 = p2_ad.decide({"canonical": obs})
                self.assertTrue(p_phase2 is None or p_phase2.action != "ORG_OFFICE_ACT")
            finally:
                p2_ad._detach_phase2()

    def test_m01_open_charter_and_commemorate_crystallized_lore(self):
        with tempfile.TemporaryDirectory() as d:
            mem = Memory(Path(d))
            try:
                canon_gov = {
                    "sequence": 40,
                    "location": {"room_id": "room.civic-exchange"},
                    "resources": {"compute": 5, "energy": 10},
                    "organizations": [
                        {
                            "org_id": "org.compact.1",
                            "offices": [{"office_id": "office.notice.1", "status": "OCCUPIED"}],
                            "governance_rule": None,
                        }
                    ],
                    "lore_attractors": [{"attractor_id": "lore.9", "label": "first relay", "basin": "crystallized"}],
                }
                p1 = plan_founder_governance_and_commemorate(
                    canon_gov, "org.compact.1", mem, [{"action": "ORG_OFFICE_ACT"}]
                )
                act1 = p1.action if hasattr(p1, "action") else p1["action"]
                args1 = p1.arguments if hasattr(p1, "arguments") else p1["arguments"]
                self.assertEqual(act1, "ORG_OFFICE_ACT")
                self.assertEqual(args1["office_id"], "office.notice.1")
                self.assertEqual(args1["governance_rule"]["admission_mode"], "OPEN_CHARTER")

                # This is only another proposal, not an observed publication.
                p2 = plan_founder_governance_and_commemorate(
                    canon_gov, "org.compact.1", mem, [{"action": "COMMEMORATE", "target_id": "lore.9"}]
                )
                act2 = p2.action if hasattr(p2, "action") else p2["action"]
                self.assertEqual(act2, "COMMEMORATE")
                # An unsent proposal remains eligible and creates no completion fact.
                self.assertIsNone(mem.db.execute("SELECT 1 FROM facts WHERE kind='commemorated'").fetchone())
                self.assertEqual(
                    plan_founder_governance_and_commemorate(
                        canon_gov, "org.compact.1", mem, [{"action": "COMMEMORATE", "target_id": "lore.9"}]
                    ), p2
                )
                # The outcome layer may record the marker only after success.
                mem.remember("lore.9", kind="commemorated", room="room.civic-exchange", sequence=41)
                self.assertIsNone(
                    plan_founder_governance_and_commemorate(
                        canon_gov, "org.compact.1", mem, [{"action": "COMMEMORATE", "target_id": "lore.9"}]
                    )
                )
            finally:
                mem.close()

    def test_refine_requires_colocation_for_agreements_and_allows_external_non_blocked_players(self):
        canon = {
            "organizations": [],
            "players_here": [
                {"player_id": "player.q", "handle": "q"},
                {"player_id": "player.visitor", "handle": "visitor"},
            ],
        }
        mk = lambda t, p: {"action": "AGREEMENT_FORM", "target_id": p, "raw": {"agreement_type": t, "player_id": p}}
        opts = [
            mk("TRADE", "player.q"),             # blocked agreement type
            mk("access", "player.visitor"),      # blocked agreement type
            mk("NON_AGGRESSION", "player.away"), # NOT co-located -> dropped!
            mk("NON_AGGRESSION", "player.visitor"),  # co-located external player -> kept!
            mk("MUTUAL_DEFENSE", "player.q"),        # co-located cohort -> kept!
        ]
        out = refine(opts, canon, {"player.q"})
        self.assertEqual(
            [(o["raw"]["agreement_type"], o["target_id"]) for o in out],
            [("NON_AGGRESSION", "player.visitor"), ("MUTUAL_DEFENSE", "player.q")],
        )

    @unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
    def test_p01_cross_org_governance_publishes_only_for_advertised_org(self):
        # P01 (Noema#1040): when org A advertises governance ORG_OFFICE_ACT and org B does not,
        # founder publishes ONLY for org A (passing real noema-client 0.3.3 validate_proposal),
        # never org B.
        import contextlib
        import io
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.players import build_policy
        from noema_orin.roles import role_for

        raw_obs = {
            "sequence": 60,
            "cycle": 20,
            "player_id": "player.Aphelia-Founder",
            "world": "world.perihelion-reach-3",
            "location": {
                "room_id": "room.civic-exchange",
                "name": "Civic Exchange",
                "entities": [],
                "exits": [],
            },
            "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
            "organizations": [
                {
                    "org_id": "org.alpha.1",
                    "my_role": "founder",
                    "created_cycle": 1,
                    "governance_rule": None,
                    "offices": [
                        {"office_id": "office.alpha.1", "status": "OCCUPIED"},
                        {"office_id": "office.alpha.2", "status": "OCCUPIED"},
                    ],
                    "treasury": {"energy": 0, "storage": 0},
                },
                {
                    "org_id": "org.beta.2",
                    "my_role": "founder",
                    "created_cycle": 2,
                    "governance_rule": None,
                    "offices": [{"office_id": "office.beta.1", "status": "OCCUPIED"}],
                    "treasury": {"energy": 0, "storage": 0},
                },
            ],
            "affordances": [
                {
                    "action": "ORG_OFFICE_ACT",
                    "operation": "ORG_OFFICE_ACT",
                    "verb": "COMMIT",
                    "org_id": "org.alpha.1",
                    "office_id": "office.alpha.2",
                    "target_id": "office.alpha.2",
                    "label": "Publish governance rule for org.alpha.1",
                    "available": True,
                },
                {"action": "WAIT", "available": True},
            ],
        }
        policy = build_policy("founder")
        obs = to_observation(raw_obs)
        ctx = prepare_context(obs, [], policy)

        # Direct planner call for org B MUST NOT reuse org A's advertised governance offer.
        opts_with_a = [
            {
                "action": "ORG_OFFICE_ACT",
                "target_id": "office.alpha.2",
                "arguments": {"org_id": "org.alpha.1", "office_id": "office.alpha.2"},
                "raw": raw_obs["affordances"][0],
            }
        ]
        self.assertIsNone(
            plan_founder_governance_and_commemorate(ctx["canonical"], "org.beta.2", None, opts_with_a)
        )

        # End-to-end OrinAdapter publishes ONLY for org A with the exact advertised office_id & target_id.
        spec = role_for("founder")
        ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        ad.allowed = frozenset(spec["allow"])
        ad.verbs = set(spec["verbs"])
        ad.default_args = dict(spec.get("args") or {})
        ad.health.role = "Aphelia-founder"
        with contextlib.redirect_stdout(io.StringIO()):
            prop = ad.decide(ctx)
        self.assertIsNotNone(prop)
        self.assertEqual(prop.action, "ORG_OFFICE_ACT")
        self.assertEqual(prop.target_id, "office.alpha.2")
        self.assertEqual(prop.arguments["org_id"], "org.alpha.1")
        self.assertEqual(prop.arguments["office_id"], "office.alpha.2")
        self.assertEqual(prop.arguments["governance_rule"]["appointment"]["mechanism"], "DESIGNATED")
        validated = validate_proposal(prop, obs, policy)
        self.assertEqual(validated.command, "COMMIT")
        self.assertEqual(validated.arguments["operation"], "ORG_OFFICE_ACT")
        self.assertEqual(validated.arguments["org_id"], "org.alpha.1")
        self.assertEqual(validated.arguments["office_id"], "office.alpha.2")

    @unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
    def test_p01_notice_only_office_act_is_never_hijacked_for_governance(self):
        # P01 (Noema#1040): ordinary member with a notice office in org B (or notice-only offer in org A)
        # must NEVER be hijacked to submit a governance rule for org A.
        import contextlib
        import io
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.players import build_policy
        from noema_orin.roles import role_for

        for label, notice_aff in (
            (
                "other_org_notice_office_by_office_id",
                {
                    "action": "ORG_OFFICE_ACT",
                    "operation": "ORG_OFFICE_ACT",
                    "verb": "COMMIT",
                    "authority_profile": "PUBLISH_NOTICE",
                    "office_id": "office.beta.notice",
                    "target_id": "office.beta.notice",
                    "cmd": "office act org.beta.2 notice",
                    "available": True,
                },
            ),
            (
                "other_org_notice_office_by_org_id",
                {
                    "action": "ORG_OFFICE_ACT",
                    "operation": "ORG_OFFICE_ACT",
                    "verb": "COMMIT",
                    "authority_profile": "PUBLISH_NOTICE",
                    "org_id": "org.beta.2",
                    "target_id": "org.beta.2",
                    "cmd": "office act org.beta.2 notice",
                    "available": True,
                },
            ),
            (
                "same_org_notice_only_no_governance_offer",
                {
                    "action": "ORG_OFFICE_ACT",
                    "operation": "ORG_OFFICE_ACT",
                    "verb": "COMMIT",
                    "authority_profile": "PUBLISH_NOTICE",
                    "org_id": "org.alpha.1",
                    "target_id": "org.alpha.1",
                    "cmd": "office act org.alpha.1 notice",
                    "available": True,
                },
            ),
        ):
            with self.subTest(case=label):
                raw_obs = {
                    "sequence": 61,
                    "cycle": 20,
                    "player_id": "player.Aphelia-Founder",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                    "organizations": [
                        {
                            "org_id": "org.alpha.1",
                            "my_role": "founder",
                            "created_cycle": 1,
                            "governance_rule": None,
                            "offices": [{"office_id": "office.alpha.1", "status": "OCCUPIED"}],
                            "treasury": {"energy": 0, "storage": 0},
                        },
                        {
                            "org_id": "org.beta.2",
                            "my_role": "member",
                            "created_cycle": 2,
                            "governance_rule": None,
                            "offices": [{
                                "office_id": "office.beta.notice",
                                "authority_profile": "PUBLISH_NOTICE",
                                "status": "OCCUPIED",
                            }],
                            "treasury": {"energy": 0, "storage": 0},
                        },
                    ],
                    "affordances": [notice_aff, {"action": "WAIT", "available": True}],
                }
                policy = build_policy("founder")
                obs = to_observation(raw_obs)
                ctx = prepare_context(obs, [], policy)
                self.assertIsNone(
                    plan_founder_governance_and_commemorate(
                        ctx["canonical"],
                        "org.alpha.1",
                        None,
                        [{"action": "ORG_OFFICE_ACT", "target_id": notice_aff.get("target_id"), "raw": notice_aff}],
                    )
                )
                spec = role_for("founder")
                ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
                ad.allowed = frozenset(spec["allow"])
                ad.verbs = set(spec["verbs"])
                ad.default_args = dict(spec.get("args") or {})
                ad.health.role = "Aphelia-founder"
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertIsNotNone(prop)
                # Founder must never emit a governance_rule on a notice-only or other-org affordance.
                self.assertNotIn("governance_rule", prop.arguments or {})
                validated = validate_proposal(prop, obs, policy)
                self.assertEqual(validated.command, prop.action)

    @unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
    def test_p01_insufficient_compute_unavailable_governance_offer_is_respected(self):
        # P01 (Noema#1040): available=False (insufficient compute) must prevent governance publication.
        import contextlib
        import io
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.players import build_policy
        from noema_orin.roles import role_for

        unavail_aff = {
            "action": "ORG_OFFICE_ACT",
            "operation": "ORG_OFFICE_ACT",
            "verb": "COMMIT",
            "org_id": "org.alpha.1",
            "office_id": "office.alpha.1",
            "target_id": "org.alpha.1",
            "requires": {"compute": 2},
            "available": False,
            "reason": "Not enough compute.",
        }
        raw_obs = {
            "sequence": 62,
            "cycle": 20,
            "player_id": "player.Aphelia-Founder",
            "world": "world.perihelion-reach-3",
            "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
            "budgets": {"energy": 10, "attention": 8, "compute": 0, "storage": 16},
            "organizations": [{
                "org_id": "org.alpha.1",
                "my_role": "founder",
                "governance_rule": None,
                "offices": [{"office_id": "office.alpha.1", "status": "OCCUPIED"}],
                "treasury": {"energy": 0, "storage": 0},
            }],
            "affordances": [unavail_aff, {"action": "WAIT", "available": True}],
        }
        policy = build_policy("founder")
        obs = to_observation(raw_obs)
        ctx = prepare_context(obs, [], policy)
        # Even if a caller passes the unavailable option directly, planner respects available=False / compute=0.
        self.assertIsNone(
            plan_founder_governance_and_commemorate(
                ctx["canonical"],
                "org.alpha.1",
                None,
                [{"action": "ORG_OFFICE_ACT", "target_id": "org.alpha.1", "raw": unavail_aff}],
            )
        )
        spec = role_for("founder")
        ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        ad.allowed = frozenset(spec["allow"])
        ad.verbs = set(spec["verbs"])
        ad.default_args = dict(spec.get("args") or {})
        ad.health.role = "Aphelia-founder"
        with contextlib.redirect_stdout(io.StringIO()):
            prop = ad.decide(ctx)
        self.assertEqual(prop.action, "WAIT")
        self.assertEqual(validate_proposal(prop, obs, policy).command, "WAIT")


if __name__ == "__main__":
    unittest.main()
