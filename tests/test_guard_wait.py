"""Synthetic coverage for the opt-in at the official SDK boundary."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from noema_orin.players import build_policy


def make_policy(factory, settings, role="custodian", independent=False):
    sdk = SimpleNamespace(ClientPolicy=factory)
    with patch.dict(sys.modules, {"noema_client.policy": sdk}), patch.dict(os.environ, settings, clear=True):
        return build_policy(role, independent_mode=independent)


class GuardWaitTests(unittest.TestCase):
    def test_legacy_default_and_pacing_flag_do_not_set_guard(self):
        for settings in ({}, {"NOEMA_GUARD_WAIT": "0"}, {"NOEMA_CYCLE_WAIT": "1"}):
            self.assertNotIn("guard_wait", make_policy(dict, settings))

    def test_every_role_path_requests_guard_without_changing_permissions(self):
        for role, independent in (("custodian", False), ("quartermaster", True), ("maintenance", True)):
            with self.subTest(role=role):
                default = make_policy(dict, {}, role, independent)
                guarded = make_policy(SimpleNamespace, {"NOEMA_GUARD_WAIT": "1"}, role, independent)
                self.assertIs(guarded.guard_wait, True)
                self.assertEqual(vars(guarded), {**default, "guard_wait": True})

    def test_incompatible_sdk_stops_instead_of_sending_legacy_wait(self):
        def legacy(**kwargs):
            if "guard_wait" in kwargs:
                raise TypeError("unexpected keyword argument 'guard_wait'")
            return SimpleNamespace()

        for factory in (legacy, lambda **kwargs: SimpleNamespace(), lambda **kwargs: SimpleNamespace(guard_wait=1)):
            with self.assertRaisesRegex(RuntimeError, "guard_wait"):
                make_policy(factory, {"NOEMA_GUARD_WAIT": "1"})

    def test_invalid_setting_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "NOEMA_GUARD_WAIT"):
            make_policy(dict, {"NOEMA_GUARD_WAIT": "yes"})
