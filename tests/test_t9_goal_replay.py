"""T-9 goal-boundary replay (#402, v1 SPEC R9; NEXT.md agent work item 3).

- At each goal boundary the Controller writes the planner's input to `mind/goal_boundaries.jsonl` (0600, bounded),
  whether or not `NOEMA_GOAL_PLANNER` is on. Capturing never asks a model and never changes the agenda.
- Replaying a case rebuilds the live prompt byte for byte, and the replayed verdict equals the live validator's.
- The harness scores a candidate's GoalProposal validity on held-out sessions. It never uses the resident slot,
  and its report holds counts only.
"""
from __future__ import annotations

import copy
import io
import json
import stat
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from noema_orin.agenda import AgendaManager, AgendaStep
from noema_orin.goal_planner import (
    BOUNDARY_LOG, BOUNDARY_LOG_MAX_BYTES, CASE_VERSION, LOG_NAME, GoalPlanner, boundary_case, from_env,
    grounding_candidates, planner_prompt, validate, validate_case,
)
from noema_orin.goal_replay import endpoint_policy, evaluate_goal_replay, first_untargeted, load_cases
from noema_orin.grounded_speech import Fact
from noema_orin.replay_eval import split_of
from test_t7_goal_planner import CANONICAL, FRESH, OBS, SEQ, STALE, _Adapter, _raw

SALT = "test-salt"


class _Journal:
    """Only `is_pending` matters here: a one-shot REPAIR on infra.relay-7 is still unsettled."""

    def is_pending(self, canonical, proposal, metadata=None):
        return proposal.action == "REPAIR" and proposal.target_id == "infra.relay-7"


class _Log:
    session = "s-heldout"


def _mind():
    from noema_orin.memory import Memory

    tmp = tempfile.TemporaryDirectory()
    mind = Path(tmp.name)
    mem = Memory(mind)
    for text, seq in ((FRESH.text, FRESH.seq), (STALE.text, STALE.seq),
                      ("Seen: room.depot._annex holds infra.valve-9.", SEQ - 5)):
        mem.db.execute("INSERT INTO facts(sequence, room, kind, text, source_sequence, stale) "
                       "VALUES (?, 'room.archive', 'consequence', ?, ?, 0)", (seq, text, seq))
    mem.db.commit()
    ids = dict(mem.db.execute("SELECT text, id FROM facts").fetchall())
    return tmp, mind, mem, {text: f"f{i}" for text, i in ids.items()}


def _adapter(mem, reply=None, journal=None):
    return _Adapter(calls=[], reply=reply, memory=mem, system="Role: custodian.", world_map=None,
                    outcome_journal=journal, transition_log=_Log(), _last_local=False, _last_local_s1=False,
                    _last_remote=False)


