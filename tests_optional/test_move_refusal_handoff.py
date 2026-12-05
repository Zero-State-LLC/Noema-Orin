"""Exercise the official client's rejected MOVE handoff with an Orin resident."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from noema_client.errors import FailureClass
from noema_client.runner import Runner
from noema_client.types import CommandResult

from noema_orin.memory import WorldMap
from noema_orin.orin_adapter import OrinAdapter
from noema_orin.roles import role_for


class MoveRefusalHandoff(unittest.TestCase):
    def test_restricted_move_reaches_orin_and_another_exit_settles(self):
        origin, restricted, alternative = "room.civic-exchange", "room.relay-quarter", "room.archive"
        exits = [
            {"direction": "east", "to_room_id": restricted},
            {"direction": "south", "to_room_id": alternative},
        ]
        observation = {
            "player_id": "player.fixture",
            "world_name": "Fixture World",
            "in_world": True,
            "sequence": 126127,
            "cycle": 23408,
            "location": {"room_id": origin, "entities": [], "exits": exits},
            "budgets": {"attention": 8, "compute": 63, "energy": 8, "storage": 0},
            "available_actions": ["MOVE", "LOOK", "WAIT"],
            "affordances": [
                {"action": "MOVE", "target_id": e["direction"], "available": True, "requires": {"energy": 2}}
                for e in exits
            ] + [{"action": "LOOK", "available": True}, {"action": "WAIT", "available": True}],
        }
        refusal = {**observation, "consequence": "That route is restricted."}
        arrival = {
            **observation,
            "sequence": observation["sequence"] + 1,
            "location": {"room_id": alternative, "entities": [], "exits": []},
            "budgets": {**observation["budgets"], "energy": 6},
        }

        def result(payload, error=None, *, settled=False):
            return CommandResult(
                ok=error is None, observation=payload, error=error, settled=settled,
                http_status=200,
                failure=FailureClass.ACTION_REJECTED if error else None,
                idempotency_key="fixture-key", request_id="fixture-request", world_status="ACTIVE",
            )

        gateway = Mock()
        gateway.send_command.side_effect = [
            result(refusal, {"code": "MOVE_REJECTED", "message": refusal["consequence"]}),
            result(observation),
            result(arrival, settled=True),
        ]

        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            adapter = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="fixture", brief="fixture")
            role = role_for("surveyor")
            adapter.allowed = frozenset(role["allow"])
            adapter.verbs = set(role["verbs"])
            adapter.supply = set(role.get("supply") or ())
            adapter.default_args = dict(role.get("args") or {})
            adapter.explorer = True
            adapter.world_map = WorldMap(Path(temp))
            try:
                adapter.world_map.observe(restricted, "Relay Quarter", 100, [origin], ["RECHARGE"])
                adapter.world_map.observe(alternative, "Archive", 90000, [origin], ["HARVEST"])
                runner = Runner(gateway, adapter)
                runner.ingest(observation, world_status="ACTIVE")

                denied = runner.turn()
                self.assertEqual((denied.proposal.action, denied.proposal.target_id), ("MOVE", "east"))
                self.assertFalse(denied.ok)
                self.assertEqual(runner.observation.location["room_id"], origin)
                self.assertEqual(runner.observation.sequence, observation["sequence"])
                self.assertEqual(runner.observation.resources, observation["budgets"])

                moved = runner.turn()
                self.assertEqual((moved.proposal.action, moved.proposal.target_id), ("MOVE", "south"))
                self.assertTrue(moved.ok and moved.result.settled)
                self.assertEqual(runner.observation.location["room_id"], alternative)
                self.assertEqual(adapter.restricted_exits, {(origin, "east"): observation["cycle"] + 4})
            finally:
                adapter.world_map.close()

        self.assertEqual(
            [(c.args[0], c.args[1]) for c in gateway.send_command.call_args_list],
            [("MOVE", {"direction": "east"}), ("OBSERVE", {}), ("MOVE", {"direction": "south"})],
        )
