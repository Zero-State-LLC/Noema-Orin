"""D-108: a reflection with a misnamed knob key keeps its persona part, and the session line says why a patch was refused.

Live from the D-105 restarts (11-29 06:02Z to 06:39Z) to 15:46Z: of 41 reflections asked for, 34 were accepted, 6
"rejected" (m06 5, m02 1) and 1 got no patch. The session line said only "rejected", so the cause can't be read back.
Replaying m06's 5 rejected sessions through the live /reflect and the same checks (nothing written) gave 79 accepted
of 82, so the outcome varies from call to call. All 3 refusals put the knob request under a top-level `knobs` key. Over
all 136 probes that day, the key was misnamed 7 times: `knobs_deltas` 3 times, `knobs` 4 times (once a delta, -1, and
twice echoing the current_knobs shape, {"energy_reserve_floor": {"value": 5}}). apply_reflection refuses any extra
key, so each lost its traits, lesson and quirk with it.

Change: `normalize_patch` renames `knobs_deltas` to `knob_deltas` and drops `knobs` (absolute or delta, it can't be
told), and the session line carries `reflection_fix` when it did, and `reflection_detail` (the check that refused the
patch and the key names, never values) when a patch is rejected. name, role and any other key are still refused.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from noema_orin import orin_adapter, persona as persona_mod, rsi as rsi_mod

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None


class NormalizePatch(unittest.TestCase):
    def setUp(self):
        self.normalize = getattr(persona_mod, "normalize_patch", None)
        self.assertIsNotNone(self.normalize, "persona.normalize_patch")

    def test_misnamed_delta_key_is_renamed(self):
        patch, fix = self.normalize({"knobs_deltas": {"energy_reserve_floor": 0}, "trait_deltas": {"caution": 0.05}})
        self.assertEqual(patch, {"knob_deltas": {"energy_reserve_floor": 0}, "trait_deltas": {"caution": 0.05}})
        self.assertEqual(fix, {"renamed": ["knobs_deltas"]})

    def test_knobs_is_dropped_not_guessed(self):
        patch, fix = self.normalize({"knobs": {"energy_reserve_floor": {"value": 5}}, "trait_deltas": {"caution": 0.05}})
        self.assertEqual(patch, {"trait_deltas": {"caution": 0.05}})
        self.assertEqual(fix, {"dropped": ["knobs"]})

    def test_both_names_present_keeps_the_real_one_and_refuses(self):
        raw = {"knob_deltas": {"dwell_before_route": -1}, "knobs_deltas": {"dwell_before_route": 1}}
        patch, fix = self.normalize(raw)
        self.assertEqual(patch, raw)
        self.assertEqual(fix, {})
        with tempfile.TemporaryDirectory() as d:
            p = persona_mod.load_or_seed(Path(d), "surveyor")
            self.assertFalse(persona_mod.apply_reflection(Path(d), p, patch)[1])

    def test_identity_keys_are_still_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = persona_mod.load_or_seed(Path(d), "founder")
            for bad in ({"name": "Admin"}, {"role": "maintenance"}, {"mission": "x", "trait_deltas": {}}):
                with self.subTest(bad=bad):
                    patch, _fix = self.normalize(bad)
                    self.assertFalse(persona_mod.apply_reflection(Path(d), p, patch)[1])

    def test_a_clean_patch_is_unchanged(self):
        raw = {"knob_deltas": {"dwell_before_route": -1}, "trait_deltas": {"thrift": -0.05}, "lesson": "x", "lesson_seq": 3}
        self.assertEqual(self.normalize(raw), (raw, {}))
        self.assertEqual(self.normalize(None), (None, {}))


class ProblemNames(unittest.TestCase):
    def test_persona_problem_names_keys_not_values(self):
        problem = getattr(persona_mod, "patch_problem", None)
        self.assertIsNotNone(problem, "persona.patch_problem")
        self.assertEqual(problem({"name": "Admin", "trait_deltas": {}}), {"gate": "persona", "extra_keys": ["name"]})
        self.assertEqual(problem({"trait_deltas": {"charisma": 0.1}}), {"gate": "persona", "unknown_traits": ["charisma"]})
        self.assertEqual(problem({"trait_deltas": {"caution": "0.1"}}), {"gate": "persona", "non_numeric_traits": ["caution"]})
        self.assertEqual(problem({"trait_deltas": None}), {"gate": "persona", "why": "trait_deltas_not_an_object"})

    def test_knob_problem_names_keys_not_values(self):
        problem = getattr(rsi_mod, "knob_problem", None)
        self.assertIsNotNone(problem, "rsi.knob_problem")
        self.assertEqual(problem({"energy": -1}), {"gate": "knobs", "unknown_knobs": ["energy"]})
        self.assertEqual(problem({"energy_reserve_floor": {"value": 5}}),
                         {"gate": "knobs", "non_numeric_knobs": ["energy_reserve_floor"]})
        self.assertEqual(problem("none"), {"gate": "knobs", "why": "not_an_object"})


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class SessionLineCarriesTheFix(unittest.TestCase):
    """ACTIVE world: six real turns, a stubbed reflection, then SIGTERM."""

    def _run(self, reflect_result):
        import contextlib
        import signal

        from noema_client import client as client_mod
        from noema_client.config import StoredCredential
        from noema_client.types import CommandResult

        from noema_orin import planner, players

        observation = {
            "world_status": "ACTIVE", "world_name": "Perihelion Reach", "cycle": 23163, "sequence": 89945,
            "player_id": "player.Rivet-Custodian", "consequence": "You wait.",
            "location": {"room_id": "room.archive", "name": "Archive", "entities": [], "exits": []},
            "budgets": {"attention": 8, "compute": 64, "energy": 80, "influence": 40, "storage": 16},
            "available_actions": ["LOOK", "WAIT"], "affordances": [{"action": "WAIT", "available": True}],
        }

        class Gateway:
            def send_command(self, command, arguments=None, **_kw):
                return CommandResult(ok=True, observation=dict(observation), error=None, settled=True, http_status=200,
                                     failure=None, idempotency_key="k", request_id="r", world_status="ACTIVE")

            def close(self):
                return None

        sessions_started = []

        class Client(client_mod.NoemaClient):
            def __init__(self, **kw):
                super().__init__("https://example.invalid", **kw)
                self._credential = StoredCredential(access_token="test-token")
                self._gateway = Gateway()

            def play(self, **kw):
                if sessions_started:
                    signal.raise_signal(signal.SIGTERM)
                sessions_started.append(True)
                # Six real Runner turns satisfy the reflection gate independently
                # of machine speed; duration is covered by client/stop tests.
                return super().play(**{**kw, "duration": None, "max_actions": 6, "cooldown": 0})

        def fake_reflect(*_a, **_kw):
            return json.loads(json.dumps(reflect_result))

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "roles.tsv").write_text("m03\tcustodian\n")
            previous_handler = signal.getsignal(signal.SIGTERM)
            pinned = planner.PINNED_HOME
            out = io.StringIO()
            try:
                with mock.patch.dict(os.environ, {"NOEMA_LLM_BASE": "http://127.0.0.1:9/v1"}), \
                        mock.patch.object(client_mod, "NoemaClient", Client), \
                        mock.patch.object(orin_adapter, "reflect", side_effect=fake_reflect):
                    for key in ("NOEMA_TOKEN", "NOEMA_SERVER", "NOEMA_WORLD_ID", "NOEMA_ADMIN_TOKEN", "NOEMA_INFERENCE_MODE",
                                "NOEMA_LOCAL_LLM_BASE", "NOEMA_CONSEQUENCE_SHADOW", "NOEMA_TRT_EMBED_URL",
                                "NOEMA_TRANSITION_LOG", "MEMORY_SYNC_URL", "MEMORY_SYNC_TOKEN"):
                        os.environ.pop(key, None)
                    with contextlib.redirect_stdout(out):
                        rc = players.main(["--member", "m03", "--root", str(root), "--session-seconds", "1.5",
                                           "--cooldown", "0.2", "--turn-gap", "0.01"])
            finally:
                signal.signal(signal.SIGTERM, previous_handler)
                planner.PINNED_HOME = pinned
            lines = [json.loads(x) for x in out.getvalue().splitlines() if x.startswith("{")]
            persona = json.loads((root / "m03" / "mind" / "persona.json").read_text())
            state = json.loads((root / "m03" / "mind" / "rsi_state.json").read_text())
        self.assertEqual(rc, 0)
        full = [x for x in lines if x.get("stop_reason") == "action_bound"]
        self.assertEqual(len(full), 1, lines)
        self.assertEqual(full[0]["actions"], 6)
        stopped = [x for x in lines if x.get("stop_reason") == "user_interrupt"]
        self.assertEqual(len(stopped), 1, lines)
        self.assertEqual(stopped[0]["stop_detail"], "SIGTERM")
        return full[0], persona, state

    def test_misnamed_delta_key_is_accepted_and_labelled(self):
        session, persona, state = self._run({"knobs_deltas": {"energy_reserve_floor": 0},
                                             "trait_deltas": {"caution": 0.05}, "lesson": "Rest before routes."})
        self.assertEqual(session["reflection"], "accepted", session)
        self.assertEqual(session.get("reflection_fix"), {"renamed": ["knobs_deltas"]})
        self.assertEqual(persona["version"], 2)
        self.assertEqual(state["candidate"]["patch"].get("knob_deltas"), {"energy_reserve_floor": 0},
                         "the candidate is registered under the real key")

    def test_knobs_echo_keeps_the_persona_part(self):
        session, persona, _state = self._run({"knobs": {"energy_reserve_floor": {"value": 5}},
                                              "trait_deltas": {"caution": 0.05}})
        self.assertEqual(session["reflection"], "accepted", session)
        self.assertEqual(session.get("reflection_fix"), {"dropped": ["knobs"]})
        self.assertEqual(persona["version"], 2)
        self.assertNotIn("knob_patch", session, "no knob was asked for")

    def test_rejected_patch_names_the_check(self):
        session, persona, state = self._run({"trait_deltas": {"charisma": 0.05}})
        self.assertEqual(session["reflection"], "rejected")
        self.assertEqual(session.get("reflection_detail"), {"gate": "persona", "unknown_traits": ["charisma"]})
        self.assertEqual(persona["version"], 1)
        self.assertIsNone(state.get("candidate"))

    def test_bad_knob_names_the_knob_check(self):
        session, _persona, _state = self._run({"knob_deltas": {"energy": -1}, "trait_deltas": {"caution": 0.05}})
        self.assertEqual(session["reflection"], "rejected")
        self.assertEqual(session.get("reflection_detail"), {"gate": "knobs", "unknown_knobs": ["energy"]})

    def test_clean_patch_has_no_extra_fields(self):
        session, _persona, _state = self._run({"trait_deltas": {"caution": 0.05}})
        self.assertEqual(session["reflection"], "accepted")
        self.assertNotIn("reflection_fix", session)
        self.assertNotIn("reflection_detail", session)


if __name__ == "__main__":
    unittest.main()
