"""Phase II runtime integration, not live activation qualification."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SDK = importlib.util.find_spec("noema_client") is not None


@unittest.skipUnless(SDK, "official noema-client integration profile")
class Phase2RuntimeTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.orin_adapter import OrinAdapter
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.mind = self.root / "m01" / "mind"
        self.mind.mkdir(parents=True)
        self.adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="test", brief="test")
        self.adapter.health.role = "Aphelia-founder"
        self.adapter.allowed = frozenset({"WAIT", "LOOK", "MOVE"})
        self.adapter.verbs = {"ORG_CREATE"}
        configure = getattr(self.adapter, "configure_phase2", None)
        self.assertTrue(callable(configure), "explicit scoped Phase II runtime must be implemented")
        configure(root=self.root, mind=self.mind, controller_id="m01", profile="hosted", protocol="1")
        self.addCleanup(self.close_stores)

    def close_stores(self):
        for key in ("memory", "world_map"):
            store = getattr(self.adapter, key, None)
            if store is not None:
                store.close()

    def observation(self, genesis="g1", world="w1", player="p1"):
        return {"self": player, "world_id": world, "genesis_id": genesis,
                "sequence": 10, "cycle": 1,
                "location": {"room_id": "r1", "name": "Civic Exchange", "exits": []},
                "resources": {"energy": 20, "attention": 20, "compute": 20, "storage": 10},
                "affordances": [{"action": "WAIT", "available": True}]}

    def test_missing_genesis_abstains_without_reading_history_or_inference(self):
        sentinel = self.mind / "agenda.json"
        sentinel.write_text('{"private":"legacy-sentinel"}')
        before = sentinel.read_bytes()
        obs = self.observation()
        obs.pop("genesis_id")
        with patch.object(self.adapter, "_chat", side_effect=AssertionError("must abstain")):
            proposal = self.adapter.decide({"canonical": obs})
        self.assertIsNone(proposal, "missing authenticated scope must submit no command")
        self.assertEqual("missing_scope_evidence", self.adapter.phase2_state)
        self.assertIsNone(self.adapter.memory)
        self.assertEqual(before, sentinel.read_bytes())
        self.assertEqual([], list(self.mind.glob("scopes/*")))

    def test_world_profile_switch_never_reuses_private_or_shared_records(self):
        self.assertTrue(self.adapter._bind_phase2(self.observation()))
        old_mind = self.adapter.mind_dir
        self.adapter.memory.remember("world-one-private", kind="fact", room="r1", sequence=10)
        self.adapter.world_map.observe("world-one-room", "private", 10, [], ["REPAIR"])
        self.assertTrue(self.adapter._bind_phase2(self.observation(genesis="g2")))
        self.assertNotEqual(old_mind, self.adapter.mind_dir)
        self.assertEqual([], self.adapter.memory.recall("world-one-private"))
        self.assertIsNone(self.adapter.world_map.where_offered({"REPAIR"}))
        self.assertNotEqual(self.mind, self.adapter.mind_dir)
        self.assertTrue(old_mind.exists(), "old evidence is preserved, not overwritten")
        self.assertTrue(self.adapter._bind_phase2(self.observation()))
        self.assertTrue(self.adapter.memory.recall("world-one-private"))

    def test_identity_loss_detaches_old_store_and_does_not_guess(self):
        self.assertTrue(self.adapter._bind_phase2(self.observation()))
        old_path = self.adapter.mind_dir
        self.adapter.memory.remember("keep", kind="fact", room="r1", sequence=10)
        obs = self.observation()
        obs.pop("self")
        self.assertFalse(self.adapter._bind_phase2(obs))
        self.assertIsNone(self.adapter.memory)
        self.assertIsNone(self.adapter.world_map)
        self.assertIsNone(self.adapter.consequence_model)
        self.assertTrue(old_path.exists())
        self.assertIsNone(self.adapter.agenda_manager)

    def test_private_agenda_journal_and_transition_paths_follow_same_scope(self):
        with patch.dict("os.environ", {"NOEMA_TRANSITION_LOG": "1"}):
            self.assertTrue(self.adapter._bind_phase2(self.observation()))
        scoped = self.adapter.mind_dir
        self.assertNotEqual(self.mind, scoped)
        self.assertEqual(scoped, self.adapter.outcome_journal.path.parent)
        self.assertEqual(scoped, self.adapter.transition_log.mind)
        self.adapter.agenda_manager.save(scoped)
        self.assertTrue((scoped / "agenda.json").is_file())
        self.assertFalse((self.mind / "agenda.json").exists())

    def test_conflicting_world_labels_never_select_scope(self):
        obs = self.observation()
        obs["world"] = "another-world"
        self.assertFalse(self.adapter._bind_phase2(obs))
        self.assertIsNone(self.adapter.world_map)


if __name__ == "__main__":
    unittest.main()
