"""Qualify same-head Chargeworks self-join and applicant-bound assignment."""
from copy import deepcopy
import unittest

from test_institution_demand import NoemaClient, ReadOnlyFixture, SCOPE, evidence

from noema_orin import institution_demand


ORG, OFFICE, APPLICANT = "org.chargeworks.fixture", "office.chargeworks.quartermaster", "player.operator"
APPLICATION = "I can serve as Quartermaster."


def checkpoint(*, founder=False):
    raw, public = evidence()
    raw["organizations"] = [{
        "org_id": ORG, "name": "Chargeworks", "charter": "Provide public energy at the landing.",
        "status": "ACTIVE", "my_role": "founder" if founder else None,
        "members": [{"agent_id": SCOPE.player_id, "role": "founder"},
                    {"agent_id": APPLICANT, "role": "member"}] if founder else [],
        "offices": [{"office_id": OFFICE, "display_name": "Quartermaster", "status": "VACANT",
                     "authority_profile": "OPERATE_RESOURCE_ACCOUNT"}],
    }]
    public["organizations"] = [{
        "org_id": ORG, "name": "Chargeworks", "charter": "Provide public energy at the landing.",
        "offices": [{"title": "Quartermaster", "status": "VACANT"}],
    }]
    raw["players_here"] = [{"player_id": APPLICANT}]
    action = "ORG_OFFICE_ASSIGN" if founder else "ORG_JOIN"
    operands = {"office_id": OFFICE, "agent_id": APPLICANT} if founder else {"org_id": ORG}
    raw["affordances"] = [{
        "action": action, "verb": "COMMIT", "operation": action,
        "target_id": OFFICE if founder else ORG, "available": True, "requires": {"compute": 1},
        **operands,
    }]
    raw["messages"] = [{
        "sender_id": APPLICANT, "message_id": "message.application", "delivered_cycle": raw["cycle"],
        "text": APPLICATION,
    }] if founder else []
    return raw, public


def decide(client, public, *, opt_in=True):
    return institution_demand.propose_chargeworks_staffing(client, SCOPE, public, fixture_opt_in=opt_in)


@unittest.skipIf(NoemaClient is not None, "pinned SDK installed")
class StaffingWithoutSdkTest(unittest.TestCase):
    def test_abstains_before_sdk_read(self):
        _, public = checkpoint()
        self.assertIsNone(decide(object(), public))


