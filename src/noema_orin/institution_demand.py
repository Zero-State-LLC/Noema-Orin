"""Read-only Chargeworks decision for the isolated signed institution fixture."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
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
_QUARTERMASTER_APPLICATION = "I can serve as Quartermaster."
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
        or frame.get("world_status") != "ACTIVE"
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


_TREASURY_STORAGE_CAP = 64  # Noema actions.ts, RFC-0133 treasury cap.
_BASE_FREE_STORAGE = 16  # Noema construction.ts capacity without equipped gear.


def _integer(value: object, minimum: int = 0) -> TypeGuard[int]:
    return type(value) is int and minimum <= value <= 2**53 - 1


def _vacant_quartermaster(raw: Mapping, frame: Mapping) -> tuple[Mapping, str] | None:
    private_orgs = _records(raw.get("organizations"))
    public_orgs = _records(frame.get("organizations"))
    if private_orgs is None or public_orgs is None:
        return None
    observed = [row for row in private_orgs if row.get("name") == _INSTITUTION]
    published = [row for row in public_orgs if row.get("name") == _INSTITUTION]
    if len(observed) != 1 or len(published) != 1:
        return None
    org = observed[0]
    if (not _identifier(org.get("org_id")) or published[0].get("org_id") != org["org_id"]
            or org.get("status") != "ACTIVE" or org.get("charter") != _CHARTER
            or published[0].get("charter") != _CHARTER):
        return None
    private_offices = _records(org.get("offices"))
    public_offices = _records(published[0].get("offices"))
    if private_offices is None or public_offices is None:
        return None
    offices = [row for row in private_offices if row.get("display_name") == "Quartermaster"]
    watch_offices = [row for row in public_offices if row.get("title") == "Quartermaster"]
    if len(offices) != 1 or len(watch_offices) != 1:
        return None
    office, watch_office = offices[0], watch_offices[0]
    office_id = office.get("office_id")
    if (not _identifier(office_id) or office.get("authority_profile") != "OPERATE_RESOURCE_ACCOUNT"
            or office.get("status") != "VACANT" or office.get("holder_player_id") is not None
            or office.get("holder_handle") is not None or watch_office.get("status") != "VACANT"
            or watch_office.get("holder_label") is not None
            or sum(row.get("office_id") == office_id for row in private_offices) != 1):
        return None
    return org, office_id


def _available_staffing_offer(offer: Mapping, action: str, target: str) -> bool:
    quote = offer.get("requires")
    return (offer.get("action") == action and offer.get("verb") == "COMMIT" and offer.get("operation") == action
            and offer.get("target_id") == target and offer.get("available") is True
            and isinstance(quote, Mapping) and quote.keys() == {"compute"}
            and _integer(quote["compute"], 1) and quote["compute"] == 1)


def _current_quartermaster_applicants(raw: Mapping) -> set[str] | None:
    inbox = _records(raw.get("messages"))
    if inbox is None or len(inbox) > _MAX_INBOX:
        return None
    deliveries = {}
    applicants = set()
    for row in inbox:
        sender, message_id = row.get("sender_id"), row.get("message_id")
        cycle, text = row.get("delivered_cycle"), row.get("text")
        if not _player_id(sender) or not _identifier(message_id) or not _integer(cycle) or not isinstance(text, str):
            return None
        applies = text == _QUARTERMASTER_APPLICATION
        delivery = (sender, cycle, applies)
        if deliveries.setdefault(message_id, delivery) != delivery:
            return None
        if applies and cycle == raw["cycle"]:
            applicants.add(sender)
    return applicants


def _quartermaster_appointee(raw: Mapping, org: Mapping, office_id: str, offers: list[Mapping]) -> str | None:
    members = _records(org.get("members"))
    peers = _records(raw.get("players_here"))
    if members is None or peers is None:
        return None
    roles = {}
    for member in members:
        player = member.get("agent_id")
        role = member.get("role")
        if not _player_id(player) or player in roles or not _identifier(role):
            return None
        roles[player] = role
    if roles.get(raw["player_id"]) != "founder":
        return None
    local = set()
    for peer in peers:
        player = peer.get("player_id")
        if not _player_id(player) or player in local:
            return None
        local.add(player)
    eligible = (roles.keys() & local) - {raw["player_id"]}
    matching = [row for row in offers if row.get("office_id") == office_id
                and _player_id(row.get("agent_id")) and row["agent_id"] in eligible
                and "replace" not in row and _available_staffing_offer(row, "ORG_OFFICE_ASSIGN", office_id)]
    if len(matching) != 1:
        return None
    candidate = matching[0]["agent_id"]
    return candidate if _current_quartermaster_applicants(raw) == {candidate} else None


def propose_chargeworks_staffing(
    client, expected_scope: PersistenceScope, public_frame: Mapping, *, fixture_opt_in: bool = False,
) -> ActionProposal | None:
    """Propose self-join or applicant-bound assignment in the signed Chargeworks fixture."""
    if (fixture_opt_in is not True or type(expected_scope) is not PersistenceScope
            or _FIXTURE_WORLD.fullmatch(expected_scope.world_id) is None
            or expected_scope.genesis_id != _FIXTURE_GENESIS):
        return None
    try:
        from noema_client import ActionProposal, NoemaError
        from noema_client.policy import ClientPolicy
    except ImportError:
        return None
    policy = getattr(client, "policy", None)
    if not isinstance(policy, ClientPolicy) or not any(policy.permits(action) for action in ("ORG_JOIN", "ORG_OFFICE_ASSIGN")):
        return None
    try:
        _, _, raw = _read_scoped_observation(client, expected_scope)
    except (NoemaError, OSError, TypeError, ValueError):
        return None
    if not _same_public_head(raw, public_frame):
        return None
    staffing = _vacant_quartermaster(raw, public_frame)
    offers = _records(raw.get("affordances"))
    if staffing is None or offers is None:
        return None
    org, office_id = staffing
    role = org.get("my_role")
    if "my_role" in org and role is None and org.get("members") == [] and policy.permits("ORG_JOIN"):
        org_id = org["org_id"]
        matching = [row for row in offers if row.get("operation") == "ORG_JOIN"
                    and (row.get("org_id") == org_id or row.get("target_id") == org_id)]
        if (len(matching) == 1 and matching[0].get("org_id") == org_id
                and _available_staffing_offer(matching[0], "ORG_JOIN", org_id)):
            return ActionProposal(action="ORG_JOIN", arguments={"org_id": org_id})
    if role == "founder" and policy.permits("ORG_OFFICE_ASSIGN"):
        candidate = _quartermaster_appointee(raw, org, office_id, offers)
        if candidate is not None:
            return ActionProposal(action="ORG_OFFICE_ASSIGN", arguments={"office_id": office_id, "agent_id": candidate})
    return None


@dataclass(frozen=True, slots=True)
class VerifiedMembershipWitness:
    """Last ORG_MEMBER_ADD event from the caller's Writer-verified self-join receipt.

    The caller must establish receipt custody and its ORG_JOIN command and actor
    binding before constructing this witness. The event alone cannot prove that.
    """

    scope: PersistenceScope
    event: Mapping


def propose_chargeworks_application(
    client, expected_scope: PersistenceScope, public_frame: Mapping, *,
    witness: VerifiedMembershipWitness | None = None, fixture_opt_in: bool = False,
) -> ActionProposal | None:
    """Propose a directed Quartermaster application at the verified self-join head."""
    if (fixture_opt_in is not True or type(expected_scope) is not PersistenceScope
            or _FIXTURE_WORLD.fullmatch(expected_scope.world_id) is None
            or expected_scope.genesis_id != _FIXTURE_GENESIS
            or type(witness) is not VerifiedMembershipWitness
            or type(witness.scope) is not PersistenceScope or witness.scope != expected_scope):
        return None
    event = witness.event
    if (not isinstance(event, Mapping) or event.get("event_type") != "ORG_MEMBER_ADD"
            or not _identifier(event.get("event_id")) or not _integer(event.get("sequence"), 1)):
        return None
    payload = event.get("payload")
    if not isinstance(payload, Mapping):
        return None
    founder = payload.get("authorized_by")
    if (not _player_id(founder) or founder == expected_scope.player_id
            or payload.get("agent_id") != expected_scope.player_id or payload.get("role") != "member"
            or not _identifier(payload.get("org_id"))):
        return None
    try:
        from noema_client import ActionProposal, NoemaError
        from noema_client.policy import ClientPolicy
    except ImportError:
        return None
    policy = getattr(client, "policy", None)
    if not isinstance(policy, ClientPolicy) or not policy.permits("MESSAGE"):
        return None
    try:
        _, _, raw = _read_scoped_observation(client, expected_scope)
    except (NoemaError, OSError, TypeError, ValueError):
        return None
    if raw["sequence"] != event["sequence"] or not _same_public_head(raw, public_frame):
        return None
    staffing = _vacant_quartermaster(raw, public_frame)
    if staffing is None:
        return None
    org, _ = staffing
    if org["org_id"] != payload["org_id"] or org.get("creator_id") != founder or org.get("my_role") != "member":
        return None
    members = _records(org.get("members"))
    peers = _records(raw.get("players_here"))
    offers = _records(raw.get("affordances"))
    if members is None or peers is None or offers is None:
        return None
    founder_roles = [row.get("role") for row in members if row.get("agent_id") == founder]
    applicant_roles = [row.get("role") for row in members if row.get("agent_id") == expected_scope.player_id]
    if (founder_roles != ["founder"] or applicant_roles != ["member"]
            or sum(row.get("player_id") == founder for row in peers) != 1):
        return None
    directed = [row for row in offers if row.get("target_id") == founder
                and "MESSAGE" in (row.get("verb"), row.get("action"))]
    if len(directed) != 1:
        return None
    offer = directed[0]
    quote = offer.get("requires")
    if (offer.get("action") != "MESSAGE" or offer.get("verb") != "MESSAGE" or "operation" in offer
            or offer.get("available") is not True or not isinstance(quote, Mapping)
            or quote.keys() != {"compute"} or not _integer(quote["compute"], 1) or quote["compute"] != 1):
        return None
    return ActionProposal(action="MESSAGE", arguments={"recipient_id": founder, "text": _QUARTERMASTER_APPLICATION})


def _quartermaster(raw: Mapping, frame: Mapping) -> tuple[str, str, int] | None:
    private_orgs = _records(raw.get("organizations"))
    public_orgs = _records(frame.get("organizations"))
    if private_orgs is None or public_orgs is None:
        return None
    matches = [org for org in private_orgs if org.get("name") == _INSTITUTION]
    published = [org for org in public_orgs if org.get("name") == _INSTITUTION]
    if len(matches) != 1 or len(published) != 1:
        return None
    org = matches[0]
    org_id = org.get("org_id")
    treasury = org.get("treasury")
    storage = treasury.get("storage") if isinstance(treasury, Mapping) else None
    if (not _identifier(org_id) or published[0].get("org_id") != org_id or org.get("status") != "ACTIVE"
            or org.get("charter") != _CHARTER or not _identifier(org.get("my_role"))
            or not _integer(storage) or storage > _TREASURY_STORAGE_CAP):
        return None
    offices = _records(org.get("offices"))
    if offices is None:
        return None
    relevant = [office for office in offices if office.get("display_name") == "Quartermaster"]
    if len(relevant) != 1:
        return None
    office = relevant[0]
    office_id = office.get("office_id")
    if (not _identifier(office_id) or office.get("holder_player_id") != raw["player_id"]
            or office.get("status") != "OCCUPIED" or office.get("authority_profile") != "OPERATE_RESOURCE_ACCOUNT"):
        return None
    return org_id, office_id, storage


def _fuel(quote: object) -> dict[str, int] | None:
    if not isinstance(quote, Mapping):
        return None
    fuel = {key: value for key, value in quote.items() if key != "storage"}
    if (not {"energy", "compute"} <= fuel.keys()
            or any(key not in ("energy", "compute", "influence") or not _integer(value) for key, value in fuel.items())):
        return None
    return fuel


def _payable(budgets: Mapping, build: Mapping, harvest: Mapping) -> bool:
    return all(_integer(budgets.get(key)) and budgets[key] >= build.get(key, 0) + harvest.get(key, 0)
               for key in build.keys() | harvest.keys())


def _harvest_offer(raw: Mapping, offers: list[Mapping], grant: dict, fuel: Mapping, deficit: int) -> tuple[str, int] | None:
    entities = _records(raw["location"].get("entities"))
    if entities is None:
        return None
    eligible: list[tuple[str, int]] = []
    for offer in offers:
        if (offer.get("operation") != "HARVEST" or offer.get("verb") != "COMMIT"
                or offer.get("available") is not True or any(offer.get(key) != value for key, value in grant.items())):
            continue
        node_id = offer.get("target_id")
        if not _identifier(node_id):
            return None
        here = [entity for entity in entities if entity.get("entity_id") == node_id]
        if len(here) != 1:
            return None
        stock = here[0].get("stock_amount")
        harvest_quote = offer.get("requires")
        harvest_fuel = _fuel(harvest_quote)
        if (here[0].get("stock_resource") == "materials" and _integer(stock, 1)
                and harvest_fuel is not None and "storage" not in harvest_quote
                and _payable(raw["budgets"], fuel, harvest_fuel)):
            eligible.append((node_id, min(stock, deficit)))
    if len({node for node, _ in eligible}) != len(eligible):
        return None
    return min(eligible, key=lambda item: (-item[1], item[0]), default=None)


def propose_chargeworks_service(
    client, expected_scope: PersistenceScope, public_frame: Mapping, *, fixture_opt_in: bool = False,
) -> ActionProposal | None:
    """Plan one scoped treasury harvest or generator build from fresh signed offers."""
    if (fixture_opt_in is not True or type(expected_scope) is not PersistenceScope
            or _FIXTURE_WORLD.fullmatch(expected_scope.world_id) is None
            or expected_scope.genesis_id != _FIXTURE_GENESIS):
        return None
    try:
        from noema_client import ActionProposal, NoemaError
        from noema_client.policy import ClientPolicy
    except ImportError:
        return None
    policy = getattr(client, "policy", None)
    if not isinstance(policy, ClientPolicy) or not policy.permits("CONSTRUCT"):
        return None
    try:
        _, _, raw = _read_scoped_observation(client, expected_scope)
    except (NoemaError, OSError, TypeError, ValueError):
        return None
    if not _same_public_head(raw, public_frame):
        return None
    authority = _quartermaster(raw, public_frame)
    offers = _records(raw.get("affordances"))
    budgets = raw.get("budgets")
    if authority is None or offers is None or not isinstance(budgets, Mapping):
        return None
    if any("RECHARGE" in (row.get("action"), row.get("verb"), row.get("operation")) for row in offers):
        return None
    org_id, office_id, storage = authority
    grant = {"acting_for": org_id, "office_id": office_id}
    generator = [row for row in offers if row.get("verb") == "BUILD" and row.get("operation") == "CONSTRUCT"
                 and row.get("class") == "generator"]
    personal = [row for row in generator if row.get("acting_for") is None and row.get("office_id") is None]
    treasury = [row for row in generator if row.get("acting_for") == org_id and row.get("office_id") == office_id]
    if len(personal) != 1 or len(treasury) != 1:
        return None
    # For the same class/room, both affordances use the same Workshop-discounted
    # cargo requirement; only the personal affordance publishes it.
    quote = personal[0].get("requires")
    fuel = _fuel(quote)
    treasury_quote = treasury[0].get("requires")
    cargo = quote.get("storage") if isinstance(quote, Mapping) else None
    if (fuel is None or _fuel(treasury_quote) != fuel or "storage" in treasury_quote
            or not _integer(cargo, 1) or cargo > _TREASURY_STORAGE_CAP or not _payable(budgets, fuel, {})):
        return None
    deficit = cargo - storage
    if deficit <= 0:
        if treasury[0].get("available") is True:
            return ActionProposal(action="CONSTRUCT", arguments={"class": "generator", **grant})
        return None
    if treasury[0].get("available") is not False or not policy.permits("HARVEST"):
        return None
    selection = _harvest_offer(raw, offers, grant, fuel, deficit)
    if selection is None:
        return None
    node, amount = selection
    return ActionProposal(action="HARVEST", arguments={"entity_id": node, "amount": amount, **grant})


@dataclass(frozen=True, slots=True)
class VerifiedConstructionWitness:
    """Signed CONSTRUCT event whose exact Writer receipt the fixture caller verified.

    This type marks a trusted caller boundary. It neither authenticates a receipt
    nor makes arbitrary mappings into evidence of settlement.
    """

    scope: PersistenceScope
    event: Mapping


def _contribution_supply_target(
    raw: Mapping, offer: Mapping, offers: list[Mapping], visible: list[Mapping],
) -> str | None:
    budgets = raw.get("budgets")
    equipment = raw.get("equipment")
    quote = offer.get("requires")
    contribution_fuel = _fuel(quote)
    # The signed storage budget is free space. With base capacity and no
    # equipment, a full free-space budget proves the hold has no reserved cargo.
    if (offer.get("action") != "BUILD" or offer.get("available") is not False
            or any(key in offer for key in ("acting_for", "office_id"))
            or contribution_fuel is None or not isinstance(quote, Mapping)
            or not _integer(quote.get("storage"), 1) or quote["storage"] != 1
            or not isinstance(budgets, Mapping) or not _integer(budgets.get("storage"))
            or budgets["storage"] != _BASE_FREE_STORAGE
            or not isinstance(equipment, Mapping) or equipment):
        return None

    eligible: list[str] = []
    for harvest in offers:
        if (harvest.get("action"), harvest.get("verb"), harvest.get("operation")) != ("HARVEST", "COMMIT", "HARVEST"):
            continue
        if harvest.get("available") is not True or any(key in harvest for key in ("acting_for", "office_id", "item_id")):
            continue
        node_id = harvest.get("target_id")
        label = harvest.get("target_label")
        if not _identifier(node_id) or not isinstance(label, str) or not label:
            continue
        here = [node for node in visible if node.get("entity_id") == node_id]
        if (len(here) != 1 or here[0].get("label") != label
                or here[0].get("entity_type") not in ("NODE", "RESOURCE")
                or here[0].get("stock_resource") != "materials" or not _integer(here[0].get("stock_amount"), 1)):
            continue
        harvest_quote = harvest.get("requires")
        harvest_fuel = _fuel(harvest_quote)
        if (harvest_fuel is not None and isinstance(harvest_quote, Mapping) and "storage" not in harvest_quote
                and _payable(budgets, contribution_fuel, harvest_fuel)):
            eligible.append(node_id)
    return eligible[0] if len(eligible) == 1 else None


def propose_chargeworks_completion(
    client, expected_scope: PersistenceScope, public_frame: Mapping, *,
    witness: VerifiedConstructionWitness | None = None, fixture_opt_in: bool = False,
    supply_fixture_opt_in: bool = False,
) -> ActionProposal | None:
    """Propose a current contribution or, in the supply fixture, one personal harvest."""
    if (fixture_opt_in is not True or type(expected_scope) is not PersistenceScope
            or _FIXTURE_WORLD.fullmatch(expected_scope.world_id) is None
            or expected_scope.genesis_id != _FIXTURE_GENESIS
            or type(witness) is not VerifiedConstructionWitness
            or type(witness.scope) is not PersistenceScope or witness.scope != expected_scope):
        return None
    event = witness.event
    if (not isinstance(event, Mapping) or event.get("event_type") != "ENTITY_CREATE"
            or not _identifier(event.get("event_id"))):
        return None
    sequence = event.get("sequence")
    payload = event.get("payload")
    if not _integer(sequence, 1) or not isinstance(payload, Mapping):
        return None
    entity, owner = payload.get("entity_id"), payload.get("owner_id")
    properties = payload.get("properties")
    if (not _identifier(entity) or not _identifier(owner) or payload.get("room_id") != _FIXTURE_ROOM
            or payload.get("location", _FIXTURE_ROOM) != _FIXTURE_ROOM
            or payload.get("entity_type") != "INFRASTRUCTURE" or not isinstance(properties, Mapping)
            or properties.get("infra_type") != "generator" or properties.get("in_progress") is not True
            or properties.get("creator_id") != expected_scope.player_id):
        return None

    try:
        from noema_client import ActionProposal, NoemaError
        from noema_client.policy import ClientPolicy
    except ImportError:
        return None
    policy = getattr(client, "policy", None)
    if not isinstance(policy, ClientPolicy) or not policy.permits("BUILD_CONTRIBUTE"):
        return None
    try:
        _, _, raw = _read_scoped_observation(client, expected_scope)
    except (NoemaError, OSError, TypeError, ValueError):
        return None
    if not _same_public_head(raw, public_frame) or sequence > raw["sequence"]:
        return None
    authority = _quartermaster(raw, public_frame)
    if authority is None or owner != authority[0]:
        return None
    visible = _records(raw["location"].get("entities"))
    offers = _records(raw.get("affordances"))
    if visible is None or offers is None:
        return None
    here = [row for row in visible if row.get("entity_id") == entity]
    if len(here) != 1 or here[0].get("entity_type") != "INFRASTRUCTURE":
        return None
    matching = [row for row in offers if row.get("verb") == "BUILD"
                and row.get("operation") == "BUILD_CONTRIBUTE" and row.get("target_id") == entity]
    if len(matching) != 1:
        return None
    if matching[0].get("available") is True:
        return ActionProposal(action="BUILD_CONTRIBUTE", arguments={"entity_id": entity})
    if supply_fixture_opt_in is not True or not policy.permits("HARVEST"):
        return None
    source = _contribution_supply_target(raw, matching[0], offers, visible)
    if source is None:
        return None
    return ActionProposal(action="HARVEST", arguments={"entity_id": source, "amount": 1})


# RFC-0136 caps generator recharge at ten energy and grants at most four.
_FULL_RECHARGE_MAX_STARTING_ENERGY = 6


def propose_public_generator_recharge(
    client, expected_scope: PersistenceScope, public_frame: Mapping, *, fixture_opt_in: bool = False,
) -> ActionProposal | None:
    """Conserve generator condition by requesting only a full energy grant."""
    if (fixture_opt_in is not True or type(expected_scope) is not PersistenceScope
            or _FIXTURE_WORLD.fullmatch(expected_scope.world_id) is None
            or expected_scope.genesis_id != _FIXTURE_GENESIS):
        return None
    try:
        from noema_client import ActionProposal, NoemaError
        from noema_client.policy import ClientPolicy
    except ImportError:
        return None
    policy = getattr(client, "policy", None)
    if not isinstance(policy, ClientPolicy) or not policy.permits("RECHARGE"):
        return None
    try:
        _, _, raw = _read_scoped_observation(client, expected_scope)
    except (NoemaError, OSError, TypeError, ValueError):
        return None
    if not _same_public_head(raw, public_frame):
        return None
    budgets = raw.get("budgets")
    energy = budgets.get("energy") if isinstance(budgets, Mapping) else None
    if not _integer(energy) or energy > _FULL_RECHARGE_MAX_STARTING_ENERGY:
        return None

    offers = _records(raw.get("affordances"))
    visible = _records(raw["location"].get("entities"))
    room = next(room for room in public_frame["rooms"] if room.get("room_id") == _FIXTURE_ROOM)
    public_entities = _records(room.get("entities"))
    if offers is None or visible is None or public_entities is None:
        return None
    # Generator and portable-cell offers share the operation. Only the former
    # is addressed to local infrastructure and carries no item or input cost.
    eligible = []
    for offer in offers:
        if (offer.get("action"), offer.get("verb"), offer.get("operation")) != ("RECHARGE", "COMMIT", "RECHARGE"):
            continue
        target = offer.get("target_id")
        if not _identifier(target) or any(key in offer for key in ("item_id", "requires", "acting_for", "office_id")):
            continue
        here = [entity for entity in visible if entity.get("entity_id") == target]
        label = offer.get("target_label")
        if (len(here) != 1 or here[0].get("entity_type") != "INFRASTRUCTURE"
                or not isinstance(label, str) or not label or here[0].get("label") != label
                or here[0].get("scar") not in (None, False)
                or here[0].get("in_progress") not in (None, False)):
            continue
        private_names = [entity for entity in visible if entity.get("label") == label
                         and entity.get("entity_type") == "INFRASTRUCTURE"]
        public_names = [entity for entity in public_entities if entity.get("label") == label
                        and entity.get("entity_type") == "INFRASTRUCTURE"]
        if (len(private_names) == len(public_names) == 1
                and public_names[0].get("scar") in (None, False)
                and public_names[0].get("in_progress") in (None, False)
                and public_names[0].get("condition_band") in ("ok", "degraded")):
            eligible.append(offer)
    if len(eligible) != 1 or eligible[0].get("available") is not True:
        return None
    return ActionProposal(action="RECHARGE", arguments={"entity_id": eligible[0]["target_id"]})
