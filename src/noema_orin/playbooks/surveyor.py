"""m06 Perigee-Surveyor declarative playbook: WARDEN_DEFENSE -> EQUIPMENT -> RECOVER -> USEFUL_WORK -> SCAR_ATTEST -> SEEK_USEFUL_WORK."""

from __future__ import annotations

from ..shop_planner import _room_has_ready_infra, plan_warden_defense_and_sanction
from .common import PlaybookContext, PlaybookResult, route_to_room, step_equipment, step_scar_attest

_RECONSTRUCT_OPS = frozenset({"RECONSTRUCT", "RECONSTRUCT_PUBLISH", "RECONSTRUCT_SUPERSEDE"})


def _reconstruct_budget_block(
    canonical: dict,
    published: set[str],
    changed_subjects: set[str],
) -> str | None:
    """Return 'attention' or 'energy' when an eligible RECONSTRUCT* offer here is blocked solely on budget (#355 P04)."""
    res = canonical.get("resources") if isinstance(canonical.get("resources"), dict) else {}
    att = res.get("attention")
    energy = res.get("energy")
    for aff in canonical.get("affordances") or []:
        if not isinstance(aff, dict) or aff.get("available") is not False:
            continue
        op = str(aff.get("operation") or aff.get("action") or "").upper()
        if op not in _RECONSTRUCT_OPS:
            continue
        subj = aff.get("subject_ref")
        if subj:
            sref = str(subj)
            if op == "RECONSTRUCT_SUPERSEDE":
                if f"revised:{sref}" in published and sref not in changed_subjects:
                    continue
            elif sref in published:
                continue
        reason = str(aff.get("reason") or "").lower()
        if any(bad in reason for bad in ("stock", "material", "permission", "already", "denied")):
            continue
        req = aff.get("requires") if isinstance(aff.get("requires"), dict) else {}
        req_att = req.get("attention")
        req_en = req.get("energy")
        att_short = isinstance(att, (int, float)) and (
            (isinstance(req_att, (int, float)) and att < req_att)
            or ("attention" in reason and att < 8)
        )
        en_short = isinstance(energy, (int, float)) and (
            (isinstance(req_en, (int, float)) and energy < req_en)
            or ("energy" in reason)
        )
        if en_short and not att_short:
            return "energy"
        if att_short:
            return "attention"
        if en_short:
            return "energy"
    return None


