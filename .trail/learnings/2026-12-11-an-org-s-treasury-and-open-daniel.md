---
title: "An org's treasury and open contracts are visible only in part to each member, so the fleet shares what it sees"
author: Daniel
date: 2026-12-11
branch: fix/civic-contract-shared-treasury
id: l-8503e415
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/handoff/NEXT.md
  - src/noema_orin/memory.py
  - src/noema_orin/orin_adapter.py
  - src/noema_orin/playbooks/founder.py
  - src/noema_orin/shop_planner.py
---

## Decided
The founder and speaker read the org treasury level and the org's open contracts from what any fleet member last saw (D-155). The engine shows the treasury to some members only, and each observation lists only the current room's contracts, while the engine's rules (escrow from the treasury, a cap of 3 open contracts per org) apply org-wide.

## Tried and ruled out
- Reading a missing `treasury` key as an empty treasury. That silently blocked every contract post by the founder and speaker. They are allowed to post; they just can't see the vault.
- Sharing only the treasury level. With per-room contract lists, the founder and speaker would each post into rooms that look empty and then retry a refused post every turn, because a refusal releases the one-shot.
- Blaming the model for unchosen useful verbs. The role playbooks choose almost every turn. TRADE, CONTRACT_POST and ORG_OFFICE_ACT are planner-only, and every offered agreement peer was already agreed.

## Watch out
- Before gating on a field of the observation, check that this member's view carries it at all. Count turns where the key is absent, not only where it is zero.
- Unknown or stale shared levels must stay empty (fail closed). The age limit is in world sequences, about 229 an hour on 2026-12-10.
- Never open the live shared map.db from a diagnostic. Opening it creates tables. Replay with a stub instead.

In the code: src/noema_orin/memory.py `observe_org_vaults`, `org_vault`, `observe_org_contracts`, `open_org_contracts`; src/noema_orin/shop_planner.py `org_treasury`, `org_open_contracts`, `ORG_VAULT_MAX_AGE`; tests/test_shared_org_vault_355.py.
