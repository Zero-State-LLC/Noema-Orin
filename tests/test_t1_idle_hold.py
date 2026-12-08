"""T-1 (#394): the two Controller causes behind m02 and m03's WAIT, WAIT, MOVE loop.

Live shapes, read-only from the Orin logs on 2026-12-08 (aggregate fields only):

- m03 (custodian, `--independent-mode`, empty hold): `idle_skip` WAIT at energy 1, `idle_skip` WAIT at energy 2,
  `loop_break` MOVE, flipping between room.civic-exchange and room.archive on every cycle. Its goal is HARVEST
  (empty hold), which is out of stock, so the WAITs are not S4. Independent mode runs without a world map
  (D-125), so `idle_skip` never routes, and the loop break took the alphabetically first exit every time.
- m02 (quartermaster, empty hold): in room.civic-exchange CRAFT, CONVERT and RECHARGE are offered but blocked
  (material, inputs, cooldown). That is S4: the role work is here, so WAIT in place. The repeat guard exempted
  only planner WAITs, so the third WAIT became a `loop_break` MOVE that spent the energy the WAITs restored.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from noema_orin.orin_adapter import S4_HOLD_TURNS, _least_recent_in_log, _s4_held, s4_hold_turns

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
CIVIC, ARCHIVE, GEN, RELAY = "room.civic-exchange", "room.archive", "room.generator-hall", "room.relay-quarter"
# civic's alphabetically first direction ("down") leads to the archive, and the archive's only exit leads back.
EXITS = {
    CIVIC: [("down", ARCHIVE), ("east", GEN), ("north", RELAY)],
    ARCHIVE: [("up", CIVIC)],
    GEN: [("west", CIVIC)],
    RELAY: [("south", CIVIC)],
}
CRAFT = {"action": "CRAFT", "available": False, "reason": "You lack the required regional material", "target_id": "kit"}
RECHARGE = {"action": "RECHARGE", "available": False,
            "reason": "You must wait before drawing power from a generator again.", "target_id": "gen"}
HARVEST = {"action": "HARVEST", "available": False, "reason": "Not enough stock available.", "target_id": "node"}
ROLE_OFFERS = {CIVIC: [CRAFT, RECHARGE, HARVEST]}


def _obs(room, energy, sequence, self_id):
    exits = [{"direction": d, "to_room_id": r, "two_way": True} for d, r in EXITS[room]]
    moves = [{"action": "MOVE", "available": True, "requires": {"energy": 1}, "target_id": d} for d, _ in EXITS[room]]
    return {
        "self": self_id, "sequence": sequence, "cycle": 24665,
        "location": {"room_id": room, "name": room, "entities": [], "exits": exits},
        "resources": {"energy": energy, "attention": 8, "compute": 10, "storage": 16, "influence": 0},
        "affordances": [dict(a) for a in ROLE_OFFERS.get(room, [])] + moves
        + [{"action": "LOOK", "available": True}, {"action": "WAIT", "available": True}],
        "inventory": [], "players_here": [], "material_lots": [],
    }


class HelperTests(unittest.TestCase):
    def test_least_recent_in_log_prefers_unseen_then_oldest(self):
        log = [{"room": CIVIC}, {"room": ARCHIVE}, {"room": CIVIC}]
        self.assertEqual(_least_recent_in_log([ARCHIVE, GEN, RELAY], log), GEN, "unseen rooms first, by id")
        log += [{"room": GEN}, {"room": CIVIC}, {"room": RELAY}]
        self.assertEqual(_least_recent_in_log([ARCHIVE, GEN, RELAY], log), ARCHIVE, "then the oldest sighting")
        self.assertIsNone(_least_recent_in_log([], log))

    def test_s4_held_counts_the_trailing_run_in_this_room(self):
        log = [{"room": CIVIC, "s4": True}, {"room": CIVIC}, {"room": CIVIC, "s4": True}, {"room": CIVIC, "s4": True}]
        self.assertEqual(_s4_held(log, CIVIC), 2)
        self.assertEqual(_s4_held(log, ARCHIVE), 0, "a run in another room does not count here")
        self.assertEqual(_s4_held([], CIVIC), 0)

    def test_bound_from_env(self):
        self.assertEqual(s4_hold_turns({}), S4_HOLD_TURNS)
        self.assertEqual(s4_hold_turns({"NOEMA_S4_HOLD_TURNS": "2"}), 2)
        self.assertEqual(s4_hold_turns({"NOEMA_S4_HOLD_TURNS": " 0 "}), 0)
        for bad in ("x", "-1", "2.5", ""):
            with self.assertRaises(ValueError, msg=bad):
                s4_hold_turns({"NOEMA_S4_HOLD_TURNS": bad})


class _World:
    """Just enough engine: MOVE costs 1 energy and changes room; WAIT gives energy below 2 with an empty hold."""

    def __init__(self, adapter, room, energy, self_id):
        self.a, self.room, self.energy, self.self_id, self.seq = adapter, room, energy, self_id, 1000
        self.turns = []

    def step(self):
        self.seq += 1
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            p = self.a.decide({"canonical": _obs(self.room, self.energy, self.seq, self.self_id)})
        turn = next(json.loads(x) for x in out.getvalue().splitlines() if x.startswith("{") and '"turn"' in x)
        self.turns.append((self.room, p.action, p.target_id, turn["source"], turn.get("s4_hold")))
        if p.action == "MOVE":
            self.room = dict(EXITS[self.room])[p.target_id]
            self.energy -= 1
        elif p.action == "WAIT" and self.energy < 2:
            self.energy += 1
        return self.turns[-1]


def _adapter(role, *, independent, tmp):
    from noema_orin.memory import WorldMap
    from noema_orin.orin_adapter import OrinAdapter
    from noema_orin.roles import role_for

    spec = role_for(role, independent_mode=independent)
    a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
    a.allowed = frozenset(spec["allow"])
    a.verbs = set(spec["verbs"])
    a.supply = set(spec.get("supply") or ())
    a.default_args = dict(spec.get("args") or {})
    a.independent_mode = independent
    a.world_map = None if independent else WorldMap(Path(tmp))
    return a


@unittest.skipUnless(_HAS_CLIENT, "needs noema_client")
class M03IndependentLoopBreak(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.a = _adapter("custodian", independent=True, tmp=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_loop_break_explores_instead_of_flipping_two_rooms(self):
        world = _World(self.a, CIVIC, 1, "player.Rivet-Custodian")
        with patch.object(self.a, "_plan", return_value=None):
            for _ in range(12):
                world.step()
        sources = [t[3] for t in world.turns[:3]]
        self.assertEqual(sources, ["idle_skip", "idle_skip", "loop_break"], "the no-route WAITs still break")
        self.assertIsNone(world.turns[0][4], "a no-route WAIT is not an S4 hold")
        rooms = {t[0] for t in world.turns}
        self.assertGreaterEqual(len(rooms), 3, f"m03 flipped between two rooms: {world.turns}")
        second_exit_from_civic = [t[2] for t in world.turns if t[0] == CIVIC and t[1] == "MOVE"][1]
        self.assertEqual(second_exit_from_civic, "east", "the archive was just seen; the generator hall was not")


@unittest.skipUnless(_HAS_CLIENT, "needs noema_client")
class M02S4Hold(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.a = _adapter("quartermaster", independent=False, tmp=self.tmp.name)

    def tearDown(self):
        self.a.world_map.close()
        self.tmp.cleanup()

    def _run(self, n, energy=2):
        world = _World(self.a, CIVIC, energy, "player.Tallow-Quartermaster")
        with patch.object(self.a, "_plan", return_value=None):
            for _ in range(n):
                world.step()
        return world.turns

    def test_s4_wait_holds_up_to_the_bound_then_breaks(self):
        self.assertEqual(self.a.s4_hold_turns, S4_HOLD_TURNS)
        turns = self._run(S4_HOLD_TURNS + 1)
        held = turns[:S4_HOLD_TURNS]
        self.assertEqual([(t[0], t[1], t[3]) for t in held], [(CIVIC, "WAIT", "idle_skip")] * S4_HOLD_TURNS,
                         f"m02 walked off its role work: {turns}")
        self.assertEqual([t[4] for t in held], list(range(1, S4_HOLD_TURNS + 1)), "the turn line counts the hold")
        self.assertEqual((turns[-1][1], turns[-1][3]), ("MOVE", "loop_break"), "past the bound the guard acts")

    def test_bound_two_is_the_old_behaviour(self):
        self.a.s4_hold_turns = 2
        turns = self._run(3)
        self.assertEqual([t[3] for t in turns], ["idle_skip", "idle_skip", "loop_break"])

    def test_bound_zero_never_marks_a_hold(self):
        self.a.s4_hold_turns = 0
        turns = self._run(3)
        self.assertEqual([t[4] for t in turns], [None, None, None])
        self.assertEqual(turns[-1][3], "loop_break")

    def test_held_wait_refuels_without_spending_it(self):
        turns = self._run(4, energy=1)
        self.assertEqual([t[1] for t in turns], ["WAIT"] * 4, "no MOVE spends the WAIT's energy inside the bound")


if __name__ == "__main__":
    unittest.main()