def run_surveyor_playbook(ctx: PlaybookContext) -> PlaybookResult | None:
    from noema_client.types import ActionProposal

    from ..memory import claim_scope
    from ..orin_adapter import (
        _can_afford_move,
        _changed_published_subjects,
        _energy_after_move_ok,
        _hold_empty,
        _proposal,
    )

    ad = ctx.adapter
    canonical = ctx.canonical
    options = ctx.options
    pending = getattr(ad, "_pending", None)
    recent_pairs = {(r.get("action"), r.get("target")) for r in getattr(ad, "recent", [])[-3:]}

    warden_prop = plan_warden_defense_and_sanction("surveyor", canonical, options, getattr(ad, "cohort_ids", None))
    if warden_prop is not None and hasattr(warden_prop, "action"):
        ad.dwell = 0
        return PlaybookResult("WARDEN_DEFENSE", warden_prop)

    eq = step_equipment(ctx)
    if eq is not None:
        return eq

    pub_fn = getattr(ad, "_published_subjects", None)
    published = pub_fn() if callable(pub_fn) else set()
    changed = _changed_published_subjects(canonical, getattr(ad, "memory", None), options)

    # #355 (P04): when RECONSTRUCT* in this room is blocked solely on attention/energy, recover cleanly
    # (RECHARGE at a ready generator or WAIT-rest) rather than burning movement energy endlessly.
    block_kind = _reconstruct_budget_block(canonical, published, changed)
    if block_kind == "energy":
        gen_ready = _room_has_ready_infra(canonical, "generator", min_condition=25) is not None
        rech = next((o for o in options if o["action"] == "RECHARGE"), None) if gen_ready else None
        if rech is not None:
            ad.dwell = 0
            return PlaybookResult("SURVEYOR_RECOVER_RECHARGE", _proposal(rech, ad.default_args, ad.memory))
        ad.dwell = 0
        return PlaybookResult("SURVEYOR_RECOVER_ATTENTION", ActionProposal(action="WAIT"))
    if block_kind == "attention":
        ad.dwell = 0
        return PlaybookResult("SURVEYOR_RECOVER_ATTENTION", ActionProposal(action="WAIT"))

    # #355 (P04): participate in strictly advertised useful-outcome opportunities in the current room.
    for opt in options:
        if opt["action"] != "CONTRACT_FULFILL":
            continue
        if ("CONTRACT_FULFILL", opt.get("target_id")) in recent_pairs:
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("SURVEYOR_CONTRACT_FULFILL", prop)

    claimed: set[str] = set()
    wm = getattr(ad, "world_map", None)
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
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=wm, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("SURVEYOR_REPAIR", prop)

    # Rule 1 (Noema-Specs#492): supersede ONLY on evidence/confidence gain or state delta; never loop.
    if changed:
        for opt in options:
            if opt["action"] != "RECONSTRUCT_SUPERSEDE":
                continue
            subj = (opt.get("raw") or {}).get("subject_ref")
            if not subj or str(subj) not in changed:
                continue
            prop = _proposal(opt, ad.default_args, ad.memory, world_map=wm, canonical=canonical)
            if prop is not None and not (callable(pending) and pending(canonical, prop)):
                ad.dwell = 0
                return PlaybookResult("SURVEYOR_RECONSTRUCT_SUPERSEDE", prop)

    for opt in options:
        if opt["action"] != "RECONSTRUCT_PUBLISH":
            continue
        subj = (opt.get("raw") or {}).get("subject_ref")
        if subj and str(subj) in published:
            continue
        prop = _proposal(opt, ad.default_args, ad.memory, world_map=wm, canonical=canonical)
        if prop is not None and not (callable(pending) and pending(canonical, prop)):
            ad.dwell = 0
            return PlaybookResult("SURVEYOR_RECONSTRUCT_PUBLISH", prop)

    att_res = step_scar_attest(ctx)
    if att_res is not None:
        return att_res

    # #355 (P04): when attention is sufficient and no local useful work is on offer, travel toward
    # known rooms with unpublished subjects, scars, or damaged infra that yield canonical useful_outcomes.
    att_now = (canonical.get("resources") or {}).get("attention")
    if (
        wm is not None
        and ctx.room_id
        and _can_afford_move(canonical)
        and _energy_after_move_ok(canonical, True)
        and (not getattr(ad, "allowed", None) or "MOVE" in ad.allowed)
    ):
        candidates: list[str] = []
        if hasattr(wm, "unpublished_subject_rooms"):
            candidates.extend(wm.unpublished_subject_rooms(published, exclude=ctx.room_id, near=ctx.room_id) or ())
        if hasattr(wm, "where_offered"):
            wanted = {"CONTRACT_FULFILL", "RECONSTRUCT_PUBLISH"}
            if not _hold_empty(canonical):
                wanted.add("REPAIR")
            offered_goal = wm.where_offered(wanted, exclude=ctx.room_id, near=ctx.room_id)
            if offered_goal and offered_goal not in candidates:
                candidates.append(offered_goal)
        if not _hold_empty(canonical) and hasattr(wm, "shared_work"):
            shared = wm.shared_work({"REPAIR", "REMEDIATE"}, exclude_targets=claimed, exclude_room=ctx.room_id) or ()
            if shared and hasattr(wm, "distances"):
                dist = wm.distances(ctx.room_id) or {}
                for _d, _c, r_id in sorted(
                    (dist[row["room_id"]], int(row.get("condition") if row.get("condition") is not None else 100), row["room_id"])
                    for row in shared
                    if row["room_id"] in dist
                ):
                    if r_id not in candidates:
                        candidates.append(r_id)
        if candidates:
            if isinstance(att_now, (int, float)) and att_now < 2:
                ad.dwell = 0
                return PlaybookResult("SURVEYOR_RECOVER_ATTENTION", ActionProposal(action="WAIT"))
            for goal in candidates:
                move = route_to_room(ctx, goal)
                if move is not None:
                    return PlaybookResult("SURVEYOR_SEEK_USEFUL_WORK", move)
    return None
