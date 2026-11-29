"""D-113: of equivalent pack-HARVEST nodes, offer only the deepest.

Engine (c13d580 world-actions.ts, HARVEST): a pack harvest credits a lot of the ROOM's archetype
(roomMaterialArchetype) at a grade set by the node's condition (lots.ts harvestGrade: below 50 WORN, else SOUND, REFINED
only with a plasma cutter at 85 or more). It costs energy 2 and compute 1 whichever node it names, and refuses FORBIDDEN
"There is not enough left to take that much." when the node holds less than the amount. So two nodes in one room with
the same stock_resource and grade bucket yield the same lot for the same cost; only their stock differs.

Live (all retained transition history, 11-28 12:37Z to 11-29 23:24Z, replayed through this `_options`): Civic Exchange
offered both entity.salvage-cache (stock 8,726 falling to about 6,504) and entity.production-node-ewm, the Exchange
Fabricator (genesis max_stock 9, regen 0.9; observed stock mean 2.24, max 9.01). The rule drops a HARVEST option on
1,555 of 9,350 observations, never the last one, and changes no other option. 562 of the 888 pack HARVESTs with an
outcome named a dropped node (m02 179, m03 31, m06 352), all chosen by the model. 47 of those were refused "There is
not enough left to take that much."; the cache drew no such refusal. The 434 accepted ones with a reported amount took
637 units (mean 1.47), where _harvest_amount on the kept node would have asked 969 (mean 2.23). Through 21:14Z, 38 of
41 such refusals came after another fleet member's accepted HARVEST of the same node in the minute between
observation and command.

Change: `_options` keeps, among available pack HARVESTs (no acting_for) whose target shows a numeric stock_amount, only
the deepest per (stock_resource, grade class). The classes are condition below 50 (WORN), 50 to 84 (SOUND) and 85 or
more (REFINED with a plasma cutter, else SOUND; kept apart so a REFINED option is never dropped), a missing condition
counting as 100. Ties keep the first in observation order. A target with no visible stock, a treasury harvest, and a
different resource or class stay on offer, so the rule never empties a menu that had a HARVEST.
"""
from __future__ import annotations

import unittest

from noema_orin.orin_adapter import _options
from noema_orin.roles import role_for

RES = {"attention": 8, "compute": 60, "energy": 70, "influence": 1, "storage": 8}
CACHE, FAB = "entity.salvage-cache", "entity.production-node-ewm"
HOME = "org.reach-compact.34df3bb5"


def _hv(target, label, **extra):
    return {"action": "HARVEST", "available": True, "cmd": f"harvest {label} 1", "kind": "resource",
            "label": f"Harvest {label}", "operation": "HARVEST", "requires": {"compute": 1, "energy": 2},
            "target_id": target, "target_label": label, "verb": "COMMIT", **extra}


def _ent(eid, stock, resource="materials", condition=None):
    e = {"entity_id": eid, "stock_resource": resource, "stock_amount": stock}
    if condition is not None:
        e["condition"] = condition
    return e


def _room(affs, ents, storage=8):
    return {"resources": {**RES, "storage": storage}, "material_lots": [], "affordances": affs,
            "location": {"room_id": "room.civic-exchange", "exits": [], "entities": ents}}


def _targets(opts, action="HARVEST"):
    return [o["target_id"] for o in opts if o["action"] == action]


