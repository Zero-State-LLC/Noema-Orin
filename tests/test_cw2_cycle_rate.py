"""CW-2 (#424, spec #422 R5): cycle rate, WAIT coverage, accepted RECHARGE/HARVEST, cost and energy over windows.

Fixture logs follow the transition-log schema (v1): turn rows with ts, session, turn, cycle, source, obs and
action, and outcome rows. The m04 shape is from 2026-12-08: m04 INSPECTs through cycle 24670 with no WAIT while
the other residents WAIT, so the cycle is held by m04.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from noema_orin.cycle_rate import NOT_COMPUTABLE, load_turns, measure, parse_time

ROOT = Path(__file__).resolve().parents[1]
T0 = 1_796_745_600  # 2026-12-08T16:00:00Z


class _Log:
    """Write one member's transition log the way TransitionLog does."""

    def __init__(self, root: Path, member: str, session: str = "s1"):
        self.mind = root / member / "mind"
        self.mind.mkdir(parents=True, exist_ok=True)
        self.session, self.turn, self.rows = session, 0, []

    def turn_row(self, ts, cycle, action, *, source="planner", consequence=None, energy=5, replaced=None, ok=None):
        row = {"v": 1, "label": "TELEMETRY", "ts": ts, "session": self.session, "turn": self.turn, "seq": ts,
               "cycle": cycle, "source": source,
               "obs": {"cycle": cycle, "resources": {"energy": energy},
                       **({"last_consequence": consequence} if consequence is not None else {})},
               "action": {"action": action, "target_id": None, "arguments": {}}}
        if replaced:
            row["replaced"] = replaced
        self.rows.append(row)
        if ok is not None:
            self.rows.append({"v": 1, "kind": "outcome", "label": "TELEMETRY", "session": self.session,
                              "turn": self.turn, "ok": ok})
        self.turn += 1
        return self

    def write(self):
        with (self.mind / "transitions.jsonl").open("w") as fh:
            for row in self.rows:
                fh.write(json.dumps(row) + "\n")


def _fleet(root: Path):
    """Cycle 100 held 3600 s by m04; cycle 101 covered by both, then held 1800 s after they WAITed; 102 open."""
    m01 = _Log(root, "m01")
    m01.turn_row(T0, 100, "MOVE").turn_row(T0 + 60, 100, "WAIT")
    m01.turn_row(T0 + 120, 100, "MOVE", consequence="You wait. Attention +2 · Compute +4.")
    m01.turn_row(T0 + 3600, 101, "WAIT", consequence="You move east.")
    m01.turn_row(T0 + 3660, 101, "RECHARGE", consequence="You wait.", ok=True)
    m01.turn_row(T0 + 3720, 101, "HARVEST", ok=False).turn_row(T0 + 3780, 101, "HARVEST")
    m01.turn_row(T0 + 5700, 102, "LOOK", energy=7)
    m01.write()
    m04 = _Log(root, "m04")
    for i in range(10):
        m04.turn_row(T0 + 30 + 300 * i, 100, "INSPECT", consequence="You study the memorial.")
    m04.turn_row(T0 + 3610, 101, "WAIT", source="cycle_wait", replaced="REPAIR", consequence="You study it.")
    m04.turn_row(T0 + 3670, 101, "WAIT", source="cycle_wait", replaced="INSPECT", consequence="Nothing happens.")
    m04.turn_row(T0 + 3730, 101, "INSPECT", consequence="You wait.", energy=3)
    m04.write()


class ParseTime(unittest.TestCase):
    def test_iso_and_epoch(self):
        self.assertEqual(parse_time("2026-12-08T16:00:00Z"), T0)
        self.assertEqual(parse_time("2026-12-08T16:00Z"), T0)
        self.assertEqual(parse_time("2026-12-08T17:00:00+01:00"), T0)
        self.assertEqual(parse_time(str(T0)), T0)
        with self.assertRaises(ValueError):
            parse_time("yesterday")


