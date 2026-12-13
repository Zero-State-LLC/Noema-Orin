"""Give another participant a bounded opportunity to finish an observed gantry."""

from noema_client.errors import NoemaError

from . import replenish_policy as replenish, yard_policy as yard
from .annex_policy import NODE, _matches, _one, _same
from .construction_policy import _abstain, _number, run_stdio
from .keeper import balance
from .restart_policy import _personal

WINDOW = 2


def _stock_signal(j, stock, source):
    """Infer a stable local baseline. Maxima can rise with observed production."""
    previous = j.pop("plateau", None)
    if stock is None or source is None or j["loaded"]:
        return False, False
    peak = j.setdefault("peak", dict(cache=0, source=0))
    peak.update(cache=max(stock, peak["cache"]), source=max(source, peak["source"]))
    if source != peak["source"] or source < 3 or source % 1 or peak["cache"] % 1:
        return False, False
    cycle, seq = j["cycle"], j["sequence"]
    same = previous and _matches(previous, cache=peak["cache"], source=source)
    adjacent = same and previous["cycle"]+1 == cycle and previous["sequence"] < seq
    if stock == peak["cache"]:
        # Multiple work rounds in one cycle preserve but never create corroboration.
        stable = bool(adjacent or (same and previous["cycle"] == cycle and previous["stable"]))
        j["plateau"] = dict(**peak, cycle=cycle, sequence=seq, stable=stable)
        return True, False
    return False, bool(adjacent and previous["stable"] and 3 < previous["cache"] - stock <= 4)


def _opening(o, home):
    """The route and vanished offer show completion. Neither identifies who worked."""
    dest = home + ".yard"
    site = _one(o["location"]["entities"], entity_id=yard.PROJECT)
    move = _one(o["affordances"], verb="MOVE", action="MOVE", target_id="south")
    return (
        site and _matches(site, label="solar gantry", entity_type="PROJECT")
        and not site.get("in_progress") and not site.get("scar")
        and not any(a.get("target_id") == yard.PROJECT and a.get("verb") == "BUILD" for a in o["affordances"])
        and yard._link(o, "south", dest)
        and _personal(move) and move["available"] is True
        and any(_same(move["requires"], dict(energy=n)) for n in (1, 2))
    )


def _watch(data, m):
    h = m["handover"]
    owner = m.get("active")
    if (not owner or not _matches(owner, scope=m["scope"][:3]+["steward"], origin=m["origin"],
                                  annex=m["annex"], paid=NODE)
            or _number(owner["sequence"]) >= h["offered_sequence"]
            or _number(owner["built_cycle"]) > h["offered_cycle"]
            or not h["offered_sequence"] < _number(h["observed_sequence"]) <= m["sequence"]
            or not h["offered_cycle"] <= _number(h["observed_cycle"]) <= m["cycle"]
            or "yard" in m or not _matches(h, scope=m["scope"], project=yard.PROJECT, phase="observed")):
        return _abstain("handover_unassigned", m)
    if "replenish" in m:
        return replenish._decide(data, observer=True, stock_signal=_stock_signal)
    return replenish._start_watch(data, m, observer=True, stock_signal=_stock_signal)


def _decide(data):
    saved = data.get("memory") or {}
    prior = saved.get("handover")
    if prior and prior["phase"] == "observed":
        return _watch(data, saved)
    if "yard" in saved or "replenish" in saved:
        return replenish._decide(data, stock_signal=_stock_signal)
    # Discard the provisional harvest until the window closes. Yard checks
    # restart evidence, assignment, prices, stock and equipment on every offer.
    result = yard.decide(data)
    if result["reason"] not in ("yard_harvest", "restart_complete"):
        return result
    m, o = result["memory"], data["observation"]
    candidate = result["reason"] == "yard_harvest" and m["yard"]["role"] == "builder"
    if not candidate and not prior:
        return result
    g = m["restart"]
    if not prior:
        m["handover"] = dict(phase="waiting", project=yard.PROJECT, scope=m["scope"],
                             offered_cycle=m["cycle"], offered_sequence=m["sequence"],
                             balance=balance(o), condition=g["condition"], tool=g["tool"])
    h = m["handover"]
    if (not _matches(h, scope=m["scope"], phase="waiting", project=yard.PROJECT, balance=balance(o),
                     condition=g["condition"], tool=g["tool"])
            or not _matches(o["equipment"]["TOOL_SLOT"], condition=h["condition"], item_id=h["tool"],
                            archetype_id=yard.foundry.RECIPE)
            or g["side"] != "buyer" or o["trades"] or h["balance"]["cargo"]
            or _number(h["offered_cycle"]) > m["cycle"]
            or _number(h["offered_sequence"]) > m["sequence"]):
        return _abstain("scope_conflict", saved)
    if candidate:
        if m["cycle"] - h["offered_cycle"] >= WINDOW and m["sequence"] > h["offered_sequence"]:
            h.update(phase="filling", takeover_cycle=m["cycle"], takeover_sequence=m["sequence"])
            return result
        del m["yard"]
    elif m["sequence"] > h["offered_sequence"] and _opening(o, m["origin"]):
        h.update(phase="observed", observed_cycle=m["cycle"], observed_sequence=m["sequence"])
        return _watch(data, m)
    return _abstain("handover_waiting", m)


def decide(data):
    try:
        return _decide(data)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)


if __name__ == "__main__":
    run_stdio(decide)
