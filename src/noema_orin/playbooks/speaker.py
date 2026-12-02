"""m05 Cantor-Speaker declarative playbook: EQUIPMENT -> CIVIC/CONTRACT WORK -> PUBLISH_NOTICE -> BOARD_DIGEST -> HERALD_PATROL -> SCAR_ATTEST -> SEEK_CIVIC_WORK."""

from __future__ import annotations

from .common import PlaybookContext, PlaybookResult, route_to_room, step_equipment, step_scar_attest


def _speaker_org_id(canonical: dict, options: list[dict]) -> str | None:
    from ..planner import home_org

    home = home_org(canonical)
    if home:
        return home
    for opt in options:
        if opt.get("action") in ("ORG_OFFICE_ACT", "CONTRACT_POST"):
            args = opt.get("arguments") or {}
            raw = opt.get("raw") or {}
            for cand in (args.get("org_id"), raw.get("org_id"), opt.get("target_id")):
                if isinstance(cand, str) and cand.startswith("org."):
                    return cand
    orgs = [o for o in (canonical.get("organizations") or []) if isinstance(o, dict) and o.get("org_id")]
    officer = next((str(o["org_id"]) for o in orgs if str(o.get("my_role") or "").lower() in ("founder", "officer")), None)
    if officer:
        return officer
    return str(orgs[0]["org_id"]) if orgs else None


def _is_org_officer(canonical: dict, org_id: str | None) -> bool:
    if not org_id:
        return False
    for org in canonical.get("organizations") or []:
        if isinstance(org, dict) and org.get("org_id") == org_id:
            return str(org.get("my_role") or "").lower() in ("founder", "officer")
    return False


def run_speaker_playbook(ctx: PlaybookContext) -> PlaybookResult | None:
    from noema_client.types import ActionProposal

    from ..orin_adapter import _can_afford_move, _proposal, grounded_market_and_contract_digest
    from ..planner import home_org
    from ..shop_planner import (
        is_governance_only_office_act,
        matching_governance_office_act_option,
        plan_civic_contract,
        plan_founder_governance_and_commemorate,
        storefront_room,
    )

    ad = ctx.adapter
    canonical = ctx.canonical
    options = ctx.options
    pending = getattr(ad, "_pending", None)

    eq = step_equipment(ctx)
    if eq is not None:
        return eq

    # #355 (Noema-Specs#492) + P01 (Noema#1040): institution notices stay NOT_COMPUTABLE. Prioritize
    # eligible advertised civic/governance or contract work, strictly matching org/office/target and
    # never misusing a notice-only ORG_OFFICE_ACT to submit a governance rule.
    org_id = _speaker_org_id(canonical, options)
    officer_orgs = [
        str(o["org_id"])
        for o in (canonical.get("organizations") or [])
        if isinstance(o, dict) and o.get("org_id") and _is_org_officer(canonical, str(o["org_id"]))
    ]
    if org_id and org_id in officer_orgs:
        officer_orgs = [org_id] + [oid for oid in officer_orgs if oid != org_id]
    for gov_org in officer_orgs:
        matched = matching_governance_office_act_option(canonical, gov_org, options)
        if matched is None:
            continue
        gov_opt, _office_id, _target_id = matched
        gov_prop = plan_founder_governance_and_commemorate(
            canonical, gov_org, ad.memory, [gov_opt], pending=pending
        )
        if gov_prop is not None and getattr(gov_prop, "action", None) == "ORG_OFFICE_ACT":
            ad.dwell = 0
            return PlaybookResult("SPEAKER_GOVERNANCE", gov_prop)

    for opt in options:
        if opt["action"] != "CONTRACT_FULFILL":
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("SPEAKER_CONTRACT_FULFILL", prop)

    contract_opt = next((o for o in options if o["action"] == "CONTRACT_POST"), None)
    if contract_opt is not None and org_id:
        c_prop = plan_civic_contract("speaker", canonical, org_id, world_map=ad.world_map)
        if c_prop is not None and getattr(c_prop, "action", None) == "CONTRACT_POST":
            c_prop.target_id = contract_opt.get("target_id")
            if not (callable(pending) and pending(canonical, c_prop)):
                ad.dwell = 0
                return PlaybookResult("SPEAKER_CONTRACT_POST", c_prop)

    for opt in options:
        if opt["action"] != "AGREEMENT_FORM":
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("SPEAKER_AGREEMENT", prop)

    notice = next(
        (
            o for o in options
            if o["action"] == "ORG_OFFICE_ACT"
            and not is_governance_only_office_act(o)
            and str((o.get("raw") or {}).get("authority_profile") or "PUBLISH_NOTICE") == "PUBLISH_NOTICE"
        ),
        None,
    )
    if notice is not None and "MESSAGE" in ad.verbs and "ORG_CREATE" not in ad.verbs:
        # D-093: the engine keeps one notice per room and drops it after a cycle; a second post in the same room
        # and cycle only overwrites the first (34 of m05's 130 notices).
        slot = (ctx.room_id, canonical.get("cycle"))
        fresh = slot[1] is None or getattr(ad, "_notice_slot", None) != slot
        p = _proposal(notice, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical) if fresh else None
        if p is not None:
            ad.dwell = 0
            ad._notice_slot = slot
            return PlaybookResult("PUBLISH_NOTICE", p)

    if ad._social_outreach_ready():
        board_opt = next((o for o in options if o["action"] == "BOARD"), None)
        if board_opt is not None and ad.world_map is not None:
            digest_txt = grounded_market_and_contract_digest(ad.memory, ad.world_map, canonical, org_name="Reach Compact")
            if digest_txt:
                ad.dwell = 0
                return PlaybookResult(
                    "BOARD_DIGEST",
                    ActionProposal(action="BOARD", target_id=board_opt.get("target_id"), arguments={"text": digest_txt}),
                )
        shop = storefront_room(ad.world_map, home_org(canonical))
        if (
            ad.world_map is not None
            and ctx.room_id
            and ctx.room_id != shop
            and not ad.world_map.observed_listings(room_id=shop)
        ):
            move = route_to_room(ctx, shop)
            if move is not None:
                return PlaybookResult("HERALD_REFRESH_EXCHANGE", move)

    att = step_scar_attest(ctx)
    if att is not None:
        return att

    # #355: when idle here (no fresh notice, digest, attest, or local civic/contract work),
    # move toward a known room with eligible civic/contract work instead of stalling on WAIT.
    if (
        ad.world_map is not None
        and ctx.room_id
        and _can_afford_move(canonical)
        and (not ad.allowed or "MOVE" in ad.allowed)
    ):
        goal = ad.world_map.where_offered(
            {"CONTRACT_FULFILL", "CONTRACT_POST", "AGREEMENT_FORM"},
            exclude=ctx.room_id,
            near=ctx.room_id,
        )
        if goal is None and hasattr(ad.world_map, "scarred_rooms"):
            scarred = ad.world_map.scarred_rooms(exclude=ctx.room_id, near=ctx.room_id)
            goal = scarred[0] if scarred else None
        if goal is None and hasattr(ad.world_map, "shared_work"):
            shared = ad.world_map.shared_work({"REPAIR"}, exclude_room=ctx.room_id)
            if shared:
                dist = ad.world_map.distances(ctx.room_id)
                reach = sorted((dist[row["room_id"]], row["room_id"]) for row in shared if row["room_id"] in dist)
                goal = reach[0][1] if reach else None
        if goal:
            move = route_to_room(ctx, goal)
            if move is not None:
                return PlaybookResult("SPEAKER_SEEK_CIVIC_WORK", move)
    return None
