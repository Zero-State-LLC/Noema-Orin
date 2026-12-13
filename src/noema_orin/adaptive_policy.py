"""Compare witnessed stock recovery before repeating a paid plant service."""
from copy import deepcopy
from math import isfinite

from noema_client.errors import NoemaError

from . import handover_policy as handover, replenish_policy as service, reserve_care_policy as reserve
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio

TRIPS, COOLDOWN, MIN_ENERGY = 2, 12, 32
MAX_EPISODES, MAX_SAMPLES = 8, 32
ACTIVE = ("trial", "repeat")


def _begin(base, o, static):
    m = base["memory"]
    old = m["reserve_care"]
    j = dict(scope=m["scope"], home=m["origin"], annex=m["annex"], room=m["origin"], node=old["node"],
             cycle=m["cycle"], sequence=m["sequence"], phase="watch", static=static,
             tool=old["tool"], condition=old["condition"], initial=old["balance"]["energy"],
             balance=old["balance"], loaded=0, spent=0, harvests=0, fuel_energy=0, fuel_units=0,
             last_fuel_id=old["last_fuel_id"], receipts=[], signals=[], episodes=[], burns=[],
             decision="watch", reason="await_plateau")
    m["adaptive"] = j
    _history(m, j)
    return _observe(m, j, o)


def _deficit(e, cache, source):
    if any(type(v) not in (int, float) or not isfinite(v) or not 0 <= v < 2**53
           for v in (cache, source, e["cache"], e["source"])):
        raise ValueError
    return round(max(0, e["cache"]-cache) + max(0, e["source"]-source), 4)


def _score(e):
    return round(sum(r["deficit"] for r in e["samples"]), 4)


def _improved(baseline, trial):
    return trial["elapsed"] < baseline["elapsed"] and trial["shortfall"] <= baseline["shortfall"]


def _check_episodes(j):
    episodes = j["episodes"]
    if len(episodes) > MAX_EPISODES:
        raise ValueError
    last = -1
    for i, e in enumerate(episodes):
        rows = e["samples"]
        if (e["mode"] not in ("baseline", "observe", *ACTIVE) or (e["mode"] == "baseline") != (i == 0)
                or not last < _number(e["cycle"]) <= j["cycle"] or len(rows) > MAX_SAMPLES
                or not 3 < e["cache"]-e["stock"] <= 4 or e["cache"] < reserve.MIN_CACHE
                or e["source"] < reserve.MIN_SOURCE or e["shortfall"] != _score(e)):
            raise ValueError
        seq = _number(e["sequence"])-1
        for offset, r in enumerate(rows):
            if (_number(r["cycle"]) != e["cycle"] + offset or r["cycle"] > j["cycle"]
                    or not seq < _number(r["sequence"]) <= j["sequence"]
                    or r["deficit"] != _deficit(e, r["cache"], r["source"])):
                raise ValueError
            seq = r["sequence"]
        if "recovered" in e:
            last = rows[-1]["cycle"]
            if (rows[-1]["deficit"] != 0 or any(r["deficit"] <= 0 for r in rows[:-1])
                    or not _matches(e, recovered=last, elapsed=last-e["cycle"])):
                raise ValueError
        elif i != len(episodes)-1:
            raise ValueError
    trips = [e for e in episodes if e["mode"] in ACTIVE]
    if len(trips) != len(j["signals"]) or len(trips) > TRIPS:
        raise ValueError
    for i, (e, signal) in enumerate(zip(trips, j["signals"])):
        if (not _matches(signal, sequence=e["sequence"], cycle=e["cycle"], stock=e["stock"])
                or not _matches(e, mode=ACTIVE[i], cache=episodes[0]["cache"], source=episodes[0]["source"])
                or e.get("recovered") != signal.get("recovered")
                or (i and (e["cycle"]-trips[0]["cycle"] < COOLDOWN
                           or not j["static"] and not _improved(episodes[0], trips[0])))):
            raise ValueError


