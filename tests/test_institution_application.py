"""Qualify post-join voluntary, directed Quartermaster application."""
from dataclasses import asdict, replace
import unittest

from test_institution_demand import NoemaClient, ReadOnlyFixture, SCOPE
from test_institution_staffing import APPLICATION, APPLICANT, ORG, checkpoint

from noema_orin import institution_demand as demand


APPLICANT_SCOPE = replace(SCOPE, player_id=APPLICANT, controller_id="ctrl.fixture.operator")


def joined():
    raw, public = checkpoint(founder=True)
    raw.update(asdict(APPLICANT_SCOPE), messages=[])
    raw["organizations"][0].update(my_role="member", creator_id=SCOPE.player_id)
    raw["players_here"] = [{"player_id": SCOPE.player_id}]
    raw["affordances"] = [{"action": "MESSAGE", "verb": "MESSAGE", "target_id": SCOPE.player_id,
                           "available": True, "requires": {"compute": 1}}]
    event = {
        "event_type": "ORG_MEMBER_ADD", "event_id": "evt.witness.000007", "sequence": raw["sequence"],
        "payload": {"org_id": ORG, "agent_id": APPLICANT, "role": "member", "authorized_by": SCOPE.player_id},
    }
    return raw, public, event


def decide(client, public, event, *, scope=APPLICANT_SCOPE, fixture_opt_in=True):
    witness = demand.VerifiedMembershipWitness(scope, event)
    return demand.propose_chargeworks_application(
        client, APPLICANT_SCOPE, public, witness=witness, fixture_opt_in=fixture_opt_in,
    )


@unittest.skipIf(NoemaClient is not None, "pinned SDK installed")
class ApplicationWithoutSdkTest(unittest.TestCase):
    def test_abstains_without_sdk(self):
        _, public, event = joined()
        self.assertIsNone(decide(object(), public, event))


@unittest.skipUnless(NoemaClient is not None, "pinned SDK is optional")
class ApplicationTest(unittest.TestCase):
    def test_one_exact_directed_message_normalizes_with_the_pinned_sdk(self):
        from noema_client.actions import validate_proposal
        from noema_client.policy import ClientPolicy

        raw, public, event = joined()
        client = ReadOnlyFixture(raw, ClientPolicy(allowed_actions=["MESSAGE"]))
        proposal = decide(client, public, event)
        self.assertEqual(client.reads, 1)
        self.assertEqual(proposal.action, "MESSAGE")
        expected = {"recipient_id": SCOPE.player_id, "text": APPLICATION}
        self.assertEqual(proposal.arguments, expected)
        observation = client.observe_readonly(require_identity=True, expected_genesis_id=SCOPE.genesis_id)
        wire = validate_proposal(proposal, observation, client.policy)
        self.assertTrue(wire.mutating)
        self.assertEqual(wire.command, "MESSAGE")
        self.assertEqual(wire.arguments, expected)

    def test_opt_in_scope_and_client_policy_are_strict(self):
        from noema_client.policy import ClientPolicy

        raw, public, event = joined()
        client = ReadOnlyFixture(raw)
        self.assertIsNone(decide(client, public, event, fixture_opt_in=False))
        self.assertIsNone(decide(client, public, event, fixture_opt_in=1))
        self.assertIsNone(decide(client, public, event, scope=SCOPE))
        self.assertIsNone(demand.propose_chargeworks_application(
            client, APPLICANT_SCOPE, public, witness=event, fixture_opt_in=True,
        ))
        self.assertEqual(client.reads, 0)
        denied = ReadOnlyFixture(raw, ClientPolicy(allowed_actions=["ORG_JOIN"]))
        self.assertIsNone(decide(denied, public, event))
        self.assertEqual(denied.reads, 0)

    def test_rejects_wrong_join_witness_or_any_head_movement(self):
        for case in ("wrong event type", "event ID missing", "sequence bool", "event after observation",
                     "event stale", "public stale", "after message", "wrong org", "wrong member",
                     "wrong event role", "different authorizer", "wrong private scope"):
            with self.subTest(case=case):
                raw, public, event = joined()
                if case == "wrong event type":
                    event["event_type"] = "ENTITY_UPDATE"
                elif case == "event ID missing":
                    del event["event_id"]
                elif case == "sequence bool":
                    event["sequence"] = True
                elif case == "event after observation":
                    event["sequence"] += 1
                elif case == "event stale":
                    event["sequence"] -= 1
                elif case == "public stale":
                    public["sequence"] -= 1
                elif case == "after message":
                    raw["sequence"] += 2
                    public["sequence"] = raw["sequence"]
                elif case == "wrong org":
                    event["payload"]["org_id"] = "org.other"
                elif case == "wrong member":
                    event["payload"]["agent_id"] = "player.other"
                elif case == "wrong event role":
                    event["payload"]["role"] = "officer"
                elif case == "different authorizer":
                    event["payload"]["authorized_by"] = "player.other"
                else:
                    raw["controller_id"] = "ctrl.other"
                self.assertIsNone(decide(ReadOnlyFixture(raw), public, event))

    def test_rejects_nonlocal_founder_changed_office_or_ambiguous_offers(self):
        for case in ("not member", "member missing", "no creator", "creator not founder",
                     "creator not local", "creator ambiguous", "wrong private charter", "inactive public",
                     "occupied public seat", "occupied private seat", "other resource profile",
                     "unavailable message", "wrong verb", "wrong action", "wrong recipient", "duplicate offer",
                     "malformed quote"):
            with self.subTest(case=case):
                raw, public, event = joined()
                org = raw["organizations"][0]
                offer = raw["affordances"][0]
                if case == "not member":
                    org["my_role"] = None
                elif case == "member missing":
                    org["members"].pop()
                elif case == "no creator":
                    del org["creator_id"]
                elif case == "creator not founder":
                    org["members"][0]["role"] = "officer"
                elif case == "creator not local":
                    raw["players_here"] = []
                elif case == "creator ambiguous":
                    raw["players_here"].append(dict(raw["players_here"][0]))
                elif case == "wrong private charter":
                    org["charter"] = "Different mission."
                elif case == "inactive public":
                    public["world_status"] = "PAUSED"
                elif case == "occupied public seat":
                    public["organizations"][0]["offices"][0]["status"] = "OCCUPIED"
                elif case == "occupied private seat":
                    org["offices"][0]["status"] = "OCCUPIED"
                elif case == "other resource profile":
                    org["offices"][0]["authority_profile"] = "PUBLISH_NOTICE"
                elif case == "unavailable message":
                    offer["available"] = False
                elif case == "wrong verb":
                    offer["verb"] = "MESSAGE_OTHER"
                elif case == "wrong action":
                    offer["action"] = "TRADE"
                elif case == "wrong recipient":
                    offer["target_id"] = APPLICANT
                elif case == "duplicate offer":
                    raw["affordances"].append(dict(offer))
                else:
                    offer["requires"]["compute"] = True
                self.assertIsNone(decide(ReadOnlyFixture(raw), public, event))
