"""Opt-in civic stewardship using observed needs and existing affordances only.

The dispatcher owns activation. This runner never calls a model or creates an
agenda store, and never treats selecting a proposal as completing civic work.
"""
from __future__ import annotations

from .common import PlaybookContext, PlaybookResult
from ..strategy import observed_needs


def run_steward_playbook(ctx: PlaybookContext) -> PlaybookResult:
    from noema_client.types import ActionProposal
    from ..orin_adapter import _proposal
    from ..planner import home_org

    ad = ctx.adapter
    canonical = ctx.canonical
    allowed = getattr(ad, "allowed", frozenset())
    options = [o for o in ctx.options if isinstance(o, dict) and o.get("action") in allowed
               and (o.get("raw") or {}).get("available") is not False]
    needs = observed_needs(canonical)

    def choose(state, option):
        proposal = _proposal(option, getattr(ad, "default_args", {}), getattr(ad, "memory", None),
                             world_map=getattr(ad, "world_map", None), canonical=canonical)
        if proposal is not None and proposal.action in allowed:
            ad.dwell = 0
            return PlaybookResult(state, proposal)
        return None

    # Bootstrap through the same offered ORG_CREATE conversion as the founder.
    # _welcome only greets newcomers after an organization already exists.
    home = home_org(canonical)
    if not home:
        creation = next((o for o in options if o["action"] == "ORG_CREATE"), None)
        if creation is not None:
            result = choose("STEWARD_BOOTSTRAP", creation)
            if result:
                return result

    if "resource_recovery" in needs:
        # Existing conversion/harvest affordances contain the engine's costs and
        # targets. Never manufacture a recovery target or amount.
        for option in options:
            action = option["action"]
            raw = option.get("raw") or {}
            resource = raw.get("resource") or raw.get("resource_type")
            mode = raw.get("convert_mode")
            recovers = ((action == "RECHARGE" and "energy" in needs["resource_recovery"])
                        or (action == "HARVEST" and (resource or "storage") in needs["resource_recovery"])
                        or (action == "CONVERT" and ((mode == "compute" and "compute" in needs["resource_recovery"])
                                                     or (mode == "power" and "energy" in needs["resource_recovery"]))))
            if recovers:
                result = choose("STEWARD_RESOURCE_RECOVERY", option)
                if result:
                    return result

    resources = canonical.get("resources") or {}
    free_storage = resources.get("storage") if isinstance(resources, dict) else None
    empty_hold = type(free_storage) in (int, float) and free_storage >= 16
    for option in options:
        if not empty_hold and option["action"] == "REPAIR" and option.get("target_id") in needs.get("infrastructure_repair", ()):
            result = choose("STEWARD_REPAIR", option)
            if result:
                return result

    # Commission only a real observed defect or scar. Check the helper's actual
    # result too, since its historical fallback includes generic delivery work.
    contract_option = next((o for o in options if o["action"] == "CONTRACT_POST"
                            and o.get("target_id") in (None, home)), None)
    if home and contract_option and ("infrastructure_repair" in needs or "evidence_review" in needs):
        from ..shop_planner import plan_civic_contract
        proposal = plan_civic_contract("founder", canonical, home, world_map=getattr(ad, "world_map", None))
        args = getattr(proposal, "arguments", None) or {}
        justified = ((args.get("contract_kind") == "REPAIR_TARGET"
                      and args.get("entity_id") in needs.get("infrastructure_repair", ()))
                     or (args.get("contract_kind") == "ATTEST_ROOM" and "evidence_review" in needs))
        if proposal is not None and proposal.action == "CONTRACT_POST" and justified:
            converted = choose("STEWARD_COMMISSION", contract_option)
            if converted is not None:
                converted.proposal.target_id = proposal.target_id
                converted.proposal.arguments = dict(args)
                return converted

    # Review a vacancy, do not appoint someone or invent succession authority.
    for option in options:
        if option["action"] == "INSPECT" and option.get("target_id") in needs.get("office_continuity", ()):
            result = choose("STEWARD_OFFICE_REVIEW", option)
            if result:
                return result

    # Outreach needs an existing addressed message and a grounded text payload,
    # not a generic call to a language model or a fabricated relationship claim.
    if needs and getattr(ad, "_social_outreach_ready", lambda: False)():
        for option in options:
            raw = option.get("raw") or {}
            if option["action"] == "MESSAGE" and option.get("target_id") and raw.get("text"):
                result = choose("STEWARD_RELATION_OUTREACH", option)
                if result:
                    return result
    return PlaybookResult("STEWARD_OBSERVE", ActionProposal(action="WAIT"),
                          note="No actionable observed civic need within offered authority.")
