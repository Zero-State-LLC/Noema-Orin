"""D-078: opt-in Controller-local transition log (observation, action, next observation)."""

import gzip
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from noema_orin.transitions import TransitionLog, _rows, iter_transitions

try:
    import noema_client  # noqa: F401

    _HAS_CLIENT = True
except ImportError:
    _HAS_CLIENT = False


def _obs(seq, room="room.a", consequence=None, **extra):
    return {"sequence": seq, "cycle": 1, "self": "player.x", "location": {"room_id": room},
            "resources": {"energy": 5}, "last_consequence": consequence, **extra}


def _prop(action, target=None, **arguments):
    return SimpleNamespace(action=action, target_id=target, arguments=arguments or None)


class TransitionLogTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.mind = Path(self._tmp.name) / "mind"
        self.mind.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_disabled_by_default_and_enabled_only_by_explicit_flag(self):
        self.assertIsNone(TransitionLog.from_env(self.mind, env={}))
        self.assertIsNone(TransitionLog.from_env(self.mind, env={"NOEMA_TRANSITION_LOG": "0"}))
        log = TransitionLog.from_env(self.mind, env={"NOEMA_TRANSITION_LOG": "1", "NOEMA_TRANSITION_LOG_MAX_MB": "2",
                                                     "NOEMA_TRANSITION_LOG_KEEP": "3"})
        self.assertIsInstance(log, TransitionLog)
        self.assertEqual(log.max_bytes, 2 * 1024 * 1024)
        self.assertEqual(log.keep, 3)

    def test_append_writes_full_observation_and_final_action(self):
        log = TransitionLog(self.mind)
        log.new_session()
        log.append(canonical=_obs(10), proposal=_prop("MOVE", "north"), source="planner")
        rows = [json.loads(line) for line in (self.mind / "transitions.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["v"], 1)
        self.assertEqual(row["label"], "TELEMETRY")
        self.assertEqual(row["turn"], 0)
        self.assertEqual(row["seq"], 10)
        self.assertEqual(row["source"], "planner")
        self.assertEqual(row["obs"]["location"]["room_id"], "room.a")
        self.assertEqual(row["action"], {"action": "MOVE", "target_id": "north", "arguments": {}})

    def test_iter_transitions_pairs_consecutive_turns_within_a_session_only(self):
        log = TransitionLog(self.mind)
        log.new_session()
        log.append(canonical=_obs(1), proposal=_prop("LOOK"), source="model")
        log.append(canonical=_obs(2, consequence="You look around."), proposal=_prop("MOVE", "north"), source="planner")
        log.append(canonical=_obs(3, room="room.b", consequence="You move north."), proposal=_prop("WAIT"), source="planner")
        log.new_session()  # a new session must not be stitched onto the previous one
        log.append(canonical=_obs(40), proposal=_prop("LOOK"), source="model")
        log.append(canonical=_obs(41, consequence="You look around."), proposal=_prop("WAIT"), source="planner")
        triples = list(iter_transitions(self.mind))
        self.assertEqual([(o["sequence"], a["action"], n["sequence"]) for o, a, n in triples],
                         [(1, "LOOK", 2), (2, "MOVE", 3), (40, "LOOK", 41)])
        self.assertEqual(triples[1][2]["last_consequence"], "You move north.")
        self.assertEqual(triples[1][2]["location"]["room_id"], "room.b")

    def test_secret_shaped_keys_are_dropped_at_any_depth(self):
        log = TransitionLog(self.mind)
        log.new_session()
        canonical = _obs(5, access_token="t0k", nested={"Authorization": "Bearer x", "keep": 1,
                                                        "items": [{"api_key": "k", "name": "wrench"}]},
                         system_prompt="private brief")
        log.append(canonical=canonical, proposal=_prop("LOOK", password="p", track="repair"), source="model")
        text = (self.mind / "transitions.jsonl").read_text()
        for leaked in ("t0k", "Bearer x", "private brief", '"k"', '"p"'):
            self.assertNotIn(leaked, text)
        row = json.loads(text)
        self.assertEqual(row["obs"]["nested"]["keep"], 1)
        self.assertEqual(row["obs"]["nested"]["items"], [{"name": "wrench"}])
        self.assertEqual(row["action"]["arguments"], {"track": "repair"})
        self.assertIn("access_token", canonical)  # the caller's observation is not mutated

    def test_rotation_compresses_segments_and_prunes_the_oldest(self):
        log = TransitionLog(self.mind, max_bytes=600, keep=2)
        log.new_session()
        for seq in range(40):
            log.append(canonical=_obs(seq, filler="x" * 100), proposal=_prop("WAIT"), source="planner")
        segments = sorted(self.mind.glob("transitions-*.jsonl.gz"))
        self.assertEqual(len(segments), 2)
        live = self.mind / "transitions.jsonl"  # absent right after a rotation
        self.assertLess(live.stat().st_size if live.exists() else 0, 600)
        with gzip.open(segments[-1], "rt", encoding="utf-8") as fh:
            self.assertEqual(json.loads(fh.readline())["v"], 1)
        # Reading spans the retained segments and the live file, in order, with no gap inside what was kept.
        seqs = [o["sequence"] for o, _a, _n in iter_transitions(self.mind)]
        self.assertEqual(seqs, list(range(seqs[0], 39)))
        self.assertGreater(seqs[0], 0)  # the oldest segments were pruned

    def test_reopening_continues_segment_numbering(self):
        first = TransitionLog(self.mind, max_bytes=300, keep=100)
        first.new_session()
        for seq in range(10):
            first.append(canonical=_obs(seq, filler="x" * 100), proposal=_prop("WAIT"), source="planner")
        before = {p.name for p in self.mind.glob("transitions-*.jsonl.gz")}
        second = TransitionLog(self.mind, max_bytes=300, keep=100)
        second.new_session()
        for seq in range(10, 20):
            second.append(canonical=_obs(seq, filler="x" * 100), proposal=_prop("WAIT"), source="planner")
        after = {p.name for p in self.mind.glob("transitions-*.jsonl.gz")}
        self.assertTrue(before < after)  # nothing overwritten

    @unittest.skipUnless(os.name == "posix", "POSIX file modes")
    def test_files_are_private(self):
        log = TransitionLog(self.mind, max_bytes=300, keep=5)
        log.new_session()
        for seq in range(10):
            log.append(canonical=_obs(seq, filler="x" * 100), proposal=_prop("WAIT"), source="planner")
        # Every row above rotated at once, so write one more under a large cap to leave a live file too.
        TransitionLog(self.mind).append(canonical=_obs(99), proposal=_prop("WAIT"), source="planner")
        paths = [self.mind / "transitions.jsonl", *self.mind.glob("transitions-*.jsonl.gz")]
        self.assertGreater(len(paths), 1)
        for path in paths:
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, path.name)



class ConcurrentReaderTests(unittest.TestCase):
    """A reader runs in another process than the writer, so the log can rotate while it reads.

    On the Orin, `cycle_rate` once listed m04's segments just before m04 rotated, then opened the new
    live file. It lost the 96 rows that had just moved into the new segment, without an error.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.mind = Path(self._tmp.name) / "mind"
        self.mind.mkdir()

    def write(self, log, seqs):
        for seq in seqs:
            log.append(canonical=_obs(seq), proposal=_prop("WAIT"), source="planner")

    def read(self, **kwargs):
        return [r["obs"]["sequence"] for r in _rows(self.mind, **kwargs) if r.get("kind") != "outcome"]

    def during_listing(self, action, *, before):
        """Run `action` once, just before or just after the reader lists the segments."""
        listing = Path.iterdir
        armed = [True]

        def iterdir(path):
            if path != self.mind or not armed[0]:
                return listing(path)
            armed[0] = False
            if before:
                action()
                return listing(path)
            found = list(listing(path))
            action()
            return iter(found)

        return patch.object(Path, "iterdir", iterdir)

    def logged(self, keep=100):
        log = TransitionLog(self.mind, max_bytes=1 << 30, keep=keep)
        log.new_session()
        self.write(log, range(0, 5))
        log._rotate()
        self.write(log, range(5, 10))
        log._rotate()
        self.write(log, range(10, 15))  # left in the live file
        return log

    def test_a_rotation_just_after_listing_loses_no_row(self):
        log = self.logged()
        with self.during_listing(log._rotate, before=False):
            self.assertEqual(self.read(), list(range(15)))

    def test_a_rotation_just_before_listing_reads_no_row_twice(self):
        log = self.logged()
        with self.during_listing(log._rotate, before=True):
            self.assertEqual(self.read(), list(range(15)))

    def test_a_segment_pruned_after_listing_does_not_fail_the_read(self):
        log = self.logged(keep=2)
        with self.during_listing(log._rotate, before=False):
            rows = self.read()
        self.assertEqual(rows, self.read(), "the read matches a quiet read after the prune")
        self.assertEqual(rows, list(range(5, 15)))

    def test_a_read_that_keeps_racing_rotations_fails_instead_of_undercounting(self):
        log = self.logged()
        listing = Path.iterdir

        def iterdir(path):
            if path == self.mind and not getattr(iterdir, "inside", False):
                iterdir.inside = True
                try:
                    log._rotate()  # every read attempt races a rotation of the live file it holds,
                    self.write(log, [99])  # and finds a new live file to hold on the next attempt
                finally:
                    iterdir.inside = False
            return listing(path)

        with patch.object(Path, "iterdir", iterdir), self.assertRaisesRegex(RuntimeError, "kept rotating"):
            self.read()

    def test_a_missing_mind_directory_still_raises_file_not_found(self):
        with self.assertRaises(FileNotFoundError):
            list(_rows(self.mind / "absent"))

    def test_newest_segments_still_limits_the_read(self):
        log = self.logged()
        with self.during_listing(log._rotate, before=True):
            self.assertEqual(self.read(newest_segments=1), list(range(10, 15)))
        self.assertEqual(self.read(newest_segments=0), [])


def _turn(action, ok=True, code=None, reason=None, failure=None):
    """Shaped like noema_client.types.TurnResult; `code` is the gateway error code."""
    result = SimpleNamespace(ok=ok, error={"code": code} if code else None)
    return SimpleNamespace(ok=ok, reason=reason, failure=SimpleNamespace(value=failure) if failure else None,
                           proposal=SimpleNamespace(action=action, target_id=None, arguments=None), result=result)


class OutcomeTests(unittest.TestCase):
    """C1 (#196): each logged turn's outcome, from the client's turn results, never from prose."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.mind = Path(self._tmp.name) / "mind"
        self.mind.mkdir()
        self.log = TransitionLog(self.mind)

    def tearDown(self):
        self._tmp.cleanup()

    def _play(self, actions, start_seq=1):
        self.log.new_session()
        for i, action in enumerate(actions):
            self.log.append(canonical=_obs(start_seq + i), proposal=_prop(action), source="planner")

    def _outcomes(self):
        from noema_orin.transitions import iter_outcomes

        return [(obs["sequence"], action["action"], outcome) for obs, action, outcome in iter_outcomes(self.mind)]

    def test_accepted_and_rejected_turns_are_labelled_with_the_client_code(self):
        self._play(["LOOK", "MOVE", "REPAIR"])
        # play() puts the ENTER_WORLD CommandResult first; it has no proposal and is not a decided turn.
        report = [SimpleNamespace(ok=True), _turn("LOOK"), _turn("MOVE", ok=False, code="STALE_HEAD", failure="server_rejection"),
                  _turn("REPAIR", ok=False, reason="POLICY_DENIED", failure="policy_rejection")]
        self.assertEqual(self.log.record_outcomes(report), 3)
        self.assertEqual(self._outcomes(), [
            (1, "LOOK", {"ok": True}),
            (2, "MOVE", {"ok": False, "code": "STALE_HEAD", "failure": "server_rejection"}),
            (3, "REPAIR", {"ok": False, "code": "POLICY_DENIED", "failure": "policy_rejection"}),
        ])

    def test_the_last_turn_of_a_session_has_an_outcome_even_without_a_next_observation(self):
        self._play(["LOOK", "WAIT"])
        self.log.record_outcomes([_turn("LOOK"), _turn("WAIT", ok=False, code="BUDGET_EXCEEDED")])
        self.assertEqual(len(list(iter_transitions(self.mind))), 1)
        self.assertEqual(self._outcomes()[-1], (2, "WAIT", {"ok": False, "code": "BUDGET_EXCEEDED"}))

    def test_a_session_without_a_report_has_no_outcomes_and_later_sessions_do_not_leak_into_it(self):
        self._play(["LOOK", "MOVE"])  # transport drop: play() raised, nothing recorded
        self._play(["WAIT"], start_seq=50)
        self.log.record_outcomes([_turn("WAIT")])
        self.assertEqual(self._outcomes(), [(1, "LOOK", None), (2, "MOVE", None), (50, "WAIT", {"ok": True})])

    def test_labelling_stops_at_the_first_turn_that_does_not_match_the_logged_action(self):
        self._play(["LOOK", "MOVE", "WAIT"])
        self.assertEqual(self.log.record_outcomes([_turn("LOOK"), _turn("TRADE", ok=False, code="X"), _turn("WAIT")]), 1)
        self.assertEqual([o for _s, _a, o in self._outcomes()], [{"ok": True}, None, None])

    def test_a_stopped_turn_without_a_proposal_is_not_a_decided_turn(self):
        self._play(["LOOK"])
        tripped = SimpleNamespace(ok=False, reason="circuit_breaker", failure=None, proposal=None, result=None)
        self.assertEqual(self.log.record_outcomes([_turn("LOOK"), tripped]), 1)
        self.assertEqual(self._outcomes(), [(1, "LOOK", {"ok": True})])

    def test_outcomes_do_not_disturb_transition_pairing_and_rows_without_them_still_read(self):
        self._play(["LOOK", "MOVE"])
        self.log.record_outcomes([_turn("LOOK"), _turn("MOVE")])
        self._play(["WAIT", "WAIT"], start_seq=10)
        self.assertEqual([(o["sequence"], n["sequence"]) for o, _a, n in iter_transitions(self.mind)], [(1, 2), (10, 11)])

    def test_outcomes_ride_the_same_rotation_and_survive_it(self):
        log = TransitionLog(self.mind, max_bytes=2000, keep=50)
        log.new_session()
        for seq in range(30):
            log.append(canonical=_obs(seq, filler="x" * 100), proposal=_prop("WAIT"), source="planner")
        log.record_outcomes([_turn("WAIT", ok=seq % 2 == 0, code=None if seq % 2 == 0 else "STALE_HEAD") for seq in range(30)])
        self.assertTrue(list(self.mind.glob("transitions-*.jsonl.gz")))
        self.assertEqual({p.name.split("-")[0].split(".")[0] for p in self.mind.iterdir()}, {"transitions"})
        from noema_orin.transitions import iter_outcomes

        got = [(obs["sequence"], outcome["ok"]) for obs, _a, outcome in iter_outcomes(self.mind)]
        self.assertEqual(got, [(seq, seq % 2 == 0) for seq in range(30)])

    def test_codes_are_bounded_strings(self):
        self._play(["LOOK"])
        self.log.record_outcomes([_turn("LOOK", ok=False, code="E" * 500)])
        self.assertEqual(len(self._outcomes()[0][2]["code"]), 80)

    def _raw_outcome_rows(self):
        rows = [json.loads(line) for line in (self.mind / "transitions.jsonl").read_text().splitlines()]
        return [row for row in rows if row.get("kind") == "outcome"]

    def test_a_refused_turn_keeps_the_world_message_in_the_private_row(self):
        # 2026-12-08: m02's SUPPLY refusals were FORBIDDEN, and only the engine's message says why
        # ("They are not here to receive supplies."). Without it the cause stayed INFERRED.
        self._play(["SUPPLY", "LOOK"])
        refused = _turn("SUPPLY", ok=False, code="FORBIDDEN", failure="server_rejection")
        refused.result.error["message"] = "They are not\nhere to receive   supplies."
        self.log.record_outcomes([refused, _turn("LOOK")])
        rows = self._raw_outcome_rows()
        self.assertEqual(rows[0]["message"], "They are not here to receive supplies.")
        self.assertNotIn("message", rows[1])

    def test_readers_do_not_return_the_message(self):
        # The message is for diagnosis from the private file. The consequence model, outcome memory,
        # the training export and every report read outcomes through these keys only.
        self._play(["SUPPLY"])
        refused = _turn("SUPPLY", ok=False, code="FORBIDDEN")
        refused.result.error["message"] = "They are not here to receive supplies."
        self.log.record_outcomes([refused])
        self.assertEqual(self._outcomes(), [(1, "SUPPLY", {"ok": False, "code": "FORBIDDEN"})])
        from noema_orin.transitions import outcome_of

        self.assertNotIn("message", outcome_of(refused))

    def test_messages_are_bounded_and_secret_shaped_text_is_not_kept(self):
        self._play(["LOOK", "LOOK", "LOOK"])
        long_msg, secret, blank = (_turn("LOOK", ok=False, code="X") for _ in range(3))
        long_msg.result.error["message"] = "m" * 1000
        secret.result.error["message"] = "bad api_key abc123"
        blank.result.error["message"] = "   "
        self.log.record_outcomes([long_msg, secret, blank])
        rows = self._raw_outcome_rows()
        self.assertEqual(len(rows[0]["message"]), 200)
        self.assertNotIn("message", rows[1])
        self.assertNotIn("message", rows[2])

    def test_an_accepted_turn_never_carries_a_message(self):
        self._play(["LOOK"])
        accepted = _turn("LOOK")
        accepted.result.error = {"message": "ignored on success"}
        self.log.record_outcomes([accepted])
        self.assertNotIn("message", self._raw_outcome_rows()[0])


class MaskedRejectionTests(unittest.TestCase):
    """noema-client 0.2.0 marks a rejected WebSocket ACT_RESULT ok because it carries an observation.

    The fleet logged 144 of 386 mutating turns as accepted that the world had refused (100 of them
    MESSAGEs answered "Name a recipient and write a message."). The server's own verdict is still in
    the result, so the outcome must follow it. Shapes copied from a live frame.
    """

    @staticmethod
    def _ws_turn(action, *, body_ok, code=None, client_ok=True):
        error = {"code": code, "message": "recipient_id and text required"} if code else None
        body = {"ok": body_ok, "observation": {"play_text": "Nothing changes."}}
        if error:
            body["error"] = error
        command = SimpleNamespace(ok=client_ok, error=error, raw={"type": "ACT_RESULT", "body": body})
        return SimpleNamespace(ok=client_ok, reason=None, failure=None,
                               proposal=SimpleNamespace(action=action, target_id=None, arguments={"kind": "social"}),
                               result=command)

    def test_masked_rejection_is_an_action_rejection(self):
        from noema_orin.transitions import about_action, outcome_of

        out = outcome_of(self._ws_turn("MESSAGE", body_ok=False, code="INVALID_REQUEST"))
        self.assertEqual(out, {"ok": False, "code": "INVALID_REQUEST", "failure": "ACTION_REJECTED"})
        self.assertTrue(about_action(out), "a refused proposal is a verdict on the action")

    def test_masked_world_incident_is_not_about_the_action(self):
        from noema_orin.transitions import about_action, outcome_of

        out = outcome_of(self._ws_turn("HARVEST", body_ok=False, code="WORLD_INCIDENT"))
        self.assertFalse(out["ok"])
        self.assertFalse(about_action(out))

    def test_not_in_world_is_not_about_the_action(self):
        """D-086: "Enter the world first." fails every verb alike; it says nothing about the proposal."""
        from noema_orin.transitions import about_action, outcome_of

        out = outcome_of(self._ws_turn("HARVEST", body_ok=False, code="NOT_IN_WORLD"))
        self.assertEqual(out["code"], "NOT_IN_WORLD")
        self.assertFalse(about_action(out))

    def test_accepted_frame_stays_ok(self):
        from noema_orin.transitions import outcome_of

        self.assertEqual(outcome_of(self._ws_turn("WAIT", body_ok=True)), {"ok": True})

    def test_fixed_client_result_is_read_once(self):
        """After noema-client#58 the client itself says ok=False; nothing is double counted."""
        from noema_orin.transitions import masked_rejection, outcome_of

        turn = self._ws_turn("MESSAGE", body_ok=False, code="INVALID_REQUEST", client_ok=False)
        self.assertIsNone(masked_rejection(turn))
        self.assertEqual(outcome_of(turn)["ok"], False)

    def test_http_result_without_frame_is_trusted(self):
        from noema_orin.transitions import masked_rejection

        turn = _turn("LOOK")
        turn.result.raw = None
        self.assertIsNone(masked_rejection(turn))

    def test_session_rejection_summary_counts_masked_rejections(self):
        from noema_orin.telemetry import rejection_summary

        turns = [self._ws_turn("MESSAGE", body_ok=False, code="INVALID_REQUEST"),
                 self._ws_turn("MESSAGE", body_ok=False, code="INVALID_REQUEST"),
                 self._ws_turn("WAIT", body_ok=True)]
        self.assertEqual(rejection_summary(turns)["by_verb_code"], {"MESSAGE:INVALID_REQUEST": 2})

    def test_logged_outcomes_follow_the_server_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            mind = Path(tmp) / "mind"
            mind.mkdir()
            log = TransitionLog(mind)
            log.new_session()
            for i, action in enumerate(["MESSAGE", "WAIT"]):
                log.append(canonical=_obs(i + 1), proposal=_prop(action), source="fallback")
            report = [SimpleNamespace(ok=True), self._ws_turn("MESSAGE", body_ok=False, code="INVALID_REQUEST"),
                      self._ws_turn("WAIT", body_ok=True)]
            self.assertEqual(log.record_outcomes(report), 2)
            from noema_orin.transitions import iter_outcomes

            outcomes = [o for _obs, _a, o in iter_outcomes(mind)]
            self.assertEqual(outcomes, [{"ok": False, "code": "INVALID_REQUEST", "failure": "ACTION_REJECTED"}, {"ok": True}])
            raw = [json.loads(line) for line in (mind / "transitions.jsonl").read_text().splitlines()]
            messages = [row.get("message") for row in raw if row.get("kind") == "outcome"]
            self.assertEqual(messages, ["recipient_id and text required", None])


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class DecideHookTests(unittest.TestCase):
    def _adapter(self):
        from noema_orin.orin_adapter import OrinAdapter

        ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        ad.allowed = frozenset({"LOOK", "WAIT", "MOVE", "RECHARGE"})
        ad.verbs = {"RECHARGE"}
        return ad

    def _canon(self, seq):
        return {"sequence": seq, "location": {"room_id": "room.dry", "name": "Dry", "exits": [], "entities": []},
                "resources": {"energy": 0, "storage": 16, "compute": 5},
                "affordances": [{"action": "RECHARGE", "operation": "RECHARGE", "available": True}]}

    def test_decide_logs_the_returned_proposal_and_stays_silent_without_a_log(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            ad = self._adapter()
            ad.decide({"canonical": self._canon(10)})  # no transition_log attached: nothing written
            self.assertEqual(list(mind.iterdir()), [])
            ad.transition_log = TransitionLog(mind)
            ad.transition_log.new_session()
            first = ad.decide({"canonical": self._canon(11)})
            ad.decide({"canonical": self._canon(12)})
            triples = list(iter_transitions(mind))
            self.assertEqual(len(triples), 1)
            obs, action, nxt = triples[0]
            self.assertEqual((obs["sequence"], nxt["sequence"]), (11, 12))
            self.assertEqual(action["action"], first.action)
            self.assertEqual(obs["affordances"][0]["action"], "RECHARGE")

    def test_a_failing_log_never_stalls_a_turn(self):
        class Broken:
            def append(self, **_kw):
                raise OSError("disk full")

        ad = self._adapter()
        ad.transition_log = Broken()
        self.assertEqual(ad.decide({"canonical": self._canon(10)}).action, "WAIT")


class FailureClass032Tests(unittest.TestCase):
    """noema-client 0.3.2 FailureClass & native WebSocket #58 handling."""

    def test_new_032_failure_classes_are_world_codes(self):
        from noema_orin.transitions import NOT_ABOUT_ACTION, about_action, outcome_of, world_code

        new_classes = (
            "STORE_UNAVAILABLE",
            "RATE_LIMITED",
            "PLAYER_UNAVAILABLE",
            "WORLD_FORBIDDEN",
            "COMMAND_RECEIPT_MISSING",
            "IDEMPOTENCY_CONFLICT",
        )
        for fc in new_classes:
            with self.subTest(failure_class=fc):
                self.assertIn(fc, NOT_ABOUT_ACTION)
                self.assertTrue(world_code(fc))
                turn = SimpleNamespace(
                    ok=False, reason=None, failure=SimpleNamespace(value=fc),
                    proposal=SimpleNamespace(action="HARVEST", target_id=None, arguments={}),
                    result=SimpleNamespace(ok=False, error={"code": fc}, raw=None),
                )
                out = outcome_of(turn)
                self.assertEqual(out, {"ok": False, "code": fc, "failure": fc})
                self.assertFalse(about_action(out))
        self.assertFalse(world_code("FORBIDDEN"))
        self.assertTrue(about_action({"ok": False, "code": "FORBIDDEN", "failure": "ACTION_REJECTED"}))

    @unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
    def test_sdk_032_ws_result_handles_ok_false_with_observation_natively(self):
        from noema_client.auth import StaticTokenProvider
        from noema_client.errors import FailureClass
        from noema_client.protocol import WebSocketGateway
        from noema_client.types import ActionProposal, TurnResult
        from noema_orin.transitions import masked_rejection, outcome_of

        gw = WebSocketGateway("ws://127.0.0.1:9/protocol/v1/ws", StaticTokenProvider("t"))
        cmd = gw._result(
            {
                "type": "ACT_RESULT",
                "body": {
                    "ok": False,
                    "observation": {"play_text": "Nothing changes."},
                    "error": {"code": "INVALID_REQUEST", "message": "bad"},
                },
            },
            "k1",
            "r1",
        )
        self.assertFalse(cmd.ok)
        self.assertEqual(cmd.failure, FailureClass.ACTION_REJECTED)
        turn = TurnResult(ok=cmd.ok, failure=cmd.failure, proposal=ActionProposal(action="MESSAGE"), result=cmd)
        self.assertIsNone(masked_rejection(turn))
        self.assertEqual(outcome_of(turn), {"ok": False, "code": "INVALID_REQUEST", "failure": "ACTION_REJECTED"})


if __name__ == "__main__":
    unittest.main()
