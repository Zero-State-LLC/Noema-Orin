import copy
import unittest

from noema_orin.institutional import assess_institution

try:
    from noema_client.errors import NoemaProtocolError
    from noema_client.observations import prepare_context, to_observation
    from noema_client.policy import ClientPolicy
except ImportError:
    NoemaProtocolError = ValueError
    prepare_context = to_observation = ClientPolicy = None


HOSTED_CONTEXT = dict(identity_schema="noema.observation-identity/1", profile="hosted",
                      protocol="agent-protocol/v1", world_id="world.fixture", genesis_id="genesis.fixture",
                      player_id="player.fixture", controller_id="controller.fixture", sequence=12, cycle=2,
                      open_contracts_observed=True, location={"room_id": "room.fixture"})
HOSTED_COMPLETE_EXTRAS = dict(
    organizations=[],
    scars=[],
    resources={"energy": 10, "compute": 10, "storage": 10},
    location={"room_id": "room.fixture", "entities": []},
)
OPEN_ROW = dict(contract_id="contract.fixture", room_id="room.fixture", org_id="org.fixture",
                kind="REPAIR_TARGET", reward_resource="storage", reward_amount=1, expires_cycle=20)
RICH_OPEN_ROW = dict(
    **OPEN_ROW,
    target_entity_id="entity.fixture",
    target_material="FERROUS_ORE",
    target_item_archetype="power_cell",
    target_condition=80,
    target_count=2,
)


def result(**fields):
    return assess_institution({**HOSTED_CONTEXT, **fields})["commitments"]


