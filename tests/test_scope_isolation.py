"""Physical scope isolation, not row-filter promises."""
import dataclasses
import hashlib
import os
import stat
import importlib
import tempfile
import unittest
from pathlib import Path

from noema_orin.memory import Memory, WorldMap


class ScopeIsolationTests(unittest.TestCase):
    def api(self):
        self.assertTrue(hasattr(Memory, "scoped"), "Phase II requires a strict Memory constructor")
        return importlib.import_module("noema_orin.scope")

    def scope(self, **changes):
        values = dict(world_id="world.one", genesis_id="genesis.one", profile="hosted",
                      protocol="canonical.v1", controller_id="controller.one", player_id="player.one")
        values.update(changes)
        return self.api().PersistenceScope(**values)

    def test_strict_api_and_immutable_scope(self):
        scope = self.scope()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            scope.world_id = "other"
        for field in dataclasses.fields(scope):
            for bad in ("", " ", None, 1, "line\nbreak"):
                with self.subTest(field=field.name, bad=bad), self.assertRaises(ValueError):
                    self.scope(**{field.name: bad})
        with tempfile.TemporaryDirectory() as tmp:
            for store in (Memory, WorldMap):
                with self.assertRaises(ValueError):
                    store.scoped(Path(tmp), scope=None)

    def test_canonical_evidence_missing_and_conflicting(self):
        cls = self.api().PersistenceScope
        args = dict(profile="hosted", protocol="canonical.v1", controller_id="controller.one")
        canonical = dict(world="world.one", world_id="world.one", genesis_id="genesis.one", self="player.one")
        self.assertEqual(cls.from_canonical(canonical, **args), self.scope())
        for key in ("genesis_id", "self"):
            bad = dict(canonical)
            del bad[key]
            with self.assertRaises(ValueError):
                cls.from_canonical(bad, **args)
        for changes in ({"world": "other"}, {"player_id": "other"}, {"genesis_hash": "other"}):
            with self.assertRaises(ValueError):
                cls.from_canonical({**canonical, **changes}, **args)
        with self.assertRaises(ValueError):
            cls.from_canonical(canonical, expected=self.scope(world_id="other"), **args)
        with self.assertRaises(ValueError):
            cls.from_canonical({"ready": True, "world_id": "world.one", "genesis_id": "genesis.one"}, **args)

    def test_paths_shared_for_six_actors_private_for_each(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            actors = [self.scope(controller_id=f"controller.{i}", player_id=f"player.{i}") for i in range(6)]
            self.assertEqual(len({s.shared_path(root) for s in actors}), 1)
            self.assertEqual(len({s.private_path(root) for s in actors}), 6)
            hostile = self.scope(world_id="../../outside", player_id="/absolute")
            for path in (hostile.shared_path(root), hostile.private_path(root)):
                self.assertTrue(path.is_relative_to(root))
                self.assertNotIn("outside", str(path))
            for field in ("world_id", "genesis_id", "profile", "protocol"):
                other = self.scope(**{field: "other"})
                self.assertNotEqual(other.shared_path(root), actors[0].shared_path(root))

    def test_physical_store_isolation_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scope = self.scope()
            with Memory.scoped(root, scope=scope) as memory:
                memory.remember("private fact", kind="observation", room="room", sequence=1)
                memory.note_player("peer", "helpful", sign=1, sequence=1)
            with WorldMap.scoped(root, scope=scope) as world:
                world.observe("room", "Room", 1, ["next"], ["REPAIR"])
                world.locate("player.one", "room", 5, 5, 1)
                world.record_work("player.one", "room", [("REPAIR", "target", "")], 1)
                world.claim_target("target", "player.one", "REPAIR", 1)
                world.observe_market_and_equipment("room", "player.one", {
                    "sequence": 1, "shop_listings": [{"listing_id": "listing", "stall_id": "stall"}]})
                with world.db:
                    world.db.execute("INSERT INTO shared_work VALUES (?,?,?,?,?,?)", ("room", "REPAIR", "target", 10, "player.one", 1))
                self.assertTrue(world.observed_listings())
                self.assertTrue(world.shared_work())
            with Memory.scoped(root, scope=scope) as memory:
                self.assertTrue(memory.recall("private"))
                self.assertTrue(memory.relations("peer"))
            for field in ("world_id", "genesis_id", "profile", "protocol"):
                other = self.scope(**{field: "other"})
                with Memory.scoped(root, scope=other) as memory, WorldMap.scoped(root, scope=other) as world:
                    self.assertEqual(memory.recall("private"), [])
                    self.assertEqual(memory.db.execute("SELECT count(*) FROM relations").fetchone()[0], 0)
                    for table in ("rooms", "exits", "offers", "positions", "work", "shop_listings", "cohort_claims", "shared_work"):
                        self.assertEqual(world.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
                    self.assertIsNone(world.next_hop("room", "next"))
            peer = self.scope(controller_id="peer", player_id="peer")
            with WorldMap.scoped(root, scope=peer) as world, Memory.scoped(root, scope=peer) as memory:
                self.assertEqual(world.next_hop("room", "next"), "next")
                self.assertEqual(memory.recall("private"), [])

    def test_embeddings_permissions_and_symlink_refusal(self):
        class Embedder:
            model_name = "fixture.only"

            def embed(self, text):
                return [1.0, 0.0]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scope = self.scope()
            with Memory.scoped(root, scope=scope, embedder=Embedder()) as memory:
                memory.remember("private semantic fact", kind="fact", room="room", sequence=1)
                self.assertEqual(memory.db.execute("SELECT count(*) FROM fact_embeddings").fetchone()[0], 1)
            for field in ("controller_id", "player_id", "world_id", "genesis_id", "profile", "protocol"):
                with Memory.scoped(root, scope=self.scope(**{field: "other"}), embedder=Embedder()) as memory:
                    self.assertEqual(memory.recall("unrelated query"), [])
                    self.assertEqual(memory.db.execute("SELECT count(*) FROM fact_embeddings").fetchone()[0], 0)
            db = scope.private_path(root) / "memory.db"
            self.assertEqual(stat.S_IMODE(os.stat(db).st_mode), 0o600)
            alternate = self.scope(world_id="symlink")
            path = alternate.shared_path(root)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(scope.private_path(root), target_is_directory=True)
            with self.assertRaises(ValueError):
                WorldMap.scoped(root, scope=alternate)

    def test_legacy_quarantine_inventory_is_read_only(self):
        module = self.api()
        with tempfile.TemporaryDirectory() as tmp:
            # The inventory skips files under any symlinked parent, and macOS temp dirs sit under /var -> /private/var.
            root = Path(tmp).resolve()
            legacy = root / "m01" / "mind" / "memory.db"
            legacy.parent.mkdir(parents=True)
            legacy.write_bytes(b"unscoped historical bytes")
            before = hashlib.sha256(legacy.read_bytes()).hexdigest()
            inventory = module.quarantine_inventory(root)
            self.assertEqual(len(inventory), 1)
            self.assertEqual(inventory[0]["sha256"], before)
            self.assertEqual(inventory[0]["status"], "QUARANTINED_UNSCOPED")
            with Memory.scoped(root, scope=self.scope()), WorldMap.scoped(root, scope=self.scope()):
                pass
            self.assertEqual(legacy.read_bytes(), b"unscoped historical bytes")
            self.assertEqual(module.quarantine_inventory(root), inventory)


if __name__ == "__main__":
    unittest.main()
