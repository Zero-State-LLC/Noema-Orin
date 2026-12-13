"""One voluntary, receipt-bound fuel service after demonstrated maintenance."""
from copy import deepcopy

from noema_client.errors import NoemaError

from . import cooperative_policy as coop, handover_policy as handover
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance, idle_fuel
from .replenish_policy import RESTORE, SOURCE, _stock

NAME = "Maintenance Mutual"
CHARTER = "Supply three materials to the founder for maintenance fuel."
TERMS = dict(name=NAME, charter=CHARTER)
UNITS = 3
FORMATION_WINDOW = 2
EXPIRY = 6
END = {"expired", "rejected", "supplied", "complete", "withheld"}


def _history(m):
    x, g = m["exchange"], m["restart"]
    actor, other = m["scope"][2], _id(x["peer"])
    if (actor == other or not _matches(x, scope=m["scope"], room=m["origin"])
            or not _matches(g, scope=m["scope"], room=m["origin"], side=x["side"],
                            peer=other, phase="complete", trade_id=_id(x["trade_id"]))):
        raise ValueError
    buyer = x["side"] == "buyer"
    trade = _one(x["receipts"], op="propose" if buyer else "accept", trade_id=x["trade_id"])
    if not trade or _number(trade["sequence"]) >= m["sequence"]:
        raise ValueError
    if buyer:
        if (x["phase"] != "bought" or not trade["sequence"] < _number(x["observed_delivery"]) < m["sequence"]
                or _number(x["fuel_units"]) != 3):
            raise ValueError
        return "founder", dict(founder=actor, receiver=actor, steward=other)
    if not _matches(x, side="seller", phase="sold") or not _matches(m["yard"], role="architect", phase="complete"):
        raise ValueError
    return "steward", dict(founder=other, receiver=other, steward=actor)


def _burden(m, o, recovered):
    return _same(m["replenish"]["balance"], balance(o)) and _paid_recoveries(m, o, recovered)


def _paid_recoveries(m, o, recovered):
    j = m["replenish"]
    rows = j["receipts"]
    signals = j["signals"]
    if (not _matches(j, scope=m["scope"], phase="complete", node=m["active"]["node"],
                     loaded=0, harvests=3, fuel_units=3, fuel_energy=6)
            or len(signals) != 3 or not 12 <= len(rows) <= 18
            or not 12 <= j["balance"]["energy"] < 45
            or j["initial"] - j["spent"] + j["fuel_energy"] != j["balance"]["energy"]
            or sum(_number(r["cost"]["energy"]) for r in rows) != j["spent"]
            or any(_number(a["sequence"]) >= _number(b["sequence"]) for a, b in zip(rows, rows[1:]))):
        return False
    last = 0
    for signal in signals:
        cycle = _number(signal["cycle"])
        group = [r for r in rows if r["cycle"] == cycle]
        if (not last < cycle < _number(signal["recovered"]) <= o["cycle"]
                or not 4 <= len(group) <= 6 or group[0]["sequence"] <= _number(signal["sequence"])
                or [r["op"] for r in group] != ["HARVEST", "MOVE", "RESTORE"] + ["REPAIR"]*(len(group)-4) + ["MOVE"]
                or not _same(group[0]["cost"], dict(energy=1, compute=1))
                or not _same(group[2]["cost"], RESTORE)
                or any(not _same(r["cost"], dict(energy=3, compute=2)) for r in group[3:-1])
                or any(not any(_same(r["cost"], dict(energy=n)) for n in (1, 2))
                       for r in (group[1], group[-1]))):
            return False
        last = signal["recovered"]
    return last == recovered and rows[-1]["sequence"] < o["sequence"]


def _heard(o, org, peers, role, after):
    if not coop._heard(o, org, peers, role):
        return
    msg = _one(o["messages"], sender_id=peers[role], text=coop.SAY[role]+org["org_id"])
    parts = msg["message_id"].split(".")
    if len(parts) == 3 and parts[0] == "msg" and parts[1].isdecimal() and after < int(parts[1]) < o["sequence"]:
        return msg["message_id"]


def _eligible(m, o, recovered):
    return (_burden(m, o, recovered) and not any(org["name"] == NAME for org in o["organizations"])
            and _number(o["budgets"]["compute"]) >= 8 and _number(o["budgets"]["influence"]) >= 7)


def _creation_quotes(o):
    return [a for a in o["affordances"] if "ORG_CREATE" in (a.get("action"), a.get("operation"))]


