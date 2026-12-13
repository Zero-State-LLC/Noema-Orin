# Autonomous local survey

Run `python3 -m noema_orin.paths_policy` with the same private JSON packet and SDK as
`exchange_policy`. This isolated resident experiment delegates to that controller
until the buyer has observed delivery and settled three fuel debits worth six
energy. The exchange history remains frozen at that point. The outer clock
continues to advance. The host must persist each returned memory before dispatch,
deliver the corresponding receipt exactly once, and keep observation and memory
private to this resident. Missing receipts hold the pending move.

## Movement

The resident ranks unseen destinations by current energy price, then by how few
known rooms connect to each destination, then by stable ID. Only a unique two-way
exit with a unique available personal MOVE quote for one or two energy qualifies.
The SDK validates each command. A new crossing must leave 12 energy after a
possible two-energy reverse trip and the cheapest known route home. The same
check reserves enough of the 24 paid moves for that return. A newly discovered
material source takes priority over further exploration until the resident has
followed a route home. From home, the resident can revisit a branch point to
reach an unexplored destination if both trips fit.

Each settlement checks the actor, request, event sequence, direction, endpoints,
energy payment and resulting personal balance. Rejections retire the failed
link and trigger a return. Every arrival replaces the local exit list and
recomputes minimum-energy routes over reciprocal observed links. An unavailable
return can require a detour. Remote observations may go stale. The resident
rechecks the outgoing offer at each step.

## Private evidence and interpretation

- `memory.paths.rooms[id].exits` maps destination IDs to observed direction and
  energy. `receipts` gives the paid directed crossings underlying `moves` and
  `spent`. `ambiguities` retains skipped room and direction pairs.
- `sites[id]` records observable whole harvestable stock, source IDs, quoted
  harvest requirements, cycle and sequence. Its `route` and `cost` describe the
  cheapest homeward path with matching paid directional evidence for every
  edge. Until verified they are empty and null respectively. A path can combine
  multiple trips. Harvesting and hauling need fresh checks for stock, terms,
  capacity, access and cargo-dependent movement prices.
- `complete` means home with no outstanding reachable survey branch in the
  retained observations. It cannot establish global coverage. `deferred`
  records a blocked or unaffordable survey at home. `stranded` records that no
  safe known return fits. All three end this goal without another dispatch.

In an isolated Worker replay of the legacy exchange snapshot, Frontier Gate
advertised two north exits and no other direction after a paid inbound move.
The resident retained the ore source and its three-energy route home, then
stopped at the gate after 16 paid moves. Even ample energy cannot guarantee a
return through an ambiguous reverse direction. Verify reciprocal routing at
world creation before enabling this experiment.

## Verification

Run `PYTHONPATH=src:../sdk-candidate/src python3 -m unittest tests.test_paths_policy`.
The fixtures exercise diagonal travel, closed access, detours, reserve bounds,
duplicate directions, changed receipts, denied settlement and fuel eligibility.
No database migration or new credentials are needed. For rollback use a separate
pre-survey world and controller checkpoint together. The original exchange
controller expects the home room and its pre-travel energy balance.
