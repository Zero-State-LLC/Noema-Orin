"""Controller-local advisory leases are atomic, bounded and scope isolated."""

import concurrent.futures
import tempfile
import threading
import unittest
from pathlib import Path

from noema_orin.memory import WorldMap


class _ReadBarrier:
    """Force old SELECT-before-write contenders to observe the same empty row."""
    def __init__(self, db, barrier):
        self.db = db
        self.barrier = barrier

    def execute(self, sql, parameters=()):
        cursor = self.db.execute(sql, parameters)
        if sql.startswith("SELECT member, expires_seq FROM cohort_claims"):
            row = cursor.fetchone()
            self.barrier.wait(timeout=5)
            return type("Result", (), {"fetchone": lambda self: row})()
        return cursor

    def __enter__(self):
        self.db.__enter__()
        return self

    def __exit__(self, *args):
        return self.db.__exit__(*args)

    def close(self):
        self.db.close()


class ClaimAtomicityTests(unittest.TestCase):
    def test_claim_scope_binds_world_and_genesis_without_guessing(self):
        import noema_orin.memory as memory_module

        scope = getattr(memory_module, "claim_scope", lambda canonical: "")
        one = scope({"world": "world.1", "genesis_id": "genesis.1"})
        self.assertTrue(one, "independently observed world/genesis must scope advisory claims")
        self.assertEqual(one, scope({"world_id": "world.1", "genesis_id": "genesis.1"}))
        self.assertNotEqual(one, scope({"world": "world.1", "genesis_id": "genesis.2"}))
        self.assertNotEqual(one, scope({"world": "world.2", "genesis_id": "genesis.1"}))
        self.assertEqual(scope({"world": "world.1"}), "")
        self.assertEqual(scope({"world": {}, "genesis_id": "genesis.1"}), "")

    def test_route_reads_only_current_observed_scope(self):
        import noema_orin.memory as memory_module
        from noema_orin.planner import route

        scope = getattr(memory_module, "claim_scope", lambda canonical: "")
        with tempfile.TemporaryDirectory() as root, WorldMap(Path(root)) as wm:
            wm.observe("room.start", "start", 10, ["room.a", "room.b"], [])
            wm.observe("room.a", "a", 10, [], [])
            wm.observe("room.b", "b", 10, [], [])
            wm.observe_shared_work("room.a", "scout", {"sequence": 10, "entities": [{"entity_id": "infra.a", "entity_type": "INFRASTRUCTURE", "condition": 20}]})
            wm.observe_shared_work("room.b", "scout", {"sequence": 10, "entities": [{"entity_id": "infra.b", "entity_type": "INFRASTRUCTURE", "condition": 50}]})
            canonical = {"world": "world.1", "genesis_id": "genesis.1", "sequence": 11,
                         "location": {"room_id": "room.start", "exits": [
                             {"direction": "a", "to_room_id": "room.a"}, {"direction": "b", "to_room_id": "room.b"}]}}
            wm.claim_target("infra.a", "peer", "REPAIR", 10, scope=scope(canonical))
            self.assertEqual(route(canonical, wm, {"REPAIR"}, explorer=False, me="worker"), "b")
            self.assertEqual(route({**canonical, "genesis_id": "genesis.2"}, wm, {"REPAIR"}, explorer=False, me="worker"), "a")

    def test_concurrent_empty_target_has_exactly_one_winner(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            WorldMap(root).close()
            barrier = threading.Barrier(2)
            def acquire(member):
                with WorldMap(root) as wm:
                    wm.db = _ReadBarrier(wm.db, barrier)
                    return wm.claim_target("entity.1", member, "REPAIR", 10)
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                winners = list(pool.map(acquire, ("player.a", "player.b")))
            self.assertEqual(sum(winners), 1, "advisory acquisition must not let both peers win")

    def test_real_connections_contend_atomically_in_each_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            WorldMap(root).close()
            for scope in ("", "hosted:test"):
                barrier = threading.Barrier(4)
                def acquire(index):
                    with WorldMap(root) as wm:
                        barrier.wait(timeout=5)
                        return wm.claim_target("entity.race", f"player.{index}", "REPAIR", 50, scope=scope)
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    self.assertEqual(sum(pool.map(acquire, range(4))), 1)

    def test_scopes_release_refresh_restart_and_expiry_are_isolated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with WorldMap(root) as wm:
                self.assertTrue(wm.claim_target("entity.1", "player.a", "REPAIR", 10, ttl=8, scope="hosted:test"))
                self.assertTrue(wm.claim_target("entity.1", "player.b", "REPAIR", 10, scope="offline:fixture"))
                self.assertEqual(wm.active_claims(11), {})
            with WorldMap(root) as wm:
                self.assertFalse(wm.claim_target("entity.1", "player.b", "REPAIR", 11, scope="hosted:test"))
                self.assertTrue(wm.claim_target("entity.1", "player.a", "REPAIR", 12, ttl=8, scope="hosted:test"))
                self.assertEqual(wm.active_claims(13, scope="hosted:test", exclude_member="player.a"), {})
                wm.release_claim("entity.1", member="player.b", scope="hosted:test")
                self.assertIn("entity.1", wm.active_claims(13, scope="hosted:test"))
                wm.release_claim("entity.1", scope="offline:fixture")
                self.assertEqual(wm.active_claims(13, scope="offline:fixture"), {})
                self.assertFalse(wm.claim_target("entity.1", "player.b", "REPAIR", 19, scope="hosted:test"))
                self.assertTrue(wm.claim_target("entity.1", "player.b", "REPAIR", 20, scope="hosted:test"))
                self.assertEqual(wm.active_claims(21, scope="hosted:test")["entity.1"]["member"], "player.b")
