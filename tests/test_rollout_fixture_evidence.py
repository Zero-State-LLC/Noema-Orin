import unittest
from dataclasses import replace

from noema_orin.rollout_evidence import BackendEvidence, FixtureWindow, PressureSample, RequestEvidence, pressure_is_current


class RolloutEvidenceTests(unittest.TestCase):
    def test_pressure_rejects_stale_wrong_boot_or_missing_stalls(self):
        sample = PressureSample('boot-a', 9, 10, 23, 1700, 0, 0, 0)
        def admit(doc):
            return pressure_is_current(doc, boot='boot-a', now=11, max_age=1)
        self.assertTrue(admit(sample))
        for invalid in (replace(sample, boot='boot-b'), replace(sample, end=9.9),
                        replace(sample, stall_pct=None), replace(sample, swap_in_pps=-1),
                        replace(sample, end=12), replace(sample, available_mib=True)):
            self.assertFalse(admit(invalid))

    def test_local_timeout_or_cancel_ack_cannot_free_capacity(self):
        guard = BackendEvidence()
        self.assertTrue(guard.begin('primary', 'request-a'))
        self.assertFalse(guard.begin('fallback', 'request-b'))
        for proof in (RequestEvidence('primary', 'request-a', 'cancel_acknowledged'),
                      RequestEvidence('primary', 'other', 'completed'),
                      RequestEvidence('foreign', 'request-a', 'completed')):
            self.assertFalse(guard.record(proof))
            self.assertFalse(guard.begin('fallback', 'request-b'))
        self.assertTrue(guard.record(RequestEvidence('primary', 'request-a', 'cancelled_execution_ended')))
        self.assertFalse(guard.begin('primary', 'request-a'))
        self.assertTrue(guard.begin('fallback', 'request-b'))
        self.assertFalse(guard.record(RequestEvidence('primary', 'request-a', 'completed')))

    def test_first_limit_and_stop_latch_prevent_new_work(self):
        for limits in ((11, True, 4), (12, False, 4), (11, False, 5)):
            window = FixtureWindow(start=10, duration=2, max_turns=5)
            self.assertTrue(window.permit(now=10, stopped=False))
            now, stopped, prior = limits
            for _ in range(prior):
                self.assertTrue(window.begin_turn(now=10, stopped=False))
            self.assertFalse(window.permit(now=now, stopped=stopped))
            self.assertFalse(window.begin_turn(now=10, stopped=False))

    def test_human_stop_between_inference_and_submission_is_latched(self):
        window = FixtureWindow(start=10, duration=2, max_turns=1)
        effects = []
        self.assertTrue(window.begin_turn(now=10, stopped=False))
        if window.permit_effect(now=10, stopped=False):
            effects.append('fixture inference')
        if window.permit_effect(now=11, stopped=True):
            effects.append('fixture submission')
        self.assertEqual(effects, ['fixture inference'])
        self.assertFalse(window.permit_effect(now=11, stopped=False))