class DeepestNode(unittest.TestCase):
    def setUp(self):
        self.allowed = frozenset(role_for("quartermaster")["allow"])

    def test_shallow_equivalent_node_is_dropped(self):
        """Live shape (m06, Civic Exchange): Fabricator first at stock 2.0, cache at 6,540."""
        can = _room([_hv(FAB, "exchange-fabricator"), _hv(CACHE, "salvage-cache"), {"action": "WAIT", "available": True}],
                    [_ent(FAB, 2.0), _ent(CACHE, 6539.6)])
        opts = _options(can, self.allowed)
        self.assertEqual(_targets(opts), [CACHE])
        self.assertEqual([o["i"] for o in opts], list(range(len(opts))))

    def test_deeper_fabricator_is_kept(self):
        """The rule reads stock, not names: a Fabricator deeper than the cache stays."""
        can = _room([_hv(FAB, "exchange-fabricator"), _hv(CACHE, "salvage-cache")], [_ent(FAB, 9.0), _ent(CACHE, 4.0)])
        self.assertEqual(_targets(_options(can, self.allowed)), [FAB])

    def test_tie_keeps_first_in_observation_order(self):
        can = _room([_hv(FAB, "exchange-fabricator"), _hv(CACHE, "salvage-cache")], [_ent(FAB, 5), _ent(CACHE, 5)])
        self.assertEqual(_targets(_options(can, self.allowed)), [FAB])

    def test_grade_buckets_are_not_equivalent(self):
        """A condition-40 node yields WORN lots, a condition-90 node SOUND ones: both stay."""
        can = _room([_hv(FAB, "exchange-fabricator"), _hv(CACHE, "salvage-cache")],
                    [_ent(FAB, 2, condition=40), _ent(CACHE, 900, condition=90)])
        self.assertEqual(sorted(_targets(_options(can, self.allowed))), sorted([FAB, CACHE]))

    def test_missing_condition_counts_as_100(self):
        """harvestGrade treats a missing condition as 100, so it pairs with a condition-90 node (same class)."""
        can = _room([_hv(FAB, "exchange-fabricator"), _hv(CACHE, "salvage-cache")],
                    [_ent(FAB, 2, condition=90), _ent(CACHE, 900)])
        self.assertEqual(_targets(_options(can, self.allowed)), [CACHE])

    def test_refined_class_kept_apart(self):
        """With a plasma cutter a condition-85+ node yields REFINED lots and a condition-70 node SOUND ones, so they are
        not equivalent: both stay. (Without a cutter both yield SOUND; keeping both then only forgoes a drop.)"""
        can = _room([_hv(FAB, "exchange-fabricator"), _hv(CACHE, "salvage-cache")],
                    [_ent(FAB, 2), _ent(CACHE, 900, condition=70)])
        self.assertEqual(sorted(_targets(_options(can, self.allowed))), sorted([FAB, CACHE]))

    def test_different_resources_both_stay(self):
        can = _room([_hv("entity.cell", "storage-cell-cache"), _hv(CACHE, "salvage-cache")],
                    [_ent("entity.cell", 2, resource="energy"), _ent(CACHE, 900)])
        self.assertEqual(sorted(_targets(_options(can, self.allowed))), sorted(["entity.cell", CACHE]))

    def test_unreadable_stock_stays_on_offer(self):
        """No stock_amount means no evidence the node is shallower; keep it."""
        can = _room([_hv(FAB, "exchange-fabricator"), _hv(CACHE, "salvage-cache")],
                    [{"entity_id": FAB, "stock_resource": "materials"}, _ent(CACHE, 900)])
        self.assertEqual(sorted(_targets(_options(can, self.allowed))), sorted([FAB, CACHE]))

    def test_treasury_harvest_is_untouched(self):
        """A treasury harvest (acting_for) fills the org vault, not the pack, and the quartermaster playbook picks it
        by acting_for; it stays beside the deepest pack harvest even when it names the shallow node."""
        can = _room([_hv(FAB, "exchange-fabricator"), _hv(FAB, "exchange-fabricator", acting_for=HOME),
                     _hv(CACHE, "salvage-cache")], [_ent(FAB, 2.0), _ent(CACHE, 6539.6)])
        opts = _options(can, self.allowed)
        self.assertEqual(sorted((o["target_id"], bool(o["raw"].get("acting_for"))) for o in opts),
                         sorted([(FAB, True), (CACHE, False)]))

    def test_single_node_unchanged(self):
        can = _room([_hv(FAB, "exchange-fabricator"), {"action": "WAIT", "available": True}], [_ent(FAB, 1.0)])
        self.assertEqual(_targets(_options(can, self.allowed)), [FAB])

    def test_unavailable_deeper_node_does_not_hide_an_available_one(self):
        """Only offered harvests compete: an unavailable cache must not knock the Fabricator off the menu."""
        cache = _hv(CACHE, "salvage-cache")
        cache["available"] = False
        can = _room([_hv(FAB, "exchange-fabricator"), cache], [_ent(FAB, 2.0), _ent(CACHE, 6539.6)])
        self.assertEqual(_targets(_options(can, self.allowed)), [FAB])

    def test_other_verbs_untouched(self):
        insp = {"action": "INSPECT", "available": True, "kind": "observe", "label": "Inspect Exchange Fabricator",
                "operation": "INSPECT", "target_id": FAB}
        can = _room([insp, _hv(FAB, "exchange-fabricator"), _hv(CACHE, "salvage-cache")],
                    [_ent(FAB, 2.0), _ent(CACHE, 6539.6)])
        opts = _options(can, self.allowed)
        self.assertEqual(_targets(opts, "INSPECT"), [FAB])
        self.assertEqual(_targets(opts), [CACHE])


if __name__ == "__main__":
    unittest.main()
