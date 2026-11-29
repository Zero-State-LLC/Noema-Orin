"""D-110: the session line counts this session's decisions and recalled memories, not the whole process's.

The session line's `decisions` was `dict(adapter.stats)` and `memories_recalled` was `adapter.stats_mem`. Both are
created once per process and never reset, so each session line carried the running total since the unit started.
Live, m04's process from log line 8889 printed decision sums of 37, 76, 110 and 140 for sessions of 31, 31, 27 and 24
turn lines, and memories_recalled of 145, 300, 430 and 550. Only the first session line of each process was right.

Change: `players.main()` takes a snapshot of both counters when a session starts, and the session line carries the
difference. `health` stays a running total: metrics.py turns it into per-session cost by differencing (cost_marks).

A loop-break turn is counted twice in `decisions`, under the source that first chose it and again under `loop_break`
(the turn lines' `turn` numbering is built on that sum, and the speaker's social cooldown counts it). That stays; the
test pins it, so a session's decisions add up to its turn lines plus its loop breaks.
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

from noema_orin import players

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None


class SessionDecisions(unittest.TestCase):
    def setUp(self):
        self.diff = getattr(players, "session_decisions", None)
        self.assertIsNotNone(self.diff, "players.session_decisions")

    def test_difference_from_the_session_start(self):
        before = {"model": 1, "planner": 0, "fallback": 0, "loop_break": 6, "idle_skip": 28, "reenter": 2}
        now = {"model": 1, "planner": 0, "fallback": 0, "loop_break": 14, "idle_skip": 59, "reenter": 2}
        self.assertEqual(self.diff(now, before),
                         {"model": 0, "planner": 0, "fallback": 0, "loop_break": 8, "idle_skip": 31, "reenter": 0})

    def test_a_source_first_seen_this_session(self):
        self.assertEqual(self.diff({"model": 3, "idle_skip": 2}, {"model": 1}), {"model": 2, "idle_skip": 2})

    def test_first_session_of_a_process(self):
        now = {"model": 5, "loop_break": 1}
        self.assertEqual(self.diff(now, {}), now)


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class SessionLineCountsOneSession(unittest.TestCase):
    """players.main() end to end with an ACTIVE world that only offers WAIT, for two full sessions, then SIGTERM in
    the cooldown after the second session line."""

    def test_second_session_line_counts_only_its_own_turns(self):
        import contextlib
        import signal
        import threading

        from noema_client import client as client_mod
        from noema_client.config import StoredCredential
        from noema_client.types import CommandResult

        from noema_orin import orin_adapter, planner

        observation = {
            "world_status": "ACTIVE", "world_name": "Perihelion Reach", "cycle": 23163, "sequence": 89945,
            "player_id": "player.Rivet-Custodian", "consequence": "You wait.",
            "location": {"room_id": "room.archive", "name": "Archive", "entities": [], "exits": []},
            "budgets": {"attention": 8, "compute": 64, "energy": 80, "influence": 40, "storage": 16},
            "available_actions": ["LOOK", "WAIT"], "affordances": [{"action": "WAIT", "available": True}],
        }
        killers: list[threading.Timer] = []

        class Out(io.StringIO):
            def write(self, s):
                n = super().write(s)
                if '"stop_reason"' in s and self.getvalue().count('"stop_reason"') >= 2 and not killers:
                    killers.append(threading.Timer(0.05, os.kill, (os.getpid(), signal.SIGTERM)))
                    killers[-1].start()
                return n

        class Gateway:
            def send_command(self, command, arguments=None, **_kw):
                return CommandResult(ok=True, observation=dict(observation), error=None, settled=True, http_status=200,
                                     failure=None, idempotency_key="k", request_id="r", world_status="ACTIVE")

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
            out = Out()
            try:
                with mock.patch.dict(os.environ, {"NOEMA_LLM_BASE": "http://127.0.0.1:9/v1"}), \
                        mock.patch.object(client_mod, "NoemaClient", Client), \
                        mock.patch.object(orin_adapter, "reflect", return_value=None):
                    for key in ("NOEMA_TOKEN", "NOEMA_SERVER", "NOEMA_WORLD_ID", "NOEMA_ADMIN_TOKEN", "NOEMA_INFERENCE_MODE",
                                "NOEMA_LOCAL_LLM_BASE", "NOEMA_CONSEQUENCE_SHADOW", "NOEMA_TRT_EMBED_URL",
                                "NOEMA_TRANSITION_LOG", "MEMORY_SYNC_URL", "MEMORY_SYNC_TOKEN"):
                        os.environ.pop(key, None)
                    with contextlib.redirect_stdout(out):
                        rc = players.main(["--member", "m03", "--root", str(root), "--session-seconds", "1.0",
                                           "--cooldown", "0.2", "--turn-gap", "0.01"])
            finally:
                for killer in killers:
                    killer.join()
                signal.signal(signal.SIGTERM, previous_handler)
                planner.PINNED_HOME = pinned

        self.assertEqual(rc, 0)
        per_session, turns, mem_used = [], 0, 0
        for raw in out.getvalue().splitlines():
            if not raw.startswith("{"):
                continue
            line = json.loads(raw)
            if "turn" in line and "source" in line:
                turns += 1
                mem_used += int(line.get("memories_used") or 0)
            elif "stop_reason" in line:
                per_session.append((line, turns, mem_used))
                turns, mem_used = 0, 0
        full = [(s, t, m) for s, t, m in per_session if s.get("stop_reason") == "duration_elapsed"]
        self.assertGreaterEqual(len(full), 2, per_session)
        for session, n_turns, n_mem in full[:2]:
            with self.subTest(turns=n_turns):
                self.assertGreater(n_turns, 1)
                decisions = session["decisions"]
                self.assertEqual(sum(decisions.values()) - decisions.get("loop_break", 0), n_turns,
                                 "each turn of this session counted once by its first source, and no earlier turn")
                self.assertEqual(session["memories_recalled"], n_mem)


if __name__ == "__main__":
    unittest.main()
