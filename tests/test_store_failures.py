"""D-112: a store failure on the settle (statement timeout or bare gateway HTTP 5xx) is the world's, not the action's.

Live (2026-11-29, every session line and transition log on the Orin): 30 sessions carried a store refusal, 27 with
`canceling statement due to statement timeout` and 3 with `HTTP_520`, 30 refusals in all. Each is how one of the 10
INCIDENTs since 11-27 began (Noema#985). The engine's own fix (#985, not deployed) names the same set
(`isTransientStoreSettlementFail`: SQLSTATE 57014, the timeout text, or `HTTP_5xx`) and answers it with
SETTLEMENT_RETRY instead of an INCIDENT.

Our code counted them as refusals of the action:
- `build_session_dossier` put them in `rejection_rate`. 17 of the 30 sessions were scored; the timeout cost each
  0.0078 to 0.0417 fitness, and pushed 3 over the 15% hard-fail line (m05 twice at 1 in 6 turns, maint 2 in 10).
  4 of the 17 met no world stop, so D-107 does not cover them.
- `about_action` (consequence model, shadow scorer) learned 24 outcome rows with these codes as refusals of WAIT,
  MOVE or HARVEST.
"""
from __future__ import annotations

import unittest

from noema_orin import transitions as transitions_mod
from noema_orin.roles import role_for
from noema_orin.rsi import build_session_dossier

TIMEOUT = "canceling statement due to statement timeout"
store_failure = getattr(transitions_mod, "store_failure", None)


def _dossier(by_code: dict, turns: int = 10) -> dict:
    log = [{"seq": i, "room": "r1", "action": "WAIT", "budgets": {"energy": 5}} for i in range(1, turns + 1)]
    return build_session_dossier(role="speaker", role_verbs=set(role_for("speaker")["verbs"]), turn_log=log,
                                 rejections={"by_verb_code": by_code})


class StoreFailureCodes(unittest.TestCase):
    def test_the_engine_set(self):
        self.assertIsNotNone(store_failure, "transitions.store_failure")
        for code in (TIMEOUT, "ERROR: canceling statement due to statement timeout", "57014", "HTTP_520", "HTTP_500",
                     "http_503"):
            self.assertTrue(store_failure(code), code)

    def test_not_store_failures(self):
        self.assertIsNotNone(store_failure, "transitions.store_failure")
        for code in ("BUDGET_EXCEEDED", "STALE_HEAD", "HTTP_404", "HTTP_5", "HTTP_5000", "statement", "", None, 57014):
            self.assertFalse(store_failure(code), repr(code))

    def test_the_engine_retry_code_is_a_world_code(self):
        """Noema#985 answers a store failure with SETTLEMENT_RETRY (not deployed on 11-29); it is the world's too."""
        self.assertIn("SETTLEMENT_RETRY", transitions_mod.NOT_ABOUT_ACTION)
        d = _dossier({"WAIT:SETTLEMENT_RETRY": 1}, turns=6)
        self.assertEqual((d["rejection_count"], d["world_failure_count"]), (0, 1))


class DossierLeavesStoreFailuresOut(unittest.TestCase):
    def test_a_timeout_is_a_world_failure(self):
        """m05's 11-28 session (L6089): 6 turns, one WAIT timeout, a 16.7% rejection rate and a hard fail."""
        d = _dossier({f"WAIT:{TIMEOUT}": 1}, turns=6)
        self.assertEqual(d["rejection_count"], 0)
        self.assertEqual(d["rejection_rate"], 0.0)
        self.assertEqual(d["world_failure_count"], 1)
        self.assertEqual(d["rejections_by_code"], {f"WAIT:{TIMEOUT}": 1}, "the dossier still shows what happened")

    def test_a_bare_5xx_is_a_world_failure(self):
        d = _dossier({"MOVE:HTTP_520": 1, "INSPECT:BUDGET_EXCEEDED": 1})
        self.assertEqual(d["rejection_count"], 1)
        self.assertEqual(d["rejection_rate"], 0.1)
        self.assertEqual(d["world_failure_count"], 1)

    def test_rejections_of_the_action_still_count(self):
        d = _dossier({"SUPPLY:FORBIDDEN": 3, f"MOVE:{TIMEOUT}": 1, "WAIT:STALE_HEAD": 1}, turns=32)
        self.assertEqual(d["rejection_count"], 3)
        self.assertEqual(d["world_failure_count"], 2)


