"""#355 role routing (m04 Archivist + m05 Speaker) and Noema-Specs#492 useful-outcome boundaries."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.dashboard.agency import agency_summary
from noema_orin.memory import Memory, WorldMap
from noema_orin.orin_adapter import (
    OrinAdapter,
    _changed_published_subjects,
    _one_record_per_subject,
)
from noema_orin.outcome_memory import OutcomeJournal, compute_useful_outcomes
from noema_orin.roles import role_for

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
ORG = "org.compact.1"


def _obs(seq: int = 10, **extra) -> dict:
    base = {
        "sequence": seq,
        "cycle": 10,
        "self": "player.vellum",
        "world_id": "world.reach",
        "genesis_id": "genesis.1",
        "location": {"room_id": "room.civic-exchange", "entities": [], "exits": []},
        "resources": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
    }
    base.update(extra)
    return base


def _prop(action: str, target_id: str | None = None, **arguments):
    return NS(action=action, target_id=target_id, arguments=arguments)


def _turn(proposal, *, after: dict | None, ok: bool = True, settled: bool = True):
    return NS(
        proposal=proposal,
        ok=ok,
        failure=None,
        reason=None,
        result=NS(observation=after, settled=settled, raw={}, error=None if ok else {"code": "DENIED"}),
    )


def _make_adapter(role: str, tmp: str, *, with_map: bool = True) -> OrinAdapter:
    spec = role_for(role)
    ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
    ad.allowed = frozenset(spec["allow"])
    ad.verbs = set(spec["verbs"])
    ad.default_args = dict(spec.get("args") or {})
    ad.health.role = f"unit-{role}"
    ad.memory = Memory(Path(tmp) / "mind")
    ad.world_map = WorldMap(Path(tmp)) if with_map else None
    return ad


class UsefulOutcomeSpec492BoundaryTests(unittest.TestCase):
    """Noema-Specs#492: Rule 1 for published accounts; institution notices remain NOT_COMPUTABLE."""

    def test_reconstruct_supersede_counts_only_on_evidence_gain_not_identical_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            mem = Memory(mind)
            j = OutcomeJournal(mind)
            try:
                # 1. Identical evidence supersede (same confidence, even with new record_id) -> NOT useful.
                p_same = _prop("RECONSTRUCT_SUPERSEDE", "scar.7", subject_ref="scar.7")
                b_same = _obs(
                    20,
                    scars=[{"scar_id": "scar.7", "reconstruction_confidence": 0.5, "status": "PUBLISHED"}],
                    records=[{"record_id": "rec.1", "subject_ref": "scar.7", "reconstruction_confidence": 0.5}],
                )
                a_same = _obs(
                    21,
                    scars=[{"scar_id": "scar.7", "reconstruction_confidence": 0.5, "status": "PUBLISHED"}],
                    records=[
                        {"record_id": "rec.1", "subject_ref": "scar.7", "reconstruction_confidence": 0.5},
                        {"record_id": "rec.2", "subject_ref": "scar.7", "reconstruction_confidence": 0.5},
                    ],
                )
                j.begin_session()
                j.note(b_same, p_same)
                j.reconcile([_turn(p_same, after=a_same)], mem)
                self.assertFalse(j.canonical_receipts[-1]["useful"])
                self.assertIsNone(j.canonical_receipts[-1]["kind"])

                # 2. Strictly higher settled confidence -> useful (Rule 1).
                p_gain = _prop("RECONSTRUCT_SUPERSEDE", "scar.7", subject_ref="scar.7")
                a_gain = _obs(
                    22,
                    scars=[{"scar_id": "scar.7", "reconstruction_confidence": 0.8, "status": "PUBLISHED"}],
                )
                j.begin_session()
                j.note(a_same, p_gain)
                j.reconcile([_turn(p_gain, after=a_gain)], mem)
                self.assertTrue(j.canonical_receipts[-1]["useful"])
                self.assertEqual(j.canonical_receipts[-1]["kind"], "reconstruction_published")

                # 3. Leaving Contested status -> useful (Rule 1).
                p_clear = _prop("RECONSTRUCT_SUPERSEDE", "scar.8", subject_ref="scar.8")
                b_clear = _obs(23, scars=[{"scar_id": "scar.8", "reconstruction_confidence": 0.4, "status": "CONTESTED"}])
                a_clear = _obs(24, scars=[{"scar_id": "scar.8", "reconstruction_confidence": 0.4, "status": "SETTLED"}])
                j.begin_session()
                j.note(b_clear, p_clear)
                j.reconcile([_turn(p_clear, after=a_clear)], mem)
                self.assertTrue(j.canonical_receipts[-1]["useful"])
                self.assertEqual(j.canonical_receipts[-1]["kind"], "reconstruction_published")

                # 4. Contested first publication alone -> NOT useful.
                p_contested = _prop("RECONSTRUCT_PUBLISH", "scar.9", subject_ref="scar.9")
                b_c = _obs(25, scars=[{"scar_id": "scar.9", "reconstruction_confidence": 0.2, "published": False, "status": "CONTESTED"}])
                a_c = _obs(26, scars=[{"scar_id": "scar.9", "reconstruction_confidence": 0.2, "published": True, "status": "CONTESTED"}])
                j.begin_session()
                j.note(b_c, p_contested)
                j.reconcile([_turn(p_contested, after=a_c)], mem)
                self.assertFalse(j.canonical_receipts[-1]["useful"])

                res = compute_useful_outcomes({"canonical_receipts": j.canonical_receipts})
                self.assertEqual(res["status"], "OBSERVED")
                self.assertEqual((res["numerator"], res["denominator"]), (2, 4))
            finally:
                mem.close()

    def test_institution_notice_remains_not_computable_in_useful_outcomes(self):
        with tempfile.TemporaryDirectory() as d:
            mind = Path(d)
            mem = Memory(mind)
            j = OutcomeJournal(mind)
            try:
                notice_prop = _prop(
                    "ORG_OFFICE_ACT",
                    ORG,
                    org_id=ORG,
                    office_id="office.notice.1",
                    notice="Reach Compact notice: Salvage Cache holds 195 stock (observed at seq 10)",
                )
                j.begin_session()
                j.note(_obs(10, self="player.Cantor-Speaker"), notice_prop)
                res = j.reconcile([_turn(notice_prop, after=_obs(11, self="player.Cantor-Speaker"))], mem)
                self.assertEqual(res["accepted"], 1)
                self.assertEqual(j.canonical_receipts, [])
                self.assertEqual(
                    compute_useful_outcomes({"canonical_receipts": j.canonical_receipts})["status"],
                    "NOT_COMPUTABLE",
                )
                self.assertEqual(agency_summary(mind, role="speaker")["useful_outcomes"]["status"], "NOT_COMPUTABLE")

                # Adding a real useful outcome counts 1/1 (the notice neither inflates numerator nor denominator).
                gov_prop = _prop(
                    "ORG_OFFICE_ACT",
                    ORG,
                    org_id=ORG,
                    office_id="office.notice.1",
                    governance_rule={"admission_mode": "OPEN_CHARTER", "appointment": {"mechanism": "DESIGNATED"}},
                )
                b_gov = _obs(12, self="player.Cantor-Speaker", organizations=[{"org_id": ORG, "governance_rule": None}])
                a_gov = _obs(
                    13,
                    self="player.Cantor-Speaker",
                    organizations=[{"org_id": ORG, "governance_rule": {"published": True, "admission_mode": "OPEN_CHARTER"}}],
                )
                j.begin_session()
                j.note(b_gov, gov_prop)
                j.reconcile([_turn(gov_prop, after=a_gov)], mem)
                uo = agency_summary(mind, role="speaker")["useful_outcomes"]
                self.assertEqual(uo["status"], "OBSERVED")
                self.assertEqual((uo["numerator"], uo["denominator"]), (1, 1))
            finally:
                mem.close()


@unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
class ArchivistRoutingAndSupersedeTests(unittest.TestCase):
    def test_archivist_routes_toward_room_with_unpublished_subject(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy

        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("archivist", d)
            try:
                ad.memory.remember("entity.relay-1", kind="published", room="room.civic-exchange", sequence=10)
                ad.memory.remember("scar.done", kind="published", room="room.depot", sequence=10)
                ad.world_map.observe("room.civic-exchange", "Civic Exchange", 50, ["room.depot", "room.archive"], ["WAIT"])
                ad.world_map.observe("room.depot", "Depot", 45, ["room.civic-exchange"], ["RECONSTRUCT_PUBLISH"])
                ad.world_map.observe("room.archive", "Archive", 48, ["room.civic-exchange"], ["RECONSTRUCT_PUBLISH"])
                ad.world_map.observe_deep_time("room.depot", {"sequence": 45, "scars": [{"scar_id": "scar.done", "strength": 0.7}]})
                ad.world_map.observe_deep_time("room.archive", {"sequence": 48, "scars": [{"scar_id": "scar.unpub", "strength": 0.4}]})

                raw_obs = {
                    "sequence": 60,
                    "cycle": 15,
                    "player_id": "player.Vellum-Archivist",
                    "world": "world.perihelion-reach-3",
                    "location": {
                        "room_id": "room.civic-exchange",
                        "name": "Civic Exchange",
                        "entities": [{"entity_id": "entity.relay-1", "condition": 90}],
                        "exits": [
                            {"direction": "north", "to_room_id": "room.depot"},
                            {"direction": "east", "to_room_id": "room.archive"},
                        ],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                    "affordances": [
                        {"action": "RECONSTRUCT_PUBLISH", "operation": "RECONSTRUCT_PUBLISH", "subject_ref": "entity.relay-1", "available": True},
                        {"action": "RECHARGE", "operation": "RECHARGE", "target_id": "entity.relay-1", "available": True},
                        {"action": "MOVE", "target_id": "north", "direction": "north", "available": True},
                        {"action": "MOVE", "target_id": "east", "direction": "east", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                policy = ClientPolicy()
                obs = to_observation(raw_obs)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertEqual((prop.action, prop.target_id), ("MOVE", "east"))
                self.assertEqual(ad.last_playbook_state, "SEEK_UNPUBLISHED_SUBJECT")
                validated = validate_proposal(prop, obs, policy)
                self.assertEqual((validated.command, validated.arguments["direction"]), ("MOVE", "east"))
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_archivist_routes_toward_unvisited_room_when_known_subjects_published(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy

        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("archivist", d)
            try:
                ad.memory.remember("entity.relay-1", kind="published", room="room.civic-exchange", sequence=10)
                ad.world_map.observe("room.civic-exchange", "Civic Exchange", 50, ["room.visited", "room.uncharted"], ["WAIT"])
                ad.world_map.observe("room.visited", "Visited", 45, ["room.civic-exchange"], ["WAIT"])

                raw_obs = {
                    "sequence": 61,
                    "cycle": 15,
                    "player_id": "player.Vellum-Archivist",
                    "world": "world.perihelion-reach-3",
                    "location": {
                        "room_id": "room.civic-exchange",
                        "name": "Civic Exchange",
                        "entities": [{"entity_id": "entity.relay-1", "condition": 90}],
                        "exits": [
                            {"direction": "north", "to_room_id": "room.visited"},
                            {"direction": "west", "to_room_id": "room.uncharted"},
                        ],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                    "affordances": [
                        {"action": "MOVE", "target_id": "north", "direction": "north", "available": True},
                        {"action": "MOVE", "target_id": "west", "direction": "west", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                policy = ClientPolicy()
                obs = to_observation(raw_obs)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertEqual((prop.action, prop.target_id), ("MOVE", "west"))
                self.assertEqual(ad.last_playbook_state, "SEEK_UNPUBLISHED_SUBJECT")
                validated = validate_proposal(prop, obs, policy)
                self.assertEqual((validated.command, validated.arguments["direction"]), ("MOVE", "west"))
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_archivist_supersedes_on_evidence_gain_and_does_not_loop_without_gain(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy

        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("archivist", d)
            j = OutcomeJournal(Path(d) / "mind")
            try:
                ad.memory.remember("scar.7", kind="published", room="room.archive", sequence=10)
                ad.memory.remember("revised:scar.7", kind="published", room="room.archive", sequence=12)
                ad.memory.remember("scar.7|conf=0.300|status=CONTESTED|strength=0.6", kind="subject_state", room=None, sequence=12)
                ad.memory.remember("scar.7|conf=0.3000|ev=1|status=CONTESTED", kind="subject_evidence", room=None, sequence=12)

                def _make_raw(seq: int, *, scar_conf: float, expected_conf: float, ev_count: int) -> dict:
                    return {
                        "sequence": seq,
                        "cycle": 20,
                        "player_id": "player.Vellum-Archivist",
                        "world": "world.perihelion-reach-3",
                        "location": {"room_id": "room.archive", "name": "Archive", "entities": [], "exits": []},
                        "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                        "scars": [{"scar_id": "scar.7", "strength": 0.6, "reconstruction_confidence": scar_conf, "status": "CONTESTED"}],
                        "affordances": [
                            {
                                "action": "RECONSTRUCT_SUPERSEDE",
                                "operation": "RECONSTRUCT_SUPERSEDE",
                                "verb": "COMMIT",
                                "subject_ref": "scar.7",
                                "target_id": "scar.7",
                                "expected_confidence": expected_conf,
                                "evidence_count": ev_count,
                                "available": True,
                            },
                            {"action": "WAIT", "available": True},
                        ],
                    }

                policy = ClientPolicy()
                # 1. Identical evidence -> suppressed, no loop!
                raw_same = _make_raw(30, scar_conf=0.3, expected_conf=0.3, ev_count=1)
                obs_same = to_observation(raw_same)
                ctx_same = prepare_context(obs_same, [], policy)
                self.assertEqual(_changed_published_subjects(ctx_same["canonical"], ad.memory, ad._menu(ctx_same)), set())
                with contextlib.redirect_stdout(io.StringIO()):
                    p_same = ad.decide(ctx_same)
                self.assertNotEqual(p_same.action, "RECONSTRUCT_SUPERSEDE")

                # 2. Strictly higher evidence/confidence -> unlocked and passes real validate_proposal!
                raw_gain = _make_raw(31, scar_conf=0.3, expected_conf=0.75, ev_count=2)
                obs_gain = to_observation(raw_gain)
                ctx_gain = prepare_context(obs_gain, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_gain = ad.decide(ctx_gain)
                self.assertEqual(p_gain.action, "RECONSTRUCT_SUPERSEDE")
                self.assertEqual(ad.last_playbook_state, "SUPERSEDE_EVIDENCE_GAIN")
                validated = validate_proposal(p_gain, obs_gain, policy)
                self.assertEqual(validated.command, "COMMIT")
                self.assertEqual(validated.arguments["operation"], "RECONSTRUCT_SUPERSEDE")

                # 3. After settlement at confidence 0.75 / SETTLED, reconcile records the settled
                # state/evidence fingerprints automatically; repeating the same observation does NOT loop!
                j.begin_session()
                settled_after = _obs(
                    32,
                    self="player.Vellum-Archivist",
                    location={"room_id": "room.archive", "entities": []},
                    scars=[{"scar_id": "scar.7", "strength": 0.6, "reconstruction_confidence": 0.75, "status": "SETTLED"}],
                )
                j.note(ctx_gain["canonical"], p_gain)
                j.reconcile([_turn(p_gain, after=settled_after)], ad.memory)

                raw_repeat = _make_raw(33, scar_conf=0.75, expected_conf=0.75, ev_count=2)
                raw_repeat["scars"][0]["status"] = "SETTLED"
                obs_repeat = to_observation(raw_repeat)
                ctx_repeat = prepare_context(obs_repeat, [], policy)
                self.assertEqual(
                    _one_record_per_subject(
                        [{"i": 0, "action": "RECONSTRUCT_SUPERSEDE", "raw": raw_repeat["affordances"][0]}],
                        ad._published_subjects(),
                        changed_subjects=_changed_published_subjects(ctx_repeat["canonical"], ad.memory, [
                            {"i": 0, "action": "RECONSTRUCT_SUPERSEDE", "raw": raw_repeat["affordances"][0]}
                        ]),
                    ),
                    [],
                )
                with contextlib.redirect_stdout(io.StringIO()):
                    p_repeat = ad.decide(ctx_repeat)
                self.assertNotEqual(p_repeat.action, "RECONSTRUCT_SUPERSEDE")
            finally:
                ad.memory.close()
                ad.world_map.close()


@unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
class SpeakerCivicRoutingTests(unittest.TestCase):
    def test_speaker_picks_advertised_governance_publish_and_passes_validate_proposal(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy

        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("speaker", d)
            try:
                ad.memory.remember("Salvage Cache holds 195 units.", kind="consequence", room="room.civic-exchange", sequence=5)
                raw_obs = {
                    "sequence": 40,
                    "cycle": 10,
                    "player_id": "player.Cantor-Speaker",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                    "organizations": [{
                        "org_id": ORG,
                        "my_role": "officer",
                        "governance_rule": None,
                        "offices": [{"office_id": "office.notice.1", "status": "OCCUPIED"}],
                        "treasury": {"energy": 10, "storage": 10},
                    }],
                    "affordances": [
                        {
                            "action": "ORG_OFFICE_ACT",
                            "operation": "ORG_OFFICE_ACT",
                            "verb": "COMMIT",
                            "authority_profile": "PUBLISH_NOTICE",
                            "org_id": ORG,
                            "target_id": ORG,
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                policy = ClientPolicy()
                obs = to_observation(raw_obs)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertEqual(prop.action, "ORG_OFFICE_ACT")
                self.assertEqual(ad.last_playbook_state, "SPEAKER_GOVERNANCE")
                self.assertEqual(prop.arguments["governance_rule"]["appointment"]["mechanism"], "DESIGNATED")
                validated = validate_proposal(prop, obs, policy)
                self.assertEqual(validated.command, "COMMIT")
                self.assertEqual(validated.arguments["operation"], "ORG_OFFICE_ACT")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_speaker_picks_advertised_contract_post_over_notice_and_passes_validate_proposal(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy

        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("speaker", d)
            try:
                ad.memory.remember("Relay damaged at 45%.", kind="consequence", room="room.relay-quarter", sequence=5)
                raw_obs = {
                    "sequence": 41,
                    "cycle": 10,
                    "player_id": "player.Cantor-Speaker",
                    "world": "world.perihelion-reach-3",
                    "location": {
                        "room_id": "room.relay-quarter",
                        "name": "Relay Quarter",
                        "entities": [{"entity_id": "entity.relay-7", "entity_type": "INFRASTRUCTURE", "condition": 45}],
                        "exits": [],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                    "organizations": [{
                        "org_id": ORG,
                        "my_role": "member",
                        "treasury": {"energy": 10, "storage": 10},
                        "offices": [{"office_id": "office.notice.1", "authority_profile": "PUBLISH_NOTICE", "status": "OCCUPIED"}],
                    }],
                    "open_contracts": [],
                    "affordances": [
                        {
                            "action": "CONTRACT_POST",
                            "operation": "CONTRACT_POST",
                            "verb": "COMMIT",
                            "org_id": ORG,
                            "target_id": ORG,
                            "available": True,
                        },
                        {
                            "action": "ORG_OFFICE_ACT",
                            "operation": "ORG_OFFICE_ACT",
                            "verb": "COMMIT",
                            "authority_profile": "PUBLISH_NOTICE",
                            "org_id": ORG,
                            "target_id": ORG,
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                policy = ClientPolicy()
                obs = to_observation(raw_obs)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertEqual(prop.action, "CONTRACT_POST")
                self.assertEqual(ad.last_playbook_state, "SPEAKER_CONTRACT_POST")
                self.assertEqual(prop.arguments["contract_kind"], "REPAIR_TARGET")
                validated = validate_proposal(prop, obs, policy)
                self.assertEqual(validated.command, "COMMIT")
                self.assertEqual(validated.arguments["operation"], "CONTRACT_POST")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_speaker_picks_advertised_contract_fulfill_and_agreement_form(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy

        policy = ClientPolicy()
        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("speaker", d)
            try:
                raw_ful = {
                    "sequence": 50,
                    "cycle": 12,
                    "player_id": "player.Cantor-Speaker",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                    "organizations": [{"org_id": ORG, "my_role": "member"}],
                    "affordances": [
                        {
                            "action": "CONTRACT_FULFILL",
                            "operation": "CONTRACT_FULFILL",
                            "verb": "COMMIT",
                            "contract_id": "contract.11",
                            "target_id": "contract.11",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_ful = to_observation(raw_ful)
                ctx_ful = prepare_context(obs_ful, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_ful = ad.decide(ctx_ful)
                self.assertEqual(p_ful.action, "CONTRACT_FULFILL")
                self.assertEqual(ad.last_playbook_state, "SPEAKER_CONTRACT_FULFILL")
                self.assertEqual(validate_proposal(p_ful, obs_ful, policy).arguments["operation"], "CONTRACT_FULFILL")

                raw_agr = {
                    "sequence": 51,
                    "cycle": 12,
                    "player_id": "player.Cantor-Speaker",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
                    "players_here": [{"player_id": "player.visitor", "handle": "visitor"}],
                    "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                    "organizations": [{"org_id": ORG, "my_role": "member"}],
                    "affordances": [
                        {
                            "action": "AGREEMENT_FORM",
                            "operation": "AGREEMENT_FORM",
                            "verb": "COMMIT",
                            "player_id": "player.visitor",
                            "target_id": "player.visitor",
                            "agreement_type": "mutual_aid",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_agr = to_observation(raw_agr)
                ctx_agr = prepare_context(obs_agr, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_agr = ad.decide(ctx_agr)
                self.assertEqual(p_agr.action, "AGREEMENT_FORM")
                self.assertEqual(ad.last_playbook_state, "SPEAKER_AGREEMENT")
                self.assertEqual(validate_proposal(p_agr, obs_agr, policy).arguments["operation"], "AGREEMENT_FORM")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_speaker_moves_toward_room_with_eligible_civic_work_when_idle_on_notices(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy

        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("speaker", d)
            try:
                ad.world_map.observe("room.civic-exchange", "Civic Exchange", 50, ["room.relay-quarter"], ["WAIT"])
                ad.world_map.observe("room.relay-quarter", "Relay Quarter", 48, ["room.civic-exchange"], ["CONTRACT_POST"])
                ad._notice_slot = ("room.civic-exchange", 12)  # notice already posted this cycle

                raw_obs = {
                    "sequence": 60,
                    "cycle": 12,
                    "player_id": "player.Cantor-Speaker",
                    "world": "world.perihelion-reach-3",
                    "location": {
                        "room_id": "room.civic-exchange",
                        "name": "Civic Exchange",
                        "entities": [],
                        "exits": [{"direction": "south", "to_room_id": "room.relay-quarter"}],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                    "organizations": [{"org_id": ORG, "my_role": "member"}],
                    "affordances": [
                        {
                            "action": "ORG_OFFICE_ACT",
                            "operation": "ORG_OFFICE_ACT",
                            "verb": "COMMIT",
                            "authority_profile": "PUBLISH_NOTICE",
                            "org_id": ORG,
                            "target_id": ORG,
                            "available": True,
                        },
                        {"action": "MOVE", "target_id": "south", "direction": "south", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                policy = ClientPolicy()
                obs = to_observation(raw_obs)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertEqual((prop.action, prop.target_id), ("MOVE", "south"))
                self.assertEqual(ad.last_playbook_state, "SPEAKER_SEEK_CIVIC_WORK")
                validated = validate_proposal(prop, obs, policy)
                self.assertEqual((validated.command, validated.arguments["direction"]), ("MOVE", "south"))
            finally:
                ad.memory.close()
                ad.world_map.close()


if __name__ == "__main__":
    unittest.main()
