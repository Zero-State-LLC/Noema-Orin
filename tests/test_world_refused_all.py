"""D-114: no RSI sample from a session in which the world refused everything it asked for.

Live (INCIDENT 12, 11-29 23:29Z to 11-30 02:55Z): the engine's store stalled and settles got no answer. noema-client
marks a send that gets no answer RETRYABLE_TRANSPORT (client.py), never WORLD_INCIDENT. 14 scored sessions saw nothing
else: the opening ENTER_WORLD and three turns, all refused RETRYABLE_TRANSPORT, until the client's breaker (3 failures
in a row) ended them `circuit_breaker`. D-107 keys on WORLD_INCIDENT and WORLD_PAUSED, so all 14 were scored. Fitness
reads the turns a session tried, and world codes are already outside the rejection rate (D-086, D-112): 11 of the 14
were three re-entry ENTER_WORLDs (D-098) and scored 0.4625 whatever the persona. Together they rolled back three
candidates (m02, m06, maint; each patch quarantined), were the third session of three promotions (m03, m04, m05), and
left six samples in baseline windows.

Change: `telemetry.world_refused_all(turns)` is true when at least one turn was refused, every refusal carried a world
code (`transitions.world_code`), and no action the Player chose was accepted; the opening ENTER_WORLD is the client's
own. players.main() then leaves the session unscored, like one that met a world stop: no fitness sample, no
reflection. A breaker session in which an action landed, or a refusal was the persona's own, stays scored.
"""
from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin import telemetry
from noema_orin.telemetry import rejection_summary

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
# Read through getattr so this file fails by assertion, not on import, against code from before D-114.
world_refused_all = getattr(telemetry, "world_refused_all", lambda turns: False)

RT = "RETRYABLE_TRANSPORT"


def _entry(code=None):
    """The session-opening ENTER_WORLD as noema-client's play() reports it: the bare CommandResult from act(), which has
    an idempotency_key and no proposal (client.py 250 to 258 for a send that got no answer)."""
    return NS(ok=code is None, observation=None, error=None if code is None else {"code": code, "message": "m"},
              settled=None, http_status=None, failure=None if code is None else NS(value=code),
              idempotency_key="k", request_id="r", world_status=None, raw=None)


def _turn(action, code=None, *, masked=None):
    """A TurnResult. `code` refuses it the usual way (ok=False, the server's code in result.error); `masked` is a refusal
    the client reported ok, with the server's verdict only in the frame (noema-client#58)."""
    if masked is not None:
        result = NS(ok=True, error={"code": masked}, raw={"body": {"ok": False, "error": {"code": masked}}})
        return NS(ok=True, reason=None, failure=None, proposal=NS(action=action, arguments={}), result=result)
    if code is None:
        return NS(ok=True, reason=None, failure=None, proposal=NS(action=action, arguments={}),
                  result=NS(ok=True, error=None, raw=None))
    return NS(ok=False, reason=None, failure=NS(value=code), proposal=NS(action=action, arguments={}),
              result=NS(ok=False, error={"code": code, "message": "m"}, raw=None))


def _report(entry, *turns):
    """Native `0.3.2` PlayReport shape: `opening_entry` separate from `turns`."""
    return NS(opening_entry=entry, turns=list(turns))


