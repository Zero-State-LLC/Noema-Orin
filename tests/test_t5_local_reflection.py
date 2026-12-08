"""T-5 (#398): local reflection runs only in the scheduler's `reflection` class (v1 SPEC R5).

When hosted reflection is unavailable (always in independent mode), `reflect()` runs on the board behind the existing
`NOEMA_REFLECT_LOCAL_FALLBACK=1`, in the T-2 scheduler's `reflection` class: so only on green admission and never ahead
of a queued turn. Without the scheduler the local path is skipped, because neither can be guaranteed.
"""
from __future__ import annotations

import importlib.util
import os
import sqlite3
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from noema_orin import orin_adapter

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
PERSONA = {"name": "Rivet", "role": "custodian"}
FAST = {"survival": (5.0, 60), "turn": (5.0, 60), "goal": (5.0, 400), "speech": (5.0, 200),
        "reflection": (5.0, 240), "batch": (5.0, 512)}


def _sched(db, member, *, level="GREEN", limits=None):
    from noema_orin.inference_scheduler import InferenceScheduler, class_limits

    return InferenceScheduler(db, member=member, admission=lambda: level,
                              limits=class_limits({}, overrides=limits or FAST), poll_s=0.005)


def _rows(db):
    with sqlite3.connect(db) as con:
        return con.execute("SELECT member, cls, state, reason FROM sched_v1 ORDER BY enqueued").fetchall()


class _Fake(types.SimpleNamespace):
    """An adapter without noema_client: records the class `_chat` was called in."""

    def _chat(self, system, user, num_predict=400, **_kw):
        self.calls.append((getattr(self, "_inference_class", None), num_predict))
        return {"trait_deltas": {"caution": 0.05}}


def _fake(**kw):
    return _Fake(**{"calls": [], "independent_mode": True, "inference_scheduler": None, **kw})


class RoutingTests(unittest.TestCase):
    def test_hosted_reflection_wins_and_the_board_is_not_used(self):
        ad = _fake(independent_mode=False)
        with patch.object(orin_adapter, "_cloud_reflect", return_value={"lesson": "x"}), \
                patch.dict(os.environ, {"NOEMA_REFLECT_LOCAL_FALLBACK": "1"}):
            self.assertEqual(orin_adapter.reflect(ad, PERSONA, []), {"lesson": "x"})
        self.assertEqual((ad.calls, ad.last_reflection_route), ([], "cloud"))

    def test_flag_off_means_no_local_reflection(self):
        for independent in (True, False):
            with self.subTest(independent=independent):
                ad = _fake(independent_mode=independent)
                with patch.object(orin_adapter, "_cloud_reflect", return_value=None) as cloud, \
                        patch.dict(os.environ, {"NOEMA_REFLECT_LOCAL_FALLBACK": "0"}):
                    self.assertIsNone(orin_adapter.reflect(ad, PERSONA, []))
                self.assertEqual((ad.calls, ad.last_reflection_route), ([], "no_cloud"))
                self.assertEqual(cloud.called, not independent)  # independent mode never asks the cloud

    def test_flag_on_without_the_scheduler_skips_the_board(self):
        ad = _fake()
        with patch.dict(os.environ, {"NOEMA_REFLECT_LOCAL_FALLBACK": "1"}):
            self.assertIsNone(orin_adapter.reflect(ad, PERSONA, []))
        self.assertEqual((ad.calls, ad.last_reflection_route), ([], "local_unscheduled"))

    def test_flag_on_with_the_scheduler_runs_in_the_reflection_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            ad = _fake(inference_scheduler=_sched(Path(tmp) / "s.db", "m01"))
            with patch.dict(os.environ, {"NOEMA_REFLECT_LOCAL_FALLBACK": "1"}):
                self.assertEqual(orin_adapter.reflect(ad, PERSONA, []), {"trait_deltas": {"caution": 0.05}})
        self.assertEqual(ad.calls, [("reflection", 240)])
        self.assertEqual(ad.last_reflection_route, "local")
        self.assertIsNone(ad._inference_class)  # the scope is restored

    def test_an_empty_or_failed_local_answer_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            sched = _sched(Path(tmp) / "s.db", "m01")
            empty = _fake(inference_scheduler=sched)
            empty._chat = lambda *a, **k: {}
            broken = _fake(inference_scheduler=sched)

            def boom(*a, **k):
                raise OSError("connection refused")

            broken._chat = boom
            with patch.dict(os.environ, {"NOEMA_REFLECT_LOCAL_FALLBACK": "1"}):
                self.assertEqual(orin_adapter.reflect(empty, PERSONA, []), {})
                self.assertIsNone(orin_adapter.reflect(broken, PERSONA, []))
        self.assertEqual((empty.last_reflection_route, broken.last_reflection_route), ("local_empty", "local_error"))


