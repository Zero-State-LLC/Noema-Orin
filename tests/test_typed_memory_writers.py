import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.memory import Memory
from noema_orin.memory_evidence import EvidenceStore
from noema_orin.scope import PersistenceScope
from noema_orin.typed_memory_writers import (
    record_observation_evidence,
    record_settled_outcome_evidence,
)


def canonical(scope, sequence):
    return {
        "world_id": scope.world_id,
        "genesis_id": scope.genesis_id,
        "self": scope.player_id,
        "sequence": sequence,
        "location": {"room_id": "room.archive"},
    }


class TypedMemoryWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.scope = PersistenceScope(
            world_id="world.writer",
            genesis_id="genesis.writer",
            profile="offline-test",
            protocol="test-v1",
            controller_id="controller.writer",
            player_id="player.writer",
        )
        self.memory = Memory.scoped(self.root / "mind", scope=self.scope)
        self.store = EvidenceStore(self.memory)

    def tearDown(self):
        self.memory.close()
        self.tmp.cleanup()

    def validator(self, observation):
        return PersistenceScope.from_canonical(
            observation,
            profile=self.scope.profile,
            protocol=self.scope.protocol,
            controller_id=self.scope.controller_id,
            expected=self.scope,
        )

    def test_observations_require_validator_and_are_source_slot_idempotent(self):
        observation = canonical(self.scope, 101)
        facts = [("offer", "room.archive offers REPAIR"),
                 ("entity", "relay-7 condition 20%")]
        self.assertEqual(record_observation_evidence(self.memory, observation, facts, validator=None), 0)
        self.assertEqual(self.store.records(), [])
        self.assertEqual(
            record_observation_evidence(self.memory, observation, facts, validator=self.validator), 2
        )
        self.assertEqual(
            record_observation_evidence(self.memory, observation, facts, validator=self.validator), 0
        )
        rows = self.store.records()
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["source_id"] for row in rows}, {"observation:101"})
        self.assertEqual({row["kind"] for row in rows}, {"observed_event"})

    def test_malformed_and_cross_scope_observations_fail_closed(self):
        observation = canonical(self.scope, 102)
        invalid = dict(observation, world_id="world.other")
        self.assertEqual(
            record_observation_evidence(self.memory, invalid, [("offer", "offer")],
                                        validator=self.validator), 0
        )
        malformed = dict(observation, sequence=True)
        self.assertEqual(
            record_observation_evidence(self.memory, malformed, [("offer", "offer")],
                                        validator=self.validator), 0
        )
        self.assertEqual(self.store.records(), [])

    def test_same_observation_source_preserves_distinct_assertions(self):
        observation = canonical(self.scope, 103)
        count = record_observation_evidence(
            self.memory, observation,
            [("offer", "room.archive offers REPAIR"),
             ("stock", "relay-7 holds 2 components")],
            validator=self.validator,
        )
        self.assertEqual(count, 2)
        rows = self.store.records()
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({row["record_id"] for row in rows}), 2)
        self.assertEqual(len({row["source_id"] for row in rows}), 1)

    def test_settled_receipt_alone_is_not_world_effect_evidence(self):
        before = canonical(self.scope, 110)
        row = {"id": "receipt.110", "action": "REPAIR", "target_id": "entity.relay",
               "status": "accepted", "outcome": {"ok": True}, "before": before}
        self.assertEqual(
            record_settled_outcome_evidence(
                self.memory, row, None, validator=self.validator
            ), 1
        )
        self.assertEqual(
            record_settled_outcome_evidence(
                self.memory, row, None, None, validator=self.validator
            ), 0
        )
        records = self.store.records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["kind"], "settled_outcome")
        self.assertEqual(records[0]["payload"]["status"], "accepted")

    def test_matching_canonical_consequence_is_idempotent_and_scope_bound(self):
        before = canonical(self.scope, 120)
        before["location"]["entities"] = [{"entity_id": "entity.relay", "condition": 20}]
        after = canonical(self.scope, 121)
        after["location"]["entities"] = [{"entity_id": "entity.relay", "condition": 70}]
        row = {"id": "receipt.120", "action": "REPAIR", "target_id": "entity.relay",
               "status": "accepted", "outcome": {"ok": True}, "before": before}
        self.assertEqual(
            record_settled_outcome_evidence(
                self.memory, row, after, validator=self.validator,
            ), 2
        )
        self.assertEqual(
            record_settled_outcome_evidence(
                self.memory, row, after, "repair_condition_improved",
                validator=self.validator,
            ), 0
        )
        records = self.store.records()
        self.assertEqual({r["kind"] for r in records}, {"settled_outcome", "observed_event"})
        consequence = next(r for r in records if r["kind"] == "observed_event")
        self.assertEqual(consequence["confidence_basis"], "matched_canonical_consequence")
        self.assertEqual(consequence["payload"]["effect_kind"], "repair_condition_improved")

    def test_changed_receipt_reuse_and_cross_scope_consequence_are_rejected(self):
        before = canonical(self.scope, 130)
        row = {"id": "receipt.130", "action": "REPAIR", "target_id": "entity.relay",
               "status": "accepted", "outcome": {"ok": True}, "before": before}
        other = canonical(self.scope, 131)
        other["genesis_id"] = "genesis.other"
        self.assertEqual(
            record_settled_outcome_evidence(
                self.memory, row, other, validator=self.validator,
            ), 1
        )
        changed = dict(row, action="HARVEST")
        with self.assertRaises(ValueError):
            record_settled_outcome_evidence(
                self.memory, changed, None, validator=self.validator
            )
        self.assertEqual(len(self.store.records()), 1)

    def test_outcome_journal_never_calls_typed_writer_without_validator(self):
        from noema_orin.outcome_memory import OutcomeJournal

        journal = OutcomeJournal(Path(self.tmp.name) / "journal")
        journal.begin_session()
        proposal = NS(action="REPAIR", target_id="entity.relay", arguments={})
        before = canonical(self.scope, 140)
        journal.note(before, proposal)
        result = NS(
            proposal=proposal, ok=True, failure=None, reason=None,
            result=NS(observation={"canonical": canonical(self.scope, 141)},
                      settled=True, raw={}, error=None),
        )
        calls = []
        journal.reconcile(
            NS(turns=[result]), self.memory,
            observation_validator=None,
            on_settlement=lambda *args: calls.append(args),
        )
        self.assertEqual(calls, [])
        self.assertEqual(self.store.records(), [])


    def test_outcome_journal_emits_only_classified_consequences_and_replays_idempotently(self):
        from noema_orin.outcome_memory import OutcomeJournal

        journal = OutcomeJournal(self.root / "journal")
        journal.begin_session()
        before = canonical(self.scope, 150)
        before["location"]["entities"] = [{"entity_id": "entity.relay", "condition": 20}]
        after = canonical(self.scope, 151)
        after["location"]["entities"] = [{"entity_id": "entity.relay", "condition": 70}]
        proposal = NS(action="REPAIR", target_id="entity.relay", arguments={})
        journal.note(before, proposal)
        result = NS(
            proposal=proposal, ok=True, failure=None, reason=None,
            result=NS(observation={"canonical": after}, settled=True, raw={}, error=None),
        )

        def writer(row, settled_after):
            return record_settled_outcome_evidence(
                self.memory, row, settled_after,
                validator=self.validator, evidence_store=self.store,
            )

        report = NS(turns=[result])
        first = journal.reconcile(
            report, self.memory, observation_validator=lambda observation: True,
            on_settlement=writer,
        )
        self.assertEqual(first["accepted"], 1)
        self.assertEqual(first["settled_evidence"], 2)
        second = journal.reconcile(
            report, self.memory, observation_validator=lambda observation: True,
            on_settlement=writer,
        )
        self.assertEqual(second["duplicate"], 1)
        self.assertEqual(second["settled_evidence"], 0)
        records = self.store.records()
        self.assertEqual({record["kind"] for record in records},
                         {"settled_outcome", "observed_event"})
        effect = next(record for record in records if record["kind"] == "observed_event")
        self.assertEqual(effect["payload"]["effect_kind"], "infra_repaired")
        self.assertEqual(effect["confidence_basis"], "matched_canonical_consequence")


    def test_next_snapshot_fallback_settles_receipt_without_world_effect(self):
        from noema_orin.outcome_memory import OutcomeJournal

        journal = OutcomeJournal(self.root / "fallback-journal")
        journal.begin_session()
        before = canonical(self.scope, 160)
        before["location"]["entities"] = [{"entity_id": "entity.relay", "condition": 20}]
        later_before = canonical(self.scope, 161)
        later_before["location"]["entities"] = [{"entity_id": "entity.relay", "condition": 70}]
        p1 = NS(action="REPAIR", target_id="entity.relay", arguments={})
        p2 = NS(action="WAIT", target_id=None, arguments={})
        journal.note(before, p1)
        journal.note(later_before, p2)
        first = NS(proposal=p1, ok=True, failure=None, reason=None,
                   result=NS(observation=None, settled=True, raw={}, error=None))
        second = NS(proposal=p2, ok=True, failure=None, reason=None,
                    result=NS(observation={"canonical": canonical(self.scope, 162)},
                              settled=True, raw={}, error=None))
        calls = []

        def writer(row, settled_after):
            calls.append((row["id"], settled_after))
            return record_settled_outcome_evidence(
                self.memory, row, settled_after,
                validator=self.validator, evidence_store=self.store,
            )

        journal.reconcile(
            NS(turns=[first, second]), self.memory,
            observation_validator=lambda observation: True,
            on_settlement=writer,
        )
        self.assertEqual(len(calls), 2)
        self.assertIsNone(calls[0][1])
        rows = self.store.records()
        self.assertEqual([row["kind"] for row in rows], ["settled_outcome", "settled_outcome"])


if __name__ == "__main__":
    unittest.main()