def _history(m, j):
    old = m["reserve_care"]
    reserve._history(dict(m, cycle=old["cycle"], sequence=old["sequence"]), old)
    if ("pending" in old or not _matches(old, phase="complete", room=m["origin"], loaded=0)
            or old["balance"]["energy"] < reserve.continuity.TARGET
            or not _matches(j, scope=m["scope"], home=m["origin"], annex=m["annex"], node=m["active"]["node"],
                            cycle=m["cycle"], sequence=m["sequence"], initial=old["balance"]["energy"], tool=old["tool"])
            or j["phase"] not in ("watch", "travel", "restore", "service", "return", "recover", "deferred", "stranded")
            or not old["sequence"] <= j["sequence"] or not old["cycle"] <= j["cycle"]
            or len(j["receipts"]) > 6*TRIPS or len(j["burns"]) > 3*TRIPS):
        raise ValueError
    _check_episodes(j)
    rows = j["receipts"]
    pulls = sum(r["op"] == "HARVEST" for r in rows)
    consumed = sum(_number(r["cost"].get("storage", 0)) for r in rows)
    if (_number(j["harvests"]) != pulls or pulls > len(j["signals"])
            or _number(j["condition"]) != old["condition"]-3*pulls
            or _number(j["spent"]) != sum(_number(r["cost"]["energy"]) for r in rows)
            or _number(j["fuel_units"]) != len(j["burns"]) or j["fuel_energy"] != 2*len(j["burns"])
            or _number(j["loaded"]) != 3*pulls - consumed - len(j["burns"])
            or not _matches(j["balance"], room=j["room"], cargo=j["loaded"],
                            free=old["balance"]["free"]-j["loaded"], energy=j["initial"]-j["spent"]+j["fuel_energy"])):
        raise ValueError
    seen = set()
    for group in (rows, j["burns"]):
        seq = old["sequence"]
        for row in group:
            rid = _id(row["request_id"])
            if (rid in seen or not seq < _number(row["sequence"]) <= j["sequence"]
                    or not old["cycle"] <= _number(row["cycle"]) <= j["cycle"]
                    or group is j["burns"] and not _matches(row, gained=2)):
                raise ValueError
            seen.add(rid)
            seq = row["sequence"]
    for e in j["signals"]:
        paid = [r for r in rows if r["cycle"] == e["cycle"]]
        ops = [r["op"] for r in paid]
        if (ops not in ([], ["HARVEST"], ["HARVEST","MOVE"], ["HARVEST","MOVE","MOVE"])
                and not any(ops == ["HARVEST","MOVE","RESTORE"]+["REPAIR"]*n+tail
                            for n in range(3) for tail in ([], ["MOVE"]))):
            raise ValueError
        if paid and (not _matches(paid[0], source=service.SOURCE, received=3, cost=reserve.PRICE)
                     or paid[0]["sequence"] <= e["sequence"]):
            raise ValueError
        if "recovered" in e and ("RESTORE" not in ops or ops[-1] != "MOVE"):
            raise ValueError


def _stop(m, reason):
    m["adaptive"].update(phase="deferred", reason=reason, decision="observe")
    return _abstain("adaptive_deferred", m)


def _plan(m, j, o, *, dispatch=False):
    result = service._plan(dict(replenish=j), o, lambda *_: (False, dispatch), limit=TRIPS)
    return dict(result, memory=m, reason=result["reason"].replace("replenish_", "adaptive_"))


def _measure(m, j, e, cache, source):
    rows, now = e["samples"], j["cycle"]
    if rows and rows[-1]["cycle"] == now:
        rows.pop()
    if now != e["cycle"]+len(rows) or len(rows) >= MAX_SAMPLES or cache is None or source is None:
        return _stop(m, "incomplete_observations")
    deficit = _deficit(e, cache, source)
    rows.append(dict(cycle=now, sequence=j["sequence"], cache=cache, source=source, deficit=deficit))
    e["shortfall"] = _score(e)
    if cache >= e["cache"] and source >= e["source"]:
        e.update(recovered=now, elapsed=now-e["cycle"])
        if e["mode"] in ACTIVE:
            j["signals"][-1]["recovered"] = now
        j["phase"] = "watch"
    return _abstain("adaptive_"+j["phase"], m)


def _choice(j, o, plateau):
    if not j["episodes"]:
        return "baseline", "unassisted"
    baseline = j["episodes"][0]
    if not _matches(plateau, cache=baseline["cache"], source=baseline["source"]):
        return "observe", "changed_plateau"
    if len(j["signals"]) >= TRIPS:
        return "observe", "trip_limit"
    if (j["balance"]["energy"] < MIN_ENERGY or j["balance"]["free"] < 3 or j["loaded"]
            or j["condition"] <= 3 or _number(o["budgets"]["compute"]) < 8):
        return "observe", "reserve"
    if j["signals"]:
        if j["cycle"]-j["signals"][-1]["cycle"] < COOLDOWN:
            return "observe", "cooldown"
        trial = _one(j["episodes"], mode="trial")
        if not j["static"] and not _improved(baseline, trial):
            return "observe", "no_joint_improvement"
        return "repeat", "static" if j["static"] else "joint_improvement"
    return "trial", "comparable_loss"


