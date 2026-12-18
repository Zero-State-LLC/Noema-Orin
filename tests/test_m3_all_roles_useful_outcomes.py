"""M3 (#355) local policy and outcome-journal tests using synthetic SDK observations."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.memory import Memory, WorldMap
from noema_orin.orin_adapter import OrinAdapter
from noema_orin.outcome_memory import USEFUL_OUTCOME_KINDS, OutcomeJournal, compute_useful_outcomes
from noema_orin.players import build_policy
from noema_orin.roles import DENY_ALWAYS, role_for

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
ORG = "org.fixture.compact"
FIXTURE_WORLD = "world.watch-qualification"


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


def _settled_turn(proposal, *, after: dict, raw_body: dict | None = None, request_id: str = "req.m3.1"):
    body = raw_body if raw_body is not None else {
        "ok": True,
        "settled": True,
        "request_id": request_id,
        "observation": after,
        "provenance": {"player_id": after.get("self") or after.get("player_id")},
        "events": [],
    }
    return NS(
        proposal=proposal,
        ok=True,
        failure=None,
        reason=None,
        result=NS(
            ok=True,
            observation=after,
            settled=True,
            raw=body,
            request_id=request_id,
            error=None,
        ),
    )


class MaintenanceHarvestOnlyInvariantTests(unittest.TestCase):
    """M3 hard invariant: maint stays strictly harvest-only."""

    def test_maint_role_remains_strictly_harvest_only(self):
        spec = role_for("maintenance")
        self.assertTrue(spec.get("operator"))
        self.assertEqual(
            set(spec["allow"]),
            {"LOOK", "INSPECT", "WAIT", "ENTER_WORLD", "OBSERVE", "HARVEST", "COMMIT.HARVEST"},
        )
        forbidden = {
            "TRADE", "CONTRACT_POST", "CONTRACT_FULFILL", "REPAIR", "COMMIT.REPAIR",
            "AGREEMENT_FORM", "ORG_OFFICE_ACT", "CONSTRUCT", "CRAFT", "MOVE",
        }
        self.assertFalse(set(spec["allow"]) & forbidden)
        self.assertFalse(set(spec["allow"]) & set(DENY_ALWAYS))
        # Even independent_mode must never expand operator maintenance permissions.
        indep = role_for("maintenance", independent_mode=True)
        self.assertEqual(set(indep["allow"]), set(spec["allow"]))


@unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
class M3ArchivistAllPublishedFallbackTests(unittest.TestCase):
    """#355 open question (a): m04 Archivist when all reachable rooms' visible subjects are already published."""

    def test_archivist_falls_back_to_contract_fulfill_and_repair_when_all_subjects_published(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation

        policy = build_policy("archivist")
        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("archivist", d, self_id="player.fixture.archivist")
            journal = OutcomeJournal(Path(d) / "archivist" / "mind")
            try:
                # All visible subjects in this room and neighbors are already published.
                ad.memory.remember("scar.old-1", kind="published", room="room.archive", sequence=10)
                ad.world_map.observe("room.archive", "Archive", 50, ["room.depot"], ["WAIT"])
                ad.world_map.observe("room.depot", "Depot", 49, ["room.archive"], ["WAIT"])
                ad.world_map.observe_deep_time("room.archive", {"sequence": 50, "scars": [{"scar_id": "scar.old-1", "strength": 0.4}]})

                # Turn 1: advertised CONTRACT_FULFILL -> Archivist cleanly falls back to ARCHIVIST_CONTRACT_FULFILL.
                raw_cf = {
                    "sequence": 60,
                    "cycle": 15,
                    "player_id": "player.fixture.archivist",
                    "world": FIXTURE_WORLD,
                    "location": {"room_id": "room.archive", "name": "Archive", "entities": [], "exits": [
                        {"direction": "north", "to_room_id": "room.depot"},
                    ]},
                    "budgets": {"energy": 10, "attention": 8, "compute": 6, "storage": 12},
                    "open_contracts": [{"contract_id": "contract.arch.1", "status": "OPEN", "room_id": "room.archive"}],
                    "affordances": [
                        {
                            "action": "CONTRACT_FULFILL",
                            "operation": "CONTRACT_FULFILL",
                            "verb": "COMMIT",
                            "contract_id": "contract.arch.1",
                            "target_id": "contract.arch.1",
                            "available": True,
                        },
                        {"action": "MOVE", "target_id": "north", "direction": "north", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_cf = to_observation(raw_cf)
                ctx_cf = prepare_context(obs_cf, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop_cf = ad.decide(ctx_cf)
                self.assertEqual((prop_cf.action, prop_cf.target_id), ("CONTRACT_FULFILL", "contract.arch.1"))
                self.assertEqual(ad.last_playbook_state, "ARCHIVIST_CONTRACT_FULFILL")
                self.assertEqual(validate_proposal(prop_cf, obs_cf, policy).arguments["operation"], "CONTRACT_FULFILL")

                journal.begin_session()
                journal.note(ctx_cf["canonical"], prop_cf)
                after_cf = {
                    **ctx_cf["canonical"],
                    "sequence": 61,
                    "open_contracts": [],
                }
                journal.reconcile([_settled_turn(prop_cf, after=after_cf)], ad.memory)

                # Turn 2: advertised unclaimed REPAIR -> Archivist cleanly falls back to ARCHIVIST_REPAIR.
                raw_rep = {
                    "sequence": 62,
                    "cycle": 15,
                    "player_id": "player.fixture.archivist",
                    "world": FIXTURE_WORLD,
                    "location": {
                        "room_id": "room.archive",
                        "name": "Archive",
                        "entities": [{"entity_id": "entity.relay-4", "entity_type": "INFRASTRUCTURE", "condition": 50}],
                        "exits": [{"direction": "north", "to_room_id": "room.depot"}],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 6, "storage": 12},
                    "affordances": [
                        {
                            "action": "REPAIR",
                            "operation": "REPAIR",
                            "verb": "COMMIT",
                            "entity_id": "entity.relay-4",
                            "target_id": "entity.relay-4",
                            "available": True,
                        },
                        {"action": "MOVE", "target_id": "north", "direction": "north", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_rep = to_observation(raw_rep)
                ctx_rep = prepare_context(obs_rep, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop_rep = ad.decide(ctx_rep)
                self.assertEqual((prop_rep.action, prop_rep.target_id), ("REPAIR", "entity.relay-4"))
                self.assertEqual(ad.last_playbook_state, "ARCHIVIST_REPAIR")
                self.assertEqual(validate_proposal(prop_rep, obs_rep, policy).arguments["operation"], "REPAIR")

                journal.begin_session()
                journal.note(ctx_rep["canonical"], prop_rep)
                after_rep = {
                    **ctx_rep["canonical"],
                    "sequence": 63,
                    "location": {
                        **ctx_rep["canonical"]["location"],
                        "entities": [{"entity_id": "entity.relay-4", "entity_type": "INFRASTRUCTURE", "condition": 85}],
                    },
                }
                journal.reconcile([_settled_turn(prop_rep, after=after_rep)], ad.memory)

                uo = compute_useful_outcomes({"canonical_receipts": journal.canonical_receipts})
                self.assertEqual(uo["status"], "OBSERVED")
                self.assertEqual((uo["numerator"], uo["denominator"]), (2, 2))
                self.assertEqual(
                    [r["kind"] for r in journal.canonical_receipts],
                    ["contract_fulfilled", "infra_repaired"],
                )
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_archivist_routes_to_remote_civic_work_instead_of_noop_revisit_when_all_published(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation

        policy = build_policy("archivist")
        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("archivist", d, self_id="player.fixture.archivist")
            try:
                ad.memory.remember("scar.done", kind="published", room="room.archive", sequence=10)
                ad.world_map.observe("room.archive", "Archive", 50, ["room.quiet", "room.civic"], ["WAIT"])
                # room.quiet is older (seq 10) so naive least_recent would loop into it!
                ad.world_map.observe("room.quiet", "Quiet", 10, ["room.archive"], ["WAIT"])
                # room.civic has eligible CONTRACT_FULFILL civic work.
                ad.world_map.observe("room.civic", "Civic", 48, ["room.archive"], ["CONTRACT_FULFILL"])
                ad.world_map.observe_deep_time("room.archive", {"sequence": 50, "scars": [{"scar_id": "scar.done", "strength": 0.5}]})

                raw = {
                    "sequence": 65,
                    "cycle": 16,
                    "player_id": "player.fixture.archivist",
                    "world": FIXTURE_WORLD,
                    "location": {
                        "room_id": "room.archive",
                        "name": "Archive",
                        "entities": [],
                        "exits": [
                            {"direction": "west", "to_room_id": "room.quiet"},
                            {"direction": "east", "to_room_id": "room.civic"},
                        ],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 6, "storage": 16},
                    "affordances": [
                        {"action": "MOVE", "target_id": "west", "direction": "west", "available": True},
                        {"action": "MOVE", "target_id": "east", "direction": "east", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs = to_observation(raw)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertEqual((prop.action, prop.target_id), ("MOVE", "east"))
                self.assertEqual(ad.last_playbook_state, "ARCHIVIST_SEEK_CIVIC_WORK")
                self.assertEqual(validate_proposal(prop, obs, policy).arguments["direction"], "east")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_archivist_does_not_stall_when_local_repair_is_claimed_by_another_resident(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation

        policy = build_policy("archivist")
        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("archivist", d, self_id="player.fixture.archivist")
            try:
                ad.memory.remember("scar.done", kind="published", room="room.archive", sequence=10)
                ad.world_map.observe("room.archive", "Archive", 50, ["room.frontier"], ["REPAIR"])
                ad.world_map.observe_deep_time("room.archive", {"sequence": 50, "scars": [{"scar_id": "scar.done", "strength": 0.4}]})
                # m03 Custodian already claimed the only local REPAIR target.
                self.assertTrue(
                    ad.world_map.claim_target(
                        "entity.relay-claimed",
                        "player.fixture.custodian",
                        "REPAIR",
                        70,
                    )
                )
                raw = {
                    "sequence": 70,
                    "cycle": 17,
                    "player_id": "player.fixture.archivist",
                    "world": FIXTURE_WORLD,
                    "location": {
                        "room_id": "room.archive",
                        "name": "Archive",
                        "entities": [{"entity_id": "entity.relay-claimed", "entity_type": "INFRASTRUCTURE", "condition": 45}],
                        "exits": [{"direction": "north", "to_room_id": "room.frontier"}],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 6, "storage": 12},
                    "affordances": [
                        {
                            "action": "REPAIR",
                            "operation": "REPAIR",
                            "verb": "COMMIT",
                            "entity_id": "entity.relay-claimed",
                            "target_id": "entity.relay-claimed",
                            "available": True,
                        },
                        {"action": "MOVE", "target_id": "north", "direction": "north", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs = to_observation(raw)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                # Must not stall on claimed REPAIR: routes to unvisited room.frontier.
                self.assertEqual((prop.action, prop.target_id), ("MOVE", "north"))
                self.assertEqual(ad.last_playbook_state, "SEEK_UNPUBLISHED_SUBJECT")
                self.assertEqual(validate_proposal(prop, obs, policy).arguments["direction"], "north")
            finally:
                ad.memory.close()
                ad.world_map.close()


@unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
class M3FounderCivicProgressTests(unittest.TestCase):
    """#355 open question (b): m01 Founder progresses toward settled agreements/contracts/repairs while #362 holds governance."""

    def test_founder_progresses_agreement_contract_fulfill_and_repair_while_governance_paused(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation

        policy = build_policy("founder")
        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("founder", d, self_id="player.fixture.founder")
            journal = OutcomeJournal(Path(d) / "founder" / "mind")
            try:
                # 1. Governance publication stays paused (#362), while AGREEMENT_FORM is advertised -> Founder picks AGREEMENT_FORM.
                raw_agr = {
                    "sequence": 70,
                    "cycle": 18,
                    "player_id": "player.fixture.founder",
                    "world": FIXTURE_WORLD,
                    "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
                    "players_here": [{"player_id": "player.peer-1", "handle": "Peer1"}],
                    "budgets": {"energy": 10, "attention": 8, "compute": 6, "storage": 12},
                    "organizations": [{"org_id": ORG, "my_role": "founder", "treasury": {"energy": 2, "storage": 1},
                                       "offices": [{"office_id": "office.notice.1", "status": "OCCUPIED"}]}],
                    "affordances": [
                        {
                            "action": "ORG_OFFICE_ACT",
                            "operation": "ORG_OFFICE_ACT",
                            "org_id": ORG,
                            "office_id": "office.notice.1",
                            "target_id": ORG,
                            "governance_rule": {"admission_mode": "OPEN_CHARTER"},
                            "available": True,
                        },
                        {
                            "action": "AGREEMENT_FORM",
                            "operation": "AGREEMENT_FORM",
                            "verb": "COMMIT",
                            "player_id": "player.peer-1",
                            "party_ids": ["player.peer-1"],
                            "target_id": "player.peer-1",
                            "agreement_type": "MUTUAL_AID",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_agr = to_observation(raw_agr)
                ctx_agr = prepare_context(obs_agr, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop_agr = ad.decide(ctx_agr)
                self.assertEqual(prop_agr.action, "AGREEMENT_FORM")
                self.assertEqual(ad.last_playbook_state, "FOUNDER_AGREEMENT")
                self.assertEqual(validate_proposal(prop_agr, obs_agr, policy).arguments["operation"], "AGREEMENT_FORM")

                # Reconcile settled AGREEMENT_FORMED receipt (#366).
                journal.begin_session()
                journal.note(ctx_agr["canonical"], prop_agr)
                after_agr = {**ctx_agr["canonical"], "sequence": 71}
                agr_body = {
                    "ok": True,
                    "settled": True,
                    "request_id": "req.founder.agr.1",
                    "observation": after_agr,
                    "provenance": {"player_id": "player.fixture.founder"},
                    "events": [{
                        "event_type": "AGREEMENT_FORMED",
                        "payload": {
                            "agreement_id": "agreement.founder.1",
                            "agreement_type": "MUTUAL_AID",
                            "party_ids": ["player.fixture.founder", "player.peer-1"],
                            "cost_payer_id": "player.fixture.founder",
                        },
                    }],
                }
                journal.reconcile([_settled_turn(prop_agr, after=after_agr, raw_body=agr_body, request_id="req.founder.agr.1")], ad.memory)

                # 2. Advertised CONTRACT_FULFILL -> Founder picks FOUNDER_CONTRACT_FULFILL.
                raw_cf = {
                    "sequence": 72,
                    "cycle": 18,
                    "player_id": "player.fixture.founder",
                    "world": FIXTURE_WORLD,
                    "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 6, "storage": 12},
                    "organizations": [{"org_id": ORG, "my_role": "founder", "treasury": {"energy": 2, "storage": 1}}],
                    "open_contracts": [{"contract_id": "contract.f.1", "status": "OPEN", "room_id": "room.civic-exchange"}],
                    "affordances": [
                        {
                            "action": "CONTRACT_FULFILL",
                            "operation": "CONTRACT_FULFILL",
                            "verb": "COMMIT",
                            "contract_id": "contract.f.1",
                            "target_id": "contract.f.1",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_cf = to_observation(raw_cf)
                ctx_cf = prepare_context(obs_cf, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop_cf = ad.decide(ctx_cf)
                self.assertEqual((prop_cf.action, prop_cf.target_id), ("CONTRACT_FULFILL", "contract.f.1"))
                self.assertEqual(ad.last_playbook_state, "FOUNDER_CONTRACT_FULFILL")
                self.assertEqual(validate_proposal(prop_cf, obs_cf, policy).arguments["operation"], "CONTRACT_FULFILL")

                journal.begin_session()
                journal.note(ctx_cf["canonical"], prop_cf)
                journal.reconcile([_settled_turn(prop_cf, after={**ctx_cf["canonical"], "sequence": 73, "open_contracts": []})], ad.memory)

                # 3. Advertised REPAIR -> Founder picks FOUNDER_REPAIR.
                raw_rep = {
                    "sequence": 74,
                    "cycle": 18,
                    "player_id": "player.fixture.founder",
                    "world": FIXTURE_WORLD,
                    "location": {
                        "room_id": "room.relay-quarter",
                        "name": "Relay Quarter",
                        "entities": [{"entity_id": "entity.relay-2", "entity_type": "INFRASTRUCTURE", "condition": 40}],
                        "exits": [],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 6, "storage": 12},
                    "organizations": [{"org_id": ORG, "my_role": "founder", "treasury": {"energy": 2, "storage": 1}}],
                    "affordances": [
                        {
                            "action": "REPAIR",
                            "operation": "REPAIR",
                            "verb": "COMMIT",
                            "entity_id": "entity.relay-2",
                            "target_id": "entity.relay-2",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_rep = to_observation(raw_rep)
                ctx_rep = prepare_context(obs_rep, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop_rep = ad.decide(ctx_rep)
                self.assertEqual((prop_rep.action, prop_rep.target_id), ("REPAIR", "entity.relay-2"))
                self.assertEqual(ad.last_playbook_state, "FOUNDER_REPAIR")
                self.assertEqual(validate_proposal(prop_rep, obs_rep, policy).arguments["operation"], "REPAIR")

                journal.begin_session()
                journal.note(ctx_rep["canonical"], prop_rep)
                after_rep = {
                    **ctx_rep["canonical"],
                    "sequence": 75,
                    "location": {
                        **ctx_rep["canonical"]["location"],
                        "entities": [{"entity_id": "entity.relay-2", "entity_type": "INFRASTRUCTURE", "condition": 75}],
                    },
                }
                journal.reconcile([_settled_turn(prop_rep, after=after_rep)], ad.memory)

                uo = compute_useful_outcomes({"canonical_receipts": journal.canonical_receipts})
                self.assertEqual(uo["status"], "OBSERVED")
                self.assertEqual((uo["numerator"], uo["denominator"]), (3, 3))
                self.assertEqual(
                    [r["kind"] for r in journal.canonical_receipts],
                    ["agreement_formed", "contract_fulfilled", "infra_repaired"],
                )
            finally:
                ad.memory.close()
                ad.world_map.close()


@unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
class M3AllSixResidentRolesUsefulOutcomesTests(unittest.TestCase):
    """Exercise each role from an advertised opportunity through local scoring of fixture receipts."""

    def test_all_six_resident_roles_validate_proposals_and_classify_fixture_receipts(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation

        scenarios = [
            # m01 Aphelia-Founder: posts civic contract (REPAIR_TARGET) at damaged room -> contract_posted
            (
                "founder",
                "player.fixture.founder",
                {
                    "sequence": 100,
                    "cycle": 20,
                    "player_id": "player.fixture.founder",
                    "world": FIXTURE_WORLD,
                    "location": {
                        "room_id": "room.relay-quarter",
                        "name": "Relay Quarter",
                        "entities": [{"entity_id": "entity.relay-1", "entity_type": "INFRASTRUCTURE", "condition": 45}],
                        "exits": [],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 6, "storage": 16},
                    "open_contracts": [],
                    "organizations": [{"org_id": ORG, "my_role": "founder", "treasury": {"energy": 12, "storage": 10}}],
                    "affordances": [
                        {"action": "CONTRACT_POST", "operation": "CONTRACT_POST", "verb": "COMMIT", "org_id": ORG, "target_id": ORG, "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                },
                lambda before, prop: {
                    **before,
                    "sequence": 101,
                    "open_contracts": [{
                        "contract_id": "contract.m01.1",
                        "org_id": ORG,
                        "poster_id": "player.fixture.founder",
                        "room_id": "room.relay-quarter",
                        "kind": "REPAIR_TARGET",
                        "status": "OPEN",
                    }],
                },
                "contract_posted",
            ),
            # m02 Tallow-Quartermaster: lists storefront CORE_SWAP at barter_stall -> trade_completed
            (
                "quartermaster",
                "player.fixture.quartermaster",
                {
                    "sequence": 110,
                    "cycle": 21,
                    "player_id": "player.fixture.quartermaster",
                    "world": FIXTURE_WORLD,
                    "location": {
                        "room_id": "room.civic-exchange",
                        "name": "Civic Exchange",
                        "entities": [{
                            "entity_id": "entity.stall-1",
                            "infra_type": "barter_stall",
                            "condition": 95,
                            "inventory": [{"item_id": "item.cell.1", "archetype": "power_cell", "condition": 100}],
                        }],
                        "exits": [],
                    },
                    "budgets": {"energy": 20, "attention": 8, "compute": 8, "storage": 16},
                    "inventory": [],
                    "shop_listings": [],
                    "affordances": [
                        {"action": "TRADE", "operation": "TRADE", "phase": "list", "stall_id": "entity.stall-1", "target_id": "entity.stall-1", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                },
                lambda before, prop: {
                    **before,
                    "sequence": 111,
                    "shop_listings": [{
                        "listing_id": "listing.m02.1", "stall_id": "entity.stall-1",
                        "owner_id": "player.fixture.quartermaster", "fills_remaining": 1,
                    }],
                },
                "trade_completed",
            ),
            # m03 Rivet-Custodian: repairs damaged relay -> infra_repaired
            (
                "custodian",
                "player.fixture.custodian",
                {
                    "sequence": 120,
                    "cycle": 22,
                    "player_id": "player.fixture.custodian",
                    "world": FIXTURE_WORLD,
                    "location": {
                        "room_id": "room.relay-quarter",
                        "name": "Relay Quarter",
                        "entities": [{"entity_id": "entity.relay-1", "entity_type": "INFRASTRUCTURE", "condition": 45}],
                        "exits": [],
                    },
                    "budgets": {"energy": 12, "attention": 8, "compute": 8, "storage": 10},
                    "affordances": [
                        {"action": "REPAIR", "operation": "REPAIR", "verb": "COMMIT", "entity_id": "entity.relay-1", "target_id": "entity.relay-1", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                },
                lambda before, prop: {
                    **before,
                    "sequence": 121,
                    "location": {
                        **before["location"],
                        "entities": [{"entity_id": "entity.relay-1", "entity_type": "INFRASTRUCTURE", "condition": 85}],
                    },
                },
                "infra_repaired",
            ),
            # m04 Vellum-Archivist: publishes unpublished scar reconstruction -> reconstruction_published
            (
                "archivist",
                "player.fixture.archivist",
                {
                    "sequence": 130,
                    "cycle": 23,
                    "player_id": "player.fixture.archivist",
                    "world": FIXTURE_WORLD,
                    "location": {"room_id": "room.archive", "name": "Archive", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 8, "storage": 16},
                    "scars": [{"scar_id": "scar.m04.1", "strength": 0.5, "published": False, "status": "UNPUBLISHED"}],
                    "affordances": [
                        {
                            "action": "RECONSTRUCT_PUBLISH",
                            "operation": "RECONSTRUCT_PUBLISH",
                            "verb": "COMMIT",
                            "subject_ref": "scar.m04.1",
                            "target_id": "scar.m04.1",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                },
                lambda before, prop: {
                    **before,
                    "sequence": 131,
                    "scars": [{"scar_id": "scar.m04.1", "strength": 0.5, "published": True, "status": "PUBLISHED", "reconstruction_confidence": 0.75}],
                },
                "reconstruction_published",
            ),
            # m05 Cantor-Speaker: fulfills advertised civic contract -> contract_fulfilled
            (
                "speaker",
                "player.fixture.speaker",
                {
                    "sequence": 140,
                    "cycle": 24,
                    "player_id": "player.fixture.speaker",
                    "world": FIXTURE_WORLD,
                    "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 8, "storage": 16},
                    "organizations": [{"org_id": ORG, "my_role": "member"}],
                    "open_contracts": [{"contract_id": "contract.m05.1", "status": "OPEN", "room_id": "room.civic-exchange"}],
                    "affordances": [
                        {
                            "action": "CONTRACT_FULFILL",
                            "operation": "CONTRACT_FULFILL",
                            "verb": "COMMIT",
                            "contract_id": "contract.m05.1",
                            "target_id": "contract.m05.1",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                },
                lambda before, prop: {
                    **before,
                    "sequence": 141,
                    "open_contracts": [],
                },
                "contract_fulfilled",
            ),
            # m06 Perigee-Surveyor: publishes unpublished frontier scar -> reconstruction_published
            (
                "surveyor",
                "player.fixture.surveyor",
                {
                    "sequence": 150,
                    "cycle": 25,
                    "player_id": "player.fixture.surveyor",
                    "world": FIXTURE_WORLD,
                    "location": {"room_id": "room.edge", "name": "Edge", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 8, "storage": 16},
                    "scars": [{"scar_id": "scar.m06.1", "strength": 0.4, "published": False, "status": "UNPUBLISHED"}],
                    "affordances": [
                        {
                            "action": "RECONSTRUCT_PUBLISH",
                            "operation": "RECONSTRUCT_PUBLISH",
                            "verb": "COMMIT",
                            "subject_ref": "scar.m06.1",
                            "target_id": "scar.m06.1",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                },
                lambda before, prop: {
                    **before,
                    "sequence": 151,
                    "scars": [{"scar_id": "scar.m06.1", "strength": 0.4, "published": True, "status": "PUBLISHED", "reconstruction_confidence": 0.7}],
                },
                "reconstruction_published",
            ),
        ]

        with tempfile.TemporaryDirectory() as d:
            for role, self_id, raw_obs, make_after, expected_kind in scenarios:
                with self.subTest(role=role):
                    policy = build_policy(role)
                    ad = _make_adapter(role, d, self_id=self_id)
                    journal = OutcomeJournal(Path(d) / role / "mind")
                    try:
                        obs = to_observation(raw_obs)
                        ctx = prepare_context(obs, [], policy)
                        with contextlib.redirect_stdout(io.StringIO()):
                            prop = ad.decide(ctx)
                        validate_proposal(prop, obs, policy)
                        before = ctx["canonical"]
                        def in_fixture_scope(observation):
                            return (
                                observation.get("world") == FIXTURE_WORLD
                                and observation.get("self") == self_id
                            )

                        journal.begin_session()
                        journal.note(before, prop)
                        after = make_after(before, prop)
                        foreign = {**after, "world": "world.fixture.other"}
                        res = journal.reconcile(
                            [_settled_turn(prop, after=foreign)], ad.memory,
                            observation_validator=in_fixture_scope,
                        )
                        self.assertEqual((res["accepted"], res["mismatch"]), (0, 1))
                        self.assertEqual(compute_useful_outcomes(
                            {"canonical_receipts": journal.canonical_receipts}
                        )["status"], "NOT_COMPUTABLE")

                        res = journal.reconcile(
                            [_settled_turn(prop, after=after)], ad.memory,
                            observation_validator=in_fixture_scope,
                        )
                        self.assertEqual(res["accepted"], 1)
                        uo = compute_useful_outcomes({"canonical_receipts": journal.canonical_receipts})
                        self.assertEqual(uo["status"], "OBSERVED", f"{role}: {uo}")
                        self.assertGreater(uo["count"], 0, f"{role}: {uo}")
                        self.assertEqual(journal.canonical_receipts[-1]["kind"], expected_kind)
                        self.assertIn(expected_kind, USEFUL_OUTCOME_KINDS)
                    finally:
                        ad.memory.close()
                        ad.world_map.close()


if __name__ == "__main__":
    unittest.main()