class WorldRefusedAll(unittest.TestCase):
    def test_live_reentry_session_during_the_stall(self):
        """m02, m04, m05 and m06 (11 sessions): the entry and three re-entry turns, all refused RETRYABLE_TRANSPORT."""
        from noema_orin.players import world_stop_met

        report = _report(_entry(RT), *[_turn("ENTER_WORLD", RT) for _ in range(3)])
        rej = rejection_summary(report)
        self.assertEqual(rej["by_verb_code"], {"ENTER_WORLD:RETRYABLE_TRANSPORT": 4})
        self.assertFalse(world_stop_met(rej), "no WORLD_INCIDENT refusal, so D-107 scored it")
        self.assertTrue(world_refused_all(report))

    def test_live_maint_and_custodian_sessions(self):
        """maint (2 sessions): three WAITs; m03 (1): REPAIR, REPAIR, MOVE. Every one refused RETRYABLE_TRANSPORT."""
        self.assertTrue(world_refused_all(_report(_entry(RT), *[_turn("WAIT", RT) for _ in range(3)])))
        self.assertTrue(world_refused_all(_report(_entry(RT), _turn("REPAIR", RT), _turn("REPAIR", RT), _turn("MOVE", RT))))

    def test_an_accepted_opening_entry_is_not_the_players_action(self):
        """The client enters on its own. Store failures (D-112) and revision races are world codes too."""
        report = _report(_entry(), _turn("WAIT", "HTTP_520"), _turn("MOVE", "STALE_HEAD"),
                         _turn("HARVEST", "canceling statement due to statement timeout"))
        self.assertTrue(world_refused_all(report))

    def test_a_landed_choice_keeps_the_session_scored(self):
        """maint on 11-29 at about 23:40Z: 13 of 16 actions landed, then three RETRYABLE_TRANSPORT refusals. Still scored."""
        report = _report(_entry(), _turn("WAIT"), _turn("HARVEST", RT), _turn("WAIT", RT), _turn("WAIT", RT))
        self.assertFalse(world_refused_all(report))
        self.assertFalse(world_refused_all(_report(_entry(RT), _turn("ENTER_WORLD"), _turn("WAIT", RT))),
                         "a re-entry the Player chose landed")

    def test_a_persona_refusal_keeps_the_session_scored(self):
        """BUDGET_EXCEEDED ended 120 of the 139 scored breaker sessions this rule leaves alone (logs on 11-30). One
        FORBIDDEN among world codes is enough."""
        self.assertFalse(world_refused_all(_report(_entry(), *[_turn("RESTORE", "BUDGET_EXCEEDED") for _ in range(3)])))
        self.assertFalse(world_refused_all(_report(_entry(RT), _turn("HARVEST", RT), _turn("HARVEST", "FORBIDDEN"))))

    def test_no_refusal_is_not_world_refused(self):
        self.assertFalse(world_refused_all(_report(_entry(), _turn("WAIT"), _turn("LOOK"))))
        self.assertFalse(world_refused_all(_report(_entry())), "a session that only entered refused nothing")
        self.assertFalse(world_refused_all([]))
        self.assertFalse(world_refused_all(None))

    def test_masked_refusal_counts_by_its_code(self):
        """A turn reported ok=False (or legacy ok=True masked frame) counts by its server error code."""
        self.assertFalse(world_refused_all(_report(_entry(), _turn("HARVEST", masked="FORBIDDEN"), _turn("WAIT", RT))))
        self.assertTrue(world_refused_all(_report(_entry(), _turn("MOVE", masked="STALE_HEAD"), _turn("WAIT", RT))))

    def test_rejection_summary_reads_refusals_as_before(self):
        """rejection_summary and world_refused_all share one refusal reader; the summary's output is unchanged."""
        report = _report(_entry("WORLD_INCIDENT"), _turn("WAIT"), _turn("HARVEST", "FORBIDDEN"),
                         _turn("MOVE", masked="STALE_HEAD"), _turn("MOVE", masked="STALE_HEAD"))
        out = rejection_summary(report)
        self.assertEqual(out["by_verb_code"], {"MOVE:STALE_HEAD": 2, "ENTER_WORLD:WORLD_INCIDENT": 1,
                                               "HARVEST:FORBIDDEN": 1})
        self.assertEqual(out["arg_keys"]["HARVEST:FORBIDDEN"], [])


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class SessionLineEndToEnd(unittest.TestCase):
    """players.main() with the real client. The first session's commands are answered as each test says, so the
    client's breaker ends it after three turns. SIGTERM comes 0.3 s into the second session, which the stop cuts short,
    so the first session always ends on its own."""

    def _run(self, *, entry, chosen, expected_stop_reason):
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
        failures = {"RETRYABLE_TRANSPORT": FailureClass.RETRYABLE_TRANSPORT, "BUDGET_EXCEEDED": FailureClass.ACTION_REJECTED}
        calls: list[str] = []
        killers: list[threading.Timer] = []

        def answer(code):
            if code is None:
                return CommandResult(ok=True, observation=dict(observation), error=None, settled=True, http_status=200,
                                     failure=None, idempotency_key="k", request_id="r", world_status="ACTIVE")
            transport = code == "RETRYABLE_TRANSPORT"  # no answer: no HTTP status, no world status (client.py 250)
            return CommandResult(ok=False, observation=None, error={"code": code, "message": "refused"}, settled=None,
                                 http_status=None if transport else 200, failure=failures[code], idempotency_key="k",
                                 request_id="r", world_status=None if transport else "ACTIVE")

        def kill_in(seconds):
            killers.append(threading.Timer(seconds, os.kill, (os.getpid(), signal.SIGTERM)))
            killers[-1].start()

        class Gateway:
            def send_command(self, command, arguments=None, **_kw):
                command = str(command).upper()
                calls.append(command)
                if command == "ENTER_WORLD":  # once at session open; 0.3.2 refreshes OBSERVE on failure mid-session
                    kill_in(30.0 if calls.count("ENTER_WORLD") == 1 else 0.3)
                    return answer(entry)
                if command == "OBSERVE":
                    return answer(None)
                return answer(chosen)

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
                        rc = players.main(["--member", "m03", "--root", str(root), "--session-seconds", "60",
                                           "--cooldown", "1", "--turn-gap", "0.1"])
            finally:
                for killer in killers:
                    killer.cancel()  # before the handler goes back: an unfired SIGTERM must not reach the test runner
                    killer.join()
                signal.signal(signal.SIGTERM, previous_handler)
                planner.PINNED_HOME = pinned
            lines = [json.loads(x) for x in out.getvalue().splitlines() if x.startswith("{")]
            sessions = [x for x in lines if "stop_reason" in x]
            rsi_state = root / "m03" / "mind" / "rsi_state.json"
            samples = json.loads(rsi_state.read_text()).get("baseline_samples") if rsi_state.exists() else None
        self.assertEqual(rc, 0)
        self.assertGreaterEqual(len(sessions), 2, lines)
        self.assertEqual(sessions[0]["stop_reason"], expected_stop_reason, sessions[0])
        self.assertEqual(sessions[1]["stop_reason"], "user_interrupt", sessions[1])
        return sessions, list(samples or [])

    def test_session_the_world_refused_gives_no_rsi_sample(self):
        sessions, samples = self._run(entry="RETRYABLE_TRANSPORT", chosen="RETRYABLE_TRANSPORT",
                                      expected_stop_reason="transport_error")
        first = sessions[0]
        self.assertEqual(first["stop_detail"], "RETRYABLE_TRANSPORT")
        rej = first["rejections"]["by_verb_code"]
        self.assertEqual(rej.get("ENTER_WORLD:RETRYABLE_TRANSPORT"), 1, rej)
        self.assertTrue(rej and all(k.endswith(":RETRYABLE_TRANSPORT") for k in rej), rej)
        self.assertIsNone(first["rsi"], "the world refused everything: no fitness sample")
        self.assertEqual(first["reflection"], "skipped")
        self.assertEqual(samples, [], "no session gave the ratchet a sample")

    def test_breaker_on_the_personas_refusals_is_still_scored(self):
        sessions, samples = self._run(entry=None, chosen="BUDGET_EXCEEDED",
                                      expected_stop_reason="circuit_breaker")
        first = sessions[0]
        self.assertEqual(first["stop_detail"], "BUDGET_EXCEEDED")
        self.assertIsNotNone(first["rsi"], first)
        self.assertEqual(first["rsi"]["verdict"], "BASELINE")
        self.assertEqual(len(samples), 1, "the first session is scored; the cut-short second is not")


if __name__ == "__main__":
    unittest.main()
