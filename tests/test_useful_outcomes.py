"""Deterministic canonical-receipt tests for compute_useful_outcomes and dashboard/agency."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.dashboard.agency import agency_summary
from noema_orin.outcome_memory import OutcomeJournal, USEFUL_OUTCOME_KINDS, compute_useful_outcomes


class _DummyMemory:
    def __init__(self):
        self.facts = []

    def remember(self, text, **kw):
        self.facts.append((text, kw["kind"], kw.get("room")))


def _obs(seq: int = 10, **extra) -> dict:
    base = {
        "sequence": seq,
        "self": "player.rivet",
        "world_id": "world.reach",
        "genesis_id": "genesis.1",
        "location": {"room_id": "room.exchange", "entities": []},
        "resources": {"energy": 10, "storage": 10},
    }
    base.update(extra)
    return base


def _prop(action: str, target_id: str | None = None, **arguments):
    return NS(action=action, target_id=target_id, arguments=arguments)


def _turn(proposal, *, after: dict | None, ok: bool = True, settled: bool = True):
    return NS(
        proposal=proposal,
        ok=ok,
        failure=None,
        reason=None,
        result=NS(observation=after, settled=settled, raw={}, error=None if ok else {"code": "DENIED"}),
    )


class UsefulOutcomesTests(unittest.TestCase):
    def test_empty_or_legacy_journal_is_not_computable(self):
        expected = {
            "status": "NOT_COMPUTABLE",
            "count": None,
            "numerator": 0,
            "denominator": 0,
            "source": "canonical_receipts",
        }
        self.assertEqual(compute_useful_outcomes(None), expected)
        self.assertEqual(compute_useful_outcomes({"v": 1, "counters": {"accepted": 50}}), expected)
        self.assertEqual(compute_useful_outcomes({"canonical_receipts": []}), expected)

    def test_unsettled_or_missing_after_never_enters_denominator(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            j = OutcomeJournal(mind)
            mem = _DummyMemory()
            p = _prop("REPAIR", "entity.relay")
            before = _obs(10, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 40}]})
            after_ok = _obs(11, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 80}]})

            j.begin_session()
            j.note(before, p)
            j.reconcile([_turn(p, after=after_ok, settled=False)], mem)
            self.assertEqual(agency_summary(mind, role="custodian")["useful_outcomes"]["status"], "NOT_COMPUTABLE")

            j.begin_session()
            j.note(before, p)
            j.reconcile([_turn(p, after=None, settled=True)], mem)
            self.assertEqual(agency_summary(mind, role="custodian")["useful_outcomes"]["status"], "NOT_COMPUTABLE")

    def test_all_canonical_useful_outcome_categories_and_non_useful_exclusion(self):
        cases = [
            # 1. Completed trade / shop fill
            (
                _prop("TRADE_ACCEPT", "stall.1"),
                _obs(10, shop_listings=[{"listing_id": "l.1", "stall_id": "stall.1", "fills_remaining": 3}]),
                _obs(11, shop_listings=[{"listing_id": "l.1", "stall_id": "stall.1", "fills_remaining": 2}]),
                True,
                "trade_completed",
            ),
            # 2. Fulfilled contract
            (
                _prop("CONTRACT_FULFILL", "c.1"),
                _obs(12, open_contracts=[{"contract_id": "c.1", "fulfilled": False}]),
                _obs(13, open_contracts=[{"contract_id": "c.1", "fulfilled": True}]),
                True,
                "contract_fulfilled",
            ),
            # 3. Repaired infrastructure
            (
                _prop("REPAIR", "entity.relay"),
                _obs(14, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 30}]}),
                _obs(15, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 75}]}),
                True,
                "infra_repaired",
            ),
            # 4. Constructed infrastructure
            (
                _prop("CONSTRUCT", "entity.beacon"),
                _obs(16, location={"room_id": "room.exchange", "entities": []}),
                _obs(17, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.beacon", "condition": 100}]}),
                True,
                "infra_constructed",
            ),
            # 5. Published reconstruction
            (
                _prop("RECONSTRUCT_PUBLISH", "scar.1", subject_ref="scar.1"),
                _obs(18, scars=[{"scar_id": "scar.1", "reconstruction_confidence": 0.2, "published": False}]),
                _obs(19, scars=[{"scar_id": "scar.1", "reconstruction_confidence": 0.7, "published": True}]),
                True,
                "reconstruction_published",
            ),
            # 6. Sanctioned / resolved contest
            (
                _prop("SANCTION", "contest.1"),
                _obs(20, contests=[{"contest_id": "contest.1", "status": "OPEN"}]),
                _obs(21, contests=[{"contest_id": "contest.1", "status": "SANCTIONED"}]),
                True,
                "contest_resolved",
            ),
            # 7. Non-useful accepted actions: BOARD & no-delta REPAIR
            (
                _prop("BOARD", None, text="Status bulletin"),
                _obs(22),
                _obs(23),
                False,
                None,
            ),
            (
                _prop("REPAIR", "entity.relay"),
                _obs(24, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 75}]}),
                _obs(25, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 75}]}),
                False,
                None,
            ),
        ]

        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            j = OutcomeJournal(mind)
            mem = _DummyMemory()
            expected_num = 0
            expected_den = 0

            for prop, before, after, is_useful, kind in cases:
                j.begin_session()
                j.note(before, prop)
                turn = _turn(prop, after=after, ok=True, settled=True)
                res = j.reconcile([turn], mem)
                self.assertEqual(res["accepted"], 1)
                expected_den += 1
                if is_useful:
                    expected_num += 1
                    self.assertIn(kind, USEFUL_OUTCOME_KINDS)
                    self.assertEqual(j.canonical_receipts[-1]["kind"], kind)
                else:
                    self.assertIsNone(j.canonical_receipts[-1]["kind"])
                # Reconciling duplicate same turn must not double-count
                self.assertEqual(j.reconcile([turn], mem)["duplicate"], 1)

            # Settled rejection counts in denominator only, not numerator
            j.begin_session()
            bad_prop = _prop("REPAIR", "entity.relay")
            before_r = _obs(26, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 75}]})
            after_r = _obs(26, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 75}]})
            j.note(before_r, bad_prop)
            self.assertEqual(j.reconcile([_turn(bad_prop, after=after_r, ok=False, settled=True)], mem)["rejected"], 1)
            expected_den += 1

            summary = agency_summary(mind, role="custodian")
            self.assertEqual(
                summary["useful_outcomes"],
                {
                    "status": "OBSERVED",
                    "count": expected_num,
                    "numerator": expected_num,
                    "denominator": expected_den,
                    "source": "canonical_receipts",
                },
            )
            self.assertEqual(expected_num, 6)
            self.assertEqual(expected_den, 9)

    def test_malformed_canonical_receipts_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            (mind / "outcome-journal.json").write_text(json.dumps({
                "v": 1,
                "pending": [],
                "abandoned": [],
                "counters": {"accepted": 1},
                "canonical_receipts": [{"id": "a" * 64, "useful": True, "kind": "<script>xss</script>"}],
            }))
            summary = agency_summary(mind, role="custodian")
            self.assertEqual(summary["settlement"], "unknown")
            self.assertEqual(summary["useful_outcomes"]["status"], "NOT_COMPUTABLE")
            self.assertNotIn("xss", json.dumps(summary))

    def test_disputed_duplicate_removes_canonical_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            j = OutcomeJournal(mind)
            mem = _DummyMemory()
            prop = _prop("REPAIR", "entity.relay")
            before = _obs(30, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 20}]})
            after = _obs(31, location={"room_id": "room.exchange", "entities": [{"entity_id": "entity.relay", "condition": 80}]})

            from noema_orin.agenda import AgendaManager, AgendaStep
            mgr = AgendaManager(steps=[AgendaStep("REPAIR_INFRA", "room.exchange", "entity.relay", created_seq=1, expires_seq=50)])
            j.begin_session()
            j.note(before, prop, {"goal_id": mgr.steps[0].step_id})
            j.reconcile([_turn(prop, after=after, ok=True, settled=True)], mem, mgr)
            self.assertEqual(agency_summary(mind, role="custodian")["useful_outcomes"]["count"], 1)

            # Conflicting duplicate disputes proof and removes its receipt from useful outcomes.
            j.reconcile([_turn(prop, after=after, ok=False, settled=True)], mem, mgr)
            self.assertEqual(agency_summary(mind, role="custodian")["useful_outcomes"]["status"], "NOT_COMPUTABLE")


if __name__ == "__main__":
    unittest.main()
