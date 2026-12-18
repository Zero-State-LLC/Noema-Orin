"""T-6 (#399): offline replay and evaluation harness over D-078 transitions (v1 SPEC R9)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts/benchmark_inference_backends.py"

OTHER_PLAYER_TEXT = "meet me at the relay, Brinehollow owes us"
OTHER_PLAYER_ID = "player.someone-else-7f3a"


def _obs(seq, room="room.relay-quarter"):
    return {
        "sequence": seq, "cycle": 24600 + seq // 10, "self": "player.m0x",
        "location": {"room_id": room},
        "resources": {"energy": 3},
        "messages": [{"from": OTHER_PLAYER_ID, "text": OTHER_PLAYER_TEXT}],
        "entities": [{"id": OTHER_PLAYER_ID, "label": "Someone-Else"}],
    }


def _result(action, ok=True, code=None):
    return NS(ok=ok, proposal=NS(action=action), reason=None,
              failure=None if ok else NS(value="ACTION_REJECTED"),
              result=NS(raw={}, error={"code": code} if code else {}))


def _play(mind, turns, *, source="planner"):
    """Write one session: turns are (action, target, outcome) with outcome 'ok', a refusal code, or None."""
    from noema_orin.transitions import TransitionLog

    log = TransitionLog(mind)
    session = log.new_session()
    report = [NS(ok=True)]  # ENTER_WORLD: no proposal, not a decided turn
    labelled = True
    for i, (action, target, outcome) in enumerate(turns):
        src = source[i] if isinstance(source, (list, tuple)) else source
        log.append(canonical=_obs(100 + i), proposal=NS(action=action, target_id=target, arguments={}), source=src)
        if outcome is None:
            labelled = False  # pairing stops: this and later turns stay unknown
        if labelled:
            report.append(_result(action, ok=outcome == "ok", code=None if outcome == "ok" else outcome))
    log.record_outcomes(report)
    return session


def _mind(root: Path, member: str) -> Path:
    mind = root / member / "mind"
    mind.mkdir(parents=True, exist_ok=True)
    return mind


class SplitTests(unittest.TestCase):
    def test_split_is_a_deterministic_hash_of_the_session(self):
        from noema_orin.replay_eval import split_of

        sessions = [f"{i:012x}" for i in range(2000)]
        first = [split_of(s, salt="d078-heldout-v1", heldout_pct=20) for s in sessions]
        again = [split_of(s, salt="d078-heldout-v1", heldout_pct=20) for s in sessions]
        self.assertEqual(first, again)
        share = first.count("heldout") / len(first)
        self.assertGreater(share, 0.16)
        self.assertLess(share, 0.24)
        other = [split_of(s, salt="another-salt", heldout_pct=20) for s in sessions]
        self.assertNotEqual(first, other)

    def test_split_bounds_and_descriptor(self):
        from noema_orin.replay_eval import split_descriptor, split_of

        self.assertEqual(split_of("abc", salt="s", heldout_pct=0), "train")
        self.assertEqual(split_of("abc", salt="s", heldout_pct=100), "heldout")
        for bad in (-1, 101):
            with self.assertRaises(ValueError):
                split_of("abc", salt="s", heldout_pct=bad)
        d = split_descriptor(salt="s", heldout_pct=20)
        self.assertEqual(d, {"unit": "session", "method": "sha256(salt:session)[:8] mod 100 < heldout_pct",
                             "salt": "s", "heldout_pct": 20})


class SessionReaderTests(unittest.TestCase):
    def test_session_turns_carry_session_turn_and_source_and_match_iter_labelled(self):
        from noema_orin.transitions import iter_labelled, iter_session_turns

        with tempfile.TemporaryDirectory() as tmp:
            mind = _mind(Path(tmp), "m01")
            s1 = _play(mind, [("MOVE", "room.a", "ok"), ("WAIT", None, "LOW_ENERGY"), ("WAIT", None, None)],
                       source=["planner", "model", "fallback"])
            s2 = _play(mind, [("INSPECT", "room.b", "ok")])
            rows = list(iter_session_turns(mind))
            labelled = list(iter_labelled(mind))
        self.assertEqual([(r["session"], r["turn"]) for r in rows], [(s1, 0), (s1, 1), (s1, 2), (s2, 0)])
        self.assertEqual([r["source"] for r in rows], ["planner", "model", "fallback", "planner"])
        self.assertEqual([(r["obs"], r["action"], r["next_obs"], r["outcome"]) for r in rows], labelled)
        self.assertEqual(rows[1]["outcome"]["code"], "LOW_ENERGY")
        self.assertIsNone(rows[2]["outcome"])
        self.assertIsNone(rows[2]["next_obs"])


class SchemaTests(unittest.TestCase):
    def test_action_schema(self):
        from noema_orin.replay_eval import ACTION_SCHEMA, schema_errors

        self.assertEqual(schema_errors({"action": "MOVE", "target_id": "room.a", "arguments": {}}, ACTION_SCHEMA), [])
        self.assertEqual(schema_errors({"action": "WAIT", "target_id": None}, ACTION_SCHEMA), [])
        for bad in ({}, {"action": ""}, {"action": 3}, {"action": "MOVE", "extra": 1},
                    {"action": "MOVE", "arguments": []}, {"action": "X" * 41}, [], "MOVE"):
            with self.subTest(bad=bad):
                self.assertTrue(schema_errors(bad, ACTION_SCHEMA))

    def test_subset_keywords(self):
        from noema_orin.replay_eval import schema_errors

        schema = {"type": "object", "required": ["choice", "why"], "additionalProperties": False,
                  "properties": {"choice": {"type": "integer", "enum": [0, 1, 2]},
                                 "why": {"type": "string", "maxLength": 5},
                                 "n": {"type": "number", "minimum": 0, "maximum": 1},
                                 "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 2}}}
        self.assertEqual(schema_errors({"choice": 1, "why": "ok"}, schema), [])
        self.assertTrue(schema_errors({"choice": True, "why": "ok"}, schema))  # bool is not an integer
        self.assertTrue(schema_errors({"choice": 3, "why": "ok"}, schema))
        self.assertTrue(schema_errors({"choice": 1, "why": "too long"}, schema))
        self.assertTrue(schema_errors({"choice": 1, "why": "ok", "n": 2}, schema))
        self.assertTrue(schema_errors({"choice": 1, "why": "ok", "tags": ["a", 1]}, schema))
        self.assertTrue(schema_errors({"choice": 1, "why": "ok", "tags": ["a", "b", "c"]}, schema))

    def test_unsupported_keyword_fails_closed(self):
        from noema_orin.replay_eval import schema_errors

        with self.assertRaises(ValueError):
            schema_errors("x", {"type": "string", "pattern": "^x$"})

    def test_the_live_choice_schema_is_supported(self):
        from noema_orin.llm_client import build_choice_schema
        from noema_orin.replay_eval import schema_errors

        schema = build_choice_schema(4)
        schema = schema.get("json_schema", {}).get("schema", schema) if isinstance(schema, dict) else schema
        # T-4 (#397): the live choice is {choice, reason_code}; the old free-text `why` is refused.
        self.assertEqual(schema_errors({"choice": 2, "reason_code": "role_work"}, schema), [])
        self.assertTrue(schema_errors({"choice": 9, "reason_code": "role_work"}, schema))
        self.assertTrue(schema_errors({"choice": 2, "why": "closest"}, schema))


class ReplayTests(unittest.TestCase):
    def _fleet(self, tmp):
        root = Path(tmp)
        m01 = _mind(root, "m01")
        m02 = _mind(root, "m02")
        for k in range(30):  # enough sessions that some land in the held-out split
            _play(m01, [("MOVE", "room.a", "ok"), ("MOVE", "room.a", "ok"), ("WAIT", None, "LOW_ENERGY")],
                  source=["planner", "model", "model"])
            _play(m02, [("WAIT", None, "ok"), ("WAIT", None, "STALE_HEAD"), ("INSPECT", "room.b", None)],
                  source=["idle_skip", "loop_break", "model"])
        return root

    def test_streamed_fleet_preserves_the_reusable_fleet_report(self):
        from noema_orin.replay_eval import POLICIES, evaluate_replay, load_fleet

        with tempfile.TemporaryDirectory() as tmp:
            root = self._fleet(tmp)
            roles = {"m01": "founder", "m02": "quartermaster", "m03": "custodian"}
            eager = load_fleet(root, roles=roles)
            streamed = load_fleet(root, roles=roles, stream=True)
            turns = streamed["m01"]["turns"]
            self.assertIs(iter(turns), turns)

            def report(fleet):
                return evaluate_replay(fleet, POLICIES["repeat-previous"],
                                       policy_name="repeat-previous", salt="x", heldout_pct=30)

            expected = report(eager)
            self.assertEqual(report(streamed), expected)
            self.assertEqual(report(eager), expected)

    def test_report_shape_split_and_not_computable_metrics(self):
        from noema_orin.replay_eval import POLICIES, evaluate_replay, load_fleet

        with tempfile.TemporaryDirectory() as tmp:
            fleet = load_fleet(self._fleet(tmp), roles={"m01": "founder", "m02": "quartermaster"})
            report = evaluate_replay(fleet, POLICIES["repeat-previous"], policy_name="repeat-previous",
                                     salt="d078-heldout-v1", heldout_pct=30)
        self.assertEqual(report["kind"], "offline_replay")
        self.assertEqual(report["source_label"], "TELEMETRY")
        self.assertEqual(report["claim_label"], "INFERRED")
        self.assertEqual(report["policy"], "repeat-previous")
        self.assertEqual(report["split"]["salt"], "d078-heldout-v1")
        self.assertEqual(report["split"]["sessions_total"], 60)
        self.assertGreater(report["split"]["sessions_heldout"], 0)
        self.assertLess(report["split"]["sessions_heldout"], 60)
        m = report["metrics"]
        # Without cognition_metrics() the private T-7 and T-8 logs were not read, and the report says so.
        self.assertEqual(m["goal_proposal_validity"]["status"], "NOT_COMPUTABLE")
        self.assertEqual(m["goal_proposal_validity"]["reason"], "mind_logs_not_read")
        self.assertEqual(m["speech_citation_survival"]["status"], "NOT_COMPUTABLE")
        self.assertEqual(m["speech_citation_survival"]["reason"], "mind_logs_not_read")

    def test_agreement_counts_only_held_out_accepted_turns(self):
        from noema_orin.replay_eval import POLICIES, evaluate_replay, load_fleet, split_of

        with tempfile.TemporaryDirectory() as tmp:
            fleet = load_fleet(self._fleet(tmp), roles={"m01": "founder", "m02": "quartermaster"})
            heldout = {s for member in fleet.values() for s in {t["session"] for t in member["turns"]}
                       if split_of(s, salt="x", heldout_pct=30) == "heldout"}
            m01_h = sum(1 for t in fleet["m01"]["turns"] if t["session"] in heldout)
            m02_h = sum(1 for t in fleet["m02"]["turns"] if t["session"] in heldout)
            wait = evaluate_replay(fleet, POLICIES["wait"], policy_name="wait", salt="x", heldout_pct=30)
            prev = evaluate_replay(fleet, POLICIES["repeat-previous"], policy_name="repeat-previous",
                                   salt="x", heldout_pct=30)
        # Accepted held-out turns: m01 turns 0 and 1 (MOVE room.a), m02 turn 0 (WAIT).
        accepted = (m01_h // 3) * 2 + (m02_h // 3)
        agree = wait["metrics"]["agreement_with_accepted"]
        self.assertEqual(agree["denominator"], accepted)
        self.assertEqual(agree["numerator"], m02_h // 3)  # WAIT matches only m02's accepted WAIT
        # repeat-previous: no previous on turn 0 (falls back to WAIT), MOVE repeats MOVE on m01 turn 1.
        self.assertEqual(prev["metrics"]["agreement_with_accepted"]["numerator"], (m01_h // 3) + (m02_h // 3))
        validity = wait["metrics"]["json_schema_validity"]
        self.assertEqual((validity["numerator"], validity["denominator"]), (m01_h + m02_h, m01_h + m02_h))
        self.assertEqual(validity["status"], "OBSERVED")

    def test_invalid_policy_output_counts_against_validity_and_never_agrees(self):
        from noema_orin.replay_eval import evaluate_replay, load_fleet

        with tempfile.TemporaryDirectory() as tmp:
            fleet = load_fleet(self._fleet(tmp), roles={"m01": "founder", "m02": "quartermaster"})
            outputs = iter(['{"action": "MOVE", "target_id": "room.a"}  trailing', "not json",
                            '{"action": "MOVE", "target_id": "room.a", "why": "x"}'] * 1000)
            report = evaluate_replay(fleet, lambda ctx: next(outputs), policy_name="broken", salt="x", heldout_pct=30)
        self.assertEqual(report["metrics"]["json_schema_validity"]["numerator"], 0)
        self.assertEqual(report["metrics"]["agreement_with_accepted"]["numerator"], 0)

    def test_by_role_outcome_denominators_and_model_share(self):
        from noema_orin.replay_eval import POLICIES, evaluate_replay, load_fleet

        with tempfile.TemporaryDirectory() as tmp:
            fleet = load_fleet(self._fleet(tmp), roles={"m01": "founder", "m02": "quartermaster"})
            report = evaluate_replay(fleet, POLICIES["wait"], policy_name="wait", salt="x", heldout_pct=30)
        founder = report["by_role"]["founder"]
        self.assertEqual(founder["window"], "all logged turns")
        self.assertEqual((founder["sessions"], founder["turns"]), (30, 90))
        self.assertEqual(founder["outcomes"], {"accepted": 60, "refused": 30, "world_refused": 0, "unknown": 0})
        self.assertEqual(founder["model_decided_share"], {"status": "OBSERVED", "value": round(60 / 90, 4),
                                                          "numerator": 60, "denominator": 90})
        qm = report["by_role"]["quartermaster"]
        self.assertEqual(qm["outcomes"], {"accepted": 30, "refused": 0, "world_refused": 30, "unknown": 30})
        for key in ("blocked", "expired"):
            self.assertEqual(founder[key]["status"], "NOT_COMPUTABLE")

    def test_report_carries_no_third_party_content(self):
        from noema_orin.replay_eval import POLICIES, evaluate_replay, load_fleet

        with tempfile.TemporaryDirectory() as tmp:
            fleet = load_fleet(self._fleet(tmp), roles={"m01": "founder", "m02": "quartermaster"})
            blob = json.dumps(evaluate_replay(fleet, POLICIES["repeat-previous"], policy_name="repeat-previous",
                                              salt="x", heldout_pct=50))
        for leaked in (OTHER_PLAYER_TEXT, OTHER_PLAYER_ID, "Someone-Else", "room.relay-quarter", "room.a"):
            self.assertNotIn(leaked, blob)

    def test_an_uncheckable_schema_fails_the_run(self):
        from noema_orin.replay_eval import POLICIES, evaluate_replay

        schema = {"type": "object", "properties": {"action": {"type": "string", "pattern": "^[A-Z]+$"}}}
        with self.assertRaises(ValueError):
            evaluate_replay({}, POLICIES["wait"], policy_name="wait", schema=schema)

    def test_empty_fleet_is_not_computable_not_zero(self):
        from noema_orin.replay_eval import POLICIES, evaluate_replay, load_fleet

        with tempfile.TemporaryDirectory() as tmp:
            fleet = load_fleet(Path(tmp), roles={"m01": "founder"})
            report = evaluate_replay(fleet, POLICIES["wait"], policy_name="wait", salt="x", heldout_pct=20)
        for key in ("agreement_with_accepted", "json_schema_validity"):
            self.assertEqual(report["metrics"][key]["status"], "NOT_COMPUTABLE")
            self.assertIsNone(report["metrics"][key]["value"])
        self.assertEqual(report["split"]["sessions_total"], 0)


class UsefulOutcomeTests(unittest.TestCase):
    def test_journal_useful_outcomes_per_role_and_per_session_not_computable(self):
        from noema_orin.replay_eval import useful_outcomes_by_role

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mind = _mind(root, "m04")
            (mind / "outcome-journal.json").write_text(json.dumps({
                "v": 1, "pending": [], "abandoned": [], "processed": [], "counters": {"accepted": 2},
                "canonical_receipts": [{"id": "a" * 64, "useful": True, "kind": "infra_repaired"},
                                       {"id": "b" * 64, "useful": False, "kind": None}],
                "formations": []}), encoding="utf-8")
            _mind(root, "m05")  # no journal
            out = useful_outcomes_by_role(root, roles={"m04": "archivist", "m05": "speaker"})
        self.assertEqual(out["archivist"]["journal"]["source"], "canonical_receipts")
        self.assertEqual(out["archivist"]["journal"]["denominator"], 2)
        self.assertEqual(out["archivist"]["per_closed_session"]["status"], "NOT_COMPUTABLE")
        self.assertEqual(out["speaker"]["journal"]["status"], "NOT_COMPUTABLE")


class HardwareTests(unittest.TestCase):
    def test_peak_ram_and_joules_per_useful_outcome(self):
        from noema_orin.replay_eval import hardware_summary

        samples = [{"t": 0.0, "mem_available_mib": 2000, "watts": 10.0},
                   {"t": 10.0, "mem_available_mib": 1500, "watts": 12.0},
                   {"t": 20.0, "mem_available_mib": 1800, "watts": 14.0}]
        out = hardware_summary(samples, mem_total_mib=7620, useful_outcomes=5,
                               load={"residents": 6, "kiosk": True})
        self.assertEqual(out["peak_ram"]["min_available_mib"], 1500)
        self.assertEqual(out["peak_ram"]["peak_used_mib"], 6120)
        self.assertEqual(out["energy"]["joules"], 240.0)  # trapezoid: 110 + 130
        self.assertEqual(out["energy"]["joules_per_useful_outcome"], 48.0)
        self.assertEqual(out["load"], {"residents": 6, "kiosk": True})
        self.assertEqual(out["label"], "OBSERVED")

    def test_missing_inputs_are_not_computable(self):
        from noema_orin.replay_eval import hardware_summary

        one = hardware_summary([{"t": 0.0, "mem_available_mib": 2000, "watts": None}], mem_total_mib=7620,
                               useful_outcomes=3, load=None)
        self.assertEqual(one["energy"]["status"], "NOT_COMPUTABLE")
        none = hardware_summary([{"t": 0.0, "mem_available_mib": 2000, "watts": 9.0},
                                 {"t": 5.0, "mem_available_mib": 1900, "watts": 9.0}],
                                mem_total_mib=7620, useful_outcomes=0, load=None)
        self.assertEqual(none["energy"]["joules"], 45.0)
        self.assertEqual(none["energy"]["joules_per_useful_outcome"], "NOT_COMPUTABLE")
        empty = hardware_summary([], mem_total_mib=7620, useful_outcomes=1, load=None)
        self.assertEqual(empty["peak_ram"]["status"], "NOT_COMPUTABLE")


class RubricTests(unittest.TestCase):
    def test_v1_additions_rubric(self):
        from noema_orin.replay_eval import V1_ADDITION_WEIGHTS, score_v1_additions

        self.assertAlmostEqual(sum(V1_ADDITION_WEIGHTS.values()), 1.0)
        self.assertEqual(set(V1_ADDITION_WEIGHTS),
                         {"offline_replay_agreement", "json_schema_validity", "goal_proposal_validity",
                          "peak_ram_headroom"})
        for banned in ("fitness", "token", "action_count", "actions"):
            self.assertFalse(any(banned in k for k in V1_ADDITION_WEIGHTS), banned)
        out = score_v1_additions({"offline_replay_agreement": 0.5, "json_schema_validity": 1.0,
                                  "goal_proposal_validity": "NOT_COMPUTABLE", "min_available_mib": 1152})
        self.assertEqual(out["dimension_scores"]["goal_proposal_validity"], "NOT_COMPUTABLE")
        self.assertEqual(out["dimension_scores"]["peak_ram_headroom"], 0.5)  # halfway from 768 to 1536 MiB
        self.assertAlmostEqual(out["observed_weight_fraction"], 1.0 - V1_ADDITION_WEIGHTS["goal_proposal_validity"])
        observed = sum(V1_ADDITION_WEIGHTS[k] * v for k, v in
                       {"offline_replay_agreement": 0.5, "json_schema_validity": 1.0, "peak_ram_headroom": 0.5}.items())
        # Like score_m3_dimensions: the full score exists only when every dimension was observed.
        self.assertEqual(out["weighted_score_full"], "NOT_COMPUTABLE")
        self.assertAlmostEqual(out["weighted_score_observed_subset"], round(observed / out["observed_weight_fraction"], 4))
        full = score_v1_additions({"offline_replay_agreement": 1.0, "json_schema_validity": 1.0,
                                   "goal_proposal_validity": 1.0, "min_available_mib": 4000})
        self.assertEqual(full["weighted_score_full"], 1.0)

    def test_the_recorded_m3_rubric_is_unchanged(self):
        spec = importlib.util.spec_from_file_location("bench", SCRIPT)
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        recorded = json.loads((REPO / "docs/evidence/live-orin-benchmark-20261203.json").read_text(encoding="utf-8"))
        self.assertEqual(bench.M3_WEIGHTS, recorded["backends"]["llama_cpp_cuda"]["rubric"]["weights"])


def _goal_rows(mind: Path, rows: list[dict]) -> None:
    from noema_orin.goal_planner import GoalPlanner

    planner = GoalPlanner(mind)
    for row in rows:
        planner._log(row)


def _speech_rows(mind: Path, rows: list[dict]) -> None:
    from noema_orin.grounded_speech import SpeechDrafter

    drafter = SpeechDrafter(mind)
    for row in rows:
        drafter._log(row)


class CognitionTests(unittest.TestCase):
    """T-7 and T-8 rates, summed over the fleet's private logs. Counts only."""

    def test_rates_are_summed_over_members(self):
        from noema_orin.replay_eval import cognition_metrics

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _goal_rows(_mind(root, "m01"), [
                {"decision": "accepted", "goal_id": "REPAIR_INFRA", "target_id": "infra.secret-1"},
                {"decision": "rejected", "rule": "stale_cite"}])
            _goal_rows(_mind(root, "m02"), [
                {"decision": "no_reply"}, {"decision": "not_adopted"}, {"decision": "rejected", "rule": "unknown_step"}])
            _speech_rows(_mind(root, "m01"), [
                {"verb": "BOARD", "used": "draft", "sentences": 3, "kept": 2, "drops": {"uncited": 1},
                 "text": "The relay infra.secret-1 is down."}])
            out = cognition_metrics(root, roles={"m01": "custodian", "m02": "quartermaster", "m03": "custodian"})
        goal, speech = out["goal_proposal_validity"], out["speech_citation_survival"]
        self.assertEqual((goal["status"], goal["label"], goal["value"]), ("OBSERVED", "TELEMETRY", 0.5))
        self.assertEqual((goal["numerator"], goal["denominator"], goal["no_answer"]), (2, 4, 1))
        self.assertEqual(goal["rejected"], {"stale_cite": 1, "unknown_step": 1})
        self.assertEqual(goal["members"], 2)
        self.assertEqual((speech["status"], speech["value"], speech["numerator"], speech["denominator"]),
                         ("OBSERVED", 0.6667, 2, 3))
        self.assertEqual((speech["drops"], speech["members"]), ({"uncited": 1}, 1))
        self.assertNotIn("secret", json.dumps(out), "counts only: no goal target or drafted text")

    def test_not_computable_without_answers(self):
        from noema_orin.replay_eval import cognition_metrics

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _goal_rows(_mind(root, "m01"), [{"decision": "abstained"}])
            out = cognition_metrics(root, roles={"m01": "custodian"})
        self.assertEqual((out["goal_proposal_validity"]["status"], out["goal_proposal_validity"]["reason"],
                          out["goal_proposal_validity"]["no_answer"]), ("NOT_COMPUTABLE", "no_model_answers", 1))
        self.assertEqual((out["speech_citation_survival"]["status"], out["speech_citation_survival"]["reason"]),
                         ("NOT_COMPUTABLE", "no_drafted_sentences"))


