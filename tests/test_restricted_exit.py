"""D-104: after the engine refuses a MOVE as restricted, leave that exit alone for ACCESS_DURATION_CYCLES.

Live (2026-11-29 01:09Z to 01:30Z): m06 (surveyor) stood in room.relay-quarter and sent MOVE east 14 times. Each was
refused MOVE_REJECTED "That route is restricted." (an access DENY on the exit, engine `isAccessDenied`). The engine
kept the exit in location.exits and its MOVE affordance `available: true`, and the idle_skip branch's route() picked
the least recently seen neighbour, Generator Hall, every time. The session's rejection rate was 0.438 against the RSI
hard-fail limit of 0.15, so a candidate canary in flight would have been rolled back for it whatever its patch did.

Shapes below are copied from m06's transitions at 01:10:38Z (affordances, exits, cycle 23408).
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
RQ = "room.relay-quarter"
EXITS = [
    {"direction": "south", "to_room_id": "room.civic-exchange", "to_room_name": "Civic Exchange", "two_way": True},
    {"direction": "down", "to_room_id": "room.infrastructure-vault", "to_room_name": "Infrastructure Vault", "two_way": True},
    {"direction": "east", "to_room_id": "room.generator-hall", "to_room_name": "Generator Hall", "two_way": True},
]


def _move_aff(direction, room_name):
    return {"action": "MOVE", "available": True, "cmd": f"move {direction}", "kind": "move",
            "label": f"Move {direction} \u00b7 {room_name}", "requires": {"energy": 2}, "target_id": direction,
            "verb": "MOVE"}


LIVE = {"attention": 8, "compute": 63, "energy": 6, "influence": 40, "storage": 0}  # m06 at 01:10Z: full hold
EMPTY_HOLD = {"attention": 8, "compute": 63, "energy": 8, "influence": 40, "storage": 16}


def _obs(consequence, *, cycle=23408, room=RQ, sequence=95541, resources=None):
    return {
        "self": "player.Perigee-Surveyor", "sequence": sequence, "cycle": cycle,
        "location": {"room_id": room, "name": "Relay Quarter", "entities": [], "exits": [dict(e) for e in EXITS]},
        "resources": dict(resources or LIVE),
        "last_consequence": consequence,
        "affordances": [_move_aff("south", "Civic Exchange"), _move_aff("down", "Infrastructure Vault"),
                        _move_aff("east", "Generator Hall"), {"action": "LOOK", "available": True},
                        {"action": "WAIT", "available": True}],
        "inventory": [], "players_here": [], "material_lots": [],
    }


class RestrictedExitHelpers(unittest.TestCase):
    def test_move_origin_reads_direction_or_destination(self):
        from types import SimpleNamespace

        from noema_orin.orin_adapter import _move_origin

        obs = _obs("You take in Relay Quarter.")
        self.assertEqual(_move_origin(obs, SimpleNamespace(action="MOVE", target_id="east", arguments={})),
                         (RQ, "east"))
        self.assertEqual(_move_origin(obs, SimpleNamespace(action="MOVE", target_id="room.generator-hall",
                                                           arguments={})), (RQ, "east"))
        self.assertEqual(_move_origin(obs, SimpleNamespace(action="MOVE", target_id=None,
                                                           arguments={"direction": "down"})), (RQ, "down"))
        self.assertIsNone(_move_origin(obs, SimpleNamespace(action="WAIT", target_id=None, arguments={})))
        self.assertIsNone(_move_origin(obs, SimpleNamespace(action="MOVE", target_id=None, arguments={})))

    def test_without_exits_copies_and_closes(self):
        from noema_orin.orin_adapter import _without_exits

        obs = _obs("That route is restricted.")
        out = _without_exits(obs, {"east"})
        self.assertEqual([e["direction"] for e in out["location"]["exits"]], ["south", "down"])
        east = [a for a in out["affordances"] if a.get("target_id") == "east"]
        self.assertEqual([a["available"] for a in east], [False])
        self.assertEqual(len(obs["location"]["exits"]), 3, "the observation itself is not changed")
        self.assertTrue(all(a.get("available") for a in obs["affordances"]))


@unittest.skipUnless(_HAS_CLIENT, "needs noema_client")
class RestrictedExitDecide(unittest.TestCase):
    def setUp(self):
        from noema_orin.memory import WorldMap
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        self.tmp = tempfile.TemporaryDirectory()
        spec = role_for("surveyor")
        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        a.allowed = frozenset(spec["allow"])
        a.verbs = set(spec["verbs"])
        a.supply = set(spec.get("supply") or ())
        a.default_args = dict(spec.get("args") or {})
        a.explorer = True
        a.world_map = WorldMap(Path(self.tmp.name))
        # Generator Hall is the least recently seen neighbour, as it was for m06: route() picks east.
        a.world_map.observe("room.generator-hall", "Generator Hall", 100, [RQ], ["RECHARGE"])
        a.world_map.observe("room.civic-exchange", "Civic Exchange", 95000, [RQ], ["HARVEST"])
        a.world_map.observe("room.infrastructure-vault", "Infrastructure Vault", 95100, [RQ], [])
        self.a = a

    def tearDown(self):
        self.a.world_map.close()
        self.tmp.cleanup()

    def _decide(self, obs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            p = self.a.decide({"canonical": obs})
        lines = [json.loads(x) for x in out.getvalue().splitlines() if x.startswith("{")]
        turn = next(x for x in lines if "turn" in x)
        return p, turn, lines

    def test_live_run_does_not_repeat_the_restricted_exit(self):
        """The m06 run: east first (least recent), then refused. Before D-104 every following MOVE was east too."""
        p, turn, _ = self._decide(_obs("You take in Relay Quarter."))
        self.assertEqual((p.action, p.target_id, turn["source"]), ("MOVE", "east", "idle_skip"))
        moves = []
        for i, cycle in enumerate((23408, 23409, 23409, 23410, 23411)):
            p, turn, lines = self._decide(_obs("That route is restricted.", cycle=cycle, sequence=95542 + i))
            if p.action == "MOVE":
                moves.append(p.target_id)
                break  # it left the room
        self.assertEqual(moves, ["south"], "the least recent open exit, on the first turn after the refusal")
        self.assertEqual(self.a.restricted_exits, {(RQ, "east"): 23408 + 4})
        self.assertEqual(turn.get("avoided_exits"), ["east"], "the turn line names the closed exit")
        self.assertEqual([x["restricted_exit"] for x in lines if "restricted_exit" in x],
                         [{"room": RQ, "direction": "east", "until_cycle": 23412}])

    def test_explicit_unavailable_offer_prevents_first_route_attempt(self):
        obs = _obs("You take in Relay Quarter.")
        obs["affordances"][2]["available"] = False
        proposal, turn, _ = self._decide(obs)
        self.assertEqual((proposal.action, proposal.target_id), ("MOVE", "south"))
        self.assertEqual(turn["avoided_exits"], ["east"])
        self.assertEqual(len(obs["location"]["exits"]), 3)
        self.assertEqual(self.a.restricted_exits, {})
        proposal, _, _ = self._decide(_obs("You take in Relay Quarter."))
        self.assertEqual((proposal.action, proposal.target_id), ("MOVE", "east"))

    def test_all_explicitly_unavailable_routes_do_not_move(self):
        obs = _obs("You take in Relay Quarter.")
        for offer in obs["affordances"]:
            if offer["action"] == "MOVE":
                offer["available"] = False
        self.a._ask = lambda *_a, **_k: None
        proposal, turn, _ = self._decide(obs)
        self.assertNotEqual(proposal.action, "MOVE")
        self.assertEqual(turn["avoided_exits"], ["down", "east", "south"])

    def test_loop_break_skips_the_restricted_exit(self):
        """m02, m03 and m05 had loop_break MOVEs refused at the same exit. Loop break reads the same exits."""
        self.a.restricted_exits = {(RQ, "east"): 23412}
        self.a.recent = [{"action": "WAIT", "target": None}] * 2
        from noema_client.types import ActionProposal

        self.a._ask = lambda *_a, **_k: ActionProposal(action="WAIT")
        self.a._plan = lambda *_a, **_k: ActionProposal(action="WAIT")
        # Empty hold: a planner WAIT that refuels (cargo aboard) is exempt from loop break, so use the empty case.
        p, turn, _ = self._decide(_obs("You wait.", cycle=23409, resources=EMPTY_HOLD))
        self.assertEqual(turn["source"], "loop_break")
        self.assertEqual((p.action, p.target_id), ("MOVE", "south"), "least recent of the open exits")

    def test_expires_after_the_access_duration(self):
        self.a.restricted_exits = {(RQ, "east"): 23412}
        p, turn, _ = self._decide(_obs("You take in Relay Quarter.", cycle=23412))
        self.assertNotEqual(p.target_id, "east", "cycle 23412 is the last closed cycle (engine: cycle > expires)")
        p, turn, _ = self._decide(_obs("You take in Relay Quarter.", cycle=23413, sequence=95700))
        self.assertEqual((p.action, p.target_id), ("MOVE", "east"), "open again at cycle 23413")
        self.assertEqual(self.a.restricted_exits, {})

    def test_only_this_rooms_exit_is_closed(self):
        """A restriction recorded in another room does not hide the same direction here."""
        self.a.restricted_exits = {("room.archive", "east"): 23412}
        p, turn, _ = self._decide(_obs("You take in Relay Quarter."))
        self.assertEqual((p.action, p.target_id), ("MOVE", "east"))
        self.assertNotIn("avoided_exits", turn)

    def test_other_refusals_do_not_close_an_exit(self):
        """A MOVE refused for energy (BUDGET_EXCEEDED) or by a stale head is not an access restriction."""
        self._decide(_obs("You take in Relay Quarter."))
        for text in ("You do not have enough energy.", "You take in Relay Quarter."):
            self.a._last_move = (RQ, "east")
            _, turn, _ = self._decide(_obs(text))
            self.assertNotIn("avoided_exits", turn)
        self.assertEqual(self.a.restricted_exits, {})

    def test_unavailable_route_is_avoided_for_one_decision(self):
        self._decide(_obs("You take in Relay Quarter."))
        proposal, turn, _ = self._decide(_obs("That route is unavailable."))
        self.assertEqual((proposal.action, proposal.target_id), ("MOVE", "south"))
        self.assertEqual(turn["avoided_exits"], ["east"])
        self.assertEqual(self.a.restricted_exits, {})
        _, turn, _ = self._decide(_obs("You take in Relay Quarter."))
        self.assertNotIn("avoided_exits", turn)

    def test_a_move_that_left_the_room_records_nothing(self):
        """The consequence text after a successful MOVE is about the new room; only a refusal in the same room counts."""
        self._decide(_obs("You take in Relay Quarter."))
        self._decide(_obs("That route is restricted.", room="room.generator-hall"))
        self.assertEqual(self.a.restricted_exits, {})

    def test_transition_log_keeps_the_raw_observation(self):
        """D-078 transitions are training data: they record what the engine showed, not the closed copy."""
        rows = []

        class Log:
            def append(self, *, canonical, proposal, source):
                rows.append(canonical)

        self.a.transition_log = Log()
        self.a.restricted_exits = {(RQ, "east"): 23412}
        self._decide(_obs("That route is restricted."))
        self.assertEqual(len(rows[-1]["location"]["exits"]), 3)


class ClientFloorTests(unittest.TestCase):
    def test_the_client_floor_carries_the_move_refusal(self):
        """D-104 sees "That route is restricted." only because the client copies a MOVE_REJECTED's text into the next
        observation's last_consequence (noema-client #91, first released in 0.3.6). With 0.3.4 and 0.3.5 it never did,
        so the rule could not fire during the 12-03 to 12-05 burst (D-139). The dependency floor must keep that copy."""
        import re

        text = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
        floor = re.search(r'"noema-client>=(\d+)\.(\d+)\.(\d+)', text)
        self.assertIsNotNone(floor)
        self.assertGreaterEqual(tuple(int(x) for x in floor.groups()), (0, 3, 6))


if __name__ == "__main__":
    unittest.main()
