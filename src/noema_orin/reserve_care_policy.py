"""Personal reserve recovery after the peer generator lapses. No additional plant trips."""
from copy import deepcopy

from noema_client.errors import NoemaError

from . import care_policy as care, continuity_policy as continuity, cue_policy as cue
from . import handover_policy as handover, peer_policy as peer, replenish_policy as service
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance

LIMIT = 5
MISSED = "missed_service"
MISSED_LIMIT, MISSED_TARGET, MISSED_WINDOW = 2, 40, 32
FLOOR = 20
MIN_CACHE, MIN_SOURCE = 30, 6
PRICE = dict(energy=1, compute=1)


def _outage(o, generator):
    machine = peer.restart._generator(o)
    return machine and machine["entity_id"] == generator and peer.restart._abandoned(o)


def _missed(g):
    return (_matches(g, phase="deferred", stop="expired", draws=0, gained=0)
            and len(g["receipts"]) == 1 and "pending" not in g
            and g["cycle"] == g["started"] + peer.WINDOW + 1
            and g["sequence"] > g["receipts"][0]["sequence"]
            and g["balance"]["energy"] == 30)


def _begin(base, o):
    m = base["memory"]
    g, old = m["peer"], m["continuity"]
    b = balance(o)
    if (not FLOOR <= b["energy"] < continuity.RESUME or b["cargo"] or b["free"] < 3
            or not _outage(o, g["generator"]) or o["trades"] or not continuity._proof(m, o)):
        return base
    m["reserve_care"] = dict(
        scope=m["scope"], started=m["cycle"], start_sequence=m["sequence"], cycle=m["cycle"],
        sequence=m["sequence"], home=m["origin"], room=m["origin"], annex=m["annex"], node=old["node"], generator=g["generator"],
        phase="watch", initial=b["energy"], balance=b, condition=old["condition"], tool=old["tool"],
        loaded=0, spent=0, harvests=0, fuel_units=0, fuel_energy=0, last_fuel_id=old["last_fuel_id"],
        receipts=[], burns=[], signals=[],
    )
    if _missed(g):
        m["reserve_care"]["mode"] = MISSED
    return _continue(dict(memory=m, observation=o, role="resident", world_id=m["scope"][0], genesis_id=m["scope"][1]))


def _history(m, j):
    g, old = m["peer"], m["continuity"]
    # Peer evidence stays frozen at handoff while the top-level observation cursor advances.
    peer._history(dict(m, cycle=g["cycle"], sequence=g["sequence"]), g)
    if "mode" in j:
        if (j["mode"] != MISSED or not _missed(g) or "care" in j or j["room"] != m["origin"]
                or j["harvests"] > MISSED_LIMIT or j["balance"]["energy"] > MISSED_TARGET
                or j["phase"] == "complete" and (j["balance"]["energy"] != MISSED_TARGET or j["loaded"])
                or any(r["cycle"] >= j["started"] + MISSED_WINDOW for r in j["receipts"])):
            raise ValueError
    elif g["phase"] != "complete" or g["draws"] != peer.owner.MAX_DRAWS:
        raise ValueError
    if (any("pending" in m[k] for k in ("continuity", "peer", "mutual", "replenish"))
            or not _matches(j, scope=m["scope"], home=m["origin"], annex=m["annex"], node=old["node"], tool=old["tool"],
                            initial=g["balance"]["energy"], generator=g["generator"], started=g["cycle"],
                            start_sequence=g["sequence"], cycle=m["cycle"], sequence=m["sequence"], signals=[])
            or not FLOOR <= _number(j["initial"]) < continuity.RESUME
            or j["phase"] not in ("watch", "burn", "complete", "deferred", "stranded")
            or len(j["receipts"]) > LIMIT+3 or len(j["burns"]) > 3*LIMIT):
        raise ValueError
    restored = care._history(j) if "care" in j else 0
    draws = [r for r in j["receipts"] if r["op"] == "HARVEST"]
    if (_number(j["harvests"]) != len(draws) or len(draws) > LIMIT
            or len(j["receipts"]) != len(draws)+len(j.get("care", {}).get("receipts", []))
            or _number(j["spent"]) != sum(_number(r["cost"]["energy"]) for r in j["receipts"])
            or _number(j["fuel_units"]) != len(j["burns"]) or _number(j["fuel_energy"]) != 2*len(j["burns"])
            or _number(j["condition"]) != old["condition"] - 3*len(draws) + restored
            or _number(j["loaded"]) != 3*len(draws)-len(j["burns"])-int(bool(restored))
            or not _matches(j["balance"], room=j["room"], energy=j["initial"]-j["spent"]+j["fuel_energy"],
                            cargo=j["loaded"], free=g["balance"]["free"]-j["loaded"])):
        raise ValueError
    for r in draws:
        if (not _matches(r, purpose="fuel_top_up", cost=PRICE, received=3, source=service.CACHE)
                or _number(r["stock_before"]) < MIN_CACHE or r["stock_after"] != r["stock_before"]-3
                or _number(r["source_stock"]) < MIN_SOURCE):
            raise ValueError
    ids = set()
    for rows in (j["receipts"], j["burns"]):
        seq, cycle = j["start_sequence"], j["started"]
        for r in rows:
            rid = _id(r["request_id"])
            if (rid in ids or not seq < _number(r["sequence"]) <= j["sequence"]
                    or not cycle <= _number(r["cycle"]) <= j["cycle"]
                    or rows is j["burns"] and not _matches(r, gained=2, purpose="reserve")):
                raise ValueError
            ids.add(rid)
            seq, cycle = r["sequence"], r["cycle"]