@unittest.skipUnless(_HAS_CLIENT, "OrinAdapter needs noema_client")
class OnTheBoardTests(unittest.TestCase):
    """The real adapter and the real scheduler; only llama-server is faked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "s.db"
        env = patch.dict(os.environ, {"NOEMA_REFLECT_LOCAL_FALLBACK": "1", "NOEMA_INDEPENDENT_MODE": "1"})
        env.start()
        self.addCleanup(env.stop)
        for key in ("NOEMA_INFERENCE_MODE", "NOEMA_DECIDE_LOCAL_FALLBACK"):
            os.environ.pop(key, None)

    def _adapter(self, **sched_kw):
        from noema_orin.orin_adapter import OrinAdapter

        ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b", timeout=60.0)
        ad.independent_mode = True
        ad.inference_scheduler = _sched(self.db, "m01", **sched_kw)
        return ad

    def test_green_reflection_calls_llama_with_the_reflection_cap(self):
        calls = []
        with patch("noema_orin.llm_client.call_llama_server",
                   side_effect=lambda **kw: calls.append(kw) or {"trait_deltas": {}}):
            self.assertEqual(orin_adapter.reflect(self._adapter(), PERSONA, []), {"trait_deltas": {}})
        self.assertEqual(calls[0]["max_tokens"], 240)
        self.assertLessEqual(calls[0]["timeout"], 20.0)
        self.assertEqual(_rows(self.db), [("m01", "reflection", "DONE", None)])

    def test_amber_or_red_never_runs_reflection(self):
        for level in ("AMBER", "RED"):
            with self.subTest(level=level), \
                    patch("noema_orin.llm_client.call_llama_server", return_value={"x": 1}) as llama:
                ad = self._adapter(level=level, limits={**FAST, "reflection": (0.2, 240)})
                self.assertIsNone(orin_adapter.reflect(ad, PERSONA, []))
                llama.assert_not_called()
                self.assertEqual(ad.last_reflection_route, "local_abstain")
        self.assertEqual({r[2:] for r in _rows(self.db)}, {("DEADLINE_MISSED", "not_admitted")})

    def test_reflection_never_starts_ahead_of_a_queued_turn(self):
        order = []
        started, release = threading.Event(), threading.Event()

        def hold(timeout, max_tokens):
            started.set()
            release.wait(10)
            return {}

        holder = threading.Thread(target=lambda: _sched(self.db, "m02").run("turn", hold, max_tokens=60))
        holder.start()
        self.assertTrue(started.wait(5))

        def llama(**kw):
            order.append("reflection" if kw["max_tokens"] == 240 else "turn")
            return {"trait_deltas": {}}

        with patch("noema_orin.llm_client.call_llama_server", side_effect=llama):
            refl = threading.Thread(target=lambda: orin_adapter.reflect(self._adapter(), PERSONA, []))
            refl.start()
            self._wait_queued(1)
            turn = threading.Thread(target=lambda: _sched(self.db, "m03").run(
                "turn", lambda timeout, max_tokens: llama(max_tokens=max_tokens), max_tokens=60))
            turn.start()
            self._wait_queued(2)
            release.set()
            for t in (holder, refl, turn):
                t.join(10)
        self.assertEqual(order, ["turn", "reflection"])

    def _wait_queued(self, n):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            with sqlite3.connect(self.db) as con:
                if con.execute("SELECT COUNT(*) FROM sched_v1 WHERE state='QUEUED'").fetchone()[0] >= n:
                    return
            time.sleep(0.005)
        self.fail(f"{n} rows never queued")


if __name__ == "__main__":
    unittest.main()
