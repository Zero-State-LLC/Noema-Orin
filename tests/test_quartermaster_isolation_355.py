"""#355: the quartermaster's isolation test, offline half.

Two conditions differ in one thing. The control is the soak's m02, rebuilt from the aggregate counts in
docs/evidence/SOAK-355-ROLE-LOOKS-2026-12-11.md: the civic exchange, an empty hold, energy 6 (the top of the
soak's 0 to 6), every recipe and contract fulfilment unavailable, and a sell offer whose ask it cannot pay.
Each treatment adds one reachable, affordable, authoritative offer: an advertised TRADE fulfilment of a listing
in the observation. The ordinary quartermaster policy chooses in every case.

A settled turn then goes through the outcome journal as the session loop does (note, reconcile, count), so the
test checks attribution, accounting at the decision and same-key replay. The settled observations follow the
engine's projection at Noema main 239b5bd6: a sold-out listing leaves `shop_listings`, and a material lot is
{material, grade, amount}, merged by material and grade, with no lot id.

Two tests pin gaps in today's counting rather than the behaviour wanted; each says so
(docs/evidence/QUARTERMASTER-ISOLATION-355-2026-12-18.md). It contacts no world. The joined SDK and Worker
run, with real supplier settlement, needs an isolated-world attach (#4), which AGENTS.md leaves to the owner.
"""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.memory import Memory, WorldMap
from noema_orin.orin_adapter import OrinAdapter
from noema_orin.outcome_memory import OutcomeJournal, _identity, compute_useful_outcomes
from noema_orin.roles import role_for

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None

PLAYER = "player.Tallow-Quartermaster"
OTHER = "player.Brine-Trader"
ORG = "org.reach-compact"
ROOM = "room.civic-exchange"

# The soak's offer set: every verb in the role-looks table, available or not as the soak saw it.
ORE_LISTING = {
    "listing_id": "listing.ore", "stall_id": "entity.trader-stall", "owner_id": OTHER, "listing_kind": "SELL_OFFER",
    "offer_asset": {"kind": "ITEM", "archetype": "power_cell", "count": 1},
    "ask_asset": {"kind": "LOT", "material": "FERROUS_ORE", "amount": 3},
    "fills_remaining": 2,
}
ORE_FOR_ENERGY = {
    "listing_id": "listing.ore-sale", "stall_id": "entity.trader-stall", "owner_id": OTHER, "listing_kind": "SELL_OFFER",
    "offer_asset": {"kind": "LOT", "material": "FERROUS_ORE", "amount": 3},
    "ask_asset": {"kind": "RESOURCE", "resource": "energy", "amount": 3},
    "fills_remaining": 1,
}
CELL_LISTING = {
    "listing_id": "listing.cell", "stall_id": "entity.trader-stall", "owner_id": OTHER, "listing_kind": "SELL_OFFER",
    "offer_asset": {"kind": "ITEM", "archetype": "power_cell", "count": 1},
    "ask_asset": {"kind": "RESOURCE", "resource": "energy", "amount": 3},
    "fills_remaining": 1,
}


def _fulfil(listing_id: str) -> dict:
    return {"action": "TRADE", "operation": "TRADE", "verb": "COMMIT", "phase": "fulfill", "listing_id": listing_id,
            "stall_id": "entity.trader-stall", "target_id": listing_id, "available": True}


def _closed(action: str, **extra) -> dict:
    return {"action": action, "operation": action, "verb": "COMMIT", "available": False,
            "reason": "completion or delivery requires a held input", **extra}


