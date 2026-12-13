"""Comparison using only a unique visible power-related name."""
from functools import partial
import re

from . import tutor_policy as tutor


def _name(j, o):
    matches = [e["to_room_id"] for e in o["location"]["exits"]
               if e["to_room_id"] in j["rooms"][j["home"]]["exits"]
               and re.search(r"\b(?:solar|power|charging|generator|energy)\b", e.get("to_room_name", ""), re.I)]
    if len(matches) == 1:
        return dict(source="label", destination=matches[0])


def decide(data, *, floor=False, watch=False):
    return tutor.survey.decide(data, floor=floor, watch=watch, guide=partial(tutor.guide, select=_name))
