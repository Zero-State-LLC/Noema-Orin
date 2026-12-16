"""Read-only Chargeworks decision for the isolated signed institution fixture."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import TYPE_CHECKING, TypeGuard

from .official_client import _read_scoped_observation
from .scope import PersistenceScope

if TYPE_CHECKING:
    from noema_client import ActionProposal

_FIXTURE_WORLD = re.compile(r"test\.hosted-canonical\.receipt-[0-9a-f]{10}")
_FIXTURE_GENESIS = "fixture.genesis.institution-e"
_FIXTURE_ROOM = "room.anchor"
_INSTITUTION = "Chargeworks"
_DEMAND = "Please establish a public charging point here."
_CHARTER = "Provide public energy at the landing."
_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_MAX_INBOX = 20


def _records(value: object) -> list[Mapping] | None:
    if not isinstance(value, list) or any(not isinstance(row, Mapping) for row in value):
        return None
    return value


def _identifier(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and _IDENTIFIER.fullmatch(value) is not None


def _player_id(value: object) -> TypeGuard[str]:
    return _identifier(value) and value.startswith("player.")


def _same_public_head(raw: Mapping, frame: object) -> bool:
    if not isinstance(frame, Mapping) or (
        frame.get("watch_live") != "watch-live/1.0"
        or frame.get("projection") != "public"
        or frame.get("freshness") != "live"
        or frame.get("world_status", "ACTIVE") != "ACTIVE"
        or frame.get("world_id") != raw["world_id"]
    ):
        return False
    if any(type(frame.get(key)) is not int or frame[key] != raw[key] for key in ("sequence", "cycle")):
        return False
    location = raw.get("location")
    if raw.get("in_world") is not True or not isinstance(location, Mapping) or location.get("room_id") != _FIXTURE_ROOM:
        return False
    rooms = _records(frame.get("rooms"))
    if rooms is None:
        return False
    here = [row for row in rooms if row.get("room_id") == _FIXTURE_ROOM]
    return len(here) == 1 and here[0].get("hidden", False) is False


def _has_unserved_formation_offer(raw: Mapping, frame: Mapping, offers: list) -> bool:
    public_orgs = _records(frame.get("organizations"))
    observed_orgs = _records(raw.get("organizations"))
    if public_orgs is None or observed_orgs is None:
        return False
    if any(not isinstance(row.get("name"), str) or row["name"] == _INSTITUTION for row in public_orgs):
        return False
    if any(not isinstance(row.get("name"), str) or row["name"] == _INSTITUTION
           or row.get("my_role") is not None for row in observed_orgs):
        return False
    if any("RECHARGE" in (row.get("action"), row.get("verb"), row.get("operation")) for row in offers):
        return False
    creation = [row for row in offers if row.get("operation") == "ORG_CREATE"]
    return len(creation) == 1 and creation[0].get("verb") == "COMMIT" and creation[0].get("available") is True


def _current_local_demand(raw: Mapping, offers: list) -> bool:
    peers = _records(raw.get("players_here"))
    inbox = _records(raw.get("messages"))
    if peers is None or inbox is None or len(inbox) > _MAX_INBOX:
        return False
    present = set()
    for peer in peers:
        player = peer.get("player_id")
        if not _player_id(player):
            return False
        present.add(player)
    local = {row["target_id"] for row in offers if row.get("verb") == "MESSAGE"
             and row.get("available") is True and _player_id(row.get("target_id"))} & present
    local.discard(raw["player_id"])

    requests = set()
    deliveries = {}
    for message in inbox:
        sender = message.get("sender_id")
        delivered = message.get("delivered_cycle")
        message_id = message.get("message_id")
        text = message.get("text")
        if (not _player_id(sender) or not _identifier(message_id) or type(delivered) is not int
                or delivered < 0 or not isinstance(text, str)):
            return False
        matches = text == _DEMAND
        delivery = (sender, delivered, matches)
        if deliveries.setdefault(message_id, delivery) != delivery:
            return False
        if matches and delivered == raw["cycle"] and sender in local:
            requests.add(sender)
    return len(requests) >= 2


def propose_chargeworks(
    client, expected_scope: PersistenceScope, public_frame: Mapping, *, fixture_opt_in: bool = False,
) -> ActionProposal | None:
    """Return one existing proposal or abstain, without submitting or retaining inbox text.

    The caller supplies the authorized fixture client and its independently read
    public WATCH snapshot. Structured inbox rows report attributed requests, not
    entitlement or actual budgets. No public frame authenticates a Player.
    """
    if fixture_opt_in is not True or type(expected_scope) is not PersistenceScope:
        return None
    if (_FIXTURE_WORLD.fullmatch(expected_scope.world_id) is None
            or expected_scope.genesis_id != _FIXTURE_GENESIS):
        return None

    try:
        from noema_client import ActionProposal, NoemaError
        from noema_client.policy import ClientPolicy
    except ImportError:
        return None

    policy = getattr(client, "policy", None)
    if not isinstance(policy, ClientPolicy) or not policy.permits("ORG_CREATE"):
        return None
    try:
        _, _, raw = _read_scoped_observation(client, expected_scope)
    except (NoemaError, OSError, TypeError, ValueError):
        return None
    if not _same_public_head(raw, public_frame):
        return None
    offers = _records(raw.get("affordances"))
    if offers is None or not _has_unserved_formation_offer(raw, public_frame, offers):
        return None
    if not _current_local_demand(raw, offers):
        return None
    return ActionProposal(action="ORG_CREATE", arguments={"name": _INSTITUTION, "charter": _CHARTER})
