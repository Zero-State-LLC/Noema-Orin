"""D-103: the end-of-session reflection asks the Worker for no thinking, and the session line says why none was accepted.

Live (2026-11-28): no reflection was accepted on any unit after 11-26 (m05's last at 11-27 09:52Z). Every session line
said "rejected". A probe of the private Worker's /reflect with a real m03 dossier showed why: gemma-4 thinks by default,
its reasoning used all 1024 output tokens (finish_reason "length") and the answer was empty, so _cloud_call() parsed
nothing and reflect() returned None. With thinking off the same payload gave a valid patch in 3 of 3 runs, in about 3 s.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from noema_orin import orin_adapter

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
ENV = {"MEMORY_SYNC_URL": "https://w", "MEMORY_SYNC_TOKEN": "t"}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _sent(urlopen):
    return json.loads(urlopen.call_args[0][0].data.decode())


class ReflectAsksForNoThinking(unittest.TestCase):
    def test_reflect_request_turns_thinking_off(self):
        body = json.dumps({"text": '{"trait_deltas": {"caution": 0.05}}'}).encode()
        with mock.patch.dict(os.environ, ENV), mock.patch("urllib.request.urlopen", return_value=_Resp(body)) as u:
            self.assertEqual(orin_adapter._cloud_reflect("s", "u"), {"trait_deltas": {"caution": 0.05}})
        self.assertIs(_sent(u).get("thinking"), False)

    def test_decide_request_is_unchanged(self):
        body = json.dumps({"text": '{"choice": 1}'}).encode()
        with mock.patch.dict(os.environ, ENV), mock.patch("urllib.request.urlopen", return_value=_Resp(body)) as u:
            orin_adapter._cloud_call("/chat", "s", "u", max_tokens=60, tier="cheap")
        self.assertNotIn("thinking", _sent(u))

    def test_empty_answer_is_no_patch(self):
        """What the Worker returned for every reflection since 11-26: a 200 with empty text."""
        body = json.dumps({"model": "@cf/google/gemma-4-26b-a4b-it", "text": "", "finish": "length"}).encode()
        with mock.patch.dict(os.environ, ENV), mock.patch("urllib.request.urlopen", return_value=_Resp(body)):
            self.assertIsNone(orin_adapter._cloud_reflect("s", "u"))


class WorkerPassesTheSwitch(unittest.TestCase):
    """The Worker is JavaScript with no test runner in CI; check the source carries the switch for /reflect only."""

    def test_worker_maps_thinking_false_to_enable_thinking_false_for_reflect(self):
        src = (Path(__file__).resolve().parents[1] / "cloud" / "memory-sync" / "src" / "index.js").read_text()
        self.assertIn('if (!decide && body.thinking === false) input.chat_template_kwargs = { enable_thinking: false };',
                      src)
        reply = src.split("return Response.json({ model")[1].split("\n")[0]
        self.assertIn("finish,", reply, "the reply names finish_reason, so a cut-off answer can be told from an empty one")


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class SessionLineSaysWhyNoReflection(unittest.TestCase):
    """players.main() end to end with an ACTIVE world: one full session, then SIGTERM shortly after it."""

    def _run(self, reflect_result, route=None, reasons=None, env=None):
        import contextlib
        import signal
        import threading

        from noema_client import client as client_mod
        from noema_client.config import StoredCredential
        from noema_client.types import CommandResult

        from noema_orin import planner, players

        observation = {
            "world_status": "ACTIVE", "world_name": "Perihelion Reach", "cycle": 23163, "sequence": 89945,
            "player_id": "player.Rivet-Custodian", "consequence": "You wait.",
            "location": {"room_id": "room.archive", "name": "Archive", "entities": [], "exits": []},
            "budgets": {"attention": 8, "compute": 64, "energy": 80, "influence": 40, "storage": 16},
            "available_actions": ["LOOK", "WAIT"], "affordances": [{"action": "WAIT", "available": True}],
        }
        sessions_seen: list[int] = []
        killers: list[threading.Timer] = []

        def ok():
            return CommandResult(ok=True, observation=dict(observation), error=None, settled=True, http_status=200,
                                 failure=None, idempotency_key="k", request_id="r", world_status="ACTIVE")

        class Gateway:
            def send_command(self, command, arguments=None, **_kw):
                return ok()

            def close(self):
                return None

        class Client(client_mod.NoemaClient):
            def __init__(self, **kw):
                super().__init__("https://example.invalid", **kw)
                self._credential = StoredCredential(access_token="test-token")
                self._gateway = Gateway()

        def fake_reflect(*_a, **_kw):
            # the full session has ended and is being reflected on: stop the unit soon after its line is printed
            sessions_seen.append(1)
            if route is not None:
                _a[0].last_reflection_route = route  # what reflect() records on the adapter (T-5)
            for counter, counts in (reasons or {}).items():
                # T-4: what _ask counts during the session, added before the session line is built
                owner, _, name = ("." + counter).rpartition(".")
                owner = getattr(_a[0], owner.strip(".")) if owner.strip(".") else _a[0]  # T-7: "goal_planner.counts"
                bucket = getattr(owner, name, None) or {}
                setattr(owner, name, {k: bucket.get(k, 0) + counts.get(k, 0) for k in set(bucket) | set(counts)})
            if not killers:
                killers.append(threading.Timer(0.5, os.kill, (os.getpid(), signal.SIGTERM)))
                killers[-1].start()
            return reflect_result

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "roles.tsv").write_text("m03\tcustodian\n")
            previous_handler = signal.getsignal(signal.SIGTERM)
            pinned = planner.PINNED_HOME
            out = io.StringIO()
            try:
                with mock.patch.dict(os.environ, {"NOEMA_LLM_BASE": "http://127.0.0.1:9/v1", **(env or {})}), \
                        mock.patch.object(client_mod, "NoemaClient", Client), \
                        mock.patch.object(orin_adapter, "reflect", side_effect=fake_reflect):
                    for key in ("NOEMA_TOKEN", "NOEMA_SERVER", "NOEMA_WORLD_ID", "NOEMA_ADMIN_TOKEN", "NOEMA_INFERENCE_MODE",
                                "NOEMA_LOCAL_LLM_BASE", "NOEMA_CONSEQUENCE_SHADOW", "NOEMA_TRT_EMBED_URL",
                                "NOEMA_TRANSITION_LOG", "MEMORY_SYNC_URL", "MEMORY_SYNC_TOKEN", "NOEMA_GOAL_PLANNER"):
                        if key in (env or {}):
                            continue
                        os.environ.pop(key, None)
                    with contextlib.redirect_stdout(out):
                        rc = players.main(["--member", "m03", "--root", str(root), "--session-seconds", "1.5",
                                           "--cooldown", "0.2", "--turn-gap", "0.01"])
            finally:
                for killer in killers:
                    killer.join()
                signal.signal(signal.SIGTERM, previous_handler)
                planner.PINNED_HOME = pinned
            lines = [json.loads(x) for x in out.getvalue().splitlines() if x.startswith("{")]
            persona = json.loads((root / "m03" / "mind" / "persona.json").read_text())
        self.assertEqual(rc, 0)
        sessions = [x for x in lines if "stop_reason" in x]
        # reflect() runs only once a session has 5 turns. On a slow runner the first 1.5 s session can make fewer, so
        # it ends `not_due` and the next full session is the reflected one. The SIGTERM then lands in the cooldown or
        # early in the session after it, which it cuts short (D-099: "skipped").
        full = [x for x in sessions if x["stop_reason"] == "duration_elapsed" and x["reflection"] != "not_due"]
        self.assertEqual(len(full), 1, lines)
        self.assertTrue(all(x["reflection"] in ("skipped", "not_due") for x in sessions if x is not full[0]), sessions)
        self.assertEqual(len(sessions_seen), 1, "reflect() ran once, for the full session")
        return full[0], persona

    def test_no_reply_is_labelled_no_patch(self):
        session, persona = self._run(None)
        self.assertEqual(session["reflection"], "no_patch")
        self.assertEqual(persona["version"], 1)

    def test_the_line_names_the_reflection_route(self):
        session, _persona = self._run(None, route="local_abstain")
        self.assertEqual(session["reflection"], "no_patch")
        self.assertEqual(session["reflection_route"], "local_abstain")
        session, _persona = self._run(None)
        self.assertNotIn("reflection_route", session)

    def test_the_line_counts_reason_codes(self):
        session, _persona = self._run(None, reasons={"stats_reason_codes": {"role_work": 2, "wait": 1},
                                                     "stats_choice_rejected": {"reason_code": 1}})
        self.assertEqual(session["reason_codes"], {"version": 1, "role_work": 2, "wait": 1})
        self.assertEqual(session["choice_rejected"], {"reason_code": 1})
        session, _persona = self._run(None)
        self.assertNotIn("reason_codes", session)
        self.assertNotIn("choice_rejected", session)

    def test_the_line_counts_goal_planner_decisions(self):
        session, _persona = self._run(None, env={"NOEMA_GOAL_PLANNER": "1"},
                                      reasons={"goal_planner.counts": {"accepted": 1, "rejected:stale_cite": 2}})
        # The flag attached a real planner (the counts above were added to it). With no model server it asks once per
        # cooldown and counts each empty reply as no_reply, never as the model breaking a rule. Whether an ask falls
        # inside the reflected session depends on the runner's speed, so only the rule counts are exact.
        counts = dict(session["goal_planner"])
        counts.pop("no_reply", None)
        self.assertEqual(counts, {"accepted": 1, "rejected:stale_cite": 2})
        session, _persona = self._run(None)
        self.assertNotIn("goal_planner", session)

    def test_invalid_patch_is_still_rejected(self):
        session, persona = self._run({"trait_deltas": {"charisma": 0.05}})
        self.assertEqual(session["reflection"], "rejected")
        self.assertEqual(persona["version"], 1)

    def test_valid_patch_is_accepted(self):
        session, persona = self._run({"trait_deltas": {"caution": 0.05}})
        self.assertEqual(session["reflection"], "accepted")
        self.assertEqual(persona["version"], 2)


if __name__ == "__main__":
    unittest.main()
