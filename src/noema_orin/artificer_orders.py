"""Receipt-bound power-cell order choice for the isolated Artificer trial."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import TYPE_CHECKING, TypeGuard

from .official_client import _read_scoped_observation
from .scope import PersistenceScope

if TYPE_CHECKING:
    from noema_client import ActionProposal

_WORLD = re.compile(r"test\.hosted-canonical\.receipt-[0-9a-f]{10}")
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_GENESIS = "fixture.genesis.artificer-d"
_ROOM = "room.anchor"
_CELL = "power_cell"


@dataclass(frozen=True, slots=True)
class VerifiedOrderCraft:
    """One authoritative CRAFT event, verified by the caller against its receipt."""

    scope: PersistenceScope
    contract_id: str
    event: Mapping


@dataclass(frozen=True, slots=True)
class ArtificerOrderDecision:
    contract_id: str
    org_id: str
    proposal: ActionProposal


def _identifier(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _count(value: object, minimum: int = 0) -> TypeGuard[int]:
    return type(value) is int and minimum <= value <= 2**53 - 1


def _rows(value: object, limit: int) -> list[Mapping] | None:
    if not isinstance(value, list) or len(value) > limit or not all(isinstance(row, Mapping) for row in value):
        return None
    return value


def _same_anchor_head(raw: Mapping, frame: Mapping) -> bool:
    if (not isinstance(frame, Mapping) or frame.get("watch_live") != "watch-live/1.0"
            or frame.get("projection") != "public" or frame.get("freshness") != "live"
            or frame.get("world_status") != "ACTIVE" or frame.get("world_id") != raw["world_id"]):
        return False
    if any(not _count(frame.get(key)) or frame[key] != raw[key] for key in ("sequence", "cycle")):
        return False
    location = raw.get("location")
    if raw.get("in_world") is not True or not isinstance(location, Mapping) or location.get("room_id") != _ROOM:
        return False
    rooms = _rows(frame.get("rooms"), 256)
    if rooms is None:
        return False
    anchors = [room for room in rooms if room.get("room_id") == _ROOM]
    return len(anchors) == 1 and anchors[0].get("hidden", False) is False


def _signed_orders(raw: Mapping, offers: list[Mapping]) -> list[tuple[int, str, str, bool]]:
    rows = _rows(raw.get("open_contracts"), 128)
    if rows is None:
        return []
    identifiers = [row.get("contract_id") for row in rows]
    if not all(_identifier(value) for value in identifiers):
        return []
    counts = Counter(identifiers)
    eligible = []
    for row in rows:
        key, org, expiry = row["contract_id"], row.get("org_id"), row.get("expires_cycle")
        if (counts[key] != 1 or not _identifier(org) or not _count(expiry) or expiry < raw["cycle"]
                or row.get("room_id") != _ROOM or row.get("kind") != "CRAFT_ITEM"
                or row.get("target_item_archetype") != _CELL or row.get("reward_resource") != "influence"
                or not _count(row.get("reward_amount"), 1) or row.get("poster_id") == raw["player_id"]):
            continue
        # A matching offer distinguishes a nonposter from the public contract row.
        matches = [offer for offer in offers if offer.get("target_id") == key
                   and "CONTRACT_FULFILL" in (offer.get("action"), offer.get("operation"))]
        if len(matches) != 1:
            continue
        offer = matches[0]
        if (offer.get("action") == offer.get("operation") == "CONTRACT_FULFILL" and offer.get("verb") == "COMMIT"
                and offer.get("org_id") == org and offer.get("target_item_archetype") == _CELL
                and offer.get("resource") == "influence" and type(offer.get("available")) is bool):
            eligible.append((expiry, key, org, offer["available"]))
    return eligible


def _can_craft(raw: Mapping, offers: list[Mapping]) -> bool:
    matching = [offer for offer in offers if offer.get("recipe_id") == _CELL
                and "CRAFT" in (offer.get("action"), offer.get("operation"))]
    if len(matching) != 1:
        return False
    offer = matching[0]
    cost = offer.get("requires")
    budgets = raw.get("budgets")
    if (offer.get("action") != "CRAFT" or offer.get("operation") != "CRAFT" or offer.get("verb") != "COMMIT"
            or offer.get("available") is not True or not isinstance(cost, Mapping)
            or set(cost) != {"energy", "compute"} or not isinstance(budgets, Mapping)
            or any(not _count(cost[k]) or cost[k] != needed or not _count(budgets.get(k), needed)
                   for k, needed in (("energy", 4), ("compute", 1)))):
        return False
    lots = _rows(raw.get("material_lots"), 128)
    return lots is not None and all(
        any(lot.get("material") == material and lot.get("grade") == "SOUND" and _count(lot.get("amount"), 1)
            for lot in lots)
        for material in ("SILICA_CELL", "SALVAGE_COMPOSITE")
    )


def _binds_cell(witness: VerifiedOrderCraft, scope: PersistenceScope, raw: Mapping, cells: list[Mapping]) -> bool:
    event = witness.event
    if (witness.scope != scope or not _identifier(witness.contract_id) or not isinstance(event, Mapping)
            or not _identifier(event.get("event_id")) or event.get("event_type") != "ENTITY_CREATE"
            or not _count(event.get("sequence"), 1) or event["sequence"] > raw["sequence"]):
        return False
    payload = event.get("payload")
    if (not isinstance(payload, Mapping) or payload.get("entity_type") != "OBJECT"
            or payload.get("owner_id") != scope.player_id or not _identifier(payload.get("entity_id"))
            or payload.get("location") != {"kind": "CONTAINER", "container_entity_id": scope.player_id}):
        return False
    properties, state = payload.get("properties"), payload.get("state")
    if (not isinstance(properties, Mapping) or not isinstance(state, Mapping)
            or properties.get("archetype") != _CELL or properties.get("origin_room_id") != _ROOM
            or properties.get("creator_id") != scope.player_id or properties.get("quality") != "STANDARD"
            or properties.get("makeshift", False) is not False or state.get("equipped_slot") is not None
            or not _count(properties.get("forged_cycle")) or properties["forged_cycle"] > raw["cycle"]
            or not _count(state.get("condition"), 80) or not _count(state.get("max_condition"), state["condition"])):
        return False
    eligible = [item for item in cells if item.get("equipped_slot") is None and _count(item.get("condition"), 80)
                and item.get("quality") in ("STANDARD", "TEMPERED")]
    return (len(eligible) == 1 and eligible[0].get("item_id") == payload["entity_id"]
            and eligible[0].get("quality") == "STANDARD"
            and eligible[0].get("condition") == state["condition"]
            and eligible[0].get("max_condition") == state["max_condition"]
            and eligible[0].get("forged_cycle") == properties["forged_cycle"])


def propose_artificer_order(
    client, expected_scope: PersistenceScope, public_frame: Mapping, *,
    witness: VerifiedOrderCraft | None = None, fixture_opt_in: bool = False,
) -> ArtificerOrderDecision | None:
    """Choose one signed craft or delivery, without dispatching or recording claims."""
    if (fixture_opt_in is not True or type(expected_scope) is not PersistenceScope
            or not _WORLD.fullmatch(expected_scope.world_id) or expected_scope.genesis_id != _GENESIS
            or (witness is not None and type(witness) is not VerifiedOrderCraft)):
        return None
    try:
        from noema_client import ActionProposal, NoemaError
        from noema_client.actions import validate_proposal
        from noema_client.policy import ClientPolicy
    except ImportError:
        return None
    action = "CRAFT" if witness is None else "CONTRACT_FULFILL"
    policy = getattr(client, "policy", None)
    if not isinstance(policy, ClientPolicy) or not policy.permits(action):
        return None
    try:
        _, observation, raw = _read_scoped_observation(client, expected_scope)
    except (NoemaError, OSError, TypeError, ValueError):
        return None
    if not _same_anchor_head(raw, public_frame):
        return None

    offers, inventory = _rows(raw.get("affordances"), 512), _rows(raw.get("inventory"), 128)
    if offers is None or inventory is None or not all(_identifier(item.get("item_id")) for item in inventory):
        return None
    cells = [item for item in inventory if item.get("archetype_id") == _CELL]
    orders = _signed_orders(raw, offers)
    if witness is None:
        if cells or not orders or not _can_craft(raw, offers):
            return None
        _, key, org, _ = min(orders)
        arguments = {"recipe_id": _CELL, "grade": "SOUND"}
    else:
        bound = [entry for entry in orders if entry[1] == witness.contract_id and entry[3]]
        if len(bound) != 1 or not _binds_cell(witness, expected_scope, raw, cells):
            return None
        _, key, org, _ = bound[0]
        arguments = {"contract_id": key}
    proposal = ActionProposal(action=action, arguments=arguments)
    try:
        validated = validate_proposal(proposal, observation, policy)
    except (NoemaError, TypeError, ValueError):
        return None
    if validated.command != "COMMIT" or validated.mutating is not True:
        return None
    if validated.arguments != {"operation": action, **arguments}:
        return None
    return ArtificerOrderDecision(key, org, proposal)
