"""Teach a previously paid route once, without promising present power at the destination."""
from copy import deepcopy
import re

from noema_client.errors import NoemaError

from . import balance_policy as owner, peer_policy as peer, restart_policy as restart, yard_policy as yard
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _number, observation_key, run_stdio
from .keeper import balance

STUDENT = "player.Lumen"
HOME = "room.civic-exchange"


def _support(m):
    y, job = m["yard"], m["call"]
    if (m["origin"] != HOME or m["call_history"] or "pending" in y
            or not _matches(job, requester=peer.FOUNDER, visit=1)
            or owner._credits(job) != owner.MAX_DRAWS*owner.GRANT
            or not owner.renew._completed(m, job, None, credit=job["gained"])
            or not _matches(y, scope=m["scope"], role="architect", phase="complete", room=HOME, home=HOME,
                            destination=HOME+".yard", generator=yard.POWER, loaded=0, site=yard.SITE)
            or not yard._history(y, m) or not 1 <= _number(y["draws"]) <= 3):
        return
    rows = y["receipts"]
    trip = rows[-(y["draws"]+2):]
    outbound, *draws, back = trip
    if (not _matches(outbound, op="MOVE", room=y["destination"], cost=dict(energy=2), cycle=y["arrival"])
            or not _matches(back, op="MOVE", room=HOME, cost=dict(energy=2))
            or not y["access_sequence"] < outbound["sequence"] < back["sequence"] <= y["sequence"]
            or not back["sequence"] < m["mutual"]["receipts"][0]["sequence"]
            or not _number(back["cycle"]) <= y["cycle"]
            or sum(_number(r.get("cost", {}).get("energy", 0)) for r in rows) != _number(y["spent"])
            or y["initial"]["energy"]-y["spent"]+y["fuel_energy"]+y["gained"] != y["balance"]["energy"]
            or draws[-1]["cycle"] != y["last_draw"] or sum(_number(r["gained"]) for r in draws) != y["gained"]):
        return
    earliest, health = outbound["cycle"], 100
    for row in draws:
        if (not _matches(row, op="RECHARGE", generator=y["generator"])
                or not earliest <= _number(row["cycle"]) <= back["cycle"]
                or not 1 <= row["gained"] <= owner.GRANT
                or not 23 <= _number(row["condition"]) <= health-owner.WEAR):
            return
        earliest, health = row["cycle"]+owner.COOLDOWN, row["condition"]
    return dict(destination=outbound["room"], generator=draws[0]["generator"],
                outbound_cost=outbound["cost"]["energy"], return_cost=back["cost"]["energy"],
                sequences=[r["sequence"] for r in trip])


def _text(proof):
    return "Power route v1 {destination} {generator} {outbound_cost} {return_cost}".format(**proof)


def _begin(base, o):
    m = base["memory"]
    job = m["call"]
    if (job.get("gained") != owner.GRANT*owner.MAX_DRAWS or job["recharges"][-1]["cycle"] != m["cycle"]
            or not _one(o["players_here"], player_id=STUDENT) or o["trades"]):
        return base
    proof = _support(m)
    move = _one(o["affordances"], action="MOVE", verb="MOVE", target_id="south")
    offer = _one(o["affordances"], action="MESSAGE", verb="MESSAGE", target_id=STUDENT)
    if (not proof or not yard._link(o, "south", proof["destination"])
            or not restart._personal(move) or not _matches(move, available=True, requires=dict(energy=proof["outbound_cost"]))
            or not restart._personal(offer) or not _matches(offer, available=True, requires=restart.FEE)
            or _number(o["budgets"]["compute"]) < restart.FEE["compute"] or _number(o["budgets"]["energy"]) < 12):
        return base
    j = dict(scope=m["scope"], room=HOME, recipient_id=STUDENT, text=_text(proof), support=proof,
             phase="sending", start_sequence=m["sequence"], started=m["cycle"], sequence=m["sequence"],
             cycle=m["cycle"], trade_id=job["trade_id"], receipts=[])
    action = restart._issue(dict(restart=j), o, "MESSAGE", dict(recipient_id=STUDENT, text=j["text"]), restart.FEE)
    m["lesson"] = j
    return dict(action, memory=m, reason="lesson_message")


