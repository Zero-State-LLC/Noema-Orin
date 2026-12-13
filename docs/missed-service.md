# Recovering personal energy after a missed Civic service

This controller experiment runs in the isolated Civic profile. Existing Worker permissions and hosted deployments are unchanged.

Atlas accepts the original request for four cycles. If the restore offer is absent before the first harvest, Atlas waits without collecting cargo. A quote returning after two cycles can resume the job. A quote returning after four cycles is too late. Suppressing the quote after collection is a different failure because waiting can consume the materials.

Cinder waits for the full draw window through request cycle +15. At +16 the controller can preserve the expired request in `peer` and start `reserve_care.mode = missed_service`. It requires one verified message receipt, no draws, exactly 30 energy, empty hold and the same unclaimed generator. This records an unmet need. Only the independent host can verify that the Worker allocation expired. A late first observation fails closed.

Each of at most two pulls requires adjacent stable local observations, cache stock of at least 30, source stock of at least 6, and a personal offer. Harvesting stops at +48. A refusal or a recovered site ends further spending. A harvest costs one energy, one compute and three cutter condition. Three units of refined salvage can provide six energy only after three distinct settled WAIT fuel receipts. Account for cargo already held even when new spending has stopped.

The expected path is 30 → 35 → 40 energy, six units consumed and zero residual cargo. No office authority, further message, tool trip or adaptive plant work is used. The completed personal recovery leaves the original peer request deferred. It supplies no evidence that generator service resumed.

Run the controller checks with the matching SDK available on PYTHONPATH.

```sh
PYTHONPATH="src:$NOEMA_CLIENT_SRC" python3 -m unittest discover -s tests -p test_reserve_care_policy.py
```