class OutcomesOfStoreFailuresTeachNothing(unittest.TestCase):
    def test_about_action(self):
        about = transitions_mod.about_action
        self.assertFalse(about({"ok": False, "code": TIMEOUT, "failure": "ACTION_REJECTED"}))
        self.assertFalse(about({"ok": False, "code": "HTTP_520", "failure": "ACTION_REJECTED"}))
        self.assertTrue(about({"ok": False, "code": "BUDGET_EXCEEDED", "failure": "ACTION_REJECTED"}))
        self.assertTrue(about({"ok": False, "code": "HTTP_404", "failure": "ACTION_REJECTED"}))
        self.assertTrue(about({"ok": True}))

    def test_consequence_model_ignores_them(self):
        from noema_orin.consequence import ConsequenceModel

        def obs(energy):
            return {"location": {"room_id": "room.a", "entities": [{"entity_id": "e.relay"}]},
                    "resources": {"energy": energy, "attention": 8, "compute": 5, "storage": 16, "influence": 0},
                    "affordances": [{"action": "WAIT", "available": True}]}

        def trained():
            model = ConsequenceModel(min_support=3)
            for _ in range(6):
                model.observe(obs(5), {"action": "WAIT", "target_id": None, "arguments": {}}, obs(6), {"ok": True})
            return model

        baseline, model = trained(), trained()
        for _ in range(50):
            model.observe(obs(5), {"action": "WAIT", "target_id": None, "arguments": {}}, obs(5),
                          {"ok": False, "code": TIMEOUT, "failure": "ACTION_REJECTED"})
            model.observe(obs(5), {"action": "WAIT", "target_id": None, "arguments": {}}, obs(5),
                          {"ok": False, "code": "HTTP_520", "failure": "ACTION_REJECTED"})
        act = {"action": "WAIT", "target_id": None}
        self.assertEqual(model.predict(obs(5), act), baseline.predict(obs(5), act))

    def test_032_store_and_transient_failure_classes_and_ambiguous_outcomes(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace as NS

        from noema_orin.outcome_memory import OutcomeJournal
        from noema_orin.transitions import world_code

        self.assertTrue(store_failure("STORE_UNAVAILABLE"))
        for code in ("STORE_UNAVAILABLE", "RATE_LIMITED", "PLAYER_UNAVAILABLE",
                     "WORLD_FORBIDDEN", "COMMAND_RECEIPT_MISSING", "IDEMPOTENCY_CONFLICT"):
            self.assertTrue(world_code(code), code)
        d = _dossier({"HARVEST:STORE_UNAVAILABLE": 2, "HARVEST:RATE_LIMITED": 1, "HARVEST:FORBIDDEN": 1}, turns=10)
        self.assertEqual((d["rejection_count"], d["world_failure_count"]), (1, 3))

        before = {"sequence": 1, "self": "player.a", "world_id": "world.a", "location": {"room_id": "room.a"}}
        prop = NS(action="COMMEMORATE", target_id="lore.a", arguments={})
        for fc in ("STORE_UNAVAILABLE", "RATE_LIMITED", "COMMAND_RECEIPT_MISSING"):
            with self.subTest(failure_class=fc), tempfile.TemporaryDirectory() as tmp:
                j = OutcomeJournal(Path(tmp))
                j.begin_session()
                j.note(before, prop)
                cmd = NS(ok=False, observation=None, error={"code": fc}, settled=None,
                         http_status=503 if fc == "STORE_UNAVAILABLE" else 429,
                         failure=fc, idempotency_key="k", request_id="r", raw={})
                turn = NS(ok=False, failure=fc, proposal=prop, result=cmd, reason=None)
                counts = j.reconcile([turn], None)
                self.assertEqual((counts["unknown"], counts["rejected"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
