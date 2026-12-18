# #355: the quartermaster's isolation test, offline half (2026-12-18)

**Verdict.** The ordinary quartermaster policy takes a reachable, affordable, authoritative offer when one exists. A settled fulfilment then counts once, as `trade_completed`, in m02's own journal. So in this test, the soak's zero comes from what m02 held and was offered, not from the policy. The test also found two gaps in how the Controller counts trades. The owner had both fixed the same day (D-179, below).

- **Labels.**
  - Test results are `OBSERVED`: a local run with the CI-pinned noema-client 0.3.7 (`7c9cae9e`).
  - The control fixture is rebuilt from the aggregate counts in [SOAK-355-ROLE-LOOKS-2026-12-11.md](SOAK-355-ROLE-LOOKS-2026-12-11.md), so its likeness to the soak is `INFERRED`.
  - Engine facts are `OBSERVED` from Noema's source at `main` `239b5bd6`.
  - The gaps' effect on live counts is `NOT_COMPUTABLE` from aggregates.
- **What it is.** `tests/test_quartermaster_isolation_355.py`, 10 tests, offline, and `tests/test_trade_credit_355.py` for the fix. Each case runs `OrinAdapter.decide` with the quartermaster's role and the client's own policy. The settled turn then goes through `OutcomeJournal.note`, `reconcile` and `compute_useful_outcomes`, as the session loop does.
- **What it is not.** It contacts no world. The joined SDK and Worker run is not done: it needs an isolated-world attach (#4), which AGENTS.md leaves to the owner. That run would cover the supplier's settlement, the engine's resource accounting and replay of the same key at the engine.

## The conditions

The control and each treatment differ in one thing. Every case is in `room.civic-exchange`, with the soak's offer set:
- an unpayable sell offer (a power cell for 3 ferrous ore) and a trade proposal;
- `CONTRACT_POST` and a treasury `HARVEST`;
- `CONTRACT_FULFILL`, `CRAFT`, `REMEDIATE` and `CONVERT`, all unavailable.

| Case | The one change | The policy's choice | Planner step |
|---|---|---|---|
| Control, energy 0 | none (empty hold) | `WAIT` | `WAIT_LOCKOUT_REST` |
| Control, energy 3 and 6 | none (empty hold) | `HARVEST` for the org | `TREASURY_HARVEST` |
| Treatment 1 | a power cell offered for 3 energy | `TRADE` fulfil of that listing, which the client's `validate_proposal` accepts | `QUARTERMASTER_TRADE_FULFILL` |
| Treatment 2 | 3 ferrous ore in the hold | `TRADE` fulfil of the soak's own ore-priced listing | `QUARTERMASTER_TRADE_FULFILL` |

The control's steps are the soak's most common non-idle ones. None of its choices can earn a useful kind, and its settled turns count 0.

**Accounting at the decision.**
- A 3-energy ask is taken at energy 6 and not at 5: `can_fulfill_trade_listing` keeps the floor of 3 (`_effective_energy_floor`).
- A 3-ore ask is taken with 3 ore and not with 2.

## Settlement, attribution and replay

- **Counted once.** A settled fulfilment gives one receipt, `trade_completed`, and `compute_useful_outcomes` reads `OBSERVED` 1 of 1. The settled observation follows the engine: the sold-out listing leaves `shop_listings`, and the cell arrives as a new item.
- **No credit without settlement:** the turn stays unknown.
- **No credit from another Player's observation:** it is a mismatch, and nothing is counted.
- **The same key.** The same observation in a fresh Controller gives the same proposal and the same journal identity.
- **No double count.** A replayed report is a duplicate, and the receipt count stays 1. A journal reloaded from disk after a restart still holds 1.

## Two gaps in the counting, fixed by D-179

1. **Credit is not bound to the trade m02 made.**
   - `_classify_useful_outcome` (`outcome_memory.py`, the `TRADE` branch) credits `trade_completed` for a settled `TRADE` when any of these holds:
     - any listing in the room lost a fill;
     - any new item appeared;
     - any new lot appeared;
     - any trade row settled.
   - It does not check that this is the listing or trade the proposal named.
   - In the pinned case, m02 only proposes a trade while another Player buys from a different listing, and m02 is credited.
   - `INFERRED`: the soak never exercised this, because m02 chose no `TRADE`. Whether other roles' counts include such credit is `NOT_COMPUTABLE` from aggregates.
2. **The journal cannot see lots.**
   - At Noema `239b5bd6`, a lot is `{material, grade, amount, origin_room_id}` (`workers/noema/src/lots.ts`). Lots merge by material and grade (`normalizeMaterialLots`), and the observation copies them as they are (`world-actions/observation.ts`, around line 515).
   - The same projection lists only open listings with fills left (around lines 516 to 518), so a sold-out listing leaves the observation.
   - The journal keys lots by `lot_id` and reads `quantity`, and the engine sends neither. Its snapshot also keeps neither `amount` nor `grade`.
   - So buying the last fill of an offer paid out in lots never counts. In the pinned case, m02 buys 3 ore for 3 energy and its receipt is not useful. A craft whose output is a lot would not count either (`INFERRED` from the same code).

## The fix (D-179)

- **Bound to the Player's own trade.** `trade_completed` now counts a purchase from the listing the proposal named, a sale from a listing the Player owns, the trade it accepted, a settled trade row it is a party to, or its own new listing. The journal keeps the proposal's `phase`, `listing_id` and `trade_id` to do this.
- **Lots as the engine sends them.** Lots are keyed by material and grade, and read by `amount`. A sold-out listing the Player named counts as bought out.
- **The two pinned tests now check the fix.** The proposal while another Player buys earns nothing. Buying the last 3 ore counts once. Both fail on the old source.
- **Live effect.** `OBSERVED` 2026-12-18 10:01Z: no Player's retained receipts hold either kind, so D-167's baseline stands. The change goes live with check-in A's deploy.

## What this means for step 5's comparison (D-178)

- Options 2 and 3 in the role-looks note have m02 hold or pay in lots. With D-179, those trades count.
- Option 2's credit comes from another Player buying from m02's listing. D-179 counts such a sale on any of m02's trade turns, since m02 is a party to it.

## How to rerun

```bash
# the client at the CI pin, extracted from the local SDK clone
git -C ~/noema-release-evidence/sdk-work archive 7c9cae9e2bbb62e33d94163f2d048c7e6afe7ad8 | tar -x -C "$CLIENT"
PYTHONPATH=src:"$CLIENT"/src python3 -m unittest tests.test_quartermaster_isolation_355 -v
```

Without the client, the 10 tests skip.
