"""Synthetic D-178 receipt windows. No external filesystem or resident data."""
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from noema_orin import transitions as tr
from scripts import flag_window_counts as counts


def decision(turn, ts, verb="WAIT", target=None, cycle=1, session="s"):
    return dict(v=1, label="TELEMETRY", session=session, turn=turn, ts=ts, cycle=cycle,
                action={"action": verb, "target_id": target}, obs={"world_id": "world.example",
                "genesis_id": "genesis.example", "self": "resident.private", "cycle": cycle})


def outcome(turn, ok=True, session="s", **more):
    return dict(v=1, label="TELEMETRY", session=session, turn=turn, kind="outcome", ok=ok, **more)


class Windows(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mind = self.root / "m04" / "mind"
        self.mind.mkdir(parents=True)

    def put(self, rows, mind=None):
        (mind or self.mind).joinpath(tr.LIVE_NAME).write_text("".join(json.dumps(row) + "\n" for row in rows))

    def report(self, start=10, end=20):
        return counts.window(self.root, start, end, ["scheduler", "reflection"])

    def read(self, rows):
        self.put(rows)
        return self.report()["roles"]["archivist"]

    def test_real_writer_delayed_labels_rotation_and_adjacent_boundary(self):
        log = tr.TransitionLog(self.mind, max_bytes=1)
        proposals = []
        for ts in (9, 10, 19, 20, 21):
            proposal = SimpleNamespace(action="INSPECT", target_id="target.private")
            with patch.object(tr.time, "time", return_value=ts):
                log.append(canonical=decision(0, ts)["obs"], proposal=proposal, source="model")
            proposals.append(SimpleNamespace(proposal=proposal, ok=True))
        self.assertEqual(log.record_outcomes(proposals), 5)
        first = self.report()
        self.assertEqual(first["active_flags"], ["scheduler", "reflection"])
        self.assertEqual(first["start_utc"], "1970-01-01T00:00:10Z")
        self.assertEqual(first["end_utc_exclusive"], "1970-01-01T00:00:20Z")
        self.assertEqual(first["roles"]["archivist"]["accepted"], 2)
        self.assertEqual(self.report(20, 21)["roles"]["archivist"]["accepted"], 1)
        self.assertNotIn("private", json.dumps(first))

    def test_role_isolation_across_restarts_and_member_collisions(self):
        rows = [decision(0, 9), decision(1, 10, "INSPECT", "a"), decision(0, 12, "INSPECT", "a", session="b"),
                decision(1, 13, "INSPECT", "a", 2, "b"), decision(2, 20, session="b"),
                outcome(1), outcome(0, session="b"), outcome(1, session="b")]
        self.put(rows)
        peer = self.root / "m02" / "mind"
        peer.mkdir(parents=True)
        self.put([decision(0, 9), decision(1, 10, "HARVEST"), decision(2, 20),
                  outcome(1, False, code="FORBIDDEN", message="Not enough stock available.")], peer)
        result = self.report()["roles"]
        a = result["archivist"]
        self.assertEqual(a["accepted"], 3)
        self.assertEqual(a["inspections"], {"1": {"tries": 2, "distinct": 1, "repeats": 1},
                                             "2": {"tries": 1, "distinct": 1, "repeats": 0}})
        q = result["quartermaster"]
        self.assertEqual(q["refusals"], {"HARVEST FORBIDDEN stock_unavailable": 1})
        self.assertEqual(q["by_verb"]["HARVEST"]["refused"], 1)
        self.assertEqual(result["founder"]["status"], "NOT_COMPUTABLE")
        self.assertEqual(len(result), 6)

    def test_missing_conflicting_duplicate_and_world_outcomes(self):
        rows = [decision(i, 9+i) for i in range(6)] + [decision(6, 20), outcome(1), outcome(1),
                outcome(2), outcome(2, False, code="FORBIDDEN"),
                outcome(4, False, code="STALE_HEAD"), outcome(5, False, failure="RETRYABLE_TRANSPORT")]
        r = self.read(rows)
        self.assertEqual((r["turns"], r["accepted"], r["unknown"], r["world_or_transport"], r["refused"]),
                         (5, 1, 2, 2, 0))
        self.assertIsNone(r["refusal_share"])
        self.assertIsNone(r["by_verb"]["WAIT"]["refusal_share"])

    def test_no_free_text_or_targets_in_aggregates(self):
        r = self.read([decision(0, 9), decision(1, 11, "CANARY", "CANARY"), decision(2, 20),
                       outcome(1, False, code="CANARY", message="CANARY", failure="ACTION_REJECTED")])
        self.assertEqual(r["refusals"], {"OTHER OTHER other": 1})
        self.assertNotIn("CANARY", json.dumps(r))
        self.assertEqual(r["refusal_share"], 1)

    def test_missing_target_does_not_invent_repeat(self):
        r = self.read([decision(0, 9), decision(1, 11, "INSPECT"), decision(2, 20), outcome(1)])
        self.assertIsNone(r["inspections"])
        self.assertEqual(r["accepted"], 1)

    def test_coverage_fails_closed(self):
        left, mid, right = decision(0, 9), decision(1, 10), decision(2, 20)
        for rows in ([left, mid], [mid, right], [left, right], [left, mid, mid, right],
                     [left, mid, dict(right, ts=8)], [left, dict(mid, ts=True), right],
                     [left, dict(mid, obs={"world_id": "different"}), right],
                     [left, dict(mid, v=2), right], [left, dict(mid, kind="unknown"), right]):
            self.assertEqual(self.read(rows)["status"], "NOT_COMPUTABLE")

    def test_missing_segment_torn_line_and_resource_limit(self):
        rows = [decision(0, 9), decision(1, 10), decision(2, 20)]
        self.put(rows)
        with patch.object(counts, "MAX_ROWS", 2):
            self.assertEqual(self.report()["roles"]["archivist"]["status"], "NOT_COMPUTABLE")
        with (self.mind / tr.LIVE_NAME).open("a") as f:
            f.write('{"v":')
        self.assertEqual(self.report()["roles"]["archivist"]["status"], "NOT_COMPUTABLE")
        for index, row in ((1, rows[0]), (3, rows[1])):
            with gzip.open(self.mind / f"transitions-{index:06d}.jsonl.gz", "wt") as fh:
                fh.write(json.dumps(row) + "\n")
        self.assertEqual(self.read([rows[-1]])["status"], "NOT_COMPUTABLE")

    def test_invalid_bounds_and_flags(self):
        for args in [(2, 2, ["scheduler"]), (2, 1, ["scheduler"]), (0, 1, ["private"]),
                     (False, 1, ["scheduler"]), (0, 1, [])]:
            with self.assertRaises(ValueError):
                counts.window(self.root, *args)

    def test_identity_aliases_and_conflicts(self):
        rows = [decision(0, 9), decision(1, 11), decision(2, 20), outcome(1)]
        obs = rows[1]["obs"]
        obs["player_id"] = obs.pop("self")
        self.assertEqual(self.read(rows)["accepted"], 1)
        obs["self"] = "player.different"
        self.assertEqual(self.read(rows)["status"], "NOT_COMPUTABLE")

    def test_member_link_cannot_repeat_another_members_private_counts(self):
        self.put([decision(0, 9), decision(1, 11), decision(2, 20), outcome(1)])
        (self.root / "m02").symlink_to(self.root / "m04", target_is_directory=True)
        self.assertEqual(self.report()["roles"]["quartermaster"]["status"], "NOT_COMPUTABLE")

    def test_snapshot_changed_mid_read(self):
        self.put([decision(0, 9), decision(1, 11), decision(2, 20), outcome(1)])
        original = counts._outcome

        def append(row):
            with (self.mind / tr.LIVE_NAME).open("a") as f:
                f.write(json.dumps(decision(3, 21)) + "\n")
            return original(row)

        with patch.object(counts, "_outcome", side_effect=append):
            self.assertEqual(self.report()["roles"]["archivist"]["status"], "NOT_COMPUTABLE")

    def test_legacy_sdk_shape_cannot_establish_genesis_or_mix_with_identity(self):
        rows = [decision(i, ts) for i, ts in enumerate([9, 10, 19, 20])]
        for row in rows:
            row["obs"] = {"world": "world.example", "self": "resident.private", "cycle": 1}
        rows.extend([outcome(1), outcome(2)])
        result = self.read(rows)
        self.assertEqual(result["accepted"], 2)
        self.assertEqual(result["identity_fields"], "world_and_player_only")
        rows[2]["obs"]["genesis_id"] = "genesis.example"
        self.assertEqual(self.read(rows)["status"], "NOT_COMPUTABLE")

    def test_world_attribution_excludes_undispatched_and_unknown_failures(self):
        rows = [decision(i, ts) for i, ts in enumerate([9, 10, 11, 12, 13, 20])]
        r = self.read(rows + [outcome(1, False, code="POLICY_DENIED", failure="INVALID_PROPOSAL"),
                             outcome(2, False, code="?"), outcome(3, False),
                             outcome(4, False, code="SERVICE_FUTURE", failure="ACTION_REJECTED")])
        self.assertEqual(r["refused"], 1)
        self.assertEqual(r["proposal_denied"], 1)
        self.assertEqual(r["unknown"], 2)
        self.assertIsNone(r["refusal_share"])

    def test_sdk_denial_never_reaches_world(self):
        try:
            from noema_client.observations import prepare_context, to_observation
            from noema_client.policy import ClientPolicy
            from noema_client.runner import Runner
            from noema_client.types import ActionProposal
        except ImportError:
            self.skipTest("official client absent")
        policy = ClientPolicy(allowed_actions=["WAIT"])
        payload = {"world_name": "Synthetic Reach", "cycle": 1, "sequence": 30, "player_id": "player.fixture"}
        proposal = ActionProposal("HARVEST", target_id="entity.fixture")
        gateway = SimpleNamespace(send_command=lambda *a, **kw: self.fail("sent a denied action"))
        runner = Runner(gateway, SimpleNamespace(decide=lambda ctx: proposal), policy)
        runner.ingest(payload)
        result = runner.turn()
        self.assertFalse(result.ok)
        self.assertIsNone(result.result)
        obs = prepare_context(to_observation(payload), [], policy)["canonical"]
        r = self.read([decision(0, 9), dict(decision(1, 10, "HARVEST"), obs=obs),
                       decision(2, 20), outcome(1, **tr.outcome_of(result))])
        self.assertEqual(r["proposal_denied"], 1)
        self.assertEqual(r["refused"], 0)
        self.assertEqual(r["refusals"], {})

    def test_outcome_for_missing_decision_across_restart_suppresses_comparison(self):
        rows = [decision(0, 9), decision(1, 11), outcome(1), outcome(2),
                decision(0, 14, session="new"), outcome(0, session="new"), decision(1, 20, session="new")]
        self.assertEqual(self.read(rows)["status"], "NOT_COMPUTABLE")

    def test_shared_inode_cannot_count_twice(self):
        self.put([decision(0, 9), decision(1, 11), decision(2, 20), outcome(1)])
        peer = self.root / "m02" / "mind"
        peer.mkdir(parents=True)
        (peer / tr.LIVE_NAME).hardlink_to(self.mind / tr.LIVE_NAME)
        roles = self.report()["roles"]
        self.assertEqual(roles["quartermaster"]["status"], "NOT_COMPUTABLE")
        self.assertEqual(roles["archivist"]["status"], "NOT_COMPUTABLE")
