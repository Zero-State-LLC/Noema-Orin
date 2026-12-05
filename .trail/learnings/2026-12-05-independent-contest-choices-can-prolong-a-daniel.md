---
title: Independent contest choices can prolong a route recovery without any policy renewal timer
author: Daniel
date: 2026-12-05
branch: fix/explicit-unavailable-routes
id: l-cab82924
scope: repo
status: active
src: agent
touches:
  - src/noema_orin/roles.py
  - src/noema_orin/players.py
  - src/noema_orin/orin_adapter.py
---

## Decided
Diagnose access restrictions by joining model action provenance, canonical contest declarations/resolutions and each restriction ID. A new restriction from a fresh contest is not automatic renewal of an old expiry. Preserve independent-mode rights and hosted world authority during recovery; route-filter approval is not permission to disable contest actions.

## Tried and ruled out
The legacy DENY_ALWAYS tuple initially appeared inconsistent with Rivet declaring contests. Live m03 had --independent-mode, which explicitly lifts CONTEST_DECLARE and enables it in ClientPolicy. Thus this was not a deny-list bypass. Two model-selected access contests generated new restrictions as soon as a recovered WAIT committed the next cycle. Wall-clock waiting alone does not expire cycle-bound rules.

## Watch out
The installed model menu carries only action and label, with access labels such as Contest access contest · this room, not universal departure-denial consequences. This is a plausible contributor, not proof of intent. A successful action or advancing sequence does not prove a committed cycle or settled MOVE. Canonical last_seen_ms is absent, so wait markers alone cannot prove the live presence set.

In the code: src/noema_orin/roles.py deny_list/role_for; src/noema_orin/players.py build_policy/system_brief; src/noema_orin/orin_adapter.py _ask. In Noema Worker: actions.ts pushDeclare; world-actions.ts restrictionHits/isAccessDenied and ACCESS_CONTEST resolution. Read-only observations on 2026-12-05 found m03 model declarations126184/126188 atcycle24646, new DENY rules through24655 aftercycle24647. Earliest open cycle24656 absent additional restrictions.