class Measures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        _fleet(self.root)
        self.turns = load_turns(self.root, ("m01", "m04", "m05"))
        self.r = measure(self.turns, T0, T0 + 7200)

    def tearDown(self):
        self.tmp.cleanup()

    def test_labels_and_window(self):
        self.assertEqual(self.r["label"], "TELEMETRY")
        self.assertEqual(self.r["window"]["seconds"], 7200)
        self.assertEqual(self.r["turns"], 21)
        self.assertEqual(self.r["members_seen"], ["m01", "m04"], "m05 has no log; it is not invented")

    def test_m1_cycles_and_the_longest_hold(self):
        m1 = self.r["m1_cycle_rate"]
        self.assertEqual((m1["first_cycle"], m1["last_cycle"], m1["committed"]), (100, 102, 2))
        self.assertEqual(m1["committed_per_24h"], 24.0)
        self.assertEqual(m1["longest_hold_s"], {"cycle": 100, "seconds": 3600, "open": False})

    def test_m2_names_the_holdout_and_flags_an_outside_hold(self):
        m2 = self.r["m2_wait_coverage"]
        self.assertEqual(m2["closed_cycles"], 2)
        self.assertEqual(m2["covered"], 1)
        self.assertEqual(m2["share"], 0.5)
        self.assertEqual(m2["holdouts"], {"100": ["m04"]})
        self.assertEqual(m2["open_cycle"], {"cycle": 102, "acting": ["m01"], "waited": []})
        outside = m2["held_after_fleet_waited"]
        self.assertEqual(outside["status"], NOT_COMPUTABLE)
        self.assertEqual(outside["cycles"], [{"cycle": 101, "lag_s": 2030}])
        self.assertEqual(m2["last_waiter"], {"m04": 1}, "in covered cycle 101 m04 WAITed last")
        self.assertEqual(m2["slowest_last_wait"], {"cycle": 101, "member": "m04", "seconds": 70})

    def test_a_wait_before_the_window_still_covers_its_cycle(self):
        m2 = measure(self.turns, T0 + 3650, T0 + 7200)["m2_wait_coverage"]
        self.assertEqual((m2["closed_cycles"], m2["covered"], m2["holdouts"]), (1, 1, {}),
                         "m01 WAITed in cycle 101 at T0+3600, before the window; wait state persists")

    def test_holds_count_from_the_cycle_start_even_before_the_window(self):
        m1 = measure(self.turns, T0 + 1800, T0 + 3000)["m1_cycle_rate"]
        self.assertEqual(m1["longest_hold_s"], {"cycle": 100, "seconds": 3000, "open": True})

    def test_wait_confirmation_rules(self):
        waits = {(t["member"], t["turn"]): t["confirmed"] for t in self.turns if t["action"] == "WAIT"}
        self.assertTrue(waits[("m01", 1)], "next observation says 'You wait.'")
        self.assertTrue(waits[("m01", 3)], "next observation says 'You wait.'")
        self.assertFalse(waits[("m04", 10)], "next observation shows something else")
        self.assertTrue(waits[("m04", 11)])

    def test_m3_counts_accepted_work(self):
        m3 = self.r["m3_accepted"]
        self.assertEqual(m3["RECHARGE"], {"accepted": 1, "rejected": 0, "unknown": 0, "accepted_per_24h": 12.0})
        self.assertEqual(m3["HARVEST"], {"accepted": 0, "rejected": 1, "unknown": 1, "accepted_per_24h": 0.0})

    def test_m4_cost_counts_only_role_work_as_displaced(self):
        m4 = self.r["m4_cost"]
        self.assertEqual(m4["forced_waits"], 2)
        self.assertEqual(m4["forced_share"], round(2 / 21, 4))
        self.assertEqual(m4["displaced_role_work"], 1, "REPAIR is role work; INSPECT is not")
        self.assertEqual(m4["displaced_role_share"], round(1 / 21, 4))

    def test_m5_median_energy_at_session_end(self):
        self.assertEqual(self.r["m5_session_end_energy"], {"m01": 7, "m04": 3})

    def test_window_and_exclusion_filter_turns(self):
        early = measure(self.turns, T0, T0 + 3000)
        self.assertEqual(early["m1_cycle_rate"]["committed"], 0)
        self.assertEqual(early["m1_cycle_rate"]["longest_hold_s"], {"cycle": 100, "seconds": 3000, "open": True})
        excluded = measure(self.turns, T0, T0 + 7200, exclude=[(T0 + 3500, T0 + 4000)])
        self.assertEqual(excluded["window"]["excluded_seconds"], 500)
        self.assertEqual(excluded["turns"], 14)

    def test_an_empty_window_is_not_computable(self):
        r = measure(self.turns, T0 - 9000, T0 - 8000)
        self.assertEqual(r["turns"], 0)
        for key in ("m1_cycle_rate", "m2_wait_coverage", "m3_accepted", "m4_cost", "m5_session_end_energy"):
            self.assertEqual(r[key], {"status": NOT_COMPUTABLE, "reason": "no_turns_in_window"}, key)

    def test_forced_waits_without_replaced_verbs_are_not_guessed(self):
        for t in self.turns:
            t.pop("replaced", None)
        m4 = measure(self.turns, T0, T0 + 7200)["m4_cost"]
        self.assertEqual(m4["displaced_role_work"], NOT_COMPUTABLE)

    def test_output_carries_no_observation_text(self):
        text = json.dumps(self.r)
        for leaked in ("You wait", "memorial", "Attention"):
            self.assertNotIn(leaked, text)


