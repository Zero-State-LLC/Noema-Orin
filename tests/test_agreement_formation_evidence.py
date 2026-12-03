import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from noema_orin.outcome_memory import OutcomeJournal, compute_useful_outcomes

ACTOR = "player.speaker"
PEER = "player.peer"


def recorded_turn(journal, *, agreement="agreement.fixture", transport="http", settled=True,
              payer=ACTOR, positively_formed=True, parties=(ACTOR, PEER), after_sequence=21,
              raw_request="request.fixture", agreement_type="TRADE"):
    before = {"self": ACTOR, "world": "world.fixture", "sequence": 20}
    after = {**before, "sequence": after_sequence}
    proposal = NS(action="AGREEMENT_FORM", target_id=PEER,
                  arguments={"agreement_type": "TRADE", "party_ids": [PEER]})
    event = {"event_type": "AGREEMENT_FORMED", "payload": {
        "agreement_id": agreement, "agreement_type": agreement_type,
        "party_ids": list(parties), "cost_payer_id": payer,
    }}
    body = {"ok": True, "settled": settled, "request_id": raw_request,
            "observation": after, "provenance": {"player_id": ACTOR},
            "events": [event] if positively_formed else []}
    raw = body if transport == "http" else {
        "type": "ACT_RESULT", "request_id": "request.fixture", "body": body,
    }
    journal.note(before, proposal)
    return NS(proposal=proposal, ok=True, result=NS(
        ok=True, observation=after, settled=settled, raw=raw, request_id="request.fixture"))


class AgreementFormationEvidenceTests(unittest.TestCase):
    def test_only_settled_matching_formations_are_scored(self):
        for transport in ("http", "ws"):
            for kwargs in ({"positively_formed": False}, {"settled": False},
                           {"payer": PEER}, {"parties": (ACTOR, "player.third")},
                           {"after_sequence": 20}, {"raw_request": "request.other"},
                           {"agreement_type": "ACCESS"}, {}):
                with self.subTest(transport=transport, kwargs=kwargs):
                    journal = OutcomeJournal(None)
                    journal.begin_session()
                    turn = recorded_turn(journal, transport=transport, **kwargs)
                    journal.reconcile([turn], None)
                    score = compute_useful_outcomes({"canonical_receipts": journal.canonical_receipts})
                    self.assertEqual(score["numerator"], 0 if kwargs else 1)
                    self.assertEqual(score["denominator"], 1 if not kwargs or kwargs == {"positively_formed": False} else 0)

    def test_settled_offer_and_rejection_are_observed_zero_not_unknown(self):
        journal = OutcomeJournal(None)
        journal.begin_session()
        offer = recorded_turn(journal, positively_formed=False, after_sequence=20)
        rejected = recorded_turn(journal, after_sequence=20)
        rejected.ok = rejected.result.ok = False
        rejected.result.error = {"code": "NOT_COLOCATED"}
        rejected.result.raw = {"ok": False, "settled": True, "error": rejected.result.error}
        journal.reconcile([offer, rejected], None)
        score = compute_useful_outcomes({"canonical_receipts": journal.canonical_receipts})
        self.assertEqual((score["status"], score["numerator"], score["denominator"]), ("OBSERVED", 0, 2))

    def test_formation_counts_once_across_duplicate_report_sessions_and_reload(self):
        with tempfile.TemporaryDirectory() as path:
            journal = OutcomeJournal(Path(path))
            journal.begin_session()
            turn = recorded_turn(journal)
            journal.reconcile([turn], None)
            journal.reconcile([turn], None)
            journal = OutcomeJournal(Path(path))
            journal.begin_session()
            replay = recorded_turn(journal, transport="ws")
            other = recorded_turn(journal, agreement="agreement.distinct")
            journal.reconcile([replay, other], None)
            score = compute_useful_outcomes({"canonical_receipts": journal.canonical_receipts})
            self.assertEqual((score["numerator"], score["denominator"]), (2, 2))

    def test_official_client_gateway_results_reach_the_journal(self):
        try:
            from noema_client.protocol import WebSocketGateway
            from noema_client.transport import HttpGateway
        except ImportError:
            self.skipTest("requires the optional official SDK")

        token = NS(reveal=lambda: "fixture-only")
        for transport in ("http", "ws"):
            with self.subTest(transport=transport):
                journal = OutcomeJournal(None)
                journal.begin_session()
                turn = recorded_turn(journal)
                body = turn.result.raw

                class Socket:
                    def send(self, frame_json):
                        frame = json.loads(frame_json)
                        kind = frame["type"]
                        payload = {"HELLO": {}, "AUTH": {"player_id": ACTOR}, "ACT": body}[kind]
                        self.reply = json.dumps({
                            "protocol": "agent-protocol/v1", "request_id": frame["request_id"],
                            "type": {"HELLO": "HELLO_ACK", "AUTH": "AUTH_ACK", "ACT": "ACT_RESULT"}[kind],
                            "body": payload,
                        })

                    def recv(self):
                        return self.reply

                    def close(self):
                        pass

                if transport == "http":
                    gateway = HttpGateway("https://example.invalid", token, http=lambda *a, **kw: body)
                else:
                    gateway = WebSocketGateway("wss://example.invalid", token, connect_factory=lambda *a, **kw: Socket())
                turn.result = gateway.send_command(
                    "COMMIT", {"operation": "AGREEMENT_FORM", **turn.proposal.arguments},
                    request_id=body["request_id"], retries=0,
                )
                self.assertEqual(journal.reconcile([turn], None)["accepted"], 1)
                self.assertEqual(journal.canonical_receipts[0]["kind"], "agreement_formed")

    def test_replay_fence_outlives_score_window_and_fails_closed_when_full(self):
        with (tempfile.TemporaryDirectory() as path,
              patch("noema_orin.outcome_memory.MAX_PROCESSED", 1),
              patch("noema_orin.outcome_memory.MAX_FORMATIONS", 2)):
            for agreement in ("agreement.first", "agreement.second", "agreement.first", "agreement.third"):
                journal = OutcomeJournal(Path(path))
                journal.begin_session()
                turn = recorded_turn(journal, agreement=agreement)
                summary = journal.reconcile([turn], None)
                self.assertEqual(summary["formation_fence_full"], int(agreement == "agreement.third"))
                self.assertEqual(journal.reconcile([turn], None)["formation_fence_full"], 0)
                if agreement == "agreement.second":
                    second = journal.canonical_receipts[:]
            self.assertEqual(len(second), 1)
            self.assertEqual(journal.canonical_receipts, second)
            self.assertEqual(OutcomeJournal(Path(path)).telemetry["formation_fence_full"], 1)
