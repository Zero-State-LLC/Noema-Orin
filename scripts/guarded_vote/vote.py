"""One synthetic resident invocation. No ambient configuration or real credentials."""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from noema_client.runner import Runner
from noema_client.transport import HttpGateway
from noema_client.types import ActionProposal

from noema_orin import players

data = json.load(sys.stdin)
home = Path(data["home"]).resolve()
os.environ.update(NOEMA_GUARD_WAIT="1", NOEMA_WAIT_OUTBOX="1")
if data["phase"] == "rollback":
    os.environ.update(NOEMA_GUARD_WAIT="0", NOEMA_WAIT_OUTBOX="0")
try:
    policy = players.build_policy("custodian", independent_mode=True, config_home=home)
except RuntimeError as exc:
    if data["phase"] == "rollback" and "existing wait-outbox" in str(exc):
        print("OPT_OUT_BLOCKED")
        sys.exit(0)
    if data["phase"] != "unsupported" or "guard_wait" not in str(exc):
        raise
    print("UNSUPPORTED")
    sys.exit(0)
if data["phase"] == "unsupported":
    raise AssertionError("old SDK silently accepted the outbox")
gateway = HttpGateway(
    data["endpoint"], SimpleNamespace(reveal=lambda: data["synthetic"])
)


def decide(_):
    if data["phase"] != "start":
        raise AssertionError("decision before recovery")
    return ActionProposal("WAIT")


adapter = SimpleNamespace(decide=decide)
if data["phase"] == "start":
    runner = Runner(gateway, adapter, policy)
    runner.ingest(data["observed"])
    result = runner.turn()
    print(result.reason)
else:
    from noema_client.client import NoemaClient

    client = players._player_client(NoemaClient, home, policy)
    client._gateway = gateway
    print(
        players._outbox_status(client.play(max_actions=1, adapter=adapter, enter=True))
    )