class HostedContractEvidenceTests(unittest.TestCase):
    def test_open_only_membership_and_explicit_empty(self):
        self.assertEqual(result(open_contracts=[OPEN_ROW]), {"status": "OBSERVED", "open": ["contract.fixture"]})
        self.assertEqual(result(open_contracts=[RICH_OPEN_ROW]), {"status": "OBSERVED", "open": ["contract.fixture"]})
        self.assertEqual(result(open_contracts=[]), {"status": "OBSERVED", "open": []})

    def test_explicit_empty_vs_omitted_affects_overall_completeness_without_inferring_terminal_status(self):
        # Explicit empty [] with complete sibling evidence yields QUIET_MONITORING / OBSERVED.
        observed_empty = assess_institution({**HOSTED_CONTEXT, **HOSTED_COMPLETE_EXTRAS, "open_contracts": []})
        self.assertEqual(observed_empty["commitments"], {"status": "OBSERVED", "open": []})
        self.assertEqual(observed_empty["mode"], "QUIET_MONITORING")
        self.assertEqual(observed_empty["evidence_status"], "OBSERVED")
        # Omitted open_contracts must NOT appear observed or quiet-monitoring.
        omitted = assess_institution({**HOSTED_CONTEXT, **HOSTED_COMPLETE_EXTRAS})
        self.assertEqual(omitted["commitments"], {"status": "UNKNOWN", "open": []})
        self.assertEqual(omitted["mode"], "UNKNOWN")
        self.assertEqual(omitted["evidence_status"], "NOT_COMPUTABLE")
        # Disappearance between observations reports empty membership without inferring terminal cause.
        first = assess_institution({**HOSTED_CONTEXT, **HOSTED_COMPLETE_EXTRAS, "sequence": 12,
                                    "open_contracts": [OPEN_ROW]})
        second = assess_institution({**HOSTED_CONTEXT, **HOSTED_COMPLETE_EXTRAS, "sequence": 13,
                                     "open_contracts": []})
        self.assertEqual(first["commitments"], {"status": "OBSERVED", "open": ["contract.fixture"]})
        self.assertEqual(second["commitments"], {"status": "OBSERVED", "open": []})
        self.assertEqual(set(second["commitments"]), {"status", "open"})

    def test_missing_malformed_foreign_and_conflicting_shapes_remain_unknown(self):
        for fields in ({}, {"open_contracts": None}, {"open_contracts": {}}, {"open_contracts": 3},
                       {"open_contracts": "invalid"}, {"open_contracts": ["not-a-dict"]},
                       {"open_contracts": [OPEN_ROW, OPEN_ROW]},
                       {"open_contracts": [{**OPEN_ROW, "room_id": "room.foreign"}]},
                       {"open_contracts": [{**OPEN_ROW, "status": "FULFILLED"}]},
                       {"open_contracts": [{**OPEN_ROW, "status": "OPEN"}]},
                       {"open_contracts": [{**OPEN_ROW, "expires_cycle": True}]},
                       {"open_contracts": [{**OPEN_ROW, "expires_cycle": -1}]},
                       {"open_contracts": [{**OPEN_ROW, "reward_amount": True}]},
                       {"open_contracts": [{**OPEN_ROW, "reward_amount": float("nan")}]},
                       {"open_contracts": [{**OPEN_ROW, "target_entity_id": 123}]},
                       {"open_contracts": [{**OPEN_ROW, "target_count": True}]},
                       {"open_contracts": [{**OPEN_ROW, "unexpected": 1}]},
                       {"open_contracts": [], "location": {}},
                       {"open_contracts": [], "open_contracts_observed": None},
                       {"open_contracts": [], "open_contracts_observed": False},
                       {"open_contracts": [], "profile": "offline-spark"},
                       {"open_contracts": [], "protocol": "agent-protocol/v2"},
                       {"open_contracts": [], "cycle": -1},
                       {"open_contracts": [], "sequence": True},
                       {"open_contracts": [], "world": "world.foreign"},
                       {"open_contracts": [], "self": "different-player"},
                       {"open_contracts": [], "identity_schema": "unknown"}):
            with self.subTest(fields=fields):
                self.assertEqual(result(**fields), {"status": "UNKNOWN", "open": []})
        # Missing required identity fields stay UNKNOWN.
        for missing in ("world_id", "genesis_id", "player_id", "controller_id", "open_contracts_observed"):
            with self.subTest(missing=missing):
                ctx = {**HOSTED_CONTEXT, "open_contracts": [OPEN_ROW]}
                del ctx[missing]
                self.assertEqual(assess_institution(ctx)["commitments"], {"status": "UNKNOWN", "open": []})

    def test_legacy_explicit_open_keeps_its_existing_semantics(self):
        self.assertEqual(assess_institution({"open_contracts": [{"contract_id": "c", "status": "OPEN"}]})["commitments"],
                         {"status": "OBSERVED", "open": ["c"]})
        self.assertEqual(assess_institution({"open_contracts": []})["commitments"],
                         {"status": "OBSERVED", "open": []})
        self.assertEqual(assess_institution({})["commitments"],
                         {"status": "UNKNOWN", "open": []})
        self.assertEqual(assess_institution({"open_contracts": [OPEN_ROW]})["commitments"],
                         {"status": "UNKNOWN", "open": []})


