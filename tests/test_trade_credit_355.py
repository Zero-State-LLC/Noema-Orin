"""Trade credit is bound to a trade the Player is a party to, and lots are read as the engine sends them (#355).

The observation shapes follow Noema main 239b5bd6: a listing carries its owner_id, a sold-out listing and a
settled trade leave the observation, and a material lot is {material, grade, amount}, merged by material and
grade, with no lot id. Needs no client.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.outcome_memory import OutcomeJournal, _classify_useful_outcome, _snapshot, _trade_ref

ME, OTHER, THIRD = "player.tallow", "player.brine", "player.oar"
STALL, MY_STALL = "entity.trader-stall", "entity.my-stall"


def _listing(lid: str, fills: int, *, owner: str = OTHER, stall: str = STALL) -> dict:
    return {"listing_id": lid, "stall_id": stall, "owner_id": owner, "listing_kind": "SELL_OFFER",
            "offer_asset": {"kind": "LOT", "material": "FERROUS_ORE", "amount": 3},
            "ask_asset": {"kind": "RESOURCE", "resource": "energy", "amount": 3}, "fills_remaining": fills}


def _trade(tid: str, *, proposer: str = OTHER, counterparty: str = ME, status: str = "OPEN") -> dict:
    return {"trade_id": tid, "proposer_id": proposer, "counterparty_id": counterparty, "status": status}


def _obs(seq: int, *, listings=(), trades=(), lots=(), inventory=()) -> dict:
    return {"sequence": seq, "self": ME, "world_id": "world.reach", "genesis_id": "genesis.1",
            "location": {"room_id": "room.civic-exchange", "entities": []},
            "resources": {"energy": 6}, "shop_listings": list(listings), "trades": list(trades),
            "material_lots": list(lots), "inventory": list(inventory)}


def _ore(amount: int, grade: str = "SOUND") -> dict:
    return {"material": "FERROUS_ORE", "grade": grade, "amount": amount}


def _score(action, target, before, after, **trade):
    return _classify_useful_outcome(action, target, before, after, outcome_ok=True, trade=trade or None)


DONE, NONE = (True, "trade_completed"), (False, None)


class TradeCreditTests(unittest.TestCase):
    def test_a_purchase_counts_for_the_listing_it_named(self):
        before = _obs(1, listings=[_listing("listing.a", 2)])
        self.assertEqual(_score("TRADE", "listing.a", before, _obs(2, listings=[_listing("listing.a", 1)]),
                                phase="fulfill", listing_id="listing.a"), DONE)
        # Bought out: the engine drops a listing with no fills left.
        self.assertEqual(_score("TRADE", "listing.a", before, _obs(2), phase="fulfill", listing_id="listing.a"), DONE)

    def test_another_players_purchase_never_counts(self):
        before = _obs(1, listings=[_listing("listing.a", 2), _listing("listing.b", 2, owner=THIRD)])
        after = _obs(2, listings=[_listing("listing.a", 2), _listing("listing.b", 1, owner=THIRD)])
        self.assertEqual(_score("TRADE", "listing.a", before, after, phase="fulfill", listing_id="listing.a"), NONE)
        self.assertEqual(_score("TRADE", OTHER, before, after, phase="propose"), NONE)
        # Nor does a sold-out listing it did not name, or one at a stall it did not name.
        self.assertEqual(_score("TRADE", "listing.a", before, _obs(2, listings=[_listing("listing.a", 2)]),
                                phase="fulfill", listing_id="listing.a"), NONE)

    def test_goods_arriving_without_a_bound_trade_never_count(self):
        before = _obs(1, lots=[_ore(1)])
        after = _obs(2, lots=[_ore(4)], inventory=[{"item_id": "item.cell-9"}])
        self.assertEqual(_score("TRADE", OTHER, before, after, phase="propose"), NONE)

    def test_a_sale_from_its_own_listing_counts_on_any_trade_turn(self):
        before = _obs(1, listings=[_listing("listing.mine", 3, owner=ME, stall=MY_STALL)])
        sold = _obs(2, listings=[_listing("listing.mine", 2, owner=ME, stall=MY_STALL)])
        self.assertEqual(_score("TRADE", MY_STALL, before, sold, phase="stock"), DONE)
        self.assertEqual(_score("TRADE", OTHER, before, sold, phase="propose"), DONE)

    def test_its_own_listing_leaving_is_not_a_sale(self):
        before = _obs(1, listings=[_listing("listing.mine", 3, owner=ME, stall=MY_STALL)])
        self.assertEqual(_score("TRADE", "listing.mine", before, _obs(2), phase="unlist", listing_id="listing.mine"),
                         NONE)
        # It cannot buy from itself either.
        self.assertEqual(_score("TRADE", "listing.mine", before, _obs(2), phase="fulfill", listing_id="listing.mine"),
                         NONE)

    def test_posting_counts_only_its_own_new_listing(self):
        before = _obs(1)
        mine = _obs(2, listings=[_listing("listing.new", 2, owner=ME, stall=MY_STALL)])
        theirs = _obs(2, listings=[_listing("listing.new", 2, owner=THIRD, stall=MY_STALL)])
        self.assertEqual(_score("TRADE", MY_STALL, before, mine, phase="list"), DONE)
        self.assertEqual(_score("TRADE", MY_STALL, before, theirs, phase="list"), NONE)
        self.assertEqual(_score("SHOP_POST", MY_STALL, before, mine), DONE)
        self.assertEqual(_score("TRADE", "listing.x", before, mine, phase="fulfill", listing_id="listing.x"), NONE)

    def test_the_trade_it_accepted_counts_when_it_settles(self):
        before = _obs(1, trades=[_trade("trade.0007"), _trade("trade.0009")])
        after = _obs(2, trades=[_trade("trade.0009")])
        self.assertEqual(_score("TRADE", "trade.0007", before, after, phase="accept", trade_id="trade.0007"), DONE)
        self.assertEqual(_score("TRADE", "trade.0009", before, after, phase="accept", trade_id="trade.0009"), NONE)
        # Rejecting closes a trade too, and is not a completed trade.
        self.assertEqual(_score("TRADE", "trade.0007", before, after, phase="reject", trade_id="trade.0007"), NONE)
        # A proposal of its own that closes may have been rejected or cancelled.
        mine = _obs(1, trades=[_trade("trade.0005", proposer=ME, counterparty=OTHER)])
        self.assertEqual(_score("TRADE", OTHER, mine, _obs(2), phase="propose"), NONE)

    def test_a_settled_trade_row_counts_only_with_it_as_a_party(self):
        before = _obs(1, trades=[_trade("trade.0003"), _trade("trade.0004", proposer=OTHER, counterparty=THIRD)])
        own = _obs(2, trades=[_trade("trade.0003", status="COMPLETED"),
                              _trade("trade.0004", proposer=OTHER, counterparty=THIRD)])
        theirs = _obs(2, trades=[_trade("trade.0003"),
                                 _trade("trade.0004", proposer=OTHER, counterparty=THIRD, status="SETTLED")])
        self.assertEqual(_score("TRADE", OTHER, before, own, phase="propose"), DONE)
        self.assertEqual(_score("TRADE", OTHER, before, theirs, phase="propose"), NONE)

    def test_naming_a_trade_cannot_override_the_observed_parties(self):
        tid = "trade.0004"
        outside = _trade(tid, proposer=OTHER, counterparty=THIRD)
        before = _obs(1, trades=[outside])
        settled = _obs(2, trades=[dict(outside, status="SETTLED")])
        self.assertEqual(_score("TRADE", tid, before, settled, phase="propose"), NONE)
        self.assertEqual(_score("TRADE", tid, before, _obs(2), phase="accept", trade_id=tid), NONE)
        mine = _obs(1, trades=[_trade(tid, proposer=ME, counterparty=OTHER)])
        self.assertEqual(_score("TRADE", tid, mine, _obs(2), phase="accept", trade_id=tid), NONE)

    def test_settled_status_aliases_do_not_earn_the_same_trade_twice(self):
        tid = "trade.0005"
        before = _obs(1, trades=[_trade(tid, status="ACCEPTED")])
        after = _obs(2, trades=[_trade(tid, status="SETTLED")])
        self.assertEqual(_score("TRADE", tid, before, after), NONE)
        self.assertEqual(_score("TRADE", tid, before, _obs(2), phase="accept", trade_id=tid), NONE)

    def test_current_purchase_needs_an_identified_seller(self):
        row = _listing("listing.a", 2)
        del row["owner_id"]
        self.assertEqual(_score("TRADE", "listing.a", _obs(1, listings=[row]), _obs(2),
                                phase="fulfill", listing_id="listing.a"), NONE)

    def test_a_new_post_with_a_matching_stall_still_needs_its_owner(self):
        row = _listing("listing.a", 2, stall=MY_STALL)
        del row["owner_id"]
        self.assertEqual(_score("TRADE", MY_STALL, _obs(1), _obs(2, listings=[row]), phase="list"), NONE)

    def test_a_row_noted_before_phases_were_kept_binds_to_its_target(self):
        before = _obs(1, listings=[_listing("listing.a", 3), _listing("listing.b", 2, stall="entity.far")])
        own_stall = _obs(2, listings=[_listing("listing.a", 2), _listing("listing.b", 2, stall="entity.far")])
        other_stall = _obs(2, listings=[_listing("listing.a", 3), _listing("listing.b", 1, stall="entity.far")])
        self.assertEqual(_score("TRADE_ACCEPT", STALL, before, own_stall), DONE)
        self.assertEqual(_score("TRADE_ACCEPT", STALL, before, other_stall), NONE)
        self.assertEqual(_score("TRADE", "listing.a", before, _obs(2, listings=own_stall["shop_listings"][1:])), DONE)
        self.assertEqual(_score("TRADE", OTHER, before, other_stall), NONE)


    def test_a_list_the_snapshot_dropped_reads_as_nothing(self):
        # Past 24 rows the snapshot drops a listing list whole; it must not read as every listing sold out.
        crowd = [_listing(f"listing.{i:02d}", 2, owner=THIRD) for i in range(25)]
        named = _listing("listing.a", 2)
        mine = _listing("listing.mine", 2, owner=ME, stall=MY_STALL)
        before = _snapshot(_obs(1, listings=[named, mine]))
        after = _snapshot(_obs(2, listings=[named, mine, *crowd]))
        self.assertIsNone(after["shop_listings"])
        self.assertEqual(_score("TRADE", "listing.a", before, after, phase="fulfill", listing_id="listing.a"), NONE)
        # Nor may a dropped list before the turn make its standing listings look newly posted.
        self.assertEqual(_score("TRADE", MY_STALL, after, _snapshot(_obs(3, listings=[named, mine])), phase="list"),
                         NONE)
        # A dropped trade list is not a settled trade either.
        trades = [_trade(f"trade.{i:04d}", proposer=OTHER, counterparty=THIRD) for i in range(25)]
        self.assertEqual(_score("TRADE", "trade.0007", _obs(1, trades=[_trade("trade.0007")]),
                                _snapshot(_obs(2, trades=[_trade("trade.0007"), *trades])),
                                phase="accept", trade_id="trade.0007"), NONE)


class LotTests(unittest.TestCase):
    def test_a_craft_that_adds_to_a_lot_counts(self):
        self.assertEqual(_score("CRAFT", "recipe.x", _obs(1, lots=[_ore(1)]), _obs(2, lots=[_ore(3)])),
                         (True, "item_crafted"))
        self.assertEqual(_score("CRAFT", "recipe.x", _obs(1, lots=[_ore(2, "WORN")]),
                                _obs(2, lots=[_ore(1, "WORN"), _ore(1, "REFINED")])), (True, "item_crafted"))

    def test_a_craft_that_only_spends_lots_does_not_count(self):
        self.assertEqual(_score("CRAFT", "recipe.x", _obs(1, lots=[_ore(3)]), _obs(2, lots=[_ore(1)])), (False, None))
        self.assertEqual(_score("CRAFT", "recipe.x", _obs(1, lots=[_ore(3)]), _obs(2, lots=[_ore(3)])), (False, None))

    def test_a_lot_or_item_list_the_snapshot_dropped_reads_as_nothing(self):
        # Past 24 rows a list is dropped whole; the lots still held must not read as newly crafted.
        many = [_ore(1, f"G{i:02d}") for i in range(25)]
        crowded = _snapshot(_obs(1, lots=many))
        self.assertIsNone(crowded["material_lots"])
        self.assertEqual(_score("CRAFT", "recipe.x", crowded, _snapshot(_obs(2, lots=many[:3]))), (False, None))
        items = [{"item_id": f"item.{i:02d}"} for i in range(25)]
        self.assertEqual(_score("CRAFT", "recipe.x", _snapshot(_obs(1, inventory=items)),
                                _snapshot(_obs(2, inventory=items[:3]))), (False, None))
        # The size cap drops every list; nothing is compared then either.
        self.assertEqual(_score("CRAFT", "recipe.x", {"sequence": 1, "self": ME}, _obs(2, lots=[_ore(3)])),
                         (False, None))

    def test_older_lot_rows_with_an_id_still_count(self):
        old = [{"lot_id": "lot.1", "material": "FERROUS_ORE", "quantity": 1}]
        new = [{"lot_id": "lot.1", "material": "FERROUS_ORE", "quantity": 2}]
        self.assertEqual(_score("CRAFT", "recipe.x", _obs(1, lots=old), _obs(2, lots=new)), (True, "item_crafted"))

    def test_the_snapshot_keeps_what_the_rules_read(self):
        snap = _snapshot(_obs(1, lots=[_ore(4)], listings=[_listing("listing.a", 2)],
                              trades=[_trade("trade.0007")]))
        self.assertEqual(snap["material_lots"], [_ore(4)])
        self.assertEqual(snap["shop_listings"][0]["owner_id"], OTHER)
        self.assertNotIn("offer_asset", snap["shop_listings"][0])
        self.assertEqual((snap["trades"][0]["proposer_id"], snap["trades"][0]["counterparty_id"]), (OTHER, ME))


class JournalBindingTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.mind = Path(self._dir.name) / "mind"
        self.path = self.mind / "outcome-journal.json"

    @staticmethod
    def _turn(proposal, after):
        return NS(proposal=proposal, ok=True, failure=None, reason=None,
                  result=NS(observation=after, settled=True, raw={}, error=None))

    def test_the_journal_keeps_the_named_listing_and_binds_credit_to_it(self):
        fulfil = NS(action="TRADE", target_id="listing.a",
                    arguments={"operation": "TRADE", "phase": "fulfill", "listing_id": "listing.a",
                               "stall_id": STALL, "note": "free text is not kept"})
        self.assertEqual(_trade_ref(fulfil), {"phase": "fulfill", "listing_id": "listing.a"})
        journal = OutcomeJournal(self.mind)
        journal.begin_session()
        journal.note(_obs(1, listings=[_listing("listing.a", 1)]), fulfil)
        self.assertEqual(json.loads(self.path.read_text())["pending"][0]["trade"],
                         {"phase": "fulfill", "listing_id": "listing.a"})
        journal.reconcile([self._turn(fulfil, _obs(2, lots=[_ore(3)]))], None)
        self.assertEqual([(r["useful"], r["kind"]) for r in journal.canonical_receipts], [DONE])

    def test_a_proposal_with_no_trade_arguments_keeps_none(self):
        self.assertIsNone(_trade_ref(NS(action="TRADE", target_id=OTHER, arguments={})))
        journal = OutcomeJournal(self.mind)
        journal.begin_session()
        journal.note(_obs(1), NS(action="WAIT", target_id=None, arguments={"phase": "fulfill"}))
        self.assertIsNone(json.loads(self.path.read_text())["pending"][0]["trade"])

    def test_a_journal_written_before_the_trade_field_still_loads(self):
        journal = OutcomeJournal(self.mind)
        journal.begin_session()
        journal.note(_obs(1), NS(action="TRADE", target_id=OTHER, arguments={"phase": "propose"}))
        state = json.loads(self.path.read_text())
        del state["pending"][0]["trade"]
        self.path.write_text(json.dumps(state))
        reloaded = OutcomeJournal(self.mind)
        self.assertEqual(reloaded.counters["corrupt"], 0)
        self.assertEqual(len(reloaded.rows), 1)


if __name__ == "__main__":
    unittest.main()