def _settle(j, r, seq, cycle):
    p = j["pending"]
    args = dict(recipient_id=STUDENT, text=j["text"])
    rid = restart._request_id(j, dict(command="MESSAGE", arguments=args))
    if (not _matches(p, op="MESSAGE", id=rid, args=args, cost=restart.FEE,
                     cycle=j["started"], sequence=j["start_sequence"])
            or r["request_id"] != rid or r["provenance"]["player_id"] != peer.STEWARD):
        raise ValueError
    if _matches(r, ok=False, settled=False, events=[]):
        del j["pending"]
        j.update(phase="deferred", stop="refused")
        return
    after = r["observation"]
    first, last = r["events"]
    message, delivery = first["payload"], last["payload"]
    if (not _matches(r, ok=True, settled=True)
            or not _matches(after, player_id=peer.STEWARD, in_world=True)
            or any(after.get(k, v) != v for k, v in zip(("world_id", "genesis_id"), j["scope"]))
            or after["location"]["room_id"] != j["room"] or after["material_lots"]
            or not _matches(after["budgets"], **dict(p["before"], compute=p["before"]["compute"]-1))
            or not j["started"] <= _number(after["cycle"]) <= cycle
            or not p["sequence"] < _number(first["sequence"])
            or not first["sequence"]+1 == _number(last["sequence"]) == _number(after["sequence"]) <= seq
            or first["event_type"] != "MESSAGE" or last["event_type"] != "MESSAGE_DELIVERED"
            or not re.fullmatch(rf'msg\.{first["sequence"]}\.[0-9a-f]{{8}}', message["message_id"])
            or not _same(message, dict(**args, message_id=message["message_id"], sender_id=peer.STEWARD,
                                       cost_paid=restart.FEE, delayed=False))
            or not _same(delivery, dict(message_id=message["message_id"], recipient_id=STUDENT,
                                        delivered_cycle=after["cycle"]))):
        raise ValueError
    j["receipts"].append(dict(op="MESSAGE", cost=restart.FEE, sequence=last["sequence"], cycle=after["cycle"],
                              request_id=rid, message_id=message["message_id"], **args))
    del j["pending"]
    j["phase"] = "complete"


def _resume(data):
    m = deepcopy(data["memory"])
    j, o = m["lesson"], data["observation"]
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    proof = _support(m)
    if (scope[2] != peer.STEWARD or m["scope"] != scope+["resident"] or data["role"] != "resident"
            or o["in_world"] is not True or room != HOME or data.get("fuel_outcome") is not None
            or not proof or not _matches(j, scope=m["scope"], room=room, recipient_id=STUDENT, support=proof,
                text=_text(proof), start_sequence=m["call"]["sequence"], started=m["call"]["cycle"],
                trade_id=m["call"]["trade_id"], cycle=m["cycle"], sequence=m["sequence"])
            or seq < j["sequence"] or cycle < j["cycle"] or seq == j["sequence"] and cycle != j["cycle"]
            or not _same(balance(o), m["call"]["balance"])):
        raise ValueError
    if j["phase"] == "sending" and "pending" in j and not j["receipts"]:
        if data.get("outcome") is None:
            return _abstain("pending", data["memory"])
        _settle(j, data["outcome"], seq, cycle)
    elif (data.get("outcome") is not None or "pending" in j or j["phase"] not in ("complete", "deferred")
          or len(j["receipts"]) != int(j["phase"] == "complete")):
        raise ValueError
    j.update(sequence=seq, cycle=cycle)
    m.update(sequence=seq, cycle=cycle)
    return _abstain("lesson_"+j["phase"], m)


def decide(data, *, floor=False, watch=False):
    try:
        if "lesson" in (data.get("memory") or {}):
            return _resume(data)
        base = peer.decide(data, floor=floor, watch=watch)
        if base["reason"] == "call_complete" and data["observation"]["player_id"] == peer.STEWARD:
            return _begin(base, data["observation"])
        return base
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