SOAK_OFFERS = [
    {"action": "TRADE", "operation": "TRADE", "verb": "COMMIT", "phase": "propose", "target_id": OTHER,
     "available": True},
    _fulfil("listing.ore"),
    {"action": "CONTRACT_POST", "operation": "CONTRACT_POST", "verb": "COMMIT", "target_id": ORG, "org_id": ORG,
     "available": True},
    _closed("CONTRACT_FULFILL", contract_id="contract.7", target_id="contract.7"),
    _closed("CRAFT", recipe_id="power_cell"),
    _closed("REMEDIATE", target_id="entity.node"),
    _closed("CONVERT"),
    {"action": "HARVEST", "operation": "HARVEST", "verb": "COMMIT", "target_id": "entity.node", "acting_for": ORG,
     "office_id": "office.reach.qm", "available": True},
    {"action": "WAIT", "available": True},
]

# Verbs whose settlement can earn a USEFUL_OUTCOME_KINDS kind for this role (outcome_memory.py).
USEFUL_VERBS = {"TRADE", "CONTRACT_POST", "CONTRACT_FULFILL", "CRAFT", "AGREEMENT_FORM", "REPAIR", "REMEDIATE",
                "CONSTRUCT", "UPGRADE", "RESTORE"}


def _raw(seq: int, *, energy: int = 6, lots=(), inventory=(), listings=(), offers=()) -> dict:
    return {
        "sequence": seq,
        "cycle": 30,
        "player_id": PLAYER,
        "world": "world.perihelion-reach-3",
        "location": {"room_id": ROOM, "name": "Civic Exchange",
                     "entities": [{"entity_id": "entity.node", "stock_amount": 6}], "exits": []},
        "budgets": {"energy": energy, "attention": 8, "compute": 10, "storage": 12},
        "material_lots": copy.deepcopy(list(lots)),
        "inventory": copy.deepcopy(list(inventory)),
        "organizations": [{"org_id": ORG, "treasury": {"storage": 2}}],
        "shop_listings": copy.deepcopy([ORE_LISTING, *listings]),
        "affordances": copy.deepcopy([*SOAK_OFFERS, *offers]),
    }


def _ore(amount: int) -> list[dict]:
    return [{"material": "FERROUS_ORE", "grade": "SOUND", "amount": amount}]  # the engine's MaterialLot


def _turn(proposal, after: dict, *, ok: bool = True, settled: bool = True):
    return NS(proposal=proposal, ok=ok, failure=None, reason=None,
              result=NS(observation=after, settled=settled, raw={}, error=None if ok else {"code": "DENIED"}))


