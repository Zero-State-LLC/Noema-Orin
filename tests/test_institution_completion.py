"""Use only a verified construction outcome and a fresh scoped target offer."""
from dataclasses import replace
import unittest

from test_institution_demand import NoemaClient, ReadOnlyFixture, SCOPE
from test_institution_service import ORG, checkpoint
from noema_orin.institution_demand import VerifiedConstructionWitness, propose_chargeworks_completion

SCAFFOLD = "entity.generator.scaffold"


def construction():
    raw, frame = checkpoint()
    raw["location"]["entities"] = [{"entity_id": SCAFFOLD, "entity_type": "INFRASTRUCTURE"}]
    raw["affordances"] = [{"action": "BUILD", "verb": "BUILD", "operation": "BUILD_CONTRIBUTE",
                           "target_id": SCAFFOLD, "available": True}]
    event = {"event_type": "ENTITY_CREATE", "event_id": "evt.tw.receipt-0123456789.000006", "sequence": 6,
             "payload": {"entity_id": SCAFFOLD, "entity_type": "INFRASTRUCTURE", "owner_id": ORG,
                         "room_id": "room.anchor", "location": "room.anchor",
                         "properties": {"infra_type": "generator", "creator_id": SCOPE.player_id,
                                        "in_progress": True}}}
    return raw, frame, event


@unittest.skipUnless(NoemaClient is not None, "pinned SDK is optional")
class InstitutionCompletionTest(unittest.TestCase):
    def decide(self, raw, frame, witness):
        return propose_chargeworks_completion(ReadOnlyFixture(raw), SCOPE, frame, witness=witness, fixture_opt_in=True)

    def test_exact_verified_live_target_normalizes_with_sdk(self):
        from noema_client.actions import validate_proposal

        raw, frame, event = construction()
        client = ReadOnlyFixture(raw)
        proposal = propose_chargeworks_completion(client, SCOPE, frame,
                                                  witness=VerifiedConstructionWitness(SCOPE, event), fixture_opt_in=True)
        self.assertEqual(client.reads, 1)
        self.assertEqual(proposal.action, "BUILD_CONTRIBUTE")
        self.assertEqual(proposal.arguments, {"entity_id": SCAFFOLD})
        obs = client.observe_readonly(require_identity=True, expected_genesis_id=SCOPE.genesis_id)
        normalized = validate_proposal(proposal, obs, client.policy)
        self.assertEqual(normalized.command, "BUILD")
        self.assertEqual(normalized.arguments, {"operation": "BUILD_CONTRIBUTE", "entity_id": SCAFFOLD})
        self.assertTrue(normalized.mutating)

    def test_explicit_opt_in_and_verified_scope_required(self):
        raw, frame, event = construction()
        client = ReadOnlyFixture(raw)
        self.assertIsNone(propose_chargeworks_completion(client, SCOPE, frame,
                                                        witness=VerifiedConstructionWitness(SCOPE, event)))
        for witness in (None, event, VerifiedConstructionWitness(None, event),
                        *(VerifiedConstructionWitness(replace(SCOPE, **{key: "other"}), event)
                          for key in ("genesis_id", "world_id", "controller_id", "player_id"))):
            self.assertIsNone(propose_chargeworks_completion(client, SCOPE, frame, witness=witness, fixture_opt_in=True))
        self.assertEqual(client.reads, 0)

    def test_wrong_or_malformed_event_abstains(self):
        for field, bad_value in (("sequence", 0), ("sequence", True), ("sequence", 8), ("sequence", 2**53),
                                 ("event_type", "ENTITY_UPDATE"), ("event_id", ""), ("owner_id", "org.other"),
                                 ("entity_id", "entity.other"), ("entity_type", "NODE"), ("room_id", "room.other"),
                                 ("infra_type", "relay"), ("creator_id", "player.other"), ("in_progress", 1)):
            with self.subTest(field=field, value=bad_value):
                raw, frame, event = construction()
                if field in event:
                    event[field] = bad_value
                elif field in event["payload"]:
                    event["payload"][field] = bad_value
                else:
                    event["payload"]["properties"][field] = bad_value
                self.assertIsNone(self.decide(raw, frame, VerifiedConstructionWitness(SCOPE, event)))

    def test_fresh_scoped_quartermaster_offer_and_colocation_required(self):
        for case in ("stale", "newer public", "wrong genesis", "wrong holder", "offsite",
                     "removed", "replaced", "unavailable", "ambiguous"):
            with self.subTest(case=case):
                raw, frame, event = construction()
                offer = raw["affordances"][0]
                if case == "stale":
                    frame["sequence"] -= 1
                elif case == "newer public":
                    frame["sequence"] += 1
                elif case == "wrong genesis":
                    raw["genesis_id"] = "genesis.other"
                elif case == "wrong holder":
                    raw["organizations"][0]["offices"][0]["holder_player_id"] = "player.other"
                elif case == "offsite":
                    raw["location"]["room_id"] = "room.other"
                elif case == "removed":
                    raw["location"]["entities"] = []
                elif case == "replaced":
                    offer["target_id"] = raw["location"]["entities"][0]["entity_id"] = "entity.other"
                elif case == "unavailable":
                    offer["available"] = False
                else:
                    raw["affordances"].append(dict(offer))
                self.assertIsNone(self.decide(raw, frame, VerifiedConstructionWitness(SCOPE, event)))
