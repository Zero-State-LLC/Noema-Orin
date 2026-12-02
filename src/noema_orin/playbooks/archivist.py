"""m04 Vellum-Archivist declarative playbook: FORENSICS -> EQUIPMENT -> FOSSIL_COMMEMORATE -> ATTENTION -> SUPERSEDE -> EVIDENCE_INSPECT -> SEEK_UNPUBLISHED."""

from __future__ import annotations

from ..shop_planner import plan_warden_defense_and_sanction
from .common import PlaybookContext, PlaybookResult, route_to_room, step_equipment

_ARCHIVIST_WORK_VERBS = frozenset({
    "RECONSTRUCT",
    "RECONSTRUCT_PUBLISH",
    "RECONSTRUCT_SUPERSEDE",
    "COMMEMORATE",
    "ATTEST",
    "CONTRACT_FULFILL",
    "INVESTIGATE",
    "CONTEST_DEFEND",
})


def run_archivist_playbook(ctx: PlaybookContext) -> PlaybookResult | None:
    from noema_client.types import ActionProposal

    from ..orin_adapter import _can_afford_move, _changed_published_subjects, _proposal

    ad = ctx.adapter
    canonical = ctx.canonical
    options = ctx.options
    pending = getattr(ad, "_pending", None)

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

    has_work_here = any(o["action"] in _ARCHIVIST_WORK_VERBS for o in options)
    pub_fn = getattr(ad, "_published_subjects", None)
    published = pub_fn() if callable(pub_fn) else set()
    if isinstance(att, (int, float)) and att >= 4 and not has_work_here:
        seen = {r.get("target") for r in ad.recent[-ad._inspect_novelty_window():] if r["action"] == "INSPECT"}
        seen |= published
        insp = next((o for o in options if o["action"] == "INSPECT" and o.get("target_id") not in seen), None)
        if insp is not None:
            ad.dwell = 0
            return PlaybookResult("EVIDENCE_INSPECT", _proposal(insp, ad.default_args, ad.memory))

    # #355: when all currently visible subjects are already published (no archivist work or unseen
    # inspect targets here), actively seek rooms with unpublished subjects or unvisited rooms.
    wm = getattr(ad, "world_map", None)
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
            fallback_goal = wm.least_recent(sorted(exits))
            if fallback_goal in exits:
                ad.dwell = 0
                return PlaybookResult("SEEK_UNPUBLISHED_SUBJECT", ActionProposal(action="MOVE", target_id=exits[fallback_goal]))
    return None