def _recheck(m, o, role, peers):
    """Only the absence of a quote opens a window. No request has been sent."""
    j = m["mutual"]
    age = j["cycle"] - _number(j["recovered"])
    if age > FORMATION_WINDOW:
        j["phase"] = "expired"
        return _wrap(m)
    b = balance(o)
    if (age < 0 or role != "founder" or peers["steward"] != j["partner"]
            or j["receipts"] or "org" in j or o["trades"] or b != j["initial"] or b != j["balance"]
            or b["cargo"] or b["free"] < UNITS or not _one(o["players_here"], player_id=j["partner"])
            or not _eligible(m, o, j["recovered"])):
        j["phase"] = "withheld"
        return _wrap(m)
    quotes = _creation_quotes(o)
    if not age or not quotes:
        return _wrap(m)
    choice = coop._issue(j, o, "ORG_CREATE", TERMS) if len(quotes) == 1 else None
    if choice and choice.get("proposal"):
        j.update(phase="observe", started=j["cycle"])
    else:
        j["phase"] = "withheld"
    return _wrap(m, choice)


def _begin(data):
    m, o = deepcopy(data["memory"]), data["observation"]
    role, peers = _history(m)
    other = peers["steward" if role == "founder" else "founder"]
    b = balance(o)
    if (o["trades"] or b["room"] != m["origin"] or b["cargo"] or b["free"] < UNITS
            or not _one(o["players_here"], player_id=other)):
        return _abstain("mutual_unavailable", m)
    j = dict(scope=m["scope"][:3]+[role], origin=m["origin"], phase="observe", sequence=m["sequence"],
             cycle=m["cycle"], started=o["cycle"], initial=b, balance=b, loaded=0, receipts=[],
             trade_id=m["exchange"]["trade_id"])
    if role == "founder":
        if not _eligible(m, o, o["cycle"]):
            return _abstain("mutual_unavailable", m)
        quotes = _creation_quotes(o)
        if not quotes:
            del j["started"]
            j.update(phase="await_offer", recovered=o["cycle"], partner=other)
            m["mutual"] = j
            return _wrap(m)
        proposal = coop._issue(j, o, "ORG_CREATE", TERMS) if len(quotes) == 1 else None
    else:
        org = coop._organization(o, j, **TERMS)
        if (not org or org["my_role"] is not None or org["offices"] or org.get("creator_id", other) != other
                or o["cycle"] - _number(org["created_cycle"]) >= EXPIRY
                or b["energy"] < 14 or _number(o["budgets"]["compute"]) < 3
                or not _same(m["yard"]["balance"], b)):
            return _abstain("mutual_unavailable", m)
        invitation = _heard(o, org, peers, "founder", m["exchange"]["receipts"][-1]["sequence"])
        if not invitation:
            return _abstain("mutual_unavailable", m)
        j.update(org=org["org_id"], started=org["created_cycle"], invitation=invitation)
        proposal = coop._say(j, o, "steward", peers["founder"])
    m["mutual"] = j
    if not proposal:
        j["phase"] = "withheld"
    return _wrap(m, proposal)


def _wrap(m, choice=None):
    if choice:
        return dict(choice, memory=m)
    return _abstain("mutual_" + m["mutual"]["phase"], m)


def _serve(j, o, org, peers):
    if (org.get("my_role") != "member" or not coop._member(org, peers, "member")
            or not _one(j["receipts"], op="MESSAGE")):
        return
    office = coop._works(org, j, "OCCUPIED")
    if not office or office.get("holder_player_id") != peers["steward"]:
        return
    j["office"] = office["office_id"]
    grant = dict(acting_for=j["org"], office_id=j["office"])
    vault = _number(org["treasury"]["storage"])
    if j["phase"] == "accepted" and vault == 0 and _number(o["budgets"]["compute"]) >= 2:
        stock = _stock(o, SOURCE)
        if stock is not None and stock >= UNITS and j["balance"]["energy"] >= 14:
            j["stock"] = stock
            return coop._issue(j, o, "HARVEST", dict(entity_id=SOURCE, amount=UNITS, **grant),
                               target_id=SOURCE, **grant)
    if j["phase"] == "stocked" and vault == UNITS:
        fields = dict(player_id=peers["receiver"], resource="storage", **grant)
        return coop._issue(j, o, "SUPPLY", dict(amount=UNITS, **fields), target_id=peers["receiver"], **fields)


def _settle(j, r, peers, seq, cycle):
    p = j["pending"]
    op = p["action"]
    if r["provenance"]["player_id"] != j["scope"][2]:
        raise ValueError
    result = coop._settle(j, r, seq, peers, **TERMS, amount=UNITS)
    if result["phase"] != "rejected":
        obs = r["observation"]
        if (not j["cycle"] <= _number(obs["cycle"]) <= cycle or obs["material_lots"]
                or obs["sequence"] != r["events"][-1]["sequence"]):
            raise ValueError
        record = dict(op=op, sequence=obs["sequence"], cycle=obs["cycle"], cost=p["cost"])
        if op in ("HARVEST", "SUPPLY"):
            if not _matches(p["args"], amount=UNITS, acting_for=j["org"], office_id=j["office"]):
                raise ValueError
            record["units"] = UNITS
            if op == "HARVEST" and (r["events"][-1]["payload"]["to"] != j["stock"] - UNITS
                                     or _stock(obs, SOURCE) != j["stock"] - UNITS):
                raise ValueError
        if op == "ORG_CREATE":
            charter = coop._organization(obs, j, **TERMS)
            if _number(charter["created_cycle"]) != obs["cycle"]:
                raise ValueError
            j["started"] = charter["created_cycle"]
        if op == "MESSAGE":
            record["message_id"] = r["events"][0]["payload"]["message_id"]
        j["receipts"].append(record)
        j["balance"] = balance(obs)
    j.update(result)
    del j["pending"]


