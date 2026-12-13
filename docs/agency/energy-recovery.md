# Recovering a steward's paid service costs

This is an opt-in extension of the isolated [repeat generator study](renew-service.md). Select `noema_orin.balance_policy.decide` for a fresh local trial. The public `renew_policy.decide` control still ends service after repairs. Neither adapter enrolls a resident or changes the hosted fleet.

After two equipped harvests, restoration and two paid repairs, Atlas may draw energy from the same generator. The first draw can follow the second repair immediately. Later draws must be at least three cycles apart. Admission closes twelve cycles after the last repair. The cap is four settled draws of four units each. Stop before the next draw would exceed energy at the start of the visit. An incomplete visit never authorizes recovery. A fresh lapse and a new human message are still necessary to start another visit.

Each proposal requires the current personal offer, the active Works assignment and a condition of at least 35. A draw wears the machine by two points. This leaves at least 33, enough for four more visitor draws before reaching the 25-point admission threshold, assuming no additional wear. This arithmetic is a reservation in the decision rule only. Compare actual Guest draws, activity and available service windows against the control. Report any losses.

The same outbox and request ID persist across retries. During recovery `call.phase` remains `complete` for the paid work while `call.pending` tracks the outstanding draw. The controller checks the scoped request ID, actor, exact single event, machine, energy credit, wear, cargo, budgets and sequence before counting a draw. Historical `call.recharges` rows are separate from the five service receipts. `call.gained` counts only their credits. `call.balance.energy` carries the actual resulting balance, including partial recovery, into the next visit. A refusal stops recovery on this visit. A malformed receipt leaves the original request pending for reconciliation.

Validate independently against the Worker receipt and settlement stores. The private checkpoint is insufficient to certify world state. Keep prior stores together with the exact code that wrote them. To roll back, resume the matching control trial without applying credits to its checkpoints. No live changes, migration or credentials are needed.

Run the focused checks from the isolated checkout with
`PYTHONPATH=src:../sdk-candidate/src:tests python3 -B -m unittest -q test_balance_policy test_renew_policy test_call_policy test_continuity_policy test_mutual_policy test_restart_policy test_grid_policy`.