@unittest.skipUnless(to_observation and prepare_context, "needs noema-client")
class PairedSdkHostedContractEvidenceTests(unittest.TestCase):
    """End-to-end projection through real noema_client into Orin assess_institution (#320)."""

    RAW_HOSTED = {
        "identity_schema": "noema.observation-identity/1",
        "world_id": "world.fixture",
        "world_name": "Fixture Frontier",
        "genesis_id": "genesis.fixture",
        "player_id": "player.fixture",
        "controller_id": "controller.fixture",
        "profile": "hosted",
        "protocol": "agent-protocol/v1",
        "cycle": 2,
        "sequence": 12,
        "location": {"room_id": "room.fixture", "name": "Fixture room", "entities": []},
        "budgets": {"energy": 10, "compute": 10, "storage": 10},
        "organizations": [],
        "scars": [],
    }

    def project_and_assess(self, raw):
        snapshot = copy.deepcopy(raw)
        obs = to_observation(snapshot)
        ctx = prepare_context(obs, [], ClientPolicy())["canonical"]
        # Projection must never synthesize wire fields back onto the raw payload.
        self.assertEqual(snapshot, raw)
        return obs, ctx, assess_institution(ctx)

    def test_paired_valid_open_only_row_and_explicit_empty(self):
        obs, ctx, report = self.project_and_assess({**self.RAW_HOSTED, "open_contracts": [RICH_OPEN_ROW]})
        self.assertEqual(obs.open_contracts, [RICH_OPEN_ROW])
        self.assertIs(ctx.get("open_contracts_observed"), True)
        self.assertEqual(report["commitments"], {"status": "OBSERVED", "open": ["contract.fixture"]})
        self.assertEqual(report["evidence_status"], "OBSERVED")

        obs_empty, ctx_empty, report_empty = self.project_and_assess({**self.RAW_HOSTED, "open_contracts": []})
        self.assertEqual(obs_empty.open_contracts, [])
        self.assertIs(ctx_empty.get("open_contracts_observed"), True)
        self.assertEqual(report_empty["commitments"], {"status": "OBSERVED", "open": []})
        self.assertEqual(report_empty["mode"], "QUIET_MONITORING")
        self.assertEqual(report_empty["evidence_status"], "OBSERVED")

    def test_paired_omitted_and_malformed_remain_unknown(self):
        for payload in ({}, {"open_contracts": None}, {"open_contracts": {}},
                        {"open_contracts": "malformed"}, {"open_contracts": 3}):
            with self.subTest(payload=payload):
                obs, ctx, report = self.project_and_assess({**self.RAW_HOSTED, **payload})
                self.assertEqual(obs.open_contracts, [])
                self.assertNotIn("open_contracts", ctx)
                self.assertNotIn("open_contracts_observed", ctx)
                self.assertEqual(report["commitments"], {"status": "UNKNOWN", "open": []})
                self.assertEqual(report["evidence_status"], "NOT_COMPUTABLE")

        for bad_rows in (["not-a-dict"], [OPEN_ROW, OPEN_ROW], [{**OPEN_ROW, "room_id": "room.foreign"}],
                         [{**OPEN_ROW, "status": "FULFILLED"}], [{**OPEN_ROW, "unexpected": 1}]):
            with self.subTest(bad_rows=bad_rows):
                _, _, report = self.project_and_assess({**self.RAW_HOSTED, "open_contracts": bad_rows})
                self.assertEqual(report["commitments"], {"status": "UNKNOWN", "open": []})
                self.assertEqual(report["evidence_status"], "NOT_COMPUTABLE")

    def test_paired_unsupported_context_and_unchanged_legacy_projection(self):
        for override in ({"profile": "offline-spark"}, {"protocol": "agent-protocol/v2"},
                         {"identity_schema": "noema.observation-identity/999"}):
            with self.subTest(override=override):
                with self.assertRaises((ValueError, NoemaProtocolError)):
                    self.project_and_assess({**self.RAW_HOSTED, **override, "open_contracts": [OPEN_ROW]})

        # Legacy unnegotiated payload keeps backward-compatible projection semantics.
        _, legacy_ctx, legacy_empty = self.project_and_assess({})
        self.assertEqual(legacy_ctx["open_contracts"], [])
        self.assertNotIn("open_contracts_observed", legacy_ctx)
        self.assertEqual(legacy_empty["commitments"], {"status": "OBSERVED", "open": []})

        _, _, legacy_explicit = self.project_and_assess(
            {"open_contracts": [{"contract_id": "c.legacy", "status": "OPEN"}]}
        )
        self.assertEqual(legacy_explicit["commitments"], {"status": "OBSERVED", "open": ["c.legacy"]})

        _, _, legacy_open_only = self.project_and_assess({"open_contracts": [OPEN_ROW]})
        self.assertEqual(legacy_open_only["commitments"], {"status": "UNKNOWN", "open": []})
