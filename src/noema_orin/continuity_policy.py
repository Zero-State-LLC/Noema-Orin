"""Personal plant stewardship after a paid mutual delivery, restricted to isolated trials."""
from copy import deepcopy

from noema_client.errors import NoemaError

from . import cooperative_policy as coop, handover_policy as handover
from . import mutual_policy as mutual, replenish_policy as service
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio

TRIPS = 6
PULLS = 16
RESUME = 49
TARGET = 54
QUIET = 12
FORMATION = ["ORG_CREATE", "MESSAGE", "ORG_MEMBER_ADD", "ORG_OFFICE_CREATE", "ORG_OFFICE_ASSIGN"]


def _proof(m, o):
    role, peers = mutual._history(m)
    a, y = m["mutual"], m["replenish"]
    rows = a["receipts"]
    recovered = y["signals"][-1]["recovered"]
    if (role != "founder" or "pending" in a or "pending" in y
            or not _matches(m["active"], scope=m["scope"][:3]+["steward"], origin=m["origin"], annex=m["annex"])
            or not mutual._paid_recoveries(m, a, recovered)
            or not _matches(a, phase="complete", scope=m["scope"][:3]+[role], origin=m["origin"],
                            trade_id=m["exchange"]["trade_id"], loaded=0, fuel_units=3, fuel_energy=6,
                            initial=y["balance"], balance=dict(y["balance"], energy=y["balance"]["energy"]+6))
            or not recovered <= _number(a["started"]) <= recovered + mutual.FORMATION_WINDOW
            or not _id(a["consent"]) or not _id(a["last_fuel_id"]) or not _id(a["org"]) or not _id(a["office"])
            or [r["op"] for r in rows] != FORMATION + ["WAIT_FUEL"]*3
            or not y["receipts"][-1]["sequence"] < rows[0]["sequence"]
            or not rows[4]["sequence"] < _number(a["observed_delivery"]) < rows[5]["sequence"]
            or rows[0]["cycle"] != a["started"] or rows[-1]["sequence"] > a["sequence"]
            or rows[-1]["cycle"] > a["cycle"]
            or any(_number(x["sequence"]) >= _number(z["sequence"]) or _number(x["cycle"]) > _number(z["cycle"])
                   for x, z in zip(rows, rows[1:]))
            or any(not _same(r["cost"], coop.PRICE[r["op"]]) for r in rows[:5])
            or any(not _matches(r, units=1, gained=2) for r in rows[5:])):
        return False
    org = coop._organization(o, a, **mutual.TERMS)
    office = coop._works(org, a, "OCCUPIED") if org else None
    return (office and office.get("holder_player_id") == peers["steward"]
            and org["created_cycle"] == a["started"] and coop._member(org, peers, role))


def _begin(data, floor, watch):
    result = mutual.decide(data)
    if result["reason"] != "mutual_complete":
        return result
    m = result["memory"]
    a, y = m["mutual"], m["replenish"]
    m["continuity"] = dict(
        scope=m["scope"], sequence=m["sequence"], cycle=m["cycle"], phase="watch",
        home=m["origin"], annex=m["annex"], room=m["origin"], node=_id(m["active"]["node"]),
        initial=a["balance"]["energy"], balance=a["balance"], loaded=0, spent=0, fuel_energy=0,
        tool=y["tool"], condition=y["condition"], harvests=0, receipts=[], signals=[], burns=[],
        peak=deepcopy(y["peak"]), last_fuel_id=a["last_fuel_id"],
    )
    return _decide(dict(data, memory=m, outcome=None, fuel_outcome=None), floor, watch)


def _reserve(work, o, floor=False):
    j = work["replenish"]
    energy = j["balance"]["energy"]
    # The host chooses the experiment. No observation or packet field sets a threshold.
    resume, target = (service.DEPARTURE_ENERGY,) * 2 if floor else (RESUME, TARGET)
    if energy >= target:
        j["refueling"] = False
    elif energy < resume:
        j["refueling"] = True
    if (not j.get("refueling") or j["loaded"] or j["balance"]["free"] < 3
            or not j.get("plateau", {}).get("stable")
            or j["signals"] and j["cycle"] - j["signals"][-1]["cycle"] < QUIET
            or sum(r.get("purpose") == "fuel_top_up" for r in j["receipts"]) >= PULLS):
        return
    # Never substitute the smaller trip source for a missing or ambiguous cache quote.
    cache = _one(o["location"]["entities"], entity_id=service.CACHE)
    before = j["plateau"]["cache"]
    if (before < 2*j["plateau"]["source"] or not cache or cache.get("entity_type") != "NODE"
            or not 85 <= _number(cache.get("condition", 100)) <= 100):
        return
    view = dict(o, location=dict(o["location"], entities=[cache]))
    pull = service.foundry.harvest(j, view, "apply")
    if pull and pull[1]["entity_id"] == service.CACHE:
        # A paid personal pull invalidates the plateau. Require fresh full observations.
        del j["plateau"]
        return service._issue(work, o, *pull[:3], **pull[3], purpose="fuel_top_up",
                              deficit=target-energy, stock_before=before)


