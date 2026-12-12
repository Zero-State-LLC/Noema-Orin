"""Engine rules this Controller copies from the Noema engine, in one place (D-160).

Each value is read from Zero-State-LLC/Noema at ENGINE_PIN, `workers/noema/src/<file>:<line>`. The CI guard in
scripts/check_cross_repo.py reads these citations. Where the engine decides affordability itself, the adapter
copies nothing and trusts the affordance's `available` flag: REFINE and both CONVERT modes since Noema #990.
"""
from __future__ import annotations

ENGINE_PIN = "acfac76f5070f826e7ff382357aa92141df45321"

# construction.ts:35. `budgets.storage` is free hold space, so the hold is empty at 16 (cargo.ts:8-10).
STORAGE_CAPACITY = 16
# items.ts:26 and items.ts:203-209: an operational, equipped cargo_rig makes the hold 22.
CARGO_RIG_BONUS = 6
# cargo.ts:4-6, cargo.ts:12-22 and cargo.ts:50-63 applyCargoFuel: WAIT burns 1 unit of material cargo (never item bulk) for +2 energy, only while
# energy is below 80, and caps energy at 80.
WAIT_FUEL_ENERGY = 2
WAIT_FUEL_BELOW = 80
# transport.ts:7-9 and transport.ts:12-23: MOVE costs 1 energy, plus 1 while free storage is below capacity. A ready route_link in the room
# or an equipped, operational cargo_rig waives the extra 1.
MOVE_BASE_COST = 1
# lots.ts:16-17 and lots.ts:77-82 harvestGrade: a node's condition below 50 harvests WORN; 85 or more harvests REFINED with a plasma
# cutter equipped; anything else SOUND.
HARVEST_WORN_BELOW = 50
HARVEST_REFINED_AT = 85
# deep-time.ts:276: a scar fossilizes 40 cycles after it was born (strength above 0.3).
DEEP_TIME_EPOCH_CYCLES = 40
# world-actions.ts:5279-5281: COMMEMORATE refuses FORBIDDEN with this text when an entity in the room already has the
# target as its commemorated_ref. Observed entities carry no commemorated_ref, so this refusal is the only sign (D-162).
COMMEMORATED_ALREADY = "That memory has already been commemorated here."
# world-actions.ts:5254 and world-actions.ts:5325: COMMEMORATE reads its memory only from `attractor_id` or `scar_id`, and REMEDIATE
# only from `scar_id`. The pinned client sends a COMMIT proposal's target as `entity_id`, which neither reads, so a bare
# target is lost and COMMEMORATE checks the room's first crystallized lore instead (D-163). The engine's own text
# command turns a bare ref into `scar_id` (actions.ts:3146-3156).
MEMORY_REF_VERBS = frozenset({"COMMEMORATE", "REMEDIATE"})


def cargo_aboard(free_storage: float) -> float:
    """What the hold carries, from free storage alone: STORAGE_CAPACITY - free storage.

    The engine counts material cargo as (capacity - free storage) - carried item bulk (items.ts:211-219), with a
    capacity of 22 under a cargo rig. An observation of another Player gives only its free storage, so this is the
    rule for an empty inventory and no equipment, which is every resident turn sampled on 2026-12-11 (D-160). With
    items or a rig aboard it overcounts material cargo.
    """
    return STORAGE_CAPACITY - free_storage
