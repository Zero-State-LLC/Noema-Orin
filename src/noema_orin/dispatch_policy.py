"""One personal request after a paid survey returns without a usable charging site."""
from copy import deepcopy

from noema_client.errors import NoemaError

from . import paths_policy as paths, peer_policy as peer, restart_policy as restart, survey_policy as survey
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance

REQUESTER = "player.Lumen"
ASK = "Survey power request for "


def _evidence(m):
    j = m["survey"]
    survey._history(m, j)
    home = m["origin"]
    if (not _matches(j, phase="complete", room=home) or "pending" in j or j.get("stop")
            or not 12 <= _number(j["balance"]["energy"]) <= 40 or j["balance"]["cargo"]
            or not j["receipts"] or len(j["sites"]) < 2 or home not in j["sites"]):
        return False
    ids = set()
    last = j["receipts"][-1]
    for room, site in j["sites"].items():
        target = _id(site["generator"])
        observed = j["rooms"][room]
        if (target in ids or not _matches(site, usable=False, cycle=observed["cycle"], sequence=observed["sequence"])
                or _number(site["condition"]) > 100 or site["cycle"] > last["cycle"]
                or not _one(j["receipts"], to=room, sequence=site["sequence"], cycle=site["cycle"])):
            return False
        ids.add(target)
        if room == home:
            if not _matches(site, generator=j["generator"], unclaimed=True, sequence=last["sequence"]):
                return False
            continue
        cost, route = paths._route(j, room, home, paid=True)
        outbound_cost, outbound = paths._route(j, home, room, paid=True)
        if (not route or not outbound or not _matches(
                site, cost=cost, route=route, outbound_cost=outbound_cost, outbound=outbound)):
            return False
    return True


def _local(m, o):
    j = m["survey"]
    org = _one(o["organizations"], org_id=j["org"], name="Maintenance Mutual", status="ACTIVE")
    atlas = _one(o["players_here"], player_id=peer.STEWARD)
    office = org and _one(org["offices"], display_name="Works", status="OCCUPIED")
    return (atlas and office and _matches(office, holder_handle=_id(atlas["handle"]))
            and not o["trades"] and o["location"]["room_id"] == j["home"])


def _request_context(g):
    # The restart client's request hash takes its namespace under trade_id.
    # Use the actual organization ID for hashing only, never record a fictional trade.
    return dict(g, trade_id=g["org"])


def _issue(m, o, op, args, cost, condition):
    g = m["dispatch"]
    context = _request_context(g)
    action = restart._issue(dict(restart=context), o, op, args, cost, condition=condition)
    g["pending"] = context["pending"]
    return dict(action, memory=m, reason="dispatch_"+op.lower())


def _begin(base, o):
    m = base["memory"]
    j = m["survey"]
    if not _evidence(m) or not _local(m, o) or not restart._abandoned(o):
        return base
    home = j["sites"][m["origin"]]
    generator = restart._generator(o)
    offer = _one(o["affordances"], action="MESSAGE", verb="MESSAGE", target_id=peer.STEWARD)
    if (not generator or m["cycle"] != home["cycle"]
            or not _matches(generator, entity_id=j["generator"], condition=home["condition"])
            or not restart._personal(offer) or not _matches(offer, available=True, requires=restart.FEE)
            or _number(o["budgets"]["compute"]) < restart.FEE["compute"]):
        return base
    m["dispatch"] = dict(scope=m["scope"], room=j["home"], peer=peer.STEWARD, side="buyer", org=j["org"],
                         initial_condition=home["condition"], generator=j["generator"], started=m["cycle"],
                         start_sequence=m["sequence"], cycle=m["cycle"], sequence=m["sequence"], phase="requesting",
                         initial=balance(o), balance=balance(o), loaded=0, spent=0, gained=0, draws=0, receipts=[])
    return _issue(m, o, "MESSAGE", dict(recipient_id=peer.STEWARD, text=ASK+j["generator"]),
                  restart.FEE, home["condition"])


def _history(m, g):
    j = m["survey"]
    home = j["sites"][m["origin"]]
    if (not _evidence(m) or not _matches(g, scope=m["scope"], room=j["home"], org=j["org"], peer=peer.STEWARD,
            side="buyer", generator=j["generator"], started=home["cycle"], initial_condition=home["condition"],
            initial=j["balance"], loaded=0, spent=0, cycle=m["cycle"], sequence=m["sequence"])
            or not home["sequence"] <= _number(g["start_sequence"]) <= g["sequence"]
            or not 25 <= _number(g["initial_condition"]) <= 100):
        raise ValueError
    peer._journal(g, g["start_sequence"], prefix=ASK)


def _resume(data):
    m, o = deepcopy(data["memory"]), data["observation"]
    g = m["dispatch"]
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    if (data["role"] != "resident" or scope[2] != REQUESTER or m["scope"] != scope+["resident"]
            or room != m["origin"] or o["in_world"] is not True or data.get("fuel_outcome") is not None
            or seq < _number(g["sequence"]) or cycle < _number(g["cycle"])
            or seq == g["sequence"] and cycle != g["cycle"]):
        return _abstain("scope_conflict", data["memory"])
    _history(m, g)
    if "pending" in g:
        if data.get("outcome") is None:
            return _abstain("pending", data["memory"])
        context = _request_context(g)
        peer._settle(context, data["outcome"], seq, cycle, prefix=ASK)
        del context["trade_id"]
        m["dispatch"] = g = context
    elif data.get("outcome") is not None or g["phase"] == "requesting":
        raise ValueError
    g.update(sequence=seq, cycle=cycle)
    m.update(sequence=seq, cycle=cycle)
    _history(m, g)
    if not _same(balance(o), g["balance"]):
        raise ValueError
    if g["phase"] == "waiting" and cycle > g["started"]+peer.WINDOW:
        g.update(phase="deferred", stop="expired")
    if g["phase"] == "waiting":
        site = survey._site(o)
        if (site and _matches(site, generator=g["generator"], usable=True)
                and peer._eligible(g, cycle, site["condition"]) and _local(m, o)):
            return _issue(m, o, "RECHARGE", dict(entity_id=g["generator"]), {}, site["condition"])
    return _abstain("dispatch_"+g["phase"], m)


def decide(data, *, floor=False, watch=False):
    try:
        o = data["observation"]
        if o["player_id"] == peer.STEWARD:
            from . import dispatch_owner
            return dispatch_owner.decide(data, floor=floor, watch=watch)
        if "dispatch" in (data.get("memory") or {}):
            return _resume(data)
        base = survey.decide(data, floor=floor, watch=watch)
        if o["player_id"] == REQUESTER and base["reason"] == "survey_complete":
            return _begin(base, o)
        return base
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