def _stalled(j, stock, source):
    """Confirm two consecutive local intervals without replenishment before dispatch."""
    full, drop = handover._stock_signal(j, stock, source)
    prior = j.pop("shortfall", None)
    if j["phase"] != "watch" or j["loaded"] or stock is None or source is None:
        return full, False
    cycle, seq = j["cycle"], j["sequence"]
    if drop:
        j["shortfall"] = dict(start=cycle, cycle=cycle, sequence=seq, stock=stock,
                              source=source, target=j["peak"]["cache"])
    elif prior and prior["source"] == source and prior["target"] == j["peak"]["cache"]:
        step = cycle - prior["cycle"]
        if step == 0 and stock == prior["stock"] and seq >= prior["sequence"]:
            j["shortfall"] = dict(prior, sequence=seq)
        elif step == 1 and seq > prior["sequence"]:
            age = cycle - prior["start"]
            if age not in (1, 2):
                return full, False
            if stock > prior["stock"] or age == 2:
                stalled = stock <= prior["stock"]
                # Bounded observation history. These are local changes, never causal claims.
                row = dict(prior, observed=cycle, end_sequence=seq, after=stock, stalled=stalled)
                j["checks"] = (j.get("checks", []) + [row])[-12:]
                return full, stalled
            j["shortfall"] = dict(prior, cycle=cycle, sequence=seq, stock=stock)
    return full, False


def _plan(m, o, floor, watch):
    j = m["continuity"]
    if j["phase"] == "travel" and j["receipts"][-1].get("purpose") == "fuel_top_up":
        j["phase"] = "burn"
    if j["phase"] == "burn":
        if j["loaded"]:
            return _abstain("continuity_burn", m)
        j["phase"] = "watch"
    if j["phase"] == "recover" and not any(
            r["op"] == "RESTORE" and r["cycle"] == j["signals"][-1]["cycle"] for r in j["receipts"]):
        j.update(phase="deferred", stop="no_restore")
    if j["phase"] == "watch" and (j["condition"] <= 3 or j["balance"]["energy"] < 13
                                  or _number(o["budgets"]["compute"]) < 1):
        j.update(phase="deferred", stop="reserve")
    # Borrow the trip planner without overwriting the evidence of the first three trips.
    work = dict(m, replenish=j)
    signal = _stalled if watch else handover._stock_signal
    result = service._plan(work, o, signal, limit=TRIPS)
    if not watch and result["reason"] == "replenish_watch":
        result = _reserve(work, o, floor) or result
    return dict(result, memory=m, reason=result["reason"].replace("replenish_", "continuity_"))


def _decide(data, floor, watch, *, care=None):
    if "continuity" not in (data.get("memory") or {}):
        return _begin(data, floor, watch)
    m = deepcopy(data["memory"])
    j, o = m["continuity"], data["observation"]
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    if (data["role"] != "resident" or m["scope"] != scope+["resident"] or o["in_world"] is not True
            or o["trades"] or not _proof(m, o)
            or not _matches(j, scope=m["scope"], home=m["origin"], annex=m["annex"], node=m["active"]["node"],
                            sequence=m["sequence"], cycle=m["cycle"], tool=m["replenish"]["tool"],
                            initial=m["mutual"]["balance"]["energy"])
            or not m["mutual"]["sequence"] <= _number(j["sequence"]) <= seq
            or not m["mutual"]["cycle"] <= _number(j["cycle"]) <= cycle
            or (j["sequence"] == seq and j["cycle"] != cycle)
            or len(j["signals"]) > TRIPS or len(j["receipts"]) > 6*TRIPS+PULLS+(3 if care else 0)):
        return _abstain("scope_conflict", data["memory"])
    pending = j.get("pending", {})
    restored = 0
    if care:
        data, restored = care(j, data, seq, cycle)
    held = service._reconcile_turn(m, j, data, seq, room, cycle)
    if held:
        return held
    if pending.get("purpose") == "fuel_top_up" and data["outcome"]["ok"]:
        outcome = data["outcome"]
        before = _number(pending["stock_before"])
        after = service._stock(outcome["observation"], service.CACHE)
        if (pending["args"]["entity_id"] != service.CACHE or after != before-3
                or not _matches(outcome["events"][-1]["payload"], entity_id=service.CACHE, to=after)):
            raise ValueError
        j["receipts"][-1].update(source=service.CACHE, stock_before=before, stock_after=after)
    fuel = data.get("fuel_outcome")
    if fuel:
        j["burns"].append(dict(sequence=fuel["events"][-1]["sequence"], cycle=fuel["observation"]["cycle"],
                               gained=2, purpose="reserve" if j["phase"] == "burn" else "surplus"))
    if (j["condition"] != m["replenish"]["condition"] - 3*j["harvests"] + restored
            or j["harvests"] != sum(r["op"] == "HARVEST" for r in j["receipts"])
            or j["spent"] != sum(_number(r["cost"]["energy"]) for r in j["receipts"])
            or len(j["burns"]) > 3*(PULLS+TRIPS) or len(j["burns"]) != j.get("fuel_units", 0)
            or 2*len(j["burns"]) != j["fuel_energy"]):
        raise ValueError
    return _plan(m, o, floor, watch)


def decide(data, *, floor=False, watch=False):
    try:
        return _decide(data, floor, watch)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
