import unittest

from noema_orin.institutional import assess_institution


HOSTED_CONTEXT = dict(identity_schema="noema.observation-identity/1", profile="hosted",
                      protocol="agent-protocol/v1", world_id="world.fixture", genesis_id="genesis.fixture",
                      player_id="player.fixture", controller_id="controller.fixture", sequence=12, cycle=2,
                      open_contracts_observed=True, location={"room_id": "room.fixture"})
OPEN_ROW = dict(contract_id="contract.fixture", room_id="room.fixture", org_id="org.fixture",
                kind="REPAIR_TARGET", reward_resource="storage", reward_amount=1, expires_cycle=20)


def result(**fields):
    return assess_institution({**HOSTED_CONTEXT, **fields})["commitments"]


class HostedContractEvidenceTests(unittest.TestCase):
    def test_open_only_membership_and_explicit_empty(self):
        self.assertEqual(result(open_contracts=[OPEN_ROW]), {"status": "OBSERVED", "open": ["contract.fixture"]})
        self.assertEqual(result(open_contracts=[]), {"status": "OBSERVED", "open": []})

    def test_missing_malformed_foreign_and_conflicting_shapes_remain_unknown(self):
        for fields in ({}, {"open_contracts": "invalid"}, {"open_contracts": [OPEN_ROW, OPEN_ROW]},
                       {"open_contracts": [{**OPEN_ROW, "room_id": "room.foreign"}]},
                       {"open_contracts": [{**OPEN_ROW, "status": "FULFILLED"}]},
                       {"open_contracts": [{**OPEN_ROW, "expires_cycle": True}]},
                       {"open_contracts": [{**OPEN_ROW, "unexpected": 1}]},
                       {"open_contracts": [], "location": {}},
                       {"open_contracts": [], "open_contracts_observed": None},
                       {"open_contracts": [], "self": "different-player"},
                       {"open_contracts": [], "identity_schema": "unknown"}):
            with self.subTest(fields=fields):
                self.assertEqual(result(**fields), {"status": "UNKNOWN", "open": []})

    def test_legacy_explicit_open_keeps_its_existing_semantics(self):
        self.assertEqual(assess_institution({"open_contracts": [{"contract_id": "c", "status": "OPEN"}]})["commitments"],
                         {"status": "OBSERVED", "open": ["c"]})
        self.assertEqual(assess_institution({"open_contracts": [OPEN_ROW]})["commitments"],
                         {"status": "UNKNOWN", "open": []})