def _cases(mind):
    return [json.loads(line) for line in (mind / BOUNDARY_LOG).read_text().splitlines()]


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.mind, self.mem, self.ids = _mind()
        self.addCleanup(self.tmp.cleanup)

    def test_a_capture_only_planner_logs_the_boundary_and_never_asks(self):
        planner = GoalPlanner(self.mind, ask=False, capture=True)
        ad, mgr = _adapter(self.mem, reply=_raw()), AgendaManager()
        self.assertIsNone(planner.maybe_plan(ad, CANONICAL, mgr, role="custodian", seq=SEQ, turn=0))
        self.assertEqual(ad.calls, [], "capturing never asks a model")
        self.assertEqual(mgr.steps, [])
        self.assertEqual(planner.counts, {}, "the session line's goal_planner counts stay empty")
        self.assertFalse((self.mind / LOG_NAME).exists())
        path = self.mind / BOUNDARY_LOG
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        (case,) = _cases(self.mind)
        self.assertEqual((case["v"], case["role"], case["seq"], case["session"]),
                         (CASE_VERSION, "custodian", SEQ, "s-heldout"))
        self.assertEqual([f["id"] for f in case["facts"]],
                         [self.ids["Seen: room.depot._annex holds infra.valve-9."], self.ids[FRESH.text]],
                         "fresh facts only, newest first, as the planner reads them")
        planner.maybe_plan(ad, CANONICAL, mgr, role="custodian", seq=SEQ, turn=3)
        self.assertEqual(len(_cases(self.mind)), 1, "the cooldown applies to capture too")

    def test_capturing_leaves_the_agenda_exactly_as_it_would_have_been(self):
        steps = [AgendaStep(goal_kind="REPAIR_INFRA", target_room="room.a", target_id="infra.x", created_seq=SEQ - 40,
                            expires_seq=SEQ),  # expires at this sequence
                 AgendaStep(goal_kind="CRAFT_FOR_FLEET", target_room="room.civic-exchange", created_seq=SEQ - 5,
                            expires_seq=SEQ + 35, resource_requirements={"energy": 9})]
        plain, captured = AgendaManager(steps=copy.deepcopy(steps)), AgendaManager(steps=copy.deepcopy(steps))
        budgets = CANONICAL["resources"]
        GoalPlanner(self.mind, ask=False, capture=True).maybe_plan(
            _adapter(self.mem), CANONICAL, captured, role="custodian", seq=SEQ, turn=5)
        self.assertEqual(plain.needs_refresh(5, SEQ, observed_budgets=budgets),
                         captured.needs_refresh(5, SEQ, observed_budgets=budgets))
        state = lambda m: [(s.step_id, s.status, s.blocked_reason, s.evidence) for s in m.steps]  # noqa: E731
        self.assertEqual(state(plain), state(captured))
        self.assertEqual(len(_cases(self.mind)), 1, "the expiry made this a boundary")

    def test_a_disabled_or_failing_capture_changes_nothing(self):
        planner = GoalPlanner(self.mind, ask=False, capture=True)
        broken = types.SimpleNamespace(memory=types.SimpleNamespace(db=None), outcome_journal=object(),
                                       world_map=types.SimpleNamespace(observed_stalls=lambda: 1 / 0))
        self.assertIsNone(planner.maybe_plan(broken, CANONICAL, AgendaManager(), role="custodian", seq=SEQ, turn=0))
        self.assertEqual(planner.counts, {})
        GoalPlanner(self.mind, ask=False, capture=False).maybe_plan(
            _adapter(self.mem), CANONICAL, AgendaManager(), role="custodian", seq=SEQ, turn=0)
        self.assertFalse((self.mind / BOUNDARY_LOG).exists())

    def test_the_boundary_log_stays_bounded(self):
        self.assertEqual(BOUNDARY_LOG_MAX_BYTES, 1024 * 1024)
        planner = GoalPlanner(self.mind, ask=False, capture=True)
        ad, mgr = _adapter(self.mem), AgendaManager()
        with mock.patch("noema_orin.goal_planner.BOUNDARY_LOG_MAX_BYTES", 8192):
            for turn in range(0, 10 * 100, 10):
                planner.maybe_plan(ad, CANONICAL, mgr, role="custodian", seq=SEQ, turn=turn)
        self.assertLessEqual((self.mind / BOUNDARY_LOG).stat().st_size, 8192)
        self.assertGreater(len(_cases(self.mind)), 1)
        self.assertEqual(stat.S_IMODE((self.mind / BOUNDARY_LOG).stat().st_mode), 0o600)

    def test_no_catalog_means_no_capture(self):
        GoalPlanner(self.mind, ask=False, capture=True).maybe_plan(
            _adapter(self.mem), CANONICAL, AgendaManager(), role="maintenance", seq=SEQ, turn=0)
        self.assertFalse((self.mind / BOUNDARY_LOG).exists())


class ReplayEqualsLiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.mind, self.mem, self.ids = _mind()
        self.addCleanup(self.tmp.cleanup)

    def test_the_replayed_prompt_is_the_live_prompt(self):
        planner = GoalPlanner(self.mind, ask=True, capture=True)
        ad = _adapter(self.mem, reply=_raw(), journal=_Journal())
        sent = []
        chat = ad._chat
        ad._chat = lambda system, user, **kw: sent.append((system, user, kw["response_format"])) or chat(
            system, user, **kw)
        planner.maybe_plan(ad, CANONICAL, AgendaManager(), role="custodian", seq=SEQ, turn=0)
        (case,) = _cases(self.mind)
        self.assertEqual(sent, [planner_prompt(case)], "system, user text and response_format, byte for byte")
        self.assertEqual(json.loads(self.mind.joinpath(LOG_NAME).read_text())["decision"], "accepted",
                         "capturing does not change what the planner does")

    def test_replayed_verdicts_equal_the_live_validator(self):
        journal = _Journal()
        mgr = AgendaManager(steps=[AgendaStep(goal_kind="CRAFT_FOR_FLEET", target_room="room.civic-exchange",
                                              created_seq=SEQ, expires_seq=SEQ + 40)])
        case = boundary_case(_adapter(self.mem, journal=journal), CANONICAL, mgr, role="custodian", seq=SEQ)
        case = json.loads(json.dumps(case))  # as it is read back from the log
        fresh, valve = self.ids[FRESH.text], self.ids["Seen: room.depot._annex holds infra.valve-9."]
        facts = [Fact(f["id"], f["text"], f["seq"]) for f in case["facts"]]
        from noema_orin.goal_planner import _journal_check, catalog

        live = dict(role="custodian", facts=facts, current_seq=SEQ, canonical=CANONICAL, agenda_steps=mgr.steps,
                    is_pending=_journal_check(journal, CANONICAL, catalog("custodian")),
                    default_rooms=case["default_rooms"])
        proposals = {
            "valid": _raw(),
            "pending_in_journal": _raw(cites=[fresh], target={"id": "infra.relay-7", "room": "room.archive"}),
            "grounded_before_trailing_dot": _raw(cites=[valve], target={"id": "infra.valve-9",
                                                                        "room": "room.depot"}),
            "unknown_target": _raw(target={"id": "infra.nowhere"}),
            "stale_cite": _raw(cites=[self.ids[STALE.text]]),
            "bad_cite": _raw(cites=["f999"]),
            "duplicate_in_agenda": _raw(goal_id="CRAFT_FOR_FLEET", target={}),
            "unknown_goal": _raw(goal_id="FLY_AWAY"),
            "shape": {"goal_id": 3},
        }
        verdicts = {}
        for name, raw in proposals.items():
            with self.subTest(name=name):
                self.assertEqual(validate_case(raw, case), validate(raw, **live))
                verdicts[name] = validate_case(raw, case)[1]
        self.assertEqual(verdicts["pending_in_journal"], "duplicate_pending")
        self.assertIsNone(verdicts["grounded_before_trailing_dot"])
        self.assertEqual(verdicts["duplicate_in_agenda"], "duplicate_pending")

    def test_grounding_candidates_cover_every_id_the_validator_could_ground(self):
        import re

        from noema_orin.goal_planner import _WORLD_ID

        def grounds(value, text):  # the validator's own test, as in `validate.grounded`
            return bool(_WORLD_ID.fullmatch(value)) and re.search(
                r"(?<![A-Za-z0-9._:-])" + re.escape(value) + r"(?![A-Za-z0-9_:-]|\.[A-Za-z0-9])", text) is not None

        for text in ("At room.depot._annex, infra.valve-9. Then node.a.b and x.y: done; room.q.. end",
                     FRESH.text, "a.b.c-d_e:f.g. h.i.-j", "room.x--y.z..w. (infra.k)"):
            found = grounding_candidates(text)
            every = {text[i:j] for i in range(len(text)) for j in range(i + 1, len(text) + 1)
                     if grounds(text[i:j], text)}
            self.assertLessEqual(every, found, text)
        self.assertNotIn("node.a", grounding_candidates("node.a.b"), "a letter follows the dot, so never alone")


