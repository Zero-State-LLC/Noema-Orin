"""#355: a journal snapshot keeps the action's target when a room lists more than 24 entities.

On the Orin, 54 accepted REPAIRs (m03, m04, m06; 2026-12-10/11) raised their target's condition in
the raw observations, yet none was credited: every one was in a room listing more than 24
entities, and the snapshot dropped the whole list, so the target was in neither snapshot.
"""
import json
import unittest
from types import SimpleNamespace as NS

from noema_orin.agenda import AgendaManager
from noema_orin.outcome_memory import (MAX_SNAPSHOT_BYTES, OutcomeJournal, _classify_useful_outcome,
                                       _snapshot)

TARGET = "entity.relay-7"
SCAR = "scar.flood-3"


def room(condition=40, n=30, target=True):
    entities = [{"entity_id": f"entity.other-{i}", "entity_type": "INFRASTRUCTURE", "condition": 10}
                for i in range(n - 1)]
    if target:
        entities.insert(n // 2, {"entity_id": TARGET, "entity_type": "INFRASTRUCTURE", "condition": condition})
    return {"self": "player.rivet", "sequence": 20, "cycle": 3, "world_id": "world.synthetic",
            "location": {"room_id": "room.busy", "exits": [], "entities": entities}}


def after(obs, **changes):
    out = json.loads(json.dumps(obs))
    out["sequence"] = obs["sequence"] + 1
    for e in out["location"]["entities"]:
        if e["entity_id"] == TARGET:
            e.update(changes)
    return out


def turn(p, observation):
    return NS(proposal=p, ok=True, failure=None, reason=None,
              result=NS(observation=observation, settled=True, raw={}, error=None))


class Memory:
    def remember(self, *a, **kw):
        pass


class SnapshotKeepsTargetTests(unittest.TestCase):
    def test_long_entity_list_keeps_only_the_target(self):
        snap = _snapshot(room(), keep_ids=(TARGET,))
        self.assertEqual([e["entity_id"] for e in snap["location"]["entities"]], [TARGET])
        self.assertEqual(snap["location"]["entities"][0]["condition"], 40)
        self.assertEqual(snap["snapshot_filtered"], ["entities"])

    def test_without_a_target_a_long_list_is_still_dropped(self):
        self.assertIsNone(_snapshot(room())["location"]["entities"])
        self.assertIsNone(_snapshot(room(), keep_ids=(None, ""))["location"]["entities"])

    def test_long_list_without_the_target_says_absent(self):
        snap = _snapshot(room(target=False), keep_ids=(TARGET,))
        self.assertEqual(snap["location"]["entities"], [])

    def test_short_lists_are_unchanged(self):
        obs = room(n=20)
        self.assertEqual(len(_snapshot(obs, keep_ids=(TARGET,))["location"]["entities"]), 20)
        self.assertNotIn("snapshot_filtered", _snapshot(obs, keep_ids=(TARGET,)))

    def test_set_difference_lists_stay_all_or_nothing(self):
        # A partial contract or listing list would look like fulfilled or new rows.
        obs = room()
        obs["open_contracts"] = [{"contract_id": f"contract.{i}"} for i in range(30)]
        obs["shop_listings"] = [{"listing_id": f"listing.{i}", "fills_remaining": 1} for i in range(30)]
        snap = _snapshot(obs, keep_ids=("contract.3", "listing.3"))
        self.assertIsNone(snap["open_contracts"])
        self.assertIsNone(snap["shop_listings"])

    def test_target_survives_the_size_cap(self):
        obs = room()
        obs["organizations"] = [{"org_id": f"org.{'x' * 120}-{i}", "status": "ACTIVE"} for i in range(24)]
        obs["records"] = [{"record_id": f"record.{'y' * 120}-{i}", "subject_ref": f"subject.{'z' * 120}-{i}"}
                          for i in range(24)]
        snap = _snapshot(obs, keep_ids=(TARGET,))
        self.assertTrue(snap.get("snapshot_truncated"))
        self.assertEqual([e["entity_id"] for e in snap["location"]["entities"]], [TARGET])
        self.assertLessEqual(len(json.dumps(snap)), MAX_SNAPSHOT_BYTES)


class BusyRoomOutcomeTests(unittest.TestCase):
    def test_repair_in_a_busy_room_is_useful(self):
        before = room(condition=40)
        b = _snapshot(before, keep_ids=(TARGET,))
        a = _snapshot(after(before, condition=80), keep_ids=(TARGET,))
        self.assertEqual(_classify_useful_outcome("REPAIR", TARGET, b, a, outcome_ok=True),
                         (True, "infra_repaired"))

    def test_repair_without_a_rise_is_not_useful(self):
        before = room(condition=40)
        b = _snapshot(before, keep_ids=(TARGET,))
        a = _snapshot(after(before), keep_ids=(TARGET,))
        self.assertEqual(_classify_useful_outcome("REPAIR", TARGET, b, a, outcome_ok=True), (False, None))

    def test_construct_of_an_existing_target_is_not_new(self):
        before = room(condition=40)
        b = _snapshot(before, keep_ids=(TARGET,))
        a = _snapshot(after(before), keep_ids=(TARGET,))
        self.assertEqual(_classify_useful_outcome("CONSTRUCT", TARGET, b, a, outcome_ok=True), (False, None))

    def test_reconstruction_through_a_long_scar_list(self):
        obs = room()
        obs["scars"] = [{"scar_id": f"scar.other-{i}", "reconstruction_confidence": 0.1} for i in range(29)]
        obs["scars"].append({"scar_id": SCAR, "reconstruction_confidence": 0.2})
        later = json.loads(json.dumps(obs))
        later["sequence"] += 1
        later["scars"][-1]["reconstruction_confidence"] = 0.5
        b, a = _snapshot(obs, keep_ids=(SCAR,)), _snapshot(later, keep_ids=(SCAR,))
        self.assertEqual(_classify_useful_outcome("RECONSTRUCT", SCAR, b, a, outcome_ok=True),
                         (True, "reconstruction_published"))

    def test_repair_goal_completes_in_a_busy_room(self):
        before = room(condition=40)
        b = _snapshot(before, keep_ids=(TARGET,))
        a = _snapshot(after(before, condition=80), keep_ids=(TARGET,))
        step = NS(goal_kind="REPAIR_INFRA")
        self.assertEqual(AgendaManager._consequence(step, "REPAIR", TARGET, b, a), "target_condition_increased")

    def test_journal_credits_a_busy_room_repair_end_to_end(self):
        journal = OutcomeJournal(None)
        journal.begin_session()
        p = NS(action="REPAIR", target_id=TARGET, arguments={})
        before = room(condition=40)
        journal.note(before, p)
        self.assertEqual(journal.reconcile([turn(p, after(before, condition=80))], Memory())["accepted"], 1)
        self.assertEqual(journal.canonical_receipts[-1]["useful"], True)
        self.assertEqual(journal.canonical_receipts[-1]["kind"], "infra_repaired")
        self.assertEqual([e["entity_id"] for e in journal.rows[0]["before"]["location"]["entities"]], [TARGET])


if __name__ == "__main__":
    unittest.main()
