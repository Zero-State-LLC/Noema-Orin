"""Isolated energy recovery after paid visits. The Worker alone grants power."""
from copy import deepcopy
import re

from noema_client.errors import NoemaError

from . import call_policy as call, renew_policy as renew, restart_policy as restart
from .annex_policy import _matches, _one, _same
from .construction_policy import _abstain, _id, _number, observation_key, run_stdio
from .keeper import balance

MAX_DRAWS, GRANT, WEAR = 4, 4, 2
COOLDOWN, WINDOW = 3, 12
# Keep enough condition for four more visitor draws even after our own wear.
MIN_BEFORE = 25 + WEAR * (1 + MAX_DRAWS)


def _credits(job):
    rows = job.get("recharges", [])
    total = _number(job.get("gained", 0))
    if type(rows) is not list or len(rows) > MAX_DRAWS or total != GRANT*len(rows):
        raise ValueError
    if not rows:
        return 0
    if (job["phase"] != "complete" or len(job["receipts"]) != len(call.OPS)
            or total > job["spent"] or job["balance"]["energy"] > job["initial"]["energy"]):
        raise ValueError
    final = job["receipts"][-1]
    earliest, sequence, condition = final["cycle"], final["sequence"], final["condition"]
    ids = set()
    for row in rows:
        rid = _id(row["request_id"])
        if (rid in ids or not re.fullmatch(r"restart\.[0-9a-f]{32}", rid)
                or not _matches(row, op="RECHARGE", generator=job["generator"], gained=GRANT)
                or not sequence < _number(row["sequence"]) <= job["sequence"]
                or not earliest <= _number(row["cycle"]) <= job["cycle"]
                or row["cycle"] >= final["cycle"] + WINDOW
                or not MIN_BEFORE <= _number(row["before"]) <= condition
                or _number(row["condition"]) != row["before"] - WEAR):
            raise ValueError
        ids.add(rid)
        earliest, sequence, condition = row["cycle"] + COOLDOWN, row["sequence"], row["condition"]
    return total


def _eligible(job, cycle, condition):
    rows = job.get("recharges", [])
    final = job["receipts"][-1]
    latest = rows[-1] if rows else final
    return (not job.get("draw_stop") and len(rows) < MAX_DRAWS
            and final["cycle"] <= cycle < final["cycle"] + WINDOW
            and (not rows or cycle >= latest["cycle"] + COOLDOWN)
            and job["balance"]["energy"] + GRANT <= job["initial"]["energy"]
            and MIN_BEFORE <= _number(condition) <= _number(latest["condition"]))


def _settle(data):
    """Verify one receipt in a scratch grid ledger without replacing any service row."""
    m = deepcopy(data["memory"])
    g, o = m["call"], data["observation"]
    p = g.pop("pending")
    scope, seq, room = observation_key(data)
    cycle = _number(o["cycle"])
    previous = renew._chain(m, credits=_credits)
    if (scope + ["resident"] != m["scope"] or scope[2] != call.OWNER or room != m["origin"]
            or data["role"] != "resident" or o["in_world"] is not True or data.get("fuel_outcome") is not None
            or not _matches(g, sequence=m["sequence"], cycle=m["cycle"])
            or not renew._completed(m, g, previous, credit=_credits(g))
            or p["id"] != restart._request_id(g, dict(command="RECHARGE", arguments=p["args"]))
            or not _matches(p, sequence=g["sequence"], cycle=g["cycle"], cost={},
                            args={"entity_id": g["generator"]}, op="RECHARGE")
            or not _matches(p["before"], energy=g["balance"]["energy"], storage=g["balance"]["free"])
            or not _eligible(g, p["cycle"], p["condition"])):
        raise ValueError
    scratch = dict(g, receipts=[], pending=p, draws=0, gained=0, spent=0)
    result = data["outcome"]
    restart.grid._verify(scratch, result, seq, cycle)
    if result["ok"] is False:
        g["draw_stop"] = "refused"
    else:
        if not restart._personal(result["events"][0]["payload"]):
            raise ValueError
        receipt, = scratch["receipts"]
        g.setdefault("recharges", []).append(dict(receipt, request_id=p["id"], before=p["condition"]))
        g.update(gained=g.get("gained", 0)+GRANT, balance=scratch["balance"],
                 cycle=receipt["cycle"], sequence=receipt["sequence"])
        m.update(cycle=g["cycle"], sequence=g["sequence"])
        if not _same(balance(o), g["balance"]):
            raise ValueError
    return dict(data, memory=m, outcome=None)


def _decide(data, floor, watch, *, peer=None):
    job = (data.get("memory") or {}).get("call", {})
    if job.get("pending", {}).get("op") == "RECHARGE":
        if data.get("outcome") is None:
            return _abstain("pending", data["memory"])
        data = _settle(data)
    base = renew._decide(data, floor, watch, credits=_credits, peer=peer)
    if base["reason"] != "call_complete":
        return base
    m, o = base["memory"], data["observation"]
    g = m["call"]
    previous = renew._chain(m, credits=_credits)
    if not renew._completed(m, g, previous, credit=_credits(g)):
        return base
    g.setdefault("recharges", [])
    g.setdefault("gained", 0)
    machine = restart._generator(o)
    if (not machine or machine["entity_id"] != g["generator"] or machine.get("unclaimed")
            or restart.NOTICE in o["unclaimed_lines"] or o["trades"] or not call._office(m, o)
            or not _eligible(g, g["cycle"], machine["condition"])):
        return base
    offer = _one([a for a in o["affordances"] if restart._personal(a)], verb="COMMIT", action="RECHARGE",
                 operation="RECHARGE", target_id=g["generator"], target_label="generator")
    if not offer or offer.get("available") is not True or "requires" in offer:
        return base
    action = restart._issue({"restart": g}, o, "RECHARGE", {"entity_id": g["generator"]}, {},
                            condition=machine["condition"])
    return dict(action, memory=m, reason="balance_recharge")


def decide(data, *, floor=False, watch=False):
    try:
        return _decide(data, floor, watch)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
