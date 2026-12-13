# Isolated relay service

This policy is limited to the local relay/1 trial in [Noema-Specs](https://github.com/Zero-State-LLC/Noema-Specs). It has no client, command loop or persistent store. It takes one personal observation and one private memory snapshot.

Call `radio_policy.decide(observation, memory)` with an empty dictionary on the initial order. The result has `command`, `arguments` and proposed `memory`. The host must bind the world, genesis, participants and exact order to its own settled evidence. Validate each action independently and publish the new memory only after matching success, including for WAIT. Reconcile an uncertain result by its original request ID. End the assignment on a refusal. Never reset memory to get another attempt.

| Phase after confirmed command | Next observation required |
|---|---|
| inspect | Empty arrival in Relay Quarter |
| gather | Civic return, personal cache stock and harvest terms |
| carry | Exact local SOUND lot and loaded outbound fare |
| repair | Same relay and the expected condition after travel or a paid repair |
| watch | A fresh change in relay health before another supply trip |
| complete or deferred | No further work on this assignment |

The memory records actor, recipient, original order ID and delivery cycle, last input cycle and sequence, relay condition, repairs, supply trips and remaining units. The temporary expected condition checks the observed post-state against the isolated profile’s 15-point repair increment. Counters are proposal state until the host commits. A successful report reflects the observed condition. Only Worker evidence establishes delivery.

The work order is fixed. Its issuer must be the sole local peer when the order arrives. No other strings become instructions. A remote report uses this recorded address only. The Controller sees no remote directory. The host must verify the recipient independently, including actual separation. Reporter activity supplies no evidence that the recipient acted on its contents.

The empty inspection precedes all supply trips. The Controller preserves four units of cache stock and budgets for the return fare above 20 energy. It stops after at most four supply trips and seven repairs, or once the order is more than 180 cycles old. An unmodified seed with missing condition or a changed personal price ends work. This trial expects no equipped tools, other inventory, competing messages or simultaneous trades.

Run without the SDK using `PYTHONPATH=src python3 -B -m unittest discover -s tests -p test_radio_policy.py`.
