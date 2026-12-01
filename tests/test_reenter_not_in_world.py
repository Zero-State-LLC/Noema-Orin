"""D-098 -> D-126: structured `NOT_IN_WORLD` / `in_world` reentry & `noema-client 0.3.2` Runner auto-enter.

Under `noema-client 0.2.0`, `_needs_reentry` scraped prose (`last_consequence` starting with
`"Enter the world first."`). Under `noema-client 0.3.2`:
- `prepare_context()["canonical"]` carries structured `in_world`,
- `_needs_reentry` inspects structured `in_world is False` or `error_code == "NOT_IN_WORLD"`, and
- `Runner.turn()` (`auto_enter=True`) automatically enters and retries when a turn command returns `NOT_IN_WORLD`.
"""
from __future__ import annotations

import importlib.util
import unittest

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
DEFAULT = {"attention": 8, "compute": 64, "energy": 80, "influence": 40, "storage": 16}


def _obs(*, in_world: bool | None = True, error_code: str | None = None,
         consequence: str = "You wait.") -> dict:
    obs = {
        "self": "player.Tallow-Quartermaster", "sequence": 89945, "cycle": 23163,
        "location": {"room_id": "room.civic-exchange", "entities": [],
                     "exits": [{"direction": "north", "to_room_id": "room.archive"}]},
        "resources": dict(DEFAULT), "last_consequence": consequence,
        "affordances": [
            {"action": "HARVEST", "available": True, "kind": "resource", "operation": "HARVEST",
             "target_id": "entity.salvage-cache", "verb": "COMMIT"},
            {"action": "WAIT", "available": True},
        ],
        "inventory": [], "players_here": [],
    }
    if in_world is not None:
        obs["in_world"] = in_world
    if error_code is not None:
        obs["error_code"] = error_code
    return obs


class NeedsReentry(unittest.TestCase):
    def test_structured_fields_trigger_reentry(self):
        from noema_orin.orin_adapter import _needs_reentry

        self.assertTrue(_needs_reentry({"in_world": False}))
        self.assertTrue(_needs_reentry({"error_code": "NOT_IN_WORLD"}))
        self.assertTrue(_needs_reentry({"error": {"code": "NOT_IN_WORLD"}}))

    def test_prose_consequence_is_no_longer_scraped(self):
        from noema_orin.orin_adapter import _needs_reentry

        self.assertFalse(_needs_reentry({"last_consequence": "Enter the world first."}))
        self.assertFalse(_needs_reentry({"last_consequence": "  enter the world first "}))
        self.assertFalse(_needs_reentry({"in_world": True}))
        self.assertFalse(_needs_reentry({}))


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class ReentersAfterNotInWorld(unittest.TestCase):
    def _adapter(self, tmp):
        from pathlib import Path

        from noema_orin.memory import Memory
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        spec = role_for("quartermaster")
        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        a.allowed = frozenset(spec["allow"])
        a.verbs = set(spec["verbs"])
        a.default_args = dict(spec.get("args") or {})
        a.health.role = "Tallow-quartermaster"
        a.memory = Memory(Path(tmp) / "mind")
        return a

    def _step(self, a, obs):
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            p = a.decide({"canonical": obs})
        lines = [ln for ln in out.getvalue().splitlines() if ln.startswith('{"turn"')]
        return p, lines

    def test_structured_not_in_world_proposes_enter_world(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            for kwargs in ({"in_world": False}, {"in_world": None, "error_code": "NOT_IN_WORLD"}):
                with self.subTest(**kwargs):
                    a = self._adapter(d)
                    p, lines = self._step(a, _obs(**kwargs))
                    self.assertEqual(p.action, "ENTER_WORLD")
                    self.assertEqual(json.loads(lines[-1])["source"], "reenter")
                    self.assertEqual(a.stats.get("reenter"), 1)

    def test_repeated_structured_not_in_world_is_not_loop_broken(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            a = self._adapter(d)
            actions = [self._step(a, _obs(in_world=False))[0].action for _ in range(3)]
            self.assertEqual(actions, ["ENTER_WORLD"] * 3, "a loop-break MOVE would only be refused again")

    def test_skips_the_planner_on_the_wiped_observation(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            a = self._adapter(d)
            called = []
            a._plan = lambda *args, **kw: called.append(1)
            self._step(a, _obs(in_world=False))
            self.assertEqual(called, [], "the observation is the entry room with default budgets, not this Player")

    def test_normal_observation_is_unchanged(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            a = self._adapter(d)
            p, _ = self._step(a, _obs(in_world=True, consequence="You enter Perihelion Reach."))
            self.assertNotEqual(p.action, "ENTER_WORLD")
            self.assertNotIn("reenter", a.stats)

    def test_runner_auto_reenters_on_not_in_world(self):
        from noema_client.errors import FailureClass
        from noema_client.policy import ClientPolicy
        from noema_client.runner import Runner
        from noema_client.types import ActionProposal, CommandResult

        sent: list[str] = []

        class _Gateway:
            def send_command(self, command, arguments=None, **_kw):
                cmd = str((arguments or {}).get("operation") or command).upper()
                sent.append(cmd)
                if cmd == "HARVEST" and sent.count("HARVEST") == 1:
                    return CommandResult(
                        ok=False, observation=None,
                        error={"code": "NOT_IN_WORLD", "message": "Enter the world first."},
                        settled=False, http_status=200, failure=FailureClass.ACTION_REJECTED,
                        idempotency_key="k1", request_id="r1",
                    )
                return CommandResult(
                    ok=True,
                    observation={
                        "world_status": "ACTIVE", "in_world": True, "sequence": 2,
                        "location": {"room_id": "room.a", "name": "A", "entities": [], "exits": []},
                        "budgets": dict(DEFAULT), "available_actions": ["HARVEST", "WAIT"],
                        "affordances": [{"action": "HARVEST", "available": True, "target_id": "entity.salvage-cache"}],
                    },
                    error=None, settled=True, http_status=200, failure=None,
                    idempotency_key="k2", request_id="r2", world_status="ACTIVE",
                )

            def close(self):
                return None

        class _Adapter:
            def decide(self, _ctx):
                return ActionProposal(action="HARVEST", target_id="entity.salvage-cache")

        runner = Runner(_Gateway(), _Adapter(), ClientPolicy(allow_harvest=True), auto_enter=True)
        runner.ingest(_obs(in_world=True))
        turn = runner.turn()
        self.assertTrue(turn.ok)
        self.assertEqual(sent, ["HARVEST", "ENTER_WORLD", "HARVEST"])


if __name__ == "__main__":
    unittest.main()