def _fuel(j, o, receipt):
    if not idle_fuel(j, o, receipt) or not _same(o["material_lots"], [] if j["loaded"] == 0 else [
            dict(amount=j["loaded"], material="SALVAGE_COMPOSITE", grade="SOUND", origin_room_id=j["origin"])]):
        raise ValueError
    if receipt:
        j["receipts"].append(dict(op="WAIT_FUEL", sequence=receipt["events"][-1]["sequence"],
                                  cycle=receipt["observation"]["cycle"], units=1, gained=2))
    if not j["loaded"]:
        if j.get("fuel_units") != UNITS or j["fuel_energy"] != 6 or balance(o)["energy"] != j["initial"]["energy"]+6:
            raise ValueError
        j["phase"] = "complete"


def _decide(data):
    saved = data.get("memory") or {}
    if "mutual" not in saved:
        result = handover.decide(data)
        if result["reason"] not in ("replenish_complete", "yard_complete"):
            return result
        if not result["memory"].get("exchange"):
            return result
        return _begin(dict(data, memory=result["memory"]))
    m = deepcopy(saved)
    j, o = m["mutual"], data["observation"]
    scope, seq, room = observation_key(data)
    role, peers = _history(m)
    cycle = _number(o["cycle"])
    if (data["role"] != "resident" or m["scope"] != scope+["resident"] or o["in_world"] is not True
            or room != m["origin"] or not _matches(j, origin=room, scope=scope+[role], sequence=m["sequence"],
                                                  cycle=m["cycle"], trade_id=m["exchange"]["trade_id"])
            or j["cycle"] > cycle or j["sequence"] > seq or (j["sequence"] == seq and j["cycle"] != cycle)):
        return _abstain("scope_conflict", saved)
    fuel = data.get("fuel_outcome")
    if "pending" in j:
        if data.get("outcome") is None:
            return _abstain("pending", saved)
        if fuel:
            raise ValueError
        _settle(j, data["outcome"], peers, seq, cycle)
    elif data.get("outcome") is not None:
        return _abstain("unmatched_result", saved)
    if j["phase"] == "fuel":
        _fuel(j, o, fuel)
        j["balance"] = balance(o)
    elif fuel:
        raise ValueError
    j.update(sequence=seq, cycle=cycle)
    m.update(sequence=seq, cycle=cycle)
    if j["phase"] in END:
        return _wrap(m)
    if j["phase"] == "await_offer":
        return _recheck(m, o, role, peers)
    org = coop._organization(o, j, **TERMS)
    if j["phase"] == "assigned" and balance(o)["cargo"]:
        office = coop._works(org, j, "OCCUPIED") if org else None
        if (not office or office.get("holder_player_id") != peers["steward"]
                or not coop._member(org, peers, "founder")
                or balance(o) != dict(j["initial"], cargo=UNITS, free=j["initial"]["free"]-UNITS)
                or not _same(o["material_lots"], [dict(amount=UNITS, material="SALVAGE_COMPOSITE", grade="SOUND",
                                                       origin_room_id=room)])):
            raise ValueError
        j.update(phase="fuel", loaded=UNITS, observed_delivery=seq)
    elif j["phase"] != "fuel" and balance(o) != j["balance"]:
        raise ValueError
    j["balance"] = balance(o)
    if j["phase"] == "fuel":
        return _wrap(m)
    if cycle - j["started"] >= EXPIRY:
        j["phase"] = "expired"
        return _wrap(m)
    other = peers["steward" if role == "founder" else "founder"]
    if not org or o["trades"] or not _one(o["players_here"], player_id=other):
        return _wrap(m)
    if role == "steward":
        return _wrap(m, _serve(j, o, org, peers))
    if j["phase"] == "invited":
        consent = _heard(o, org, peers, "steward", j["receipts"][-1]["sequence"])
        if not consent:
            return _wrap(m)
        j["consent"] = consent
    if j["phase"] in ("joined", "vacant") and not j.get("consent"):
        raise ValueError
    return _wrap(m, coop._found(j, o, peers, org))


def decide(data):
    try:
        return _decide(data)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
