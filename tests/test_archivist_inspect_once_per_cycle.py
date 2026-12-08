"""#426: the archivist INSPECTs each target at most once per world cycle.

Live shape (`TELEMETRY`, m04's turn lines, 2026-12-08): in m04's last 400 turns, 379 were EVIDENCE_INSPECTs in
`room.civic-exchange`, rotating through 25 memorials. Each one came back exactly 25 INSPECTs later, because
`seen` only covered the novelty window (6 to 30 recent INSPECTs). The consequence was "Memorial Economic is here.".

Engine `acfac76`: INSPECT's only state change is `applyInspectEvidence` -> `creditInspect`, which sets
`inspects[subject] = observation`. So re-inspecting an unchanged entity in the same cycle adds no evidence.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from noema_orin.memory import Memory, WorldMap
from noema_orin.orin_adapter import OrinAdapter
from noema_orin.players import build_policy
from noema_orin.roles import role_for

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
CIVIC = "room.civic-exchange"
MEMORIALS = [f"entity.memorial.m{i:02d}" for i in range(25)]


def _adapter(tmp: str) -> OrinAdapter:
    spec = role_for("archivist")
    ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief=str(spec["brief"]))
    ad.allowed = frozenset(spec["allow"])
    ad.verbs = set(spec["verbs"])
    ad.default_args = dict(spec.get("args") or {})
    ad.self_id = "player.fixture.archivist"
    ad.health.role = "m-archivist"
    ad.memory = Memory(Path(tmp) / "mind")
    ad.world_map = WorldMap(Path(tmp) / "map")
    return ad


def _raw(seq: int, cycle: int) -> dict:
    return {
        "sequence": seq,
        "cycle": cycle,
        "player_id": "player.fixture.archivist",
        "world": "world.watch-qualification",
        "location": {"room_id": CIVIC, "name": "Civic Exchange", "entities": [],
                     "exits": [{"direction": "east", "to_room_id": "room.generator-hall"}]},
        "budgets": {"energy": 5, "attention": 8, "compute": 60, "storage": 16},
        "affordances": [{"action": "INSPECT", "target_id": m, "available": True} for m in MEMORIALS]
        + [{"action": "MOVE", "target_id": "east", "direction": "east", "available": True},
           {"action": "WAIT", "available": True}],
    }


@unittest.skipUnless(_HAS_CLIENT, "needs noema_client")
class ArchivistInspectsOncePerCycle(unittest.TestCase):
    def setUp(self):
        from noema_client.observations import prepare_context, to_observation

        self._ctx = lambda raw: prepare_context(to_observation(raw), [], build_policy("archivist"))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ad = _adapter(tmp.name)
        self.addCleanup(self.ad.memory.close)
        self.addCleanup(self.ad.world_map.close)
        self.seq = 1000

    def _turns(self, n: int, cycle: int) -> list[tuple[str, str | None, str | None]]:
        out = []
        for _ in range(n):
            self.seq += 1
            with contextlib.redirect_stdout(io.StringIO()):
                p = self.ad.decide(self._ctx(_raw(self.seq, cycle)))
            out.append((p.action, p.target_id, self.ad.last_playbook_state))
        return out

    def test_no_memorial_is_inspected_twice_in_one_cycle(self):
        turns = self._turns(40, cycle=24670)
        inspected = Counter(t for a, t, _ in turns if a == "INSPECT")
        self.assertEqual(max(inspected.values()), 1, inspected.most_common(3))
        self.assertEqual(set(inspected), set(MEMORIALS), "each memorial is still inspected once")

    def test_after_the_round_it_stops_inspecting_here(self):
        turns = self._turns(40, cycle=24670)
        after = turns[len(MEMORIALS):]
        self.assertTrue(after)
        self.assertNotIn("EVIDENCE_INSPECT", {s for _, _, s in after}, after[:3])

    def test_a_new_cycle_allows_one_more_round(self):
        self._turns(30, cycle=24670)
        turns = self._turns(30, cycle=24671)
        inspected = Counter(t for a, t, _ in turns if a == "INSPECT")
        self.assertEqual(set(inspected), set(MEMORIALS))
        self.assertEqual(max(inspected.values()), 1)

    def test_a_replaced_inspect_does_not_count_as_inspected(self):
        """Only the final proposal counts: an INSPECT that a guard turned into a WAIT stays unseen."""
        from unittest.mock import patch

        from noema_client.types import ActionProposal

        self.seq += 1
        forced = lambda raw, prop, src: (ActionProposal(action="WAIT"), prop.action)  # noqa: E731 - CW-1's shape
        with contextlib.redirect_stdout(io.StringIO()), patch.object(self.ad, "_cycle_wait_apply", side_effect=forced):
            p = self.ad.decide(self._ctx(_raw(self.seq, 24670)))
        self.assertEqual(p.action, "WAIT")
        turns = self._turns(30, cycle=24670)
        inspected = Counter(t for a, t, _ in turns if a == "INSPECT")
        self.assertEqual(set(inspected), set(MEMORIALS))


if __name__ == "__main__":
    unittest.main()
