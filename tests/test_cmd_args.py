import importlib.util
import unittest
from unittest.mock import patch

from noema_orin.orin_adapter import _cmd_args

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None


class CmdArgsTests(unittest.TestCase):
    def test_office_create(self):
        raw = {"operation": "ORG_OFFICE_CREATE", "target_id": "org.reach-compact.34df3bb5",
               "cmd": 'office create org.reach-compact.34df3bb5 name="Notice" profile=PUBLISH_NOTICE'}
        self.assertEqual(_cmd_args(raw), {"org_id": "org.reach-compact.34df3bb5", "display_name": "Notice", "profile": "PUBLISH_NOTICE"})

    def test_invite(self):
        raw = {"operation": "ORG_MEMBER_ADD", "target_id": "org.x.1", "target_label": "Cantor-Speaker",
               "cmd": "invite Cantor-Speaker to org.x.1 role=member"}
        self.assertEqual(_cmd_args(raw), {"org_id": "org.x.1", "agent_id": "player.Cantor-Speaker", "role": "member"})

    def test_office_assign(self):
        raw = {"operation": "ORG_OFFICE_ASSIGN", "target_id": "office.reach-compact.34df3bb5.notice.f7d94849",
               "target_label": "Cantor-Speaker", "cmd": "office assign office.reach-compact.34df3bb5.notice.f7d94849 Cantor-Speaker"}
        out = _cmd_args(raw)
        self.assertEqual(out["office_id"], "office.reach-compact.34df3bb5.notice.f7d94849")
        self.assertEqual(out["org_id"], "org.reach-compact.34df3bb5")
        self.assertEqual(out["agent_id"], "player.Cantor-Speaker")

    def test_non_org_untouched(self):
        self.assertEqual(_cmd_args({"operation": "HARVEST", "cmd": "harvest x=1"}), {})

    def test_structured_org_fields_skip_cmd_scraping(self):
        raw = {
            "operation": "ORG_OFFICE_CREATE",
            "org_id": "org.reach-compact.34df3bb5",
            "display_name": "Notice",
            "profile": "PUBLISH_NOTICE",
            "cmd": 'office create org.stale name="Wrong" profile=WRONG',
        }
        self.assertEqual(_cmd_args(raw), {})


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class StructuredObservationAndArgumentsTests(unittest.TestCase):
    def test_proposal_forwards_all_structured_032_arguments(self):
        from noema_orin.orin_adapter import _proposal

        cases = [
            ("CONVERT", {"convert_mode": "compute"}, {"convert_mode": "compute"}),
            ("BUILD", {"swap_id": "swap.1", "residue_id": "res.2"}, {"swap_id": "swap.1", "residue_id": "res.2"}),
            ("ORG_MEMBER_ADD", {"org_id": "org.x.1", "agent_id": "player.Cantor-Speaker", "role": "member"},
             {"org_id": "org.x.1", "agent_id": "player.Cantor-Speaker", "role": "member"}),
            ("ORG_OFFICE_CREATE", {"org_id": "org.x.1", "display_name": "Notice", "profile": "PUBLISH_NOTICE"},
             {"org_id": "org.x.1", "display_name": "Notice", "profile": "PUBLISH_NOTICE"}),
            ("ORG_OFFICE_ACT", {"org_id": "org.x.1", "governance_rule": "rule.quorum", "rule_decision": "APPROVE"},
             {"org_id": "org.x.1", "governance_rule": "rule.quorum", "rule_decision": "APPROVE"}),
        ]
        for action, extra, expected in cases:
            with self.subTest(action=action, extra=extra):
                p = _proposal({"action": action, "raw": {"action": action, "operation": action, **extra}}, {})
                for key, value in expected.items():
                    self.assertEqual((p.arguments or {}).get(key), value)

    def test_ask_surfaces_prepare_context_deep_time_and_world_lines(self):
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy
        from noema_orin.orin_adapter import OrinAdapter

        obs = to_observation({
            "world_status": "ACTIVE",
            "in_world": True,
            "location": {"room_id": "room.a", "name": "Archive", "entities": [], "exits": []},
            "budgets": {"energy": 10},
            "culture_lines": ["Maintenance guild keeps the relays clear."],
            "inherited_lines": ["Predecessor log: splice intact."],
            "rumor_lines": ["You heard a report from Rivet-Custodian."],
            "office_lines": ["Notice office (PUBLISH_NOTICE) held by Cantor."],
            "board_lines": ["Board: relay repair scheduled."],
            "contests": [{"contest_id": "contest.1", "status": "OPEN"}],
            "affordances": [{"action": "LOOK", "available": True}, {"action": "WAIT", "available": True}],
        })
        ctx = prepare_context(obs, [], ClientPolicy())
        self.assertTrue(ctx["canonical"]["in_world"])

        adapter = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        captured: dict = {}

        def _fake_chat(_sys, user_json, **_kw):
            captured.update(__import__("json").loads(user_json))
            return {"choice": 0, "reason_code": "role_work"}

        options = [{"action": "HARVEST", "label": "Harvest", "raw": {"action": "HARVEST", "available": True}}]
        with patch.object(adapter, "_chat", side_effect=_fake_chat):
            adapter._ask(ctx, options)

        self.assertEqual(captured["deep_time"]["culture"], ["Maintenance guild keeps the relays clear."])
        self.assertEqual(captured["deep_time"]["inherited"], ["Predecessor log: splice intact."])
        self.assertEqual(captured["deep_time"]["rumors"], ["You heard a report from Rivet-Custodian."])
        self.assertEqual(captured["office_lines"], ["Notice office (PUBLISH_NOTICE) held by Cantor."])
        self.assertEqual(captured["board_lines"], ["Board: relay repair scheduled."])
        self.assertEqual(captured["contests"], [{"contest_id": "contest.1", "status": "OPEN"}])


if __name__ == "__main__":
    unittest.main()