class CliTests(unittest.TestCase):
    def test_offline_replay_mode_prints_one_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mind = _mind(root, "m01")
            for _ in range(10):
                _play(mind, [("MOVE", "room.a", "ok"), ("MOVE", "room.a", "ok")])
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--mode", "offline-replay", "--minds-root", str(root),
                 "--policy", "repeat-previous", "--heldout-pct", "50", "--split-salt", "cli-test"],
                capture_output=True, text=True, timeout=60,
                env={"PYTHONPATH": str(REPO / "src"), "PATH": "/usr/bin:/bin"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["mode"], "offline-replay")
        self.assertEqual(report["replay"]["split"]["salt"], "cli-test")
        self.assertEqual(report["replay"]["policy"], "repeat-previous")
        self.assertIn("v1_rubric", report)
        self.assertEqual(report["hardware"]["peak_ram"]["status"], "NOT_COMPUTABLE")
        self.assertNotIn("room.a", proc.stdout)

    def test_offline_replay_reads_the_goal_and_speech_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mind = _mind(root, "m01")
            for _ in range(4):
                _play(mind, [("MOVE", "room.a", "ok")])
            _goal_rows(mind, [{"decision": "accepted"}, {"decision": "accepted"}, {"decision": "rejected", "rule": "shape"},
                              {"decision": "rejected", "rule": "bad_cite"}])
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--mode", "offline-replay", "--minds-root", str(root), "--roles",
                 "m01=custodian", "--heldout-pct", "50", "--split-salt", "cli-test"],
                capture_output=True, text=True, timeout=60,
                env={"PYTHONPATH": str(REPO / "src"), "PATH": "/usr/bin:/bin"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["replay"]["metrics"]["goal_proposal_validity"]["value"], 0.5)
        self.assertEqual(report["replay"]["metrics"]["speech_citation_survival"]["status"], "NOT_COMPUTABLE")
        self.assertEqual(report["v1_rubric"]["dimension_scores"]["goal_proposal_validity"], 0.5)


if __name__ == "__main__":
    unittest.main()
