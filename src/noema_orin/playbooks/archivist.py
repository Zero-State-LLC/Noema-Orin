"""m04 Vellum-Archivist declarative playbook: FORENSICS -> EQUIPMENT -> FOSSIL_COMMEMORATE -> ATTENTION -> SUPERSEDE -> PUBLISH -> CIVIC_FALLBACK -> EVIDENCE_INSPECT -> SEEK_UNPUBLISHED_OR_CIVIC."""

from __future__ import annotations

from ..shop_planner import plan_warden_defense_and_sanction
from .common import PlaybookContext, PlaybookResult, route_to_room, step_equipment

_ARCHIVIST_PRIMARY_VERBS = frozenset({
    "RECONSTRUCT",
    "RECONSTRUCT_PUBLISH",
    "RECONSTRUCT_SUPERSEDE",
    "COMMEMORATE",
    "ATTEST",
    "INVESTIGATE",
    "CONTEST_DEFEND",
})

_ARCHIVIST_WORK_VERBS = _ARCHIVIST_PRIMARY_VERBS | frozenset({
    "CONTRACT_FULFILL",
    "REPAIR",
    "COMMIT.REPAIR",
})


def run_archivist_playbook(ctx: PlaybookContext) -> PlaybookResult | None:
    from noema_client.types import ActionProposal

    from ..memory import claim_scope
    from ..orin_adapter import _can_afford_move, _changed_published_subjects, _hold_empty, _proposal

    ad = ctx.adapter
    canonical = ctx.canonical
    options = ctx.options
    pending = getattr(ad, "_pending", None)
    recent_pairs = {(r.get("action"), r.get("target")) for r in getattr(ad, "recent", [])[-3:]}

    warden_prop = plan_warden_defense_and_sanction("archivist", canonical, options, getattr(ad, "cohort_ids", None))
    if warden_prop is not None and hasattr(warden_prop, "action"):
        ad.dwell = 0
        return PlaybookResult("WARDEN_FORENSICS", warden_prop)

    eq = step_equipment(ctx)
    if eq is not None:
        return eq

    if any(o["action"] == "COMMEMORATE" for o in options):
        commemorated = (
            {str(r[0]) for r in ad.memory.db.execute("SELECT text FROM facts WHERE kind='commemorated'").fetchall()}
            if ad.memory is not None
            else set()
        )
        for scar in canonical.get("scars") or []:
            if not isinstance(scar, dict) or not scar.get("scar_id"):
                continue
            sid = str(scar["scar_id"])
            if (scar.get("fossilized") or float(scar.get("strength") or 0.0) >= 0.85) and sid not in commemorated:
                # A fossil is observed, but commemorating it is still only proposed.
                proposal = ActionProposal(action="COMMEMORATE", target_id=sid, arguments={"scar_id": sid, "target_id": sid})
                if callable(pending) and pending(canonical, proposal):
                    continue
                ad.dwell = 0
                return PlaybookResult("COMMEMORATE_FOSSIL", proposal)

    att = (canonical.get("resources") or {}).get("attention")
    if isinstance(att, (int, float)) and att < 2:
        ad.dwell = 0
        return PlaybookResult("WAIT_ATTENTION", ActionProposal(action="WAIT"))

    # #355 (Noema-Specs#492 Rule 1): trigger RECONSTRUCT_SUPERSEDE when new evidence raises settled
    # confidence/fidelity, leaves Contested, or reflects a subject state delta (never loops on identical evidence).
    changed = _changed_published_subjects(canonical, getattr(ad, "memory", None), options)
    if changed:
        for opt in options:
            if opt["action"] != "RECONSTRUCT_SUPERSEDE":
                continue
            subj = (opt.get("raw") or {}).get("subject_ref")
            if not subj or str(subj) not in changed:
                continue
            proposal = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
            if proposal is None or (callable(pending) and pending(canonical, proposal)):
                continue
            ad.dwell = 0
            return PlaybookResult("SUPERSEDE_EVIDENCE_GAIN", proposal)

    pub_fn = getattr(ad, "_published_subjects", None)
    published = pub_fn() if callable(pub_fn) else set()

    # #355: deterministically publish advertised unpublished reconstructions before falling back.
    for opt in options:
        if opt["action"] != "RECONSTRUCT_PUBLISH":
            continue
        subj = (opt.get("raw") or {}).get("subject_ref")
        if subj and str(subj) in published:
            continue
        proposal = _proposal(opt, ad.default_args, ad.memory, world_map=ad.world_map, canonical=canonical)
        if proposal is None or (callable(pending) and pending(canonical, proposal)):
            continue
        ad.dwell = 0
        return PlaybookResult("ARCHIVIST_RECONSTRUCT_PUBLISH", proposal)

    has_primary_work_here = any(o["action"] in _ARCHIVIST_PRIMARY_VERBS for o in options)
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

    # #355 M3: when all local visible subjects are already published (no primary archival work here),
    # cleanly fall back to eligible advertised civic actions (CONTRACT_FULFILL, REPAIR) instead of idling.
    if not has_primary_work_here:
        for opt in options:
            if opt["action"] != "CONTRACT_FULFILL":
                continue
            if ("CONTRACT_FULFILL", opt.get("target_id")) in recent_pairs:
                continue
            proposal = _proposal(opt, ad.default_args, ad.memory, world_map=wm, canonical=canonical)
            if proposal is not None and not (callable(pending) and pending(canonical, proposal)):
                ad.dwell = 0
                return PlaybookResult("ARCHIVIST_CONTRACT_FULFILL", proposal)

        for opt in options:
            if opt["action"] not in ("REPAIR", "COMMIT.REPAIR"):
                continue
            tid = str(opt.get("target_id") or "")
            if tid and tid in claimed:
                continue
            if (opt["action"], opt.get("target_id")) in recent_pairs:
                continue
            proposal = _proposal(opt, ad.default_args, ad.memory, world_map=wm, canonical=canonical)
            if proposal is not None and not (callable(pending) and pending(canonical, proposal)):
                ad.dwell = 0
                return PlaybookResult("ARCHIVIST_REPAIR", proposal)

    # Reaching here means any local CONTRACT_FULFILL / REPAIR options were already claimed,
    # recently tried, or pending — do not let skipped civic offers stall EVIDENCE_INSPECT or routing.
    has_work_here = has_primary_work_here
    if isinstance(att, (int, float)) and att >= 4 and not has_work_here:
        seen = {r.get("target") for r in ad.recent[-ad._inspect_novelty_window():] if r["action"] == "INSPECT"}
        seen |= published
        inspected = getattr(ad, "_inspected_this_cycle", None)
        if callable(inspected):
            seen |= inspected(canonical)  # #426: at most one INSPECT per target per world cycle
        insp = next((o for o in options if o["action"] == "INSPECT" and o.get("target_id") not in seen), None)
        if insp is not None:
            ad.dwell = 0
            return PlaybookResult("EVIDENCE_INSPECT", _proposal(insp, ad.default_args, ad.memory))

    # #355: when all currently visible subjects are already published (no archivist work or unseen
    # inspect targets here), actively seek rooms with unpublished subjects, unvisited frontiers, or
    # eligible remote civic actions (CONTRACT_FULFILL / REPAIR) before falling back to revisit loops.
    if (
        not has_work_here
        and wm is not None
        and ctx.room_id
        and _can_afford_move(canonical)
        and (not getattr(ad, "allowed", None) or "MOVE" in ad.allowed)
    ):
        loc = canonical.get("location") or {}
        exits = {
            e.get("to_room_id"): e.get("direction")
            for e in loc.get("exits") or []
            if isinstance(e, dict) and e.get("to_room_id") and e.get("direction")
        }
        if exits:
            candidates: list[str] = []
            if hasattr(wm, "unpublished_subject_rooms"):
                candidates.extend(wm.unpublished_subject_rooms(published, exclude=ctx.room_id, near=ctx.room_id))
            if hasattr(wm, "unvisited_rooms"):
                candidates.extend(
                    r for r in wm.unvisited_rooms(exclude=ctx.room_id, near=ctx.room_id)
                    if r not in candidates
                )
            for goal in candidates:
                if goal in exits:
                    ad.dwell = 0
                    return PlaybookResult("SEEK_UNPUBLISHED_SUBJECT", ActionProposal(action="MOVE", target_id=exits[goal]))
                move = route_to_room(ctx, goal)
                if move is not None:
                    return PlaybookResult("SEEK_UNPUBLISHED_SUBJECT", move)

            # All reachable rooms' visible subjects are published and all known rooms visited:
            # seek eligible remote civic work (CONTRACT_FULFILL or unclaimed REPAIR) before revisiting.
            allowed = getattr(ad, "allowed", None)
            civic_verbs: set[str] = set()
            if not allowed or "CONTRACT_FULFILL" in allowed:
                civic_verbs.add("CONTRACT_FULFILL")
            can_repair = (not allowed or "REPAIR" in allowed) and not _hold_empty(canonical)
            if can_repair:
                civic_verbs.add("REPAIR")
            civic_goals: list[str] = []
            if civic_verbs and hasattr(wm, "where_offered"):
                offered = wm.where_offered(civic_verbs, exclude=ctx.room_id, near=ctx.room_id)
                if offered:
                    civic_goals.append(offered)
            if can_repair and hasattr(wm, "shared_work"):
                shared = wm.shared_work({"REPAIR"}, exclude_targets=claimed, exclude_room=ctx.room_id) or ()
                if shared and hasattr(wm, "distances"):
                    dist = wm.distances(ctx.room_id) or {}
                    for _d, _c, r_id in sorted(
                        (dist[row["room_id"]], int(row.get("condition") if row.get("condition") is not None else 100), row["room_id"])
                        for row in shared
                        if row["room_id"] in dist
                    ):
                        if r_id not in civic_goals:
                            civic_goals.append(r_id)
            for goal in civic_goals:
                if goal in exits:
                    ad.dwell = 0
                    return PlaybookResult("ARCHIVIST_SEEK_CIVIC_WORK", ActionProposal(action="MOVE", target_id=exits[goal]))
                move = route_to_room(ctx, goal)
                if move is not None:
                    return PlaybookResult("ARCHIVIST_SEEK_CIVIC_WORK", move)

            fallback_goal = wm.least_recent(sorted(exits))
            if fallback_goal in exits:
                ad.dwell = 0
                return PlaybookResult("SEEK_UNPUBLISHED_SUBJECT", ActionProposal(action="MOVE", target_id=exits[fallback_goal]))
    return None
