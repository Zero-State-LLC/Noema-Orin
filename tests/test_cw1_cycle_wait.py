"""CW-1 (#423, spec #422, D-132): at most one forced WAIT per world cycle, behind NOEMA_CYCLE_WAIT.

Live shape, read-only from the Orin transition logs on 2026-12-08 (aggregate fields only): at cycle 24670, m04
(archivist) took 56 planner turns in room.civic-exchange, 55 INSPECTs of different memorials and 1 REPAIR, and
never WAITed. The engine commits a cycle only when every present Player has WAITed in it (engine acfac76,
world-time.ts), and only WAIT writes wait_until_cycle, so that one Controller held the clock for every Player.
After an accepted WAIT the next observation's last_consequence begins "You wait.".
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import unittest
from unittest.mock import MagicMock, patch

from noema_orin.orin_adapter import (
    CYCLE_WAIT_AFTER_TURNS,
    CYCLE_WAIT_MIN_SECONDS,
    CycleWait,
    cycle_wait_config,
)

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
CIVIC = "room.civic-exchange"
CYCLE = 24670
WAITED = "You wait. Attention +0 · Compute +0."


class ConfigTests(unittest.TestCase):
    def test_defaults_are_off_three_turns_fifteen_minutes(self):
        self.assertEqual(cycle_wait_config({}), CycleWait(False, CYCLE_WAIT_AFTER_TURNS, CYCLE_WAIT_MIN_SECONDS))
        self.assertEqual((CYCLE_WAIT_AFTER_TURNS, CYCLE_WAIT_MIN_SECONDS), (3, 900))

    def test_values_from_env(self):
        env = {"NOEMA_CYCLE_WAIT": " 1 ", "NOEMA_CYCLE_WAIT_AFTER_TURNS": "0", "NOEMA_CYCLE_WAIT_MIN_SECONDS": "86400"}
        self.assertEqual(cycle_wait_config(env), CycleWait(True, 0, 86400))
        self.assertFalse(cycle_wait_config({"NOEMA_CYCLE_WAIT": "0"}).enabled)

    def test_bad_values_fail_closed(self):
        for key, bad in (("NOEMA_CYCLE_WAIT", "yes"), ("NOEMA_CYCLE_WAIT", "2"), ("NOEMA_CYCLE_WAIT", ""),
                         ("NOEMA_CYCLE_WAIT_AFTER_TURNS", "51"), ("NOEMA_CYCLE_WAIT_AFTER_TURNS", "-1"),
                         ("NOEMA_CYCLE_WAIT_AFTER_TURNS", "2.5"), ("NOEMA_CYCLE_WAIT_MIN_SECONDS", "86401"),
                         ("NOEMA_CYCLE_WAIT_MIN_SECONDS", "x")):
            with self.assertRaises(ValueError, msg=f"{key}={bad!r}"):
                cycle_wait_config({key: bad})

    @unittest.skipUnless(_HAS_CLIENT, "needs noema_client")
    def test_adapter_reads_env_at_startup(self):
        from noema_orin.orin_adapter import OrinAdapter

        with patch.dict("os.environ", {"NOEMA_CYCLE_WAIT_AFTER_TURNS": "x"}):
            with self.assertRaises(ValueError):
                OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        with patch.dict("os.environ", {"NOEMA_CYCLE_WAIT": "1"}):
            a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        self.assertTrue(a.cycle_wait.enabled)


def _obs(seq, *, cycle=CYCLE, consequence=None, wait_available=True, **extra):
    return {
        "self": "player.Quill-Archivist", "sequence": seq, "cycle": cycle,
        "location": {"room_id": CIVIC, "name": CIVIC, "entities": [],
                     "exits": [{"direction": "east", "to_room_id": "room.generator-hall", "two_way": True}]},
        "resources": {"energy": 5, "attention": 8, "compute": 10, "storage": 16, "influence": 0},
        "affordances": [{"action": "INSPECT", "available": True, "target_id": f"entity.memorial.{i}"} for i in range(8)]
        + [{"action": "MOVE", "available": True, "requires": {"energy": 1}, "target_id": "east"},
           {"action": "WAIT", "available": wait_available}],
        "inventory": [], "players_here": [], "material_lots": [],
        **({"last_consequence": consequence} if consequence is not None else {}),
        **extra,
    }


@unittest.skipUnless(_HAS_CLIENT, "needs noema_client")
class CycleWaitRule(unittest.TestCase):
    """m04's streak: the planner INSPECTs a new memorial every turn, about 70 s apart."""

    def setUp(self):
        from noema_orin.orin_adapter import OrinAdapter

        self.a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        self.a.turn_log = []
        self.a.cycle_wait = CycleWait(True, 3, 900)
        self.now = 1000.0
        self.a._cw_clock = lambda: self.now
        self.seq = 5000
        self.n = 0
        self.lines = []

    def _plan(self, *_args, **_kwargs):
        from noema_client.types import ActionProposal

        self.n += 1
        return ActionProposal(action="INSPECT", target_id=f"entity.memorial.{self.n % 8}")

    def _turn(self, *, step=300.0, plan=None, **obs):
        """One decide() call. `consequence` defaults to what the engine would show after the last proposal."""
        self.seq += 1
        if "consequence" not in obs and self.lines:
            obs["consequence"] = WAITED if self.lines[-1]["action"] == "WAIT" else "You study the memorial."
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(self.a, "_plan", side_effect=plan or self._plan), \
                patch.object(self.a, "_idle_exit", return_value=None):
            p = self.a.decide({"canonical": _obs(self.seq, **obs)})
        line = next(json.loads(x) for x in out.getvalue().splitlines() if x.startswith('{"turn"'))
        self.lines.append(line)
        self.now += step
        return p, line

    def test_flag_off_changes_nothing(self):
        self.a.cycle_wait = CycleWait(False, 0, 0)
        for _ in range(8):
            p, line = self._turn()
            self.assertEqual((p.action, line["source"]), ("INSPECT", "planner"))
            self.assertNotIn("cycle_wait_replaced", line)
        self.assertFalse(any(getattr(self.a, "stats_cycle_wait", {}).values()))

    def test_m04_streak_gets_one_wait_after_the_grace(self):
        actions = [self._turn()[0].action for _ in range(10)]
        # Turns at t=0, 300, 600 are inside the grace; the fourth (t=900, three turns already taken) is forced.
        self.assertEqual(actions, ["INSPECT"] * 3 + ["WAIT"] + ["INSPECT"] * 6, actions)
        forced = self.lines[3]
        self.assertEqual((forced["source"], forced["cycle_wait_replaced"]), ("cycle_wait", "INSPECT"))
        self.assertEqual(self.a.stats_cycle_wait, {"forced": 1, "confirmed": 1})

    def test_turns_alone_do_not_fire_before_the_time_floor(self):
        actions = [self._turn(step=10.0)[0].action for _ in range(30)]
        self.assertNotIn("WAIT", actions, "30 turns in 300 s stay under the 900 s floor")

    def test_time_alone_does_not_fire_before_the_turn_grace(self):
        self.a.cycle_wait = CycleWait(True, 3, 0)
        actions = [self._turn(step=3600.0)[0].action for _ in range(5)]
        self.assertEqual(actions, ["INSPECT"] * 3 + ["WAIT", "INSPECT"])

    def test_a_new_cycle_needs_a_new_wait(self):
        for _ in range(5):
            self._turn()
        actions = [self._turn(cycle=CYCLE + 1)[0].action for _ in range(6)]
        self.assertEqual(actions, ["INSPECT"] * 3 + ["WAIT"] + ["INSPECT"] * 2, actions)
        self.assertEqual(self.a.stats_cycle_wait["forced"], 2)

    def test_a_cycle_that_advances_after_the_wait_counts_as_confirmed(self):
        for _ in range(4):
            self._turn()
        self._turn(cycle=CYCLE + 1, consequence="The cycle turns.")
        self.assertEqual(self.a.stats_cycle_wait, {"forced": 1, "confirmed": 1})

    def test_an_organic_wait_means_nothing_is_forced(self):
        from noema_client.types import ActionProposal

        def plan(*_a, **_k):
            self.n += 1
            return ActionProposal(action="WAIT") if self.n == 2 else ActionProposal(
                action="INSPECT", target_id=f"entity.memorial.{self.n % 8}")

        actions = [self._turn(plan=plan)[0].action for _ in range(8)]
        self.assertEqual(actions.count("WAIT"), 1, actions)
        self.assertFalse(any(line["source"] == "cycle_wait" for line in self.lines))

    def test_unconfirmed_wait_retries_once_then_stops_for_the_cycle(self):
        actions = [self._turn(consequence="You take in the room.")[0].action for _ in range(9)]
        self.assertEqual(actions, ["INSPECT"] * 3 + ["WAIT", "WAIT"] + ["INSPECT"] * 4, actions)
        self.assertEqual(self.a.stats_cycle_wait, {"forced": 2, "unconfirmed": 2})

    def test_unavailable_or_disallowed_wait_is_never_forced(self):
        actions = [self._turn(wait_available=False)[0].action for _ in range(6)]
        self.assertNotIn("WAIT", actions)
        self.a.allowed = frozenset({"INSPECT", "LOOK", "MOVE"})
        actions = [self._turn()[0].action for _ in range(3)]
        self.assertNotIn("WAIT", actions)

    def test_reentry_is_never_replaced(self):
        for _ in range(4):
            self._turn(consequence="You study the memorial.", wait_available=False)
        p, line = self._turn(in_world=False)
        self.assertEqual((p.action, line["source"]), ("ENTER_WORLD", "reenter"))

    def test_transition_log_records_the_replaced_verb_only_on_forced_waits(self):
        self.a.transition_log = MagicMock()
        for _ in range(5):
            self._turn()
        calls = self.a.transition_log.append.call_args_list
        self.assertEqual([c.kwargs.get("replaced") for c in calls], [None, None, None, "INSPECT", None])
        self.assertEqual(calls[3].kwargs["source"], "cycle_wait")
        self.assertNotIn("replaced", calls[0].kwargs, "other turns call append exactly as before")

    def test_transition_row_keeps_the_replaced_verb(self):
        import tempfile
        from pathlib import Path

        from noema_client.types import ActionProposal
        from noema_orin.transitions import TransitionLog

        with tempfile.TemporaryDirectory() as tmp:
            log = TransitionLog(Path(tmp))
            log.append(canonical=_obs(1), proposal=ActionProposal(action="WAIT"), source="cycle_wait", replaced="REPAIR")
            log.append(canonical=_obs(2), proposal=ActionProposal(action="LOOK"), source="planner")
            rows = [json.loads(x) for x in (Path(tmp) / "transitions.jsonl").read_text().splitlines()]
        self.assertEqual([r.get("replaced") for r in rows], ["REPAIR", None])

    def test_forced_wait_comes_before_the_advisory_claim(self):
        from noema_client.types import ActionProposal

        self.a.world_map = MagicMock()
        self.a.world_map.claim_target.return_value = True
        self.a.self_id = "player.Quill-Archivist"

        def plan(*_a, **_k):
            self.n += 1
            return ActionProposal(action="REPAIR", target_id=f"entity.relay.{self.n}")

        actions = [self._turn(plan=plan)[0].action for _ in range(4)]
        self.assertEqual(actions[3], "WAIT")
        self.assertEqual(self.lines[3]["cycle_wait_replaced"], "REPAIR")
        self.assertEqual(self.a.world_map.claim_target.call_count, 3, "the forced WAIT took no claim")


if __name__ == "__main__":
    unittest.main()