@unittest.skipUnless(NoemaClient is not None, "pinned SDK is optional")
class StaffingTest(unittest.TestCase):
    def test_one_grounded_offer_per_call_normalizes_to_exact_sdk_commit(self):
        from noema_client.actions import validate_proposal
        from noema_client.policy import ClientPolicy

        for founder, action, args in (
            (False, "ORG_JOIN", {"org_id": ORG}),
            (True, "ORG_OFFICE_ASSIGN", {"office_id": OFFICE, "agent_id": APPLICANT}),
        ):
            with self.subTest(action=action):
                raw, public = checkpoint(founder=founder)
                client = ReadOnlyFixture(raw, ClientPolicy(allowed_actions=[action]))
                proposal = decide(client, public)
                self.assertEqual(client.reads, 1)
                self.assertEqual(proposal.action, action)
                self.assertEqual(proposal.arguments, args)
                obs = client.observe_readonly(require_identity=True, expected_genesis_id=SCOPE.genesis_id)
                wire = validate_proposal(proposal, obs, client.policy)
                self.assertEqual(wire.command, "COMMIT")
                self.assertTrue(wire.mutating)
                self.assertEqual(wire.arguments, {"operation": action, **args})

    def test_default_and_policy_are_fail_closed(self):
        from noema_client.policy import ClientPolicy

        raw, public = checkpoint()
        client = ReadOnlyFixture(raw)
        self.assertIsNone(decide(client, public, opt_in=False))
        self.assertIsNone(decide(client, public, opt_in=1))
        self.assertEqual(client.reads, 0)
        self.assertIsNone(decide(ReadOnlyFixture(raw, ClientPolicy(allowed_actions=["HARVEST"])), public))

    def test_join_abstains_for_incomplete_ambiguous_or_stale_evidence(self):
        for case in ("wrong charter", "wrong public charter", "wrong org", "wrong target", "gone offer",
                     "duplicate offer", "ambiguous public org", "ambiguous private org", "unavailable",
                     "bad quote", "staffed public", "staffed private", "wrong authority", "duplicate office",
                     "stale", "wrong actor", "already member", "missing role", "offsite"):
            with self.subTest(case=case):
                raw, public = checkpoint()
                org = raw["organizations"][0]
                offered = raw["affordances"][0]
                if case == "wrong charter":
                    org["charter"] = "Different mission."
                elif case == "wrong public charter":
                    public["organizations"][0]["charter"] = "Different mission."
                elif case == "wrong org":
                    offered["org_id"] = "org.other"
                elif case == "wrong target":
                    offered["target_id"] = "org.other"
                elif case == "gone offer":
                    raw["affordances"] = []
                elif case == "duplicate offer":
                    raw["affordances"].append(deepcopy(offered))
                elif case == "ambiguous public org":
                    public["organizations"].append(deepcopy(public["organizations"][0]))
                elif case == "ambiguous private org":
                    raw["organizations"].append(deepcopy(org))
                elif case == "unavailable":
                    offered["available"] = False
                elif case == "bad quote":
                    offered["requires"]["compute"] = True
                elif case == "staffed public":
                    public["organizations"][0]["offices"][0]["status"] = "OCCUPIED"
                elif case == "staffed private":
                    org["offices"][0]["status"] = "OCCUPIED"
                elif case == "wrong authority":
                    org["offices"][0]["authority_profile"] = "PUBLISH_NOTICE"
                elif case == "duplicate office":
                    org["offices"].append(deepcopy(org["offices"][0]))
                elif case == "stale":
                    public["sequence"] -= 1
                elif case == "wrong actor":
                    raw["controller_id"] = "ctrl.other"
                elif case == "already member":
                    org["my_role"] = "member"
                elif case == "missing role":
                    del org["my_role"]
                else:
                    raw["location"]["room_id"] = "room.other"
                self.assertIsNone(decide(ReadOnlyFixture(raw), public))

    def test_assignment_requires_unique_local_member_and_current_private_application(self):
        for case in ("no application", "stale application", "future application", "different text",
                     "different sender", "duplicate delivery conflict", "competing application",
                     "second eligible member", "not member", "not local", "founder absent", "not founder",
                     "wrong seat", "attempted replace", "already staffed", "offer gone", "unavailable"):
            with self.subTest(case=case):
                raw, public = checkpoint(founder=True)
                org = raw["organizations"][0]
                offer = raw["affordances"][0]
                application = raw["messages"][0]
                if case == "no application":
                    raw["messages"] = []
                elif case == "stale application":
                    application["delivered_cycle"] -= 1
                elif case == "future application":
                    application["delivered_cycle"] += 1
                elif case == "different text":
                    application["text"] = "Can you serve as Quartermaster?"
                elif case == "different sender":
                    application["sender_id"] = "player.other"
                elif case == "duplicate delivery conflict":
                    raw["messages"].append({**application, "sender_id": "player.other"})
                elif case == "competing application":
                    raw["messages"].append({**application, "sender_id": "player.other", "message_id": "message.other"})
                elif case == "second eligible member":
                    org["members"].append({"agent_id": "player.other", "role": "member"})
                    raw["players_here"].append({"player_id": "player.other"})
                    raw["affordances"].append({**offer, "agent_id": "player.other"})
                elif case == "not member":
                    org["members"].pop()
                elif case == "not local":
                    raw["players_here"] = []
                elif case == "founder absent":
                    org["members"].pop(0)
                elif case == "not founder":
                    org["my_role"] = "officer"
                elif case == "wrong seat":
                    offer["target_id"] = "office.other"
                elif case == "attempted replace":
                    offer["replace"] = True
                elif case == "already staffed":
                    org["offices"][0]["status"] = "OCCUPIED"
                elif case == "offer gone":
                    raw["affordances"] = []
                else:
                    offer["available"] = False
                self.assertIsNone(decide(ReadOnlyFixture(raw), public))
