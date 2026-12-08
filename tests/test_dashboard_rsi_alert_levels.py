"""The kiosk banner counts every alert that is not "expected".

A canary rollback for fitness regression is the RSI ratchet working as designed: the candidate scored worse over its
canary window and the last good persona and knobs came back. On 2026-12-08 the banner showed nine of them as crit, out
of 8 rollbacks against 68 promotions that day. A rollback forced by a hard limit (an energy-0 streak, a broken tool,
too many world rejections) says a session went wrong, so it stays loud, as a warning.
"""
import unittest

from noema_orin.dashboard.state import classify_alerts


def _levels(*texts: str) -> dict[str, str]:
    return {i["text"]: i["level"] for i in classify_alerts(list(texts), hw={}, units={})}


class RsiRollbackAlertLevels(unittest.TestCase):
    def test_fitness_regression_rollback_is_expected(self):
        text = "m04: rsi_rollback (fitness_regression(0.3009<0.3715))"
        self.assertEqual(_levels(text)[text], "expected")

    def test_hard_limit_rollbacks_warn(self):
        texts = (
            "m02: rsi_rollback (rejection_rate=0.2609)",
            "m01: rsi_rollback (zero_energy_streak=10)",
            "m06: rsi_rollback (unequipped_broken_tool_turns=12)",
        )
        levels = _levels(*texts)
        for t in texts:
            self.assertEqual(levels[t], "warn", t)

    def test_rollback_without_a_reason_warns(self):
        text = "m02: rsi_rollback (regression)"  # metrics.digest's text when the event has no reason
        self.assertEqual(_levels(text)[text], "warn")

    def test_no_rollback_is_crit(self):
        texts = (
            "maint: rsi_rollback (fitness_regression(0.2617<0.3138))",
            "m02: rsi_rollback (rejection_rate=0.2609)",
            "m05: rsi_rollback (regression)",
        )
        self.assertNotIn("crit", _levels(*texts).values())

    def test_other_crit_alerts_unchanged(self):
        levels = _levels(
            "m03: energy 0 for last 12 turns (Noema#907)",
            "world INCIDENT: latest session stopped on WORLD_INCIDENT for 1 member(s) (m01); world mutation blocked",
            "m01: Traceback in last session",
        )
        self.assertEqual(set(levels.values()), {"crit"})

    def test_kiosk_count_for_the_2026_12_08_banner(self):
        observed = [
            "maint: rsi_rollback (fitness_regression(0.2617<0.3138))",
            "m04: rsi_rollback (fitness_regression(0.3009<0.3715))",
            "m06: rsi_rollback (fitness_regression(0.429<0.4304))",
            "maint: rsi_rollback (fitness_regression(0.2516<0.3139))",
            "m02: rsi_rollback (rejection_rate=0.2609)",
            "m02: rsi_rollback (fitness_regression(0.2755<0.3229))",
            "m04: rsi_rollback (fitness_regression(0.301<0.3715))",
            "m04: rsi_rollback (fitness_regression(0.3016<0.3715))",
            "m05: rsi_rollback (fitness_regression(0.3043<0.3763))",
        ]
        items = classify_alerts(observed, hw={}, units={})
        loud = [i for i in items if i["level"] != "expected"]
        self.assertEqual([i["text"] for i in loud], ["m02: rsi_rollback (rejection_rate=0.2609)"])


if __name__ == "__main__":
    unittest.main()
