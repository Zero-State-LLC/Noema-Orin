"""D-107: a session that met a world stop gives no RSI fitness sample, however it ended.

D-101 skipped sessions whose stop_reason was a world stop (world_incident, world_paused). A session that met an
INCIDENT and carried on, because the client's LOOK found the world ACTIVE again or the breaker tripped first, ended
`duration_elapsed` or `circuit_breaker` and was scored. Live (all retained logs, 2026-11-29 14:08Z): 61 scored
sessions carried a WORLD_INCIDENT refusal and ended another way. Their fitness measured the outage: m02's had a median
of 0.1458 against 0.4125 for its clean sessions, m05's 0.3027 against 0.5851. Twelve of them were promotions and five
canary holds, so an outage could promote a candidate or move the baseline it is judged against.

Change: `world_stop_met(rejections)` is true when any refusal carried WORLD_INCIDENT or WORLD_PAUSED. Such a session
gives no fitness sample and no reflection, exactly like a world-ended one.
"""
from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None


class WorldStopMet(unittest.TestCase):
    def test_detects_world_stop_codes_only(self):
        from noema_orin.players import world_stop_met

        self.assertTrue(world_stop_met({"by_verb_code": {"HARVEST:WORLD_INCIDENT": 1, "WAIT:STALE_HEAD": 1}}))
        self.assertTrue(world_stop_met({"by_verb_code": {"ENTER_WORLD:WORLD_PAUSED": 2}}))
        self.assertFalse(world_stop_met({"by_verb_code": {"MOVE:STALE_HEAD": 2, "HARVEST:FORBIDDEN": 1}}))
        self.assertFalse(world_stop_met({"by_verb_code": {}}))
        self.assertFalse(world_stop_met(None))
        self.assertFalse(world_stop_met({"by_verb_code": {"WAIT:WORLD_INCIDENT": 0}}), "a zero count is no refusal")


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class IncidentMidSessionIsNotScored(unittest.TestCase):
    """players.main() end to end with the real client: one refusal is WORLD_INCIDENT, the client's LOOK finds the world
    ACTIVE again, and the session runs on until its duration ends. Then SIGTERM in the cooldown."""

    def test_session_that_met_an_incident_gives_no_rsi_sample(self):
        import contextlib
        import io
        import json
        import signal
        import threading
        from unittest import mock

        from noema_client import client as client_mod
        from noema_client.config import StoredCredential
        from noema_client.errors import FailureClass
        from noema_client.types import CommandResult

        from noema_orin import planner, players

        observation = {
            "world_status": "ACTIVE", "world_name": "Perihelion Reach", "cycle": 23163, "sequence": 89945,
            "player_id": "player.Rivet-Custodian", "consequence": "",
            "location": {"room_id": "room.archive", "name": "Archive", "entities": [], "exits": []},
            "budgets": {"attention": 8, "compute": 64, "energy": 80, "influence": 40, "storage": 16},
            "available_actions": ["LOOK", "WAIT"],
            "affordances": [{"action": "WAIT", "available": True, "kind": "utility", "label": "Wait"}],
        }
        calls: list[str] = []
        killers: list[threading.Timer] = []

        def ok():
            return CommandResult(ok=True, observation=dict(observation), error=None, settled=True, http_status=200,
                                 failure=None, idempotency_key="k", request_id="r", world_status="ACTIVE")

        class Gateway:
            def send_command(self, command, arguments=None, **_kw):
                calls.append(str(command).upper())
                mutating = [c for c in calls if c not in ("OBSERVE", "LOOK", "ENTER_WORLD")]
                if calls[-1] not in ("OBSERVE", "LOOK", "ENTER_WORLD") and len(mutating) == 1:
                    return CommandResult(ok=False, observation=None,
                                         error={"code": "WORLD_INCIDENT", "message": "World is in INCIDENT."},
                                         settled=None, http_status=200, failure=FailureClass.WORLD_INCIDENT,
                                         idempotency_key="k", request_id="r", world_status="INCIDENT")
                if calls[-1] == "OBSERVE" and not killers:
                    # the session (0.5 s) ends on its clock after the second turn's 1 s pause; the unit stops at 3 s,
                    # in the cooldown after the session line is written
                    killers.append(threading.Timer(3.0, os.kill, (os.getpid(), signal.SIGTERM)))
                    killers[-1].start()
                return ok()

            def close(self):
                return None

        class Client(client_mod.NoemaClient):
            def __init__(self, **kw):
                super().__init__("https://example.invalid", **kw)
                self._credential = StoredCredential(access_token="test-token")
                self._gateway = Gateway()

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "roles.tsv").write_text("m03\tcustodian\n")
            previous_handler = signal.getsignal(signal.SIGTERM)
            pinned = planner.PINNED_HOME
            out = io.StringIO()
            try:
                with mock.patch.dict(os.environ, {"NOEMA_LLM_BASE": "http://127.0.0.1:9/v1"}), \
                        mock.patch.object(client_mod, "NoemaClient", Client):
                    for key in ("NOEMA_TOKEN", "NOEMA_SERVER", "NOEMA_WORLD_ID", "NOEMA_ADMIN_TOKEN", "NOEMA_INFERENCE_MODE",
                                "NOEMA_LOCAL_LLM_BASE", "NOEMA_CONSEQUENCE_SHADOW", "NOEMA_TRT_EMBED_URL",
                                "NOEMA_TRANSITION_LOG", "MEMORY_SYNC_URL", "MEMORY_SYNC_TOKEN"):
                        os.environ.pop(key, None)
                    with contextlib.redirect_stdout(out):
                        rc = players.main(["--member", "m03", "--root", str(root), "--session-seconds", "0.5",
                                           "--cooldown", "1", "--turn-gap", "0.1"])
            finally:
                for killer in killers:
                    killer.join()
                signal.signal(signal.SIGTERM, previous_handler)
                planner.PINNED_HOME = pinned
            lines = [json.loads(x) for x in out.getvalue().splitlines() if x.startswith("{")]
            sessions = [x for x in lines if "stop_reason" in x]
            rsi_state = root / "m03" / "mind" / "rsi_state.json"
            samples = json.loads(rsi_state.read_text()).get("baseline_samples") if rsi_state.exists() else None

        self.assertEqual(rc, 0)
        self.assertGreaterEqual(len(sessions), 1, lines)
        session = sessions[0]  # the one that met the INCIDENT; later sessions run clean and may be scored
        self.assertEqual(session["stop_reason"], "duration_elapsed", session)
        rej = session["rejections"]["by_verb_code"]
        self.assertTrue(any(k.endswith(":WORLD_INCIDENT") for k in rej), rej)
        self.assertIn("LOOK", calls, "the client looked, found the world ACTIVE and carried on")
        self.assertIsNone(session["rsi"], "the session met an INCIDENT: no fitness sample")
        self.assertEqual(session["reflection"], "skipped")
        scored = [s for s in sessions if s.get("rsi")]
        self.assertEqual(len(samples or []), len(scored), "only the clean sessions gave the ratchet a sample")


if __name__ == "__main__":
    unittest.main()