@unittest.skipUnless(_HAS_CLIENT, "needs the pinned noema-client")
class QuartermasterIsolation355Tests(unittest.TestCase):
    def setUp(self):
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        self.policy = build_policy("quartermaster")
        self._prepare, self._to_obs = prepare_context, to_observation
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)

    def _adapter(self, name: str = "a") -> OrinAdapter:
        spec = role_for("quartermaster")
        ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        ad.allowed, ad.verbs = frozenset(spec["allow"]), set(spec["verbs"])
        ad.default_args, ad.builds = dict(spec.get("args") or {}), tuple(spec.get("builds") or ())
        ad.health.role = "Tallow-quartermaster"
        root = Path(self._dir.name) / name
        ad.memory, ad.world_map = Memory(root / "mind"), WorldMap(root)
        self.addCleanup(ad.world_map.close)
        self.addCleanup(ad.memory.close)
        return ad

    def _context(self, raw: dict) -> tuple[object, dict]:
        obs = self._to_obs(raw)
        return obs, self._prepare(obs, [], self.policy)

    def _choose(self, raw: dict, ad: OrinAdapter | None = None):
        ad = ad or self._adapter()
        obs, ctx = self._context(raw)
        with contextlib.redirect_stdout(io.StringIO()):
            proposal = ad.decide(ctx)
        return ad, obs, ctx, proposal

    def _settle(self, ctx: dict, proposal, after_raw: dict, *, mind: Path | None = None):
        journal = OutcomeJournal(mind or Path(self._dir.name) / "journal")
        journal.begin_session()
        journal.note(ctx["canonical"], proposal)
        report = [_turn(proposal, self._context(after_raw)[1]["canonical"])]
        journal.reconcile(report, None)
        return journal, report

    # -- The choice --------------------------------------------------------------------------------------------

    def test_control_the_soak_condition_chooses_no_verb_that_can_earn_a_useful_kind(self):
        for energy in (0, 3, 6):
            with self.subTest(energy=energy):
                ad, _, ctx, p = self._choose(_raw(10, energy=energy))
                self.assertNotIn(p.action, USEFUL_VERBS)
                journal, _ = self._settle(ctx, p, _raw(11, energy=energy))
                self.assertEqual(compute_useful_outcomes({"canonical_receipts": journal.canonical_receipts})["count"], 0)

    def test_treatment_an_affordable_energy_priced_offer_is_taken_by_the_ordinary_policy(self):
        from noema_client.actions import validate_proposal

        raw = _raw(20, listings=[CELL_LISTING], offers=[_fulfil("listing.cell")])
        ad, obs, _, p = self._choose(raw)
        self.assertEqual((p.action, p.target_id, p.arguments.get("phase")), ("TRADE", "listing.cell", "fulfill"))
        self.assertEqual(ad.last_playbook_state, "QUARTERMASTER_TRADE_FULFILL")
        # Authoritative: the official client validates it against the advertised affordance.
        validated = validate_proposal(p, obs, self.policy)
        self.assertEqual((validated.command, validated.arguments["phase"]), ("TRADE", "fulfill"))

    def test_treatment_a_hold_that_covers_the_ask_unlocks_the_soaks_own_listing(self):
        ad, _, _, p = self._choose(_raw(30, lots=_ore(3)))
        self.assertEqual((p.action, p.target_id), ("TRADE", "listing.ore"))
        self.assertEqual(ad.last_playbook_state, "QUARTERMASTER_TRADE_FULFILL")

    # -- Accounting at the decision ----------------------------------------------------------------------------

    def test_the_policy_pays_only_what_leaves_its_energy_floor_and_holds_the_whole_ask(self):
        # Energy: a 3-energy ask needs 3 above the floor of 3 (_effective_energy_floor), so 6 and not 5.
        for energy, taken in ((5, False), (6, True)):
            with self.subTest(energy=energy):
                _, _, _, p = self._choose(_raw(40, energy=energy, listings=[CELL_LISTING],
                                               offers=[_fulfil("listing.cell")]))
                self.assertEqual(p.action == "TRADE" and p.target_id == "listing.cell", taken)
        # A lot ask: 2 of the 3 ore asked is not enough.
        for amount, taken in ((2, False), (3, True)):
            with self.subTest(ore=amount):
                _, _, _, p = self._choose(_raw(41, lots=_ore(amount)))
                self.assertEqual(p.action == "TRADE" and p.target_id == "listing.ore", taken)

    # -- Settlement and attribution ----------------------------------------------------------------------------

    def _cell_trade(self):
        raw = _raw(50, listings=[CELL_LISTING], offers=[_fulfil("listing.cell")])
        _, _, ctx, p = self._choose(raw)
        # Sold out, so the listing leaves the observation; the cell arrives as a new item.
        after = _raw(51, energy=3, inventory=[{"item_id": "item.cell-9", "archetype": "power_cell", "condition": 100}])
        return ctx, p, after

    def test_a_settled_fulfilment_is_one_trade_completed_in_m02s_own_journal(self):
        ctx, p, after = self._cell_trade()
        journal, _ = self._settle(ctx, p, after)
        self.assertEqual([(r["useful"], r["kind"]) for r in journal.canonical_receipts], [(True, "trade_completed")])
        result = compute_useful_outcomes({"canonical_receipts": journal.canonical_receipts})
        self.assertEqual((result["status"], result["numerator"], result["denominator"]), ("OBSERVED", 1, 1))

    def test_no_credit_without_settlement_or_from_another_players_observation(self):
        ctx, p, after = self._cell_trade()
        for name, after_raw, settled in (("unsettled", after, False), ("stranger", {**after, "player_id": OTHER}, True)):
            with self.subTest(name):
                journal = OutcomeJournal(Path(self._dir.name) / name)
                journal.begin_session()
                journal.note(ctx["canonical"], p)
                counts = journal.reconcile([_turn(p, self._context(after_raw)[1]["canonical"], settled=settled)], None)
                self.assertEqual(journal.canonical_receipts, [])
                self.assertEqual((counts["unknown"], counts["mismatch"]), (1, int(name == "stranger")))

    def test_known_gap_a_trade_that_completed_nothing_of_m02s_is_credited_for_another_listing(self):
        """Pins today's gap, not the behaviour wanted.

        _classify_useful_outcome credits trade_completed for a settled TRADE when any listing in the room
        loses a fill, not only the one the proposal named. Here m02 only proposes a trade, and another player
        buys from a different listing between the two observations. Flip this once credit is bound to the
        listing or trade the proposal named.
        """
        from noema_client.types import ActionProposal

        _, ctx = self._context(_raw(60))
        propose = ActionProposal(action="TRADE", target_id=OTHER, arguments={"phase": "propose"})
        after = _raw(61)
        after["shop_listings"][0]["fills_remaining"] = 1  # listing.ore: someone else's purchase
        journal, _ = self._settle(ctx, propose, after)
        self.assertEqual([(r["useful"], r["kind"]) for r in journal.canonical_receipts], [(True, "trade_completed")])

    def test_known_gap_buying_the_last_fill_of_a_lot_offer_is_never_credited(self):
        """Pins today's gap, not the behaviour wanted.

        The ordinary policy buys three ore for three energy. The listing sells out and leaves the observation,
        and the ore merges into m02's existing lot. The journal keys lots by a lot_id the engine never sends,
        and its snapshot keeps neither amount nor grade, so nothing it can see has changed. Flip this once the
        journal can see a lot's amount by material and grade.
        """
        raw = _raw(65, lots=_ore(1), listings=[ORE_FOR_ENERGY], offers=[_fulfil("listing.ore-sale")])
        _, _, ctx, p = self._choose(raw)
        self.assertEqual((p.action, p.target_id), ("TRADE", "listing.ore-sale"))
        journal, _ = self._settle(ctx, p, _raw(66, energy=3, lots=_ore(4)))
        self.assertEqual([(r["useful"], r["kind"]) for r in journal.canonical_receipts], [(False, None)])

    # -- Same-key replay ---------------------------------------------------------------------------------------

    def test_the_same_observation_gives_the_same_key_in_a_fresh_controller(self):
        raw = _raw(70, listings=[CELL_LISTING], offers=[_fulfil("listing.cell")])
        first = self._choose(raw, self._adapter("first"))[3]
        second = self._choose(copy.deepcopy(raw), self._adapter("second"))[3]
        self.assertEqual(_identity(first), _identity(second))
        self.assertEqual((first.action, first.target_id, first.arguments), (second.action, second.target_id, second.arguments))

    def test_a_replayed_report_and_a_restart_never_count_the_trade_twice(self):
        ctx, p, after = self._cell_trade()
        mind = Path(self._dir.name) / "replay"
        journal, report = self._settle(ctx, p, after, mind=mind)
        counts = journal.reconcile(report, None)
        self.assertEqual(counts["duplicate"], 1)
        self.assertEqual(len(journal.canonical_receipts), 1)
        restarted = OutcomeJournal(mind)
        self.assertEqual(len(restarted.canonical_receipts), 1)
        restarted.begin_session()
        restarted.reconcile(report, None)
        self.assertEqual(compute_useful_outcomes({"canonical_receipts": restarted.canonical_receipts})["count"], 1)


if __name__ == "__main__":
    unittest.main()