def _straddle(root: Path, with_m06: bool):
    """Cycle 200: m04's WAIT at T0+100 is the last first-WAIT, so 200 commits then. m02 WAITs again at
    T0+130, filed under 200 but after that commit, so in the world it covers 201. In 201 m02 only HARVESTs.
    m06 (optional) WAITs under 200 only before the commit, then only HARVESTs in 201."""
    m01 = _Log(root, "m01")
    m01.turn_row(T0, 200, "WAIT").turn_row(T0 + 150, 201, "MOVE").turn_row(T0 + 160, 201, "WAIT")
    m01.turn_row(T0 + 400, 202, "LOOK").write()
    m04 = _Log(root, "m04")
    m04.turn_row(T0 + 100, 200, "WAIT").turn_row(T0 + 170, 201, "WAIT").turn_row(T0 + 410, 202, "LOOK").write()
    m02 = _Log(root, "m02")
    m02.turn_row(T0 + 50, 200, "WAIT").turn_row(T0 + 130, 200, "WAIT", consequence="You wait.")
    m02.turn_row(T0 + 180, 201, "HARVEST").turn_row(T0 + 420, 202, "LOOK").write()
    if with_m06:
        m06 = _Log(root, "m06")
        m06.turn_row(T0 + 20, 200, "WAIT").turn_row(T0 + 190, 201, "HARVEST").turn_row(T0 + 430, 202, "LOOK").write()


class LateWaits(unittest.TestCase):
    """A WAIT filed under cycle c but sent after c's last first-WAIT most likely reached the world after
    c committed, so it covers c+1 (D-132: one applied WAIT covers the cycle it is applied in). INFERRED."""

    def _m2(self, with_m06):
        with tempfile.TemporaryDirectory() as tmp:
            _straddle(Path(tmp), with_m06)
            turns = load_turns(Path(tmp), ("m01", "m02", "m04", "m06"))
            return measure(turns, T0, T0 + 600)["m2_wait_coverage"]

    def test_a_holdout_with_a_late_wait_is_explained_and_share_is_unchanged(self):
        m2 = self._m2(with_m06=False)
        self.assertEqual((m2["closed_cycles"], m2["covered"], m2["share"]), (2, 1, 0.5))
        self.assertEqual(m2["holdouts"], {"201": ["m02"]})
        late = m2["late_waits"]
        self.assertEqual(late["label"], "INFERRED")
        self.assertEqual(late["holdouts_explained"], {"201": ["m02"]})
        self.assertEqual(late["share_counting_late_waits"], 1.0)

    def test_a_wait_before_the_commit_explains_nothing(self):
        m2 = self._m2(with_m06=True)
        self.assertEqual(m2["holdouts"], {"201": ["m02", "m06"]})
        self.assertEqual(m2["late_waits"]["holdouts_explained"], {"201": ["m02"]},
                         "m06 WAITed under 200 only before its commit, so 201 still lacks m06")
        self.assertEqual(m2["late_waits"]["share_counting_late_waits"], 0.5)

    def test_the_fleet_fixture_has_no_late_waits(self):
        with tempfile.TemporaryDirectory() as tmp:
            _fleet(Path(tmp))
            m2 = measure(load_turns(Path(tmp), ("m01", "m04")), T0, T0 + 7200)["m2_wait_coverage"]
        self.assertEqual(m2["late_waits"]["holdouts_explained"], {})
        self.assertEqual(m2["late_waits"]["share_counting_late_waits"], m2["share"])


class Cli(unittest.TestCase):
    def test_two_windows_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            _fleet(Path(tmp))
            out = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "cycle_rate.py"), "--minds-root", tmp,
                 "--members", "m01,m04", "--window", str(T0), str(T0 + 3600),
                 "--window", "2026-12-08T17:00Z", "2026-12-08T18:00Z"],
                capture_output=True, text=True, check=True)
        report = json.loads(out.stdout)
        self.assertEqual(report["label"], "TELEMETRY")
        self.assertEqual(report["members_without_logs"], [])
        self.assertEqual([w["m1_cycle_rate"]["first_cycle"] for w in report["windows"]], [100, 101])

    def test_members_without_logs_are_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            _fleet(Path(tmp))
            out = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "cycle_rate.py"), "--minds-root", tmp,
                 "--members", "m01,m04,maint", "--window", str(T0), str(T0 + 3600)],
                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["members_without_logs"], ["maint"])


if __name__ == "__main__":
    unittest.main()
