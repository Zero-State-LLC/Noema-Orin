"""Choose at most one step towards a useful workshop in an isolated room."""
from __future__ import annotations

import hashlib
import json

from noema_client.actions import validate_proposal
from noema_client.errors import NoemaError
from noema_client.observations import to_observation
from noema_client.policy import ClientPolicy
from noema_client.types import ActionProposal

from .construction_policy import _abstain, _id, _number, harvest_proposal, observation_key, run_stdio


# Stop for review on Worker cost changes. Never infer a cheaper offer from text.
WORKSHOP_COST = {"energy": 6, "compute": 3, "storage": 5, "influence": 0}


def _decide(data):
    obs = data["observation"]
    if data["role"] != "custodian" or obs.get("in_world") is not True:
        return _abstain("ineligible")
    key = observation_key(data)
    offers = obs["affordances"]
    # The public entity omits class and readiness. Defer while any local site is active.
    if any(a.get("operation") == "BUILD_CONTRIBUTE" for a in offers):
        return _abstain("finish_existing_site")
    builds = [a for a in offers if a.get("verb") == a.get("action") == "BUILD"
              and a.get("operation") == "CONSTRUCT" and "acting_for" not in a and "office_id" not in a]
    workshops = [a for a in builds if a.get("class") == "workshop"]
    if len(workshops) != 1:
        return _abstain("no_unique_workshop")
    offer = workshops[0]
    cost = offer["requires"]
    if cost != WORKSHOP_COST or not all(type(v) is int for v in cost.values()):
        return _abstain("unknown_cost")
    need = cost["storage"]
    # Each distinct later build with a storage cost can save one unit.
    # Include a collaborator's one cargo unit in the break-even estimate.
    potential = {_id(a["class"]) for a in builds
                 if a["class"] != "workshop" and _number(a["requires"]["storage"]) > 0}
    if len(potential) < need + 1:
        return _abstain("insufficient_potential_savings")
    if any(_number(obs["budgets"].get(k, 0)) < _number(cost[k]) for k in ("energy", "compute", "influence")):
        return _abstain("insufficient_fuel")
    if offer["available"] is True:
        proposal = ActionProposal(action="CONSTRUCT", arguments={"class": "workshop"})
        reason = "build_workshop"
    elif offer["available"] is False:
        held = sum(_number(lot["amount"]) for lot in obs["material_lots"])
        proposal = harvest_proposal(obs, need - held, cost)
        if proposal is None:
            return _abstain("no_affordable_supply")
        reason = "gather_materials"
    else:
        return _abstain("invalid_offer")
    action = validate_proposal(proposal, to_observation(obs), ClientPolicy(allowed_actions=[proposal.action]))
    expected = {**proposal.arguments, "operation": proposal.action}
    if proposal.target_id:
        expected["entity_id"] = proposal.target_id
    if action.arguments != expected or action.command != ("COMMIT" if proposal.target_id else "BUILD"):
        return _abstain("sdk_mismatch")
    request_id = "workshop." + hashlib.sha256(json.dumps([key, expected], sort_keys=True).encode()).hexdigest()[:32]
    return {"request_id": request_id, "proposal": {"command": action.command, "arguments": expected},
            "reason": reason, "potential_savings": len(potential)}


def decide(data):
    try:
        return _decide(data)
    except (NoemaError, KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return _abstain("invalid_input")


if __name__ == "__main__":
    run_stdio(decide)
