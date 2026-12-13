"""Respond to a second caller using a fresh personal job and the same equipment."""
from noema_client.errors import NoemaError

from . import balance_policy as owner, peer_policy as peer
from .construction_policy import _abstain

SURVEY = ("player.Lumen", "Survey power request for ")


def _prior(job):
    return (job["visit"] == 1 and job["requester"] == peer.FOUNDER
            and owner._credits(job) == owner.MAX_DRAWS * owner.GRANT)


def decide(data, *, floor=False, watch=False):
    try:
        saved = data.get("memory") or {}
        if saved.get("call_history"):
            prior, = saved["call_history"]
            if not _prior(prior) or saved["call"]["visit"] != 2:
                raise ValueError
            return owner._decide(data, floor, watch, peer=SURVEY)
        base = peer.decide(data, floor=floor, watch=watch)
        if base["reason"] != "call_complete":
            return base
        m = base["memory"]
        job = m["call"]
        if not _prior(job) or "pending" in job:
            return base
        return owner.renew._renew(m, data["observation"], None,
                                  credit=owner._credits(job), peer=SURVEY) or base
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, NoemaError, RecursionError, OverflowError):
        return _abstain("invalid_input", data.get("memory") if isinstance(data, dict) else None)
