"""m02 Tallow-Quartermaster declarative playbook: EQUIPMENT -> STOREFRONT -> SUPPLY -> STALL/WORK -> BUILD -> FALLOW_HARVEST."""

from __future__ import annotations

from ..planner import home_org
from ..shop_planner import (
    _room_has_ready_infra,
    can_fulfill_trade_listing,
    craft_option_has_materials,
    find_damaged_barter_stall_room,
    plan_quartermaster_shop,
    quartermaster_needs_shop_visit,
    storefront_room,
)
from .common import PlaybookContext, PlaybookResult, route_to_room, step_equipment


def _room_damaged_barter_stall(canonical: dict) -> dict | None:
    loc = canonical.get("location") or {}
    for ent in loc.get("entities") or canonical.get("entities") or []:
        if not isinstance(ent, dict) or not ent.get("entity_id") or ent.get("in_progress"):
            continue
        cls = str(ent.get("infra_type") or "").strip().lower()
        lbl = str(ent.get("label") or "").strip().lower().replace("-", "_")
        if cls != "barter_stall" and "barter_stall" not in lbl:
            continue
        cond = ent.get("condition")
        if cond is not None and int(cond) < 25:
            return ent
    return None


def run_quartermaster_playbook(ctx: PlaybookContext) -> PlaybookResult | None:
    from noema_client.types import ActionProposal

    from ..orin_adapter import (
        _can_afford_move,
        _can_supply,
        _needs_supply,
        _proposal,
        _toward_needy_custodian,
        _treasury_build_waiting,
        _vault_harvest_amount,
        _vault_storage,
        _wait_refuels,
    )

    ad = ctx.adapter
    canonical = ctx.canonical
    options = ctx.options
    pending = getattr(ad, "_pending", None)
    recent_pairs = {(r.get("action"), r.get("target")) for r in getattr(ad, "recent", [])[-3:]}

    eq = step_equipment(ctx)
    if eq is not None:
        return eq

    shop_prop = plan_quartermaster_shop(canonical, ctx.knobs, recent_actions=getattr(ad, "recent", None))
    if shop_prop is not None and hasattr(shop_prop, "action"):
        ad.dwell = 0
        return PlaybookResult("STOREFRONT", shop_prop)

    # D-092: serve a colocated peer with recorded need before walking anywhere. m02 walked to the custodian
    # (SEEK_CUSTODIAN), arrived with SUPPLY on offer, and RETURN_STOREFRONT pulled it straight back.
    custodian = ad.role_handles.get("custodian")
    served = {r.get("target") for r in getattr(ad, "recent", [])[-10:] if r["action"] == "SUPPLY"}
    for o in options:
        if "SUPPLY" in ad.verbs and o["action"] == "SUPPLY" and o.get("target_id") not in served:
            if _needs_supply(o, custodian, ad.world_map, ad.cohort_ids):
                ok_sup, sup_amt = _can_supply(o, canonical, world_map=ad.world_map)
                if ok_sup:
                    ad.dwell = 0
                    p = _proposal(o, ad.default_args, ad.memory)
                    if p is not None:
                        p.arguments = {**(p.arguments or {}), "amount": sup_amt}
                        # Relationship evidence belongs to confirmed submission outcomes.
                    return PlaybookResult("SUPPLY_PEER", p)

    home_id = home_org(canonical)
    treasury_floor = ad._effective_treasury_floor()
    has_ready_stall = _room_has_ready_infra(canonical, "barter_stall", min_condition=25) is not None

    if quartermaster_needs_shop_visit(canonical, ad.world_map, ctx.knobs, home_id):
        move = route_to_room(ctx, storefront_room(ad.world_map, home_id))
        if move is not None:
            return PlaybookResult("RETURN_STOREFRONT", move)

    # #355 (P04): when no ready barter_stall is in the current room, pursue advertised barter_stall
    # construction, damaged-stall remediation/routing, or eligible advertised CONTRACT_FULFILL /
    # CRAFT / TRADE fulfill affordances instead of spinning in zero-useful-outcome WAITs.
    if not has_ready_stall:
        # (b) Advertised, affordable CONSTRUCT for barter_stall in this room.
        for opt in options:
            if opt["action"] not in ("CONSTRUCT", "BUILD"):
                continue
            raw = opt.get("raw") or {}
            if str(raw.get("class") or "").strip().lower() != "barter_stall":
                continue
            if raw.get("acting_for") and _vault_storage(canonical) < treasury_floor:
                continue
            prop = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
            if prop is not None and not (callable(pending) and pending(canonical, prop)):
                ad.dwell = 0
                return PlaybookResult("CONSTRUCT_BARTER_STALL", prop)

        # (a) Local damaged barter_stall: repair directly if advertised, post a REPAIR_TARGET contract if
        # advertised and affordable, or route toward a known damaged stall room.
        dmg_here = _room_damaged_barter_stall(canonical)
        if dmg_here is not None:
            dmg_id = str(dmg_here["entity_id"])
            rep_opt = next(
                (o for o in options if o["action"] in ("REPAIR", "COMMIT.REPAIR") and o.get("target_id") == dmg_id),
                None,
            )
            if rep_opt is not None:
                prop = _proposal(rep_opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
                if prop is not None and not (callable(pending) and pending(canonical, prop)):
                    ad.dwell = 0
                    return PlaybookResult("REPAIR_BARTER_STALL", prop)
            c_opt = next((o for o in options if o["action"] == "CONTRACT_POST"), None)
            already_contracted = any(
                isinstance(c, dict)
                and str(c.get("status") or "OPEN") == "OPEN"
                and str(c.get("kind") or "") == "REPAIR_TARGET"
                and str(c.get("target_entity_id") or "") == dmg_id
                for c in (canonical.get("open_contracts") or [])
            )
            if c_opt is not None and not already_contracted and _vault_storage(canonical) >= 3:
                c_raw = c_opt.get("raw") or {}
                c_org = (
                    (c_opt.get("arguments") or {}).get("org_id")
                    or c_raw.get("org_id")
                    or home_id
                    or (c_opt.get("target_id") if str(c_opt.get("target_id") or "").startswith("org.") else None)
                )
                if c_org:
                    prop = ActionProposal(
                        action="CONTRACT_POST",
                        target_id=c_opt.get("target_id"),
                        arguments={
                            "org_id": str(c_org),
                            "contract_kind": "REPAIR_TARGET",
                            "entity_id": dmg_id,
                            "target_condition": 80,
                            "reward_resource": "storage",
                            "reward_amount": 3,
                        },
                    )
                    if not (callable(pending) and pending(canonical, prop)):
                        ad.dwell = 0
                        return PlaybookResult("CONTRACT_BARTER_STALL", prop)
        elif (
            ad.world_map is not None
            and ctx.room_id
            and _can_afford_move(canonical)
            and (not ad.allowed or "MOVE" in ad.allowed)
        ):
            can_help_dmg = (
                ("REPAIR" in (ad.allowed or set()))
                or ("CONTRACT_POST" in (ad.allowed or set()) and _vault_storage(canonical) >= 3)
            )
            if can_help_dmg:
                dmg_room = find_damaged_barter_stall_room(ad.world_map, home_id, exclude_room=ctx.room_id)
                if dmg_room:
                    move = route_to_room(ctx, dmg_room)
                    if move is not None:
                        return PlaybookResult("SEEK_DAMAGED_STALL", move)

    # #355 (S24): strictly advertised useful-outcome opportunities (CONTRACT_FULFILL -> CRAFT ->
    # TRADE fulfill) run even in a storefront room with a ready barter_stall once shop planning has
    # nothing to list/stock.
    for opt in options:
        if opt["action"] != "CONTRACT_FULFILL":
            continue
        if ("CONTRACT_FULFILL", opt.get("target_id")) in recent_pairs:
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("QUARTERMASTER_CONTRACT_FULFILL", prop)

    for opt in options:
        if opt["action"] != "CRAFT":
            continue
        if not craft_option_has_materials(opt, canonical):
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("QUARTERMASTER_CRAFT", prop)

    e_floor = ad._effective_energy_floor() if hasattr(ad, "_effective_energy_floor") else 2
    for opt in options:
        if opt["action"] != "TRADE":
            continue
        if not can_fulfill_trade_listing(opt, canonical, home_org_id=home_id, energy_floor=e_floor):
            continue
        if ("TRADE", opt.get("target_id")) in recent_pairs:
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("QUARTERMASTER_TRADE_FULFILL", prop)

    vault = next((o for o in options if "SUPPLY" in ad.verbs and o["action"] == "HARVEST" and (o.get("raw") or {}).get("acting_for")), None)
    tbuild = next(
        (
            o for o in options
            if "SUPPLY" in ad.verbs
            and o["action"] in ("CONSTRUCT", "BUILD")
            and (o.get("raw") or {}).get("acting_for")
            and str((o.get("raw") or {}).get("class") or "") in ad.builds
        ),
        None,
    )
    if tbuild is not None and _vault_storage(canonical) >= treasury_floor:
        ad.dwell = 0
        return PlaybookResult("TREASURY_BUILD", _proposal(tbuild, ad.default_args, ad.memory))
    if (
        "SUPPLY" in ad.verbs
        and _vault_storage(canonical) >= treasury_floor
        and _treasury_build_waiting(canonical, ad.builds, ad._built_classes())
        and _wait_refuels(canonical.get("resources") or {})
    ):
        ad.dwell = 0
        return PlaybookResult("WAIT_TREASURY_BUILD_FUEL", ActionProposal(action="WAIT"))

    fuel = ad._fuel_for_build(canonical, options) if "SUPPLY" in ad.verbs else None
    if fuel is not None:
        ad.dwell = 0
        return PlaybookResult("COLLECT_BUILD_FUEL", fuel)

    step = _toward_needy_custodian(canonical, custodian, ad.world_map) if "SUPPLY" in ad.verbs else None
    if step is not None and _can_afford_move(canonical):
        ad.dwell = 0
        return PlaybookResult("SEEK_CUSTODIAN", ActionProposal(action="MOVE", target_id=step))

    if vault is not None:
        scar_w = float(ctx.knobs.get("scar_avoidance_weight", 0.7))
        here_pressure = (
            ad.world_map.room_pressure_for(ctx.room_id)
            if ad.world_map is not None and ctx.room_id and hasattr(ad.world_map, "room_pressure_for")
            else 0.0
        )
        if (
            scar_w >= 0.5
            and here_pressure >= 3.0
            and ad.world_map is not None
            and _can_afford_move(canonical)
            and (not ad.allowed or "MOVE" in ad.allowed)
        ):
            better = (
                ad.world_map.low_pressure_offered(
                    {"HARVEST"},
                    exclude=ctx.room_id,
                    near=ctx.room_id,
                    pressure_weight=scar_w,
                    max_pressure=here_pressure,
                )
                if hasattr(ad.world_map, "low_pressure_offered")
                else None
            )
            if better:
                move = route_to_room(ctx, better)
                if move is not None:
                    return PlaybookResult("FALLOW_ROTATION", move)
        ad.dwell = 0
        p = _proposal(vault, ad.default_args, ad.memory)
        if p is not None:
            p.arguments = {**(p.arguments or {}), "amount": _vault_harvest_amount(vault, canonical)}
        return PlaybookResult("TREASURY_HARVEST", p)

    # Idle fallback when no local stall/supply/harvest work exists: seek known rooms with CONTRACT_FULFILL or CRAFT.
    if (
        not has_ready_stall
        and ad.world_map is not None
        and ctx.room_id
        and _can_afford_move(canonical)
        and (not ad.allowed or "MOVE" in ad.allowed)
        and hasattr(ad.world_map, "where_offered")
    ):
        goal = ad.world_map.where_offered({"CONTRACT_FULFILL", "CRAFT"}, exclude=ctx.room_id, near=ctx.room_id)
        if goal:
            move = route_to_room(ctx, goal)
            if move is not None:
                return PlaybookResult("QUARTERMASTER_SEEK_WORK", move)
    return None