def _observe(m, j, o):
    if j["room"] != j["home"]:
        return _stop(m, "away")
    cache, source = (service._stock(o, x) for x in (service.CACHE, service.SOURCE))
    plateau = j.get("plateau")
    _, loss = handover._stock_signal(j, cache, source)
    episodes = j["episodes"]
    if episodes and "recovered" not in episodes[-1]:
        return _measure(m, j, episodes[-1], cache, source)
    if (not loss or plateau["cache"] < reserve.MIN_CACHE or source < reserve.MIN_SOURCE
            or len(episodes) >= MAX_EPISODES):
        return _abstain("adaptive_watch", m)
    mode, reason = _choice(j, o, plateau)
    e = dict(mode=mode, reason=reason, cycle=j["cycle"], sequence=j["sequence"], cache=plateau["cache"],
             source=source, stock=cache, samples=[], shortfall=0)
    if mode in ACTIVE:
        action = _plan(m, j, o, dispatch=True)
        if not action["proposal"]:
            mode, reason = "observe", "withheld"
            e.update(mode=mode, reason=reason)
    episodes.append(e)
    j.update(decision=mode, reason=reason)
    if mode in ACTIVE:
        return action
    return _measure(m, j, e, cache, source)


def _resume(data, static):
    m, o = deepcopy(data["memory"]), data["observation"]
    j = m["adaptive"]
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    if (scope[2] != reserve.peer.FOUNDER or data["role"] != "resident" or m["scope"] != scope+["resident"]
            or o["in_world"] is not True or o["trades"] or not reserve.continuity._proof(m, o)
            or j["static"] is not static or seq < j["sequence"] or cycle < j["cycle"]
            or seq == j["sequence"] and cycle != j["cycle"]):
        return _abstain("scope_conflict", data["memory"])
    _history(m, j)
    p = j.get("pending")
    if p and (not _matches(p, sequence=j["sequence"], cycle=j["cycle"])
              or p["cycle"] != j["signals"][-1]["cycle"] or data.get("fuel_outcome") is not None):
        raise ValueError
    held = service._reconcile_turn(m, j, data, seq, room, cycle)
    if held:
        return held
    if p and data["outcome"]["ok"]:
        r = j["receipts"][-1]
        r["request_id"] = p["id"]
        if r["cycle"] != p["cycle"]:
            raise ValueError
        if p["op"] == "HARVEST":
            outcome = data["outcome"]
            after = service._stock(outcome["observation"], service.SOURCE)
            if (p["args"] != dict(entity_id=service.SOURCE, amount=1) or after != j["episodes"][-1]["source"]-3
                    or not _matches(outcome["events"][-1]["payload"], entity_id=service.SOURCE, to=after)):
                raise ValueError
            r.update(source=service.SOURCE)
    fuel = data.get("fuel_outcome")
    if fuel:
        if any(fuel["observation"].get(k, v) != v for k, v in zip(("world_id","genesis_id"), scope)):
            raise ValueError
        j["burns"].append(dict(request_id=fuel["request_id"], cycle=fuel["observation"]["cycle"],
                               sequence=fuel["events"][-1]["sequence"], gained=2))
    _history(m, j)
    if j["phase"] in ("deferred", "stranded"):
        return _abstain("adaptive_"+j["phase"], m)
    if j["phase"] == "recover" and not any(r["op"] == "RESTORE" and r["cycle"] == j["signals"][-1]["cycle"]
                                             for r in j["receipts"]):
        return _stop(m, "no_restore")
    if j["phase"] in ("watch", "recover"):
        return _observe(m, j, o)
    if cycle != j["signals"][-1]["cycle"]:
        return _stop(m, "trip_interrupted")
    return _plan(m, j, o)


def decide(data, *, floor=False, watch=False, static=False):
    try:
        if type(static) is not bool:
            raise ValueError
        if "adaptive" in (data.get("memory") or {}):
            return _resume(data, static)
        base = reserve.decide(data, floor=floor, watch=watch)
        if base["reason"] == "reserve_care_complete" and base["memory"]["reserve_care"].get("mode") != reserve.MISSED:
            return _begin(base, data["observation"], static)
        return base
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