def _settle(m, j, data, seq, room, cycle):
    p = j.get("pending", {})
    if j.get("mode") == MISSED and p:
        if (p.get("purpose") != "fuel_top_up" or j["harvests"] >= MISSED_LIMIT
                or j["cycle"] >= j["started"] + MISSED_WINDOW or j["balance"]["energy"] > MISSED_TARGET-5):
            raise ValueError
    data, _ = care._reconcile(j, data, seq, cycle)
    pull = p.get("purpose") == "fuel_top_up"
    if p and not pull and p.get("purpose") != care.PURPOSE:
        raise ValueError
    if pull and (j["phase"] != "watch" or j["loaded"] or j["harvests"] >= LIMIT
                 or not FLOOR <= j["balance"]["energy"] < continuity.TARGET
                 or not _matches(p, op="HARVEST", args=dict(entity_id=service.CACHE, amount=1), cost=PRICE,
                                 material=service.foundry.SALVAGE, units=3, cycle=j["cycle"], sequence=j["sequence"])
                 or not _matches(p["before"], energy=j["balance"]["energy"], storage=j["balance"]["free"])
                 or _number(p["stock_before"]) < MIN_CACHE or _number(p["source_stock"]) < MIN_SOURCE):
        raise ValueError
    held = service._reconcile_turn(m, j, data, seq, room, cycle)
    if held:
        return held
    if pull and data["outcome"]["ok"]:
        outcome = data["outcome"]
        after = service._stock(outcome["observation"], service.CACHE)
        if (after != p["stock_before"]-3 or not _matches(outcome["events"][-1]["payload"],
                entity_id=service.CACHE, operation="HARVEST", field="stock_amount", to=after)):
            raise ValueError
        j["receipts"][-1].update(source=service.CACHE, stock_before=p["stock_before"], stock_after=after,
                                 source_stock=p["source_stock"], request_id=p["id"])
        j["phase"] = "burn"
    fuel = data.get("fuel_outcome")
    if fuel:
        after = fuel["observation"]
        if any(after.get(k, v) != v for k, v in zip(("world_id", "genesis_id"), m["scope"])):
            raise ValueError
        j["burns"].append(dict(request_id=fuel["request_id"], sequence=fuel["events"][-1]["sequence"],
                               cycle=after["cycle"], purpose="reserve", gained=2))
    _history(m, j)
    if j["phase"] == "burn":
        if j["loaded"]:
            if j.get("mode") == MISSED:
                return _abstain("reserve_care_burn", m)
            fresh = pull and j["receipts"][-1]["cycle"] == cycle
            return care._plan(m, j, data["observation"], paid_pull=fresh) or _abstain("reserve_care_burn", m)
        j["phase"] = "watch"


def _plan(m, j, o):
    missed = j.get("mode") == MISSED
    energy = j["balance"]["energy"]
    if j["phase"] == "watch":
        if j["room"] != j["home"] or j["loaded"]:
            raise ValueError
        if missed and energy == MISSED_TARGET:
            j["phase"] = "complete"
        elif missed and (j["harvests"] >= MISSED_LIMIT or energy > MISSED_TARGET-5
                         or j["cycle"] >= j["started"] + MISSED_WINDOW):
            j.update(phase="deferred", stop="reserve_limit")
        elif energy >= continuity.TARGET:
            j["phase"] = "complete"
        elif j["harvests"] >= LIMIT or energy < FLOOR or j["condition"] <= 3:
            j.update(phase="deferred", stop="reserve_limit")
        elif not _outage(o, j["generator"]):
            j.update(phase="deferred", stop="outage_ended")
    if j["phase"] != "watch":
        return _abstain("reserve_care_"+j["phase"], m)
    cache, source = (service._stock(o, key) for key in (service.CACHE, service.SOURCE))
    # A local plateau can settle below an old maximum. A decline itself never pays for a pull.
    j.pop("peak", None)
    handover._stock_signal(j, cache, source)
    if (cache is not None and source is not None and cache >= MIN_CACHE and source >= MIN_SOURCE
            and j.get("plateau", {}).get("stable") and _number(o["budgets"]["compute"]) >= 1):
        quote = _one(o["affordances"], action="HARVEST", verb="COMMIT", operation="HARVEST", target_id=service.CACHE)
        if (peer.restart._personal(quote) and _matches(quote, available=True, requires=PRICE)
                and (missed or "care" in j or j["condition"]-3 > care.WEAR or
                     (_number(o["budgets"]["compute"]) >= 2 and service._route(j, o, "up", j["annex"])))):
            action = continuity._reserve(dict(replenish=j), o)
            if action:
                j["pending"]["source_stock"] = source
                return dict(action, memory=m, reason="reserve_care_harvest")
    return _abstain("reserve_care_watch", m)


def _continue(data):
    m = deepcopy(data["memory"])
    j, o = m["reserve_care"], data["observation"]
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    if (scope[2] != peer.FOUNDER or data["role"] != "resident" or m["scope"] != scope+["resident"]
            or o["in_world"] is not True or o["trades"] or not continuity._proof(m, o)
            or not j["sequence"] <= seq or not j["cycle"] <= cycle
            or seq == j["sequence"] and cycle != j["cycle"]):
        return _abstain("scope_conflict", data["memory"])
    _history(m, j)
    return _settle(m, j, data, seq, room, cycle) or _plan(m, j, o)


def decide(data, *, floor=False, watch=False):
    try:
        if "reserve_care" in (data.get("memory") or {}):
            return _continue(data)
        base = cue.decide(data, floor=floor, watch=watch)
        if (data["observation"]["player_id"] == peer.FOUNDER
                and (base["reason"] == "peer_complete"
                     or base["reason"] == "peer_deferred" and _missed(base["memory"]["peer"]))):
            return _begin(base, data["observation"])
        return base
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
