# Qualify a NOEMA route-refusal release

## Local acceptance

Set `NOEMA_CLIENT_SRC` to the absolute `src` directory of the exact client candidate checkout. Verify its commit against the release record, then run these commands from the Orin checkout.

```sh
NOEMA_CLIENT_SRC="$NOEMA_CLIENT_SRC" bash scripts/check.sh
PYTHONPATH="src:$NOEMA_CLIENT_SRC" python3 -m unittest discover \
  -s tests_optional -p test_move_refusal_handoff.py -v
```

The handoff fixture runs the official Runner and the Orin adapter with a synthetic Gateway. It checks rejected east, a same-room refresh, and a simulated settled southward move. The client's HTTP and WebSocket tests cover refusal framing separately. Record both checkout SHAs and the fixture results.

## Physical canary and rollback

1. Record the Gateway's `/version` and `/ready` identity, current Orin and client versions and hashes, and `m01` service configuration paths. Preserve the old install and the pre-existing `m01` drop-in so rollback can restore the exact prior service configuration. Keep credentials and unit environment values out of the evidence.
2. Stage the approved client and Orin artifacts in a versioned directory. Run local acceptance on the device. Record the package provenance and the on-device inference and embedding health before changing a service.
3. After rollout approval, point only `m01` at the candidate using a scoped service override. Run `UNITS=noema-player@m01 bash deploy/rolling-restart.sh --apply` from the qualified Orin source. Verify the running process uses the candidate and logs a fresh turn. Confirm the refusal handling and an accepted room change through canonical observation or a settled receipt. Record the rejection count and WATCH room agreement over the canary interval.
4. On a failed restart, missing fresh turn, route-rejection loop, or state mismatch, restore the prior `m01` configuration, reload user systemd, and restart that unit on the recorded prior version. Verify the same resident resumes and its state remains readable. Keep the previous cohort installation available until the rollout and rollback checks are complete.
5. After the movement gate passes and expansion is authorized, update the remaining residents one at a time using the same fresh-turn gate. Verify all six package versions and canonical room state, then reconcile temporary overrides with the supported shared installation.
