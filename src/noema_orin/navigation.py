"""Resolve semantic exits in one personal observation. An exit never authorizes a move."""
from typing import Literal, NamedTuple, get_args

from .construction_policy import _id

Kind = Literal["workshop", "solar_yard", "transit", "foundry", "entry", "other"]
_KINDS = frozenset(get_args(Kind))
_DIRECTIONS = frozenset("north northeast east southeast south southwest west northwest up down".split())


class Exit(NamedTuple):
    direction: str
    target: str


def tagged(location: dict) -> bool:
    """Only an entirely untagged exit list may enter legacy name resolution."""
    exits = location.get("exits")
    return not isinstance(exits, list) or any(
        not isinstance(edge, dict) or "destination_kind" in edge for edge in exits
    )


def resolve(location: dict, kind: Kind, *, direction: str | None = None,
            destination: str | None = None) -> Exit | None:
    """Check the whole local set before returning a unique, reciprocal, identity-bound edge."""
    edges = location.get("exits")
    if kind == "other" or not isinstance(edges, list) or len(edges) > len(_DIRECTIONS):
        return None
    try:
        seen_ids = {_id(location.get("room_id"))}
        seen_directions: set[str] = set()
        by_kind: dict[str, Exit] = {}
        for edge in edges:
            if not isinstance(edge, dict) or edge.get("two_way") is not True:
                return None
            role = _id(edge.get("destination_kind"))
            heading = _id(edge.get("direction"))
            target = _id(edge.get("to_room_id"))
            if (role not in _KINDS or role in by_kind or heading not in _DIRECTIONS
                    or heading in seen_directions or target in seen_ids):
                return None
            seen_ids.add(target)
            seen_directions.add(heading)
            # Several ordinary neighbors are legitimate. None is a navigable specialty.
            if role != "other":
                by_kind[role] = Exit(heading, target)
    except ValueError:
        return None
    selected = by_kind.get(kind)
    if (not selected or direction is not None and direction != selected.direction
            or destination is not None and destination != selected.target):
        return None
    return selected
