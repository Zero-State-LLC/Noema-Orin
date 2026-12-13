"""At most three distinct Guest requests in an isolated, personal generator service trial."""

import re

from noema_client.errors import NoemaError

from . import call_policy as call
from .annex_policy import _matches, _same
from .construction_policy import _abstain, _id, _number, run_stdio
from .keeper import balance

MAX_VISITS = 3


def _completed(m, job, previous, *, credit=0):
    """Require the entire prior paid sequence, including two personal repairs."""
    return ("pending" not in job and _matches(
        job, phase="complete", scope=m["scope"], room=m["origin"], generator=m["grid"]["generator"],
        side="seller", trade_id=m["exchange"]["trade_id"], loaded=0)
        and call.restart._owner(m, job) and call._history(m, job, previous, credit=credit)
        and len(job["receipts"]) == len(call.OPS)
        and not job.get("fuel_units") and not job.get("fuel_energy")
        and job["receipts"][-1]["condition"] >= 25)


def _chronology(job, after):
    message = re.fullmatch(r"msg\.([1-9][0-9]*)\.[0-9a-f]{8}", _id(job["message_id"]))
    rows = job["receipts"]
    first = rows[0]["sequence"] if rows else job["sequence"]
    delivered = _number(job["delivered"])
    if (not message or not _number(after["sequence"]) < int(message[1]) < _number(first)
            or not after["cycle"] <= delivered <= _number(job["started"]) < delivered + call.WINDOW
            or job["started"] > _number(job["cycle"])):
        return False
    if rows and rows[-1]["cycle"] >= delivered + call.WINDOW:
        return False
    # The Worker may apply wear or a Guest draw between repairs. Only the
    # settled improvement within each action belongs to the steward.
    if len(rows) >= 3 and not 25 <= _number(rows[2]["condition"]) <= 50:
        return False
    return all(25 <= _number(row["before"]) < _number(row["condition"]) <= 100 for row in rows[3:])


def _chain(m, *, credits=None):
    archive = m["call_history"]
    if type(archive) is not list or len(archive) >= MAX_VISITS:
        raise ValueError
    previous = None
    for visit, job in enumerate(archive+[m["call"]], 1):
        if _number(job["visit"]) != visit:
            raise ValueError
        after = (previous or m["mutual"])["receipts"][-1]
        if previous and credits and previous.get("recharges"):
            after = previous["recharges"][-1]
        if not _chronology(job, after) or (previous and job["delivered"] <= after["cycle"]):
            raise ValueError
        if visit <= len(archive):
            if not _completed(m, job, previous, credit=credits(job) if credits else 0):
                raise ValueError
            previous = job
    return previous


def _renew(m, o, previous, *, credit=0, peer=None):
    old = m["call"]
    visit = old["visit"] + 1
    if visit > MAX_VISITS or not _completed(m, old, previous, credit=credit):
        return
    msg = call._message(m, o, visit, peer=peer)
    last = old["recharges"][-1] if credit else old["receipts"][-1]
    if (not msg or int(msg["message_id"].split(".")[1]) <= last["sequence"]
            or msg["delivered_cycle"] <= last["cycle"] or not call._office(m, o)
            or not call.restart._abandoned(o) or o["trades"]
            or not _same(balance(o), old["balance"]) or old["condition"] <= 6
            or _number(o["budgets"]["compute"]) < sum(cost["compute"] for cost in call.COSTS)
            or old["balance"]["energy"] < 12 + sum(cost["energy"] for cost in call.COSTS)):
        return
    g = dict(scope=m["scope"], room=m["origin"], side="seller", started=m["cycle"],
             sequence=m["sequence"], cycle=m["cycle"], generator=old["generator"],
             trade_id=old["trade_id"], message_id=msg["message_id"], delivered=msg["delivered_cycle"],
             initial=balance(o), balance=balance(o), loaded=0, tool=old["tool"],
             condition=old["condition"], harvests=0, spent=0, receipts=[], phase="gathering", visit=visit)
    if peer:
        g["requester"] = peer[0]
    # Do not roll history until a fresh quote yields a personal pull.
    trial = dict(m, call=g, call_history=m["call_history"]+[old])
    choice = call._plan(trial, o, visit, peer=peer)
    return choice if choice["reason"] == "call_harvest" else None


def _decide(data, floor, watch, *, credits=None, peer=None):
    saved = data.get("memory") or {}
    if "call" not in saved:
        if "call_history" in saved:
            raise ValueError
        result = call._decide(data, floor, watch, peer=peer)
        memory = result.get("memory") or {}
        if "call" in memory:
            memory["call"]["visit"] = 1
            memory["call_history"] = []
        return result
    if peer and saved["call"]["visit"] not in (1, 2):
        raise ValueError
    previous = _chain(saved, credits=credits)
    credit = credits(saved["call"]) if credits else 0
    result = call._decide(data, floor, watch, previous=previous, visit=saved["call"]["visit"], credit=credit, peer=peer)
    if peer or result["reason"] != "call_complete" or saved["call"]["phase"] != "complete":
        return result
    return _renew(result["memory"], data["observation"], previous, credit=credit) or result


def decide(data, *, floor=False, watch=False):
    try:
        return _decide(data, floor, watch)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