class FlagTests(unittest.TestCase):
    def test_capture_is_on_by_default_and_asking_stays_off(self):
        planner = from_env({}, "/tmp/x")
        self.assertIsInstance(planner, GoalPlanner)
        self.assertEqual((planner.ask, planner.capture), (False, True))
        self.assertIsNone(from_env({"NOEMA_GOAL_BOUNDARY_LOG": "0"}, "/tmp/x"))
        on = from_env({"NOEMA_GOAL_PLANNER": "1"}, "/tmp/x")
        self.assertEqual((on.ask, on.capture), (True, True))
        quiet = from_env({"NOEMA_GOAL_PLANNER": "1", "NOEMA_GOAL_BOUNDARY_LOG": "0"}, "/tmp/x")
        self.assertEqual((quiet.ask, quiet.capture), (True, False))


def _write_member(root, member, cases):
    mind = root / member / "mind"
    mind.mkdir(parents=True)
    (mind / BOUNDARY_LOG).write_text("".join(json.dumps(c) + "\n" for c in cases) + '{"torn', encoding="utf-8")


def _session(want):
    for i in range(1000):
        if split_of(f"s{i}", salt=SALT, heldout_pct=50) == want:
            return f"s{i}"
    raise AssertionError(want)


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.mind, self.mem, self.ids = _mind()
        self.addCleanup(self.tmp.cleanup)
        case = boundary_case(_adapter(self.mem, journal=_Journal()), CANONICAL, AgendaManager(), role="custodian",
                             seq=SEQ)
        self.case = json.loads(json.dumps(case))
        self.held, self.train = _session("heldout"), _session("train")
        self.root = Path(tempfile.mkdtemp())

    def _fleet(self):
        cases = [dict(self.case, session=s) for s in (self.held, self.held, self.held, self.train)]
        cases.append(dict(self.case, session=self.held, catalog_version=99))
        cases.append(dict(self.case, session=None))
        _write_member(self.root, "m03", cases)
        return load_cases(self.root, roles={"m03": "custodian", "m04": "archivist"})

    def test_scores_held_out_cases_with_the_live_validator(self):
        replies = iter([_raw(), _raw(target={"id": "infra.nowhere"}), None])
        report = evaluate_goal_replay(self._fleet(), lambda *_a: next(replies), policy_name="scripted", salt=SALT,
                                      heldout_pct=50)
        rate = report["goal_proposal_validity"]
        self.assertEqual((rate["status"], rate["value"], rate["numerator"], rate["denominator"]),
                         ("OBSERVED", 0.5, 1, 2))
        self.assertEqual(rate["rejected"], {"unknown_target": 1})
        self.assertEqual(rate["no_answer"], 1)
        self.assertEqual(report["cases"]["loaded"], 6)
        self.assertEqual(report["cases"]["scored"], 3)
        self.assertEqual(report["cases"]["skipped"], {"catalog_version": 1, "no_session": 1, "train": 1})
        self.assertEqual(report["by_role"]["custodian"]["value"], 0.5)
        self.assertEqual(report["split"]["salt"], SALT)
        self.assertEqual(report["claim_label"], "INFERRED")

    def test_a_case_limit_is_shared_by_every_member(self):
        # `--max-cases 20` on the Orin scored 20 founder cases and nobody else's (2026-12-12): it took m01's first.
        roles = {"m01": "founder", "m02": "quartermaster", "m03": "custodian"}
        cases = {m: [dict(self.case, session=self.held, role=roles[m], seq=SEQ + i) for i in range(n)]
                 for m, n in (("m01", 10), ("m02", 10), ("m03", 2))}
        seen = []
        report = evaluate_goal_replay(cases, lambda _s, _u, _f, case: seen.append((case["role"], case["seq"] - SEQ)),
                                      policy_name="scripted", salt=SALT, heldout_pct=50, max_cases=12)
        self.assertEqual({r: t["no_answer"] for r, t in report["by_role"].items()},
                         {"founder": 5, "quartermaster": 5, "custodian": 2}, "a short member's share goes to the rest")
        self.assertEqual([i for r, i in seen if r == "founder"], [0, 2, 4, 6, 8], "spread over the log, not its start")
        self.assertEqual((report["cases"]["scored"], report["cases"]["skipped"]), (12, {"max_cases": 10}))
        self.assertEqual(report["cases"]["limit"], {"max_cases": 12, "method": "equal share per member, evenly spaced"})
        again = []
        evaluate_goal_replay(cases, lambda _s, _u, _f, case: again.append((case["role"], case["seq"] - SEQ)),
                             policy_name="other", salt=SALT, heldout_pct=50, max_cases=12)
        self.assertEqual(seen, again, "every candidate answers the same cases")

    def test_a_limit_above_the_case_count_scores_them_all(self):
        fleet = self._fleet()
        free = evaluate_goal_replay(fleet, first_untargeted, policy_name="p", salt=SALT, heldout_pct=50,
                                    clock=lambda: 0.0)
        capped = evaluate_goal_replay(fleet, first_untargeted, policy_name="p", salt=SALT, heldout_pct=50,
                                      max_cases=99, clock=lambda: 0.0)
        self.assertNotIn("limit", free["cases"])
        self.assertEqual(capped["cases"].pop("limit")["max_cases"], 99)
        self.assertEqual(free, capped)

    def test_the_report_holds_counts_only(self):
        report = evaluate_goal_replay(self._fleet(), first_untargeted, policy_name="first-untargeted", salt=SALT,
                                      heldout_pct=50)
        text = json.dumps(report)
        for secret in ("infra.relay", "room.archive", "damaged", self.held, "f1", OBS):
            self.assertNotIn(secret, text)

    def test_no_held_out_answer_is_not_computable(self):
        report = evaluate_goal_replay({"m03": []}, first_untargeted, policy_name="first-untargeted")
        self.assertEqual(report["goal_proposal_validity"]["status"], "NOT_COMPUTABLE")

    def test_the_floor_policy_is_a_valid_untargeted_goal(self):
        raw = first_untargeted(*planner_prompt(self.case), self.case)
        self.assertEqual(raw["goal_id"], "CRAFT_FOR_FLEET")
        self.assertIsNone(validate_case(raw, self.case)[1])

    def test_an_answer_the_policy_raises_on_is_no_answer(self):
        def boom(*_a):
            raise OSError("down")

        report = evaluate_goal_replay(self._fleet(), boom, policy_name="boom", salt=SALT, heldout_pct=50)
        self.assertEqual(report["goal_proposal_validity"]["no_answer"], 3)
        self.assertEqual(report["goal_proposal_validity"]["status"], "NOT_COMPUTABLE")

    def test_the_resident_slot_is_refused(self):
        for url in ("http://127.0.0.1:8081/v1", "http://localhost:8081", "http://[::1]:8081/v1/chat/completions"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                endpoint_policy(url, "m")
        self.assertTrue(callable(endpoint_policy("http://127.0.0.1:8090/v1", "cand-a")))

    def test_the_cli_mode(self):
        import importlib.util

        self._fleet()
        script = Path(__file__).resolve().parents[1] / "scripts" / "benchmark_inference_backends.py"
        spec = importlib.util.spec_from_file_location("bench_goal", script)
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        out = io.StringIO()
        with redirect_stdout(out):
            code = bench.main(["--mode", "goal-replay", "--minds-root", str(self.root), "--roles", "m03=custodian",
                               "--split-salt", SALT, "--heldout-pct", "50"])
        self.assertEqual(code, 0)
        report = json.loads(out.getvalue())
        self.assertEqual((report["mode"], report["policy"]), ("goal-replay", "first-untargeted"))
        self.assertEqual(report["goal_proposal_validity"]["value"], 1.0)
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            bench.main(["--mode", "goal-replay", "--goal-policy", "endpoint", "--minds-root", str(self.root)])


if __name__ == "__main__":
    unittest.main()
