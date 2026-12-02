"""Unattended play must not revive the deferred publication path."""

import unittest

from noema_orin.orin_adapter import _options
from noema_orin.shop_planner import plan_founder_governance_and_commemorate


class GovernanceDiscoveryHoldTests(unittest.TestCase):
    def test_notice_and_unversioned_publication_never_trigger_founder_publication(self):
        notice = {"action": "ORG_OFFICE_ACT", "cmd": 'notice org.other "posted"', "target_id": "org.other"}
        legacy_offer = {
            "action": "ORG_OFFICE_ACT", "org_id": "org.home", "target_id": "office.home",
            "governance_rule": {"decision": {"offices": ["office.home"], "quorum": 1}},
        }
        for published in (None, {"published": True, "admission_mode": "INVITE_ONLY"}):
            canonical = {
                "resources": {"compute": 10},
                "organizations": [{"org_id": "org.home", "governance_rule": published,
                                   "offices": [{"office_id": "office.home", "status": "OCCUPIED"}]}],
            }
            for row in (notice, legacy_offer):
                with self.subTest(row=row, published=published):
                    options = _options({**canonical, "affordances": [row]}, frozenset({"ORG_OFFICE_ACT"}))
                    self.assertIsNone(plan_founder_governance_and_commemorate(canonical, "org.home", None, options))
                    self.assertEqual([o["raw"] for o in options], [notice] if row is notice else [])
