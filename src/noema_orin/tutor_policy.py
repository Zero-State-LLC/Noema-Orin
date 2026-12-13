"""Prefer a credible lead, then test the site personally. Never infer permission."""
import re

from . import survey_policy as survey
from .annex_policy import _one
from .construction_policy import _id, _number

TEACHER = "player.Atlas"
ROUTE = re.compile(r"Power route v1 ([\w.:-]{1,128}) ([\w.:-]{1,128}) ([12]) ([12])", re.ASCII)


def _claim(j, o):
    sender = _one(o["players_here"], player_id=TEACHER)
    org = _one(o["organizations"], org_id=j["org"], status="ACTIVE")
    if not sender or not org:
        return
    office = _one(org["offices"], display_name="Works", status="OCCUPIED")
    if (not office or office.get("holder_player_id", TEACHER) != TEACHER
            or office["holder_handle"] != _id(sender["handle"])
            or not _one(o["players_here"], handle=sender["handle"])):
        return
    offers = [r for r in o["messages"] if r["sender_id"] == TEACHER and r["text"].startswith("Power route ")]
    if len(offers) != 1:
        return
    row = offers[0]
    fields = ROUTE.fullmatch(row["text"])
    sent = re.fullmatch(r"msg\.([1-9][0-9]{0,15})\.[0-9a-f]{8}", row["message_id"])
    online = j["trigger"][1]
    delivered = _number(row["delivered_cycle"])
    if (not fields or not sent or row.get("recipient_id", o["player_id"]) != o["player_id"]
            or not online["sequence"] < int(sent[1]) < o["sequence"]
            or not online["cycle"] <= delivered <= o["cycle"] <= delivered+12
            or fields[2] == j["generator"]):
        return
    return dict(source="message", destination=_id(fields[1]), generator=_id(fields[2]),
                message_id=row["message_id"], sender_id=TEACHER, delivered_cycle=delivered,
                outbound_cost=int(fields[3]), return_cost=int(fields[4]))


def guide(j, o, select=_claim):
    home = j["home"]
    if j["moves"] == 0:
        try:
            tip = select(j, o)
            if tip:
                edge = j["rooms"][home]["exits"].get(tip["destination"])
                if edge and edge["energy"] == tip.get("outbound_cost", edge["energy"]):
                    j["hint"] = dict(tip, cycle=o["cycle"], sequence=o["sequence"], result="unverified")
                    return tip["destination"], False
        except (KeyError, ValueError, TypeError, AttributeError):
            pass
        return None, False
    tip = j.get("hint")
    if not tip:
        return None, False
    target = tip["destination"]
    first = j["receipts"][0]
    if j["moves"] == 1:
        site = j["sites"].get(target)
        reverse = j["rooms"][j["room"]]["exits"].get(home)
        valid = (first["to"] == target and site and site["generator"] != j["generator"]
                 and site["generator"] == tip.get("generator", site["generator"]) and reverse
                 and reverse["energy"] == tip.get("return_cost", reverse["energy"]))
        tip["result"] = "verified_site" if valid else "contradicted"
    # A verified site narrows the search objective. The route planner still
    # requires real directed payments to publish a return route.
    return None, tip["result"] == "verified_site"


def decide(data, *, floor=False, watch=False):
    if isinstance(data, dict) and isinstance(data.get("observation"), dict) and data["observation"].get("player_id") == TEACHER:
        from . import tutor_owner
        return tutor_owner.decide(data, floor=floor, watch=watch)
    return survey.decide(data, floor=floor, watch=watch, guide=guide)
