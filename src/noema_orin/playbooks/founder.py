"""m01 Aphelia-Founder playbook: WELCOME -> EQUIPMENT -> COMMEMORATE -> CIVIC_CONTRACT -> CONTRACT_FULFILL -> AGREEMENT -> REPAIR -> EXCHANGE -> SEEK_CIVIC_WORK."""

from __future__ import annotations

from ..planner import home_org
from ..shop_planner import (
    founder_needs_exchange_visit,
    plan_civic_contract,
    plan_founder_governance_and_commemorate,
)
from .common import PlaybookContext, PlaybookResult, route_to_room, step_equipment


def run_founder_playbook(ctx: PlaybookContext) -> PlaybookResult | None:
    from ..memory import claim_scope
    from ..orin_adapter import _can_afford_move, _hold_empty, _proposal

    ad = ctx.adapter
    canonical = ctx.canonical
    options = ctx.options
    pending = getattr(ad, "_pending", None)
    recent_pairs = {(r.get("action"), r.get("target")) for r in getattr(ad, "recent", [])[-3:]}

    welcome = ad._welcome(canonical, options) if "ORG_CREATE" in ad.verbs else None
    if welcome is not None:
        return PlaybookResult("WELCOME_NEWCOMER", welcome)
    eq = step_equipment(ctx)
    if eq is not None:
        return eq

    home_id = home_org(canonical)
    # Unattended governance publication stays strictly paused (#362); commemoration remains active.
    lore_prop = plan_founder_governance_and_commemorate(
        canonical, home_id, ad.memory, options, pending=pending
    )
    if lore_prop is not None and hasattr(lore_prop, "action"):
        ad.dwell = 0
        return PlaybookResult("COMMEMORATE", lore_prop)

    contract_prop = plan_civic_contract("founder", canonical, home_id, world_map=ad.world_map)
    if contract_prop is not None and hasattr(contract_prop, "action"):
        contract_opt = next((o for o in options if o.get("action") == "CONTRACT_POST"), None)
        if contract_opt is not None and contract_opt.get("target_id") is not None:
            contract_prop.target_id = contract_opt.get("target_id")
        if not (callable(pending) and pending(canonical, contract_prop)):
            ad.dwell = 0
            return PlaybookResult("CIVIC_CONTRACT", contract_prop)

    # #355 M3: while governance publication stays paused (#362), reliably progress toward settled
    # CONTRACT_FULFILL, AGREEMENT_FORM, or REPAIR when advertised rather than idling.
    for opt in options:
        if opt["action"] != "CONTRACT_FULFILL":
            continue
        if ("CONTRACT_FULFILL", opt.get("target_id")) in recent_pairs:
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("FOUNDER_CONTRACT_FULFILL", prop)

    pub_fn = getattr(ad, "_published_subjects", None)
    published = pub_fn() if callable(pub_fn) else set()
    for opt in options:
        if opt["action"] != "AGREEMENT_FORM":
            continue
        raw = opt.get("raw") or {}
        peer = str(raw.get("player_id") or opt.get("target_id") or "")
        if peer and f"agreement:{peer}" in published:
            continue
        if ("AGREEMENT_FORM", opt.get("target_id")) in recent_pairs:
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("FOUNDER_AGREEMENT", prop)

    wm = getattr(ad, "world_map", None)
    claimed: set[str] = set()
    if (
        not getattr(ad, "independent_mode", False)
        and wm is not None
        and ctx.seq is not None
        and hasattr(wm, "active_claims")
    ):
        scope = claim_scope(canonical)
        claimed = set(
            wm.active_claims(
                int(ctx.seq),
                exclude_member=getattr(ad, "self_id", None),
                **({"scope": scope} if scope else {}),
            )
            or {}
        )

    for opt in options:
        if opt["action"] not in ("REPAIR", "COMMIT.REPAIR"):
            continue
        tid = str(opt.get("target_id") or "")
        if tid and tid in claimed:
            continue
        if (opt["action"], opt.get("target_id")) in recent_pairs:
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=wm, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("FOUNDER_REPAIR", prop)

    if founder_needs_exchange_visit(canonical, home_id, wm):
        move = route_to_room(ctx, "room.civic-exchange")
        if move is not None:
            return PlaybookResult("RETURN_EXCHANGE", move)

    # #355 M3: when no local contract/agreement/repair work is offered, move toward a known room
    # advertising eligible civic work instead of idling.
    if (
        wm is not None
        and ctx.room_id
        and _can_afford_move(canonical)
        and (not getattr(ad, "allowed", None) or "MOVE" in ad.allowed)
    ):
        allowed = getattr(ad, "allowed", None)
        wanted: set[str] = {"CONTRACT_FULFILL", "AGREEMENT_FORM"}
        # #355 (S24): never route out of room.civic-exchange solely for CONTRACT_POST (which
        # would immediately ping-pong back via RETURN_EXCHANGE), and do not seek CONTRACT_POST
        # anywhere when org open_contracts are already saturated (>= 2), compute < 1, or unfunded.
        if home_id and ctx.room_id != "room.civic-exchange":
            res = canonical.get("resources") if isinstance(canonical.get("resources"), dict) else {}
            open_org = [
                c for c in (canonical.get("open_contracts") or [])
                if isinstance(c, dict) and c.get("org_id") == home_id
            ]
            org = next(
                (o for o in (canonical.get("organizations") or []) if isinstance(o, dict) and o.get("org_id") == home_id),
                None,
            )
            treasury = (org or {}).get("treasury") if isinstance((org or {}).get("treasury"), dict) else {}
            funded = int(treasury.get("storage") or 0) >= 2 or int(treasury.get("energy") or 0) >= 6
            if int(res.get("compute") or 0) >= 1 and len(open_org) < 2 and funded:
                wanted.add("CONTRACT_POST")
        can_repair = (not allowed or "REPAIR" in allowed) and not _hold_empty(canonical)
        if can_repair:
            wanted.add("REPAIR")
        if allowed:
            wanted &= set(allowed)
        goal = wm.where_offered(wanted, exclude=ctx.room_id, near=ctx.room_id) if (wanted and hasattr(wm, "where_offered")) else None
        if goal is None and can_repair and hasattr(wm, "shared_work"):
            shared = wm.shared_work({"REPAIR"}, exclude_targets=claimed, exclude_room=ctx.room_id) or ()
            if shared and hasattr(wm, "distances"):
                dist = wm.distances(ctx.room_id) or {}
                reach = sorted(
                    (dist[row["room_id"]], int(row.get("condition") if row.get("condition") is not None else 100), row["room_id"])
                    for row in shared
                    if row["room_id"] in dist
                )
                goal = reach[0][2] if reach else None
        if goal:
            move = route_to_room(ctx, goal)
            if move is not None:
                return PlaybookResult("FOUNDER_SEEK_CIVIC_WORK", move)
    return None
