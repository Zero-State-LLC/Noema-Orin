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
    def test_archivist_takes_first_hop_to_unpublished_subject_over_revisit(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_client.policy import ClientPolicy

        for published, expected in ((True, "west"), (False, "east")):
            with self.subTest(published=published), tempfile.TemporaryDirectory() as d:
                ad = _make_adapter("archivist", d)
                try:
                    start, east, archive, back, west = [f"room.{r}" for r in
                                                        ("start", "east", "archive", "back", "west")]
                    for room, seq, exits in ((start, 55, [east, west]), (east, 50, [archive]),
                                             (archive, 40, [back]), (back, 30, [west]),
                                             (west, 20, [start])):
                        ad.world_map.observe(room, room, seq, exits, ["MOVE"])
                    ad.world_map.observe_deep_time(archive, {"sequence": 40, "scars": [
                        {"scar_id": "scar.archive", "strength": 0.4},
                    ]})
                    if published:
                        ad.memory.remember("scar.archive", kind="published", room=archive, sequence=40)
                    obs = to_observation({
                        "sequence": 60, "cycle": 15, "player_id": "player.Vellum-Archivist",
                        "world": "world.perihelion-reach-3",
                        "location": {"room_id": start, "name": "Start", "entities": [], "exits": [
                            {"direction": direction, "to_room_id": room}
                            for direction, room in (("east", east), ("west", west))
                        ]},
                        "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                        "affordances": [{"action": "MOVE", "available": True, "target_id": direction,
                                         "direction": direction} for direction in ("east", "west")],
                    })
                    policy = ClientPolicy()
                    with contextlib.redirect_stdout(io.StringIO()):
                        proposal = ad.decide(prepare_context(obs, [], policy))
                    result = validate_proposal(proposal, obs, policy)
                    self.assertEqual((result.command, result.arguments["direction"]), ("MOVE", expected))
                finally:
                    ad.memory.close()
                    ad.world_map.close()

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
    def test_speaker_ignores_unversioned_governance_offer(self):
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
                            "org_id": ORG,
                            "office_id": "office.notice.1",
                            "target_id": ORG,
                            "label": "Publish governance rule",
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
                self.assertEqual(prop.action, "WAIT")
                self.assertEqual(validate_proposal(prop, obs, policy).command, "WAIT")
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

    def test_speaker_does_not_hijack_notice_only_office_act_for_governance(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        with tempfile.TemporaryDirectory() as d:
            ad = _make_adapter("speaker", d)
            try:
                ad.memory.remember("Salvage Cache holds 195 units.", kind="consequence", room="room.civic-exchange", sequence=5)
                raw_obs = {
                    "sequence": 61,
                    "cycle": 12,
                    "player_id": "player.Cantor-Speaker",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 5, "storage": 16},
                    "organizations": [{
                        "org_id": ORG,
                        "my_role": "officer",
                        "governance_rule": None,
                        "offices": [{"office_id": "office.notice.1", "authority_profile": "PUBLISH_NOTICE", "status": "OCCUPIED"}],
                    }],
                    "affordances": [
                        {
                            "action": "ORG_OFFICE_ACT",
                            "operation": "ORG_OFFICE_ACT",
                            "verb": "COMMIT",
                            "authority_profile": "PUBLISH_NOTICE",
                            "org_id": ORG,
                            "target_id": ORG,
                            "cmd": f"office act {ORG} notice",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                policy = build_policy("speaker")
                obs = to_observation(raw_obs)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertEqual(prop.action, "ORG_OFFICE_ACT")
                self.assertEqual(ad.last_playbook_state, "PUBLISH_NOTICE")
                self.assertNotIn("governance_rule", prop.arguments or {})
                self.assertIn("notice", prop.arguments or {})
                validated = validate_proposal(prop, obs, policy)
                self.assertEqual(validated.command, "COMMIT")
            finally:
                ad.memory.close()
                ad.world_map.close()


@unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
class QuartermasterRouting355Tests(unittest.TestCase):
    """P04 (#355): m02 Quartermaster routing when no ready barter_stall is in room."""

    def _qm(self, tmp: str) -> OrinAdapter:
        spec = role_for("quartermaster")
        ad = _make_adapter("quartermaster", tmp)
        ad.builds = tuple(spec.get("builds") or ())
        ad.health.role = "Tallow-quartermaster"
        return ad

    def test_quartermaster_routes_to_known_ready_barter_stall_and_damaged_stall(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        policy = build_policy("quartermaster")
        with tempfile.TemporaryDirectory() as d:
            ad = self._qm(d)
            try:
                # 1. Known ready barter_stall in room.archive with no live listings and enough energy -> move east.
                ad.world_map.observe("room.civic-exchange", "Civic Exchange", 50, ["room.archive"], ["WAIT"])
                ad.world_map.observe("room.archive", "Archive", 49, ["room.civic-exchange"], ["WAIT"])
                ad.world_map.observe_market_and_equipment(
                    "room.archive",
                    "player.Vellum-Archivist",
                    {
                        "sequence": 49,
                        "location": {
                            "entities": [
                                {"entity_id": "entity.stall-1", "infra_type": "barter_stall", "owner_id": ORG, "condition": 90}
                            ]
                        },
                        "shop_listings": [],
                    },
                )
                raw_ready = {
                    "sequence": 60,
                    "cycle": 15,
                    "player_id": "player.Tallow-Quartermaster",
                    "world": "world.perihelion-reach-3",
                    "location": {
                        "room_id": "room.civic-exchange",
                        "name": "Civic Exchange",
                        "entities": [],
                        "exits": [{"direction": "east", "to_room_id": "room.archive"}],
                    },
                    "budgets": {"energy": 20, "attention": 8, "compute": 10, "storage": 16},
                    "organizations": [{"org_id": ORG, "my_role": "member", "treasury": {"storage": 10, "energy": 10}}],
                    "affordances": [
                        {"action": "MOVE", "target_id": "east", "direction": "east", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_ready = to_observation(raw_ready)
                ctx_ready = prepare_context(obs_ready, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx_ready)
                self.assertEqual((prop.action, prop.target_id), ("MOVE", "east"))
                self.assertEqual(ad.last_playbook_state, "RETURN_STOREFRONT")
                validated = validate_proposal(prop, obs_ready, policy)
                self.assertEqual((validated.command, validated.arguments["direction"]), ("MOVE", "east"))

                # 2. Anti-loop (D-092): when energy is too low to fund a listing on arrival, do NOT ping-pong.
                raw_low = {**raw_ready, "sequence": 61, "budgets": {"energy": 6, "attention": 8, "compute": 10, "storage": 16}}
                obs_low = to_observation(raw_low)
                ctx_low = prepare_context(obs_low, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop_low = ad.decide(ctx_low)
                self.assertNotEqual(ad.last_playbook_state, "RETURN_STOREFRONT")
                validate_proposal(prop_low, obs_low, policy)

                # 3. Known damaged barter_stall (condition < 25) in room.archive + treasury can post repair contract -> route east.
                ad.recent.clear()
                ad.world_map.observe_market_and_equipment(
                    "room.archive",
                    "player.Vellum-Archivist",
                    {
                        "sequence": 62,
                        "location": {
                            "entities": [
                                {"entity_id": "entity.stall-1", "infra_type": "barter_stall", "owner_id": ORG, "condition": 15}
                            ]
                        },
                        "shop_listings": [],
                    },
                )
                raw_dmg = {**raw_ready, "sequence": 63, "budgets": {"energy": 10, "attention": 8, "compute": 10, "storage": 16}}
                obs_dmg = to_observation(raw_dmg)
                ctx_dmg = prepare_context(obs_dmg, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop_dmg = ad.decide(ctx_dmg)
                self.assertEqual((prop_dmg.action, prop_dmg.target_id), ("MOVE", "east"))
                self.assertEqual(ad.last_playbook_state, "SEEK_DAMAGED_STALL")
                validated_dmg = validate_proposal(prop_dmg, obs_dmg, policy)
                self.assertEqual((validated_dmg.command, validated_dmg.arguments["direction"]), ("MOVE", "east"))

                # 4. Upon arriving at damaged barter_stall with CONTRACT_POST advertised, posts REPAIR_TARGET contract.
                raw_at_dmg = {
                    "sequence": 64,
                    "cycle": 15,
                    "player_id": "player.Tallow-Quartermaster",
                    "world": "world.perihelion-reach-3",
                    "location": {
                        "room_id": "room.archive",
                        "name": "Archive",
                        "entities": [{"entity_id": "entity.stall-1", "infra_type": "barter_stall", "condition": 15}],
                        "exits": [],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 10, "storage": 16},
                    "organizations": [{"org_id": ORG, "my_role": "member", "treasury": {"storage": 10, "energy": 10}}],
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
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_at_dmg = to_observation(raw_at_dmg)
                ctx_at_dmg = prepare_context(obs_at_dmg, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop_cp = ad.decide(ctx_at_dmg)
                self.assertEqual(prop_cp.action, "CONTRACT_POST")
                self.assertEqual(prop_cp.arguments["contract_kind"], "REPAIR_TARGET")
                self.assertEqual(prop_cp.arguments["entity_id"], "entity.stall-1")
                self.assertEqual(ad.last_playbook_state, "CONTRACT_BARTER_STALL")
                self.assertEqual(validate_proposal(prop_cp, obs_at_dmg, policy).arguments["operation"], "CONTRACT_POST")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_quartermaster_constructs_barter_stall_when_advertised_and_affordable(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        policy = build_policy("quartermaster")
        with tempfile.TemporaryDirectory() as d:
            ad = self._qm(d)
            try:
                raw_obs = {
                    "sequence": 70,
                    "cycle": 16,
                    "player_id": "player.Tallow-Quartermaster",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.civic-exchange", "name": "Civic Exchange", "entities": [], "exits": []},
                    "budgets": {"energy": 12, "attention": 8, "compute": 10, "storage": 8},
                    "organizations": [{"org_id": ORG, "my_role": "member", "treasury": {"storage": 5, "energy": 0}}],
                    "affordances": [
                        {
                            "action": "BUILD",
                            "verb": "BUILD",
                            "operation": "CONSTRUCT",
                            "class": "barter_stall",
                            "requires": {"energy": 6},
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs = to_observation(raw_obs)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                self.assertEqual(prop.action, "CONSTRUCT")
                self.assertEqual(prop.arguments.get("class"), "barter_stall")
                self.assertEqual(ad.last_playbook_state, "CONSTRUCT_BARTER_STALL")
                validated = validate_proposal(prop, obs, policy)
                self.assertEqual(validated.command, "BUILD")
                self.assertEqual(validated.arguments["operation"], "CONSTRUCT")
                self.assertEqual(validated.arguments["class"], "barter_stall")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_quartermaster_participates_in_advertised_contract_fulfill_craft_and_trade_fulfill(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        policy = build_policy("quartermaster")
        with tempfile.TemporaryDirectory() as d:
            ad = self._qm(d)
            try:
                # 1. Advertised CONTRACT_FULFILL -> picked and validated.
                raw_cf = {
                    "sequence": 80,
                    "cycle": 18,
                    "player_id": "player.Tallow-Quartermaster",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.relay-quarter", "name": "Relay Quarter", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 10, "storage": 12},
                    "affordances": [
                        {
                            "action": "CONTRACT_FULFILL",
                            "operation": "CONTRACT_FULFILL",
                            "verb": "COMMIT",
                            "contract_id": "contract.42",
                            "target_id": "contract.42",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_cf = to_observation(raw_cf)
                ctx_cf = prepare_context(obs_cf, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_cf = ad.decide(ctx_cf)
                self.assertEqual((p_cf.action, p_cf.target_id), ("CONTRACT_FULFILL", "contract.42"))
                self.assertEqual(ad.last_playbook_state, "QUARTERMASTER_CONTRACT_FULFILL")
                self.assertEqual(validate_proposal(p_cf, obs_cf, policy).arguments["operation"], "CONTRACT_FULFILL")

                # 2. Anti-loop: repeating same contract_id in recent[-3:] is skipped (does not spin).
                raw_cf2 = {**raw_cf, "sequence": 81}
                obs_cf2 = to_observation(raw_cf2)
                ctx_cf2 = prepare_context(obs_cf2, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_cf2 = ad.decide(ctx_cf2)
                self.assertNotEqual(ad.last_playbook_state, "QUARTERMASTER_CONTRACT_FULFILL")

                # 3. World marks CRAFT unavailable with missing silica -> skipped cleanly.
                raw_craft_miss = {
                    "sequence": 82,
                    "cycle": 18,
                    "player_id": "player.Tallow-Quartermaster",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.workshop", "name": "Workshop", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 10, "storage": 12},
                    "material_lots": [{"material": "SALVAGE_COMPOSITE", "amount": 2, "grade": "SOUND"}],
                    "affordances": [
                        {
                            "action": "CRAFT",
                            "operation": "CRAFT",
                            "verb": "COMMIT",
                            "recipe_id": "power_cell",
                            "available": False,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_cm = to_observation(raw_craft_miss)
                ctx_cm = prepare_context(obs_cm, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_cm = ad.decide(ctx_cm)
                self.assertNotEqual(ad.last_playbook_state, "QUARTERMASTER_CRAFT")

                # 4. World offers CRAFT backed by silica and salvage -> picked and validated.
                raw_craft_ok = {
                    **raw_craft_miss,
                    "sequence": 83,
                    "material_lots": [
                        {"material": "SILICA_CELL", "amount": 1, "grade": "SOUND"},
                        {"material": "SALVAGE_COMPOSITE", "amount": 1, "grade": "SOUND"},
                    ],
                    "affordances": [
                        {**raw_craft_miss["affordances"][0], "available": True},
                        raw_craft_miss["affordances"][1],
                    ],
                }
                obs_co = to_observation(raw_craft_ok)
                ctx_co = prepare_context(obs_co, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_co = ad.decide(ctx_co)
                self.assertEqual(p_co.action, "CRAFT")
                self.assertEqual(p_co.arguments.get("recipe_id"), "power_cell")
                self.assertEqual(ad.last_playbook_state, "QUARTERMASTER_CRAFT")
                self.assertEqual(validate_proposal(p_co, obs_co, policy).arguments["operation"], "CRAFT")

                # 5. Advertised TRADE fulfill rejects 1:1 energy swap & P2P propose, accepts real lot/item fulfill.
                raw_trade = {
                    "sequence": 84,
                    "cycle": 18,
                    "player_id": "player.Tallow-Quartermaster",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.market", "name": "Market", "entities": [], "exits": []},
                    "budgets": {"energy": 12, "attention": 8, "compute": 10, "storage": 10},
                    "material_lots": [{"material": "FERROUS_ORE", "amount": 4, "grade": "SOUND"}],
                    "shop_listings": [
                        {
                            "listing_id": "listing.swap1to1",
                            "stall_id": "entity.other-stall",
                            "owner_id": "player.other",
                            "listing_kind": "BUY_ORDER",
                            "offer_asset": {"kind": "RESOURCE", "resource": "energy", "amount": 3},
                            "ask_asset": {"kind": "RESOURCE", "resource": "energy", "amount": 3},
                            "fills_remaining": 1,
                        },
                        {
                            "listing_id": "listing.good",
                            "stall_id": "entity.other-stall",
                            "owner_id": "player.other",
                            "listing_kind": "SELL_OFFER",
                            "offer_asset": {"kind": "ITEM", "archetype": "power_cell", "count": 1},
                            "ask_asset": {"kind": "LOT", "material": "FERROUS_ORE", "amount": 3},
                            "fills_remaining": 1,
                        },
                    ],
                    "affordances": [
                        {
                            "action": "TRADE",
                            "operation": "TRADE",
                            "phase": "propose",
                            "target_id": "player.other",
                            "available": True,
                        },
                        {
                            "action": "TRADE",
                            "operation": "TRADE",
                            "phase": "fulfill",
                            "listing_id": "listing.swap1to1",
                            "stall_id": "entity.other-stall",
                            "target_id": "listing.swap1to1",
                            "available": True,
                        },
                        {
                            "action": "TRADE",
                            "operation": "TRADE",
                            "phase": "fulfill",
                            "listing_id": "listing.good",
                            "stall_id": "entity.other-stall",
                            "target_id": "listing.good",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_tr = to_observation(raw_trade)
                ctx_tr = prepare_context(obs_tr, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_tr = ad.decide(ctx_tr)
                self.assertEqual(p_tr.action, "TRADE")
                self.assertEqual(p_tr.arguments.get("phase"), "fulfill")
                self.assertEqual(p_tr.arguments.get("listing_id"), "listing.good")
                self.assertEqual(ad.last_playbook_state, "QUARTERMASTER_TRADE_FULFILL")
                validated_tr = validate_proposal(p_tr, obs_tr, policy)
                self.assertEqual((validated_tr.command, validated_tr.arguments["phase"]), ("TRADE", "fulfill"))
            finally:
                ad.memory.close()
                ad.world_map.close()


@unittest.skipUnless(_HAS_CLIENT, "requires noema-client")
class SurveyorRouting355Tests(unittest.TestCase):
    """P04 (#355): m06 Surveyor useful-work participation, attention recovery, and target routing."""

    def _surveyor(self, tmp: str) -> OrinAdapter:
        ad = _make_adapter("surveyor", tmp)
        ad.explorer = True
        ad.health.role = "Perigee-surveyor"
        return ad

    def test_surveyor_participates_in_advertised_repair_contract_fulfill_and_reconstruct_publish(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        policy = build_policy("surveyor")
        with tempfile.TemporaryDirectory() as d:
            ad = self._surveyor(d)
            try:
                # 1. Advertised CONTRACT_FULFILL -> picked and validated.
                raw_cf = {
                    "sequence": 90,
                    "cycle": 20,
                    "player_id": "player.Perigee-Surveyor",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.relay-quarter", "name": "Relay Quarter", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 8, "compute": 8, "storage": 10},
                    "affordances": [
                        {
                            "action": "CONTRACT_FULFILL",
                            "operation": "CONTRACT_FULFILL",
                            "verb": "COMMIT",
                            "contract_id": "contract.77",
                            "target_id": "contract.77",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_cf = to_observation(raw_cf)
                ctx_cf = prepare_context(obs_cf, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_cf = ad.decide(ctx_cf)
                self.assertEqual((p_cf.action, p_cf.target_id), ("CONTRACT_FULFILL", "contract.77"))
                self.assertEqual(ad.last_playbook_state, "SURVEYOR_CONTRACT_FULFILL")
                self.assertEqual(validate_proposal(p_cf, obs_cf, policy).arguments["operation"], "CONTRACT_FULFILL")

                # 2. Advertised REPAIR (unclaimed) -> picked and validated.
                raw_rep = {
                    "sequence": 91,
                    "cycle": 20,
                    "player_id": "player.Perigee-Surveyor",
                    "world": "world.perihelion-reach-3",
                    "location": {
                        "room_id": "room.relay-quarter",
                        "name": "Relay Quarter",
                        "entities": [{"entity_id": "entity.relay-9", "entity_type": "INFRASTRUCTURE", "condition": 45}],
                        "exits": [],
                    },
                    "budgets": {"energy": 10, "attention": 8, "compute": 8, "storage": 10},
                    "affordances": [
                        {
                            "action": "REPAIR",
                            "operation": "REPAIR",
                            "verb": "COMMIT",
                            "entity_id": "entity.relay-9",
                            "target_id": "entity.relay-9",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_rep = to_observation(raw_rep)
                ctx_rep = prepare_context(obs_rep, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_rep = ad.decide(ctx_rep)
                self.assertEqual((p_rep.action, p_rep.target_id), ("REPAIR", "entity.relay-9"))
                self.assertEqual(ad.last_playbook_state, "SURVEYOR_REPAIR")
                self.assertEqual(validate_proposal(p_rep, obs_rep, policy).arguments["operation"], "REPAIR")

                # 2b. Advisory lease guard: REPAIR target claimed by another cohort member is skipped.
                ad.world_map.release_claim("entity.relay-9")
                self.assertTrue(ad.world_map.claim_target("entity.relay-9", "player.Rivet-Custodian", "REPAIR", 91))
                raw_rep_claimed = {**raw_rep, "sequence": 91}
                obs_rep_c = to_observation(raw_rep_claimed)
                ctx_rep_c = prepare_context(obs_rep_c, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_rep_c = ad.decide(ctx_rep_c)
                self.assertNotEqual(ad.last_playbook_state, "SURVEYOR_REPAIR")

                # 3. Advertised RECONSTRUCT_PUBLISH on unpublished scar -> picked and validated.
                raw_pub = {
                    "sequence": 92,
                    "cycle": 20,
                    "player_id": "player.Perigee-Surveyor",
                    "world": "world.perihelion-reach-3",
                    "location": {"room_id": "room.archive", "name": "Archive", "entities": [], "exits": []},
                    "budgets": {"energy": 10, "attention": 6, "compute": 8, "storage": 16},
                    "scars": [{"scar_id": "scar.new", "strength": 0.5, "published": False}],
                    "affordances": [
                        {
                            "action": "RECONSTRUCT_PUBLISH",
                            "operation": "RECONSTRUCT_PUBLISH",
                            "verb": "COMMIT",
                            "subject_ref": "scar.new",
                            "target_id": "scar.new",
                            "available": True,
                        },
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_pub = to_observation(raw_pub)
                ctx_pub = prepare_context(obs_pub, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_pub = ad.decide(ctx_pub)
                self.assertEqual(p_pub.action, "RECONSTRUCT_PUBLISH")
                self.assertEqual(ad.last_playbook_state, "SURVEYOR_RECONSTRUCT_PUBLISH")
                self.assertEqual(validate_proposal(p_pub, obs_pub, policy).arguments["operation"], "RECONSTRUCT_PUBLISH")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_surveyor_reconstruct_supersede_only_on_evidence_gain_no_loop(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        policy = build_policy("surveyor")
        with tempfile.TemporaryDirectory() as d:
            ad = self._surveyor(d)
            try:
                ad.memory.remember("scar.5", kind="published", room="room.archive", sequence=10)
                ad.memory.remember("revised:scar.5", kind="published", room="room.archive", sequence=12)
                ad.memory.remember("scar.5|conf=0.400|status=PUBLISHED|strength=0.5", kind="subject_state", room=None, sequence=12)
                ad.memory.remember("scar.5|conf=0.4000|ev=1|status=PUBLISHED", kind="subject_evidence", room=None, sequence=12)

                def _raw(seq: int, expected_conf: float, ev: int) -> dict:
                    return {
                        "sequence": seq,
                        "cycle": 22,
                        "player_id": "player.Perigee-Surveyor",
                        "world": "world.perihelion-reach-3",
                        "location": {"room_id": "room.archive", "name": "Archive", "entities": [], "exits": []},
                        "budgets": {"energy": 10, "attention": 6, "compute": 8, "storage": 16},
                        "scars": [{"scar_id": "scar.5", "strength": 0.5, "reconstruction_confidence": 0.4, "status": "PUBLISHED"}],
                        "affordances": [
                            {
                                "action": "RECONSTRUCT_SUPERSEDE",
                                "operation": "RECONSTRUCT_SUPERSEDE",
                                "verb": "COMMIT",
                                "subject_ref": "scar.5",
                                "target_id": "scar.5",
                                "expected_confidence": expected_conf,
                                "evidence_count": ev,
                                "available": True,
                            },
                            {"action": "WAIT", "available": True},
                        ],
                    }

                # Identical evidence -> suppressed, no loop.
                obs_same = to_observation(_raw(95, 0.4, 1))
                ctx_same = prepare_context(obs_same, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_same = ad.decide(ctx_same)
                self.assertNotEqual(p_same.action, "RECONSTRUCT_SUPERSEDE")

                # Strictly higher evidence/confidence -> unlocked and validated.
                obs_gain = to_observation(_raw(96, 0.85, 2))
                ctx_gain = prepare_context(obs_gain, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    p_gain = ad.decide(ctx_gain)
                self.assertEqual(p_gain.action, "RECONSTRUCT_SUPERSEDE")
                self.assertEqual(ad.last_playbook_state, "SURVEYOR_RECONSTRUCT_SUPERSEDE")
                self.assertEqual(validate_proposal(p_gain, obs_gain, policy).arguments["operation"], "RECONSTRUCT_SUPERSEDE")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_surveyor_recovers_attention_or_recharges_when_reconstruct_blocked_instead_of_moving(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        policy = build_policy("surveyor")
        with tempfile.TemporaryDirectory() as d:
            ad = self._surveyor(d)
            try:
                ad.world_map.observe("room.archive", "Archive", 50, ["room.depot"], ["RECONSTRUCT_PUBLISH"])
                ad.world_map.observe("room.depot", "Depot", 40, ["room.archive"], ["WAIT"])

                # 1. Blocked solely on attention (even with empty hold and 3 consecutive WAITs) -> rests via WAIT, never burns MOVE!
                for step_i, att_now in enumerate((0, 2, 4)):
                    raw_att = {
                        "sequence": 100 + step_i,
                        "cycle": 25 + step_i,
                        "player_id": "player.Perigee-Surveyor",
                        "world": "world.perihelion-reach-3",
                        "location": {
                            "room_id": "room.archive",
                            "name": "Archive",
                            "entities": [],
                            "exits": [{"direction": "north", "to_room_id": "room.depot"}],
                        },
                        "budgets": {"energy": 10, "attention": att_now, "compute": 8, "storage": 16},
                        "scars": [{"scar_id": "scar.unpub", "strength": 0.6}],
                        "affordances": [
                            {
                                "action": "RECONSTRUCT_PUBLISH",
                                "operation": "RECONSTRUCT_PUBLISH",
                                "verb": "COMMIT",
                                "subject_ref": "scar.unpub",
                                "target_id": "scar.unpub",
                                "requires": {"attention": 6},
                                "available": False,
                                "reason": "Not enough attention.",
                            },
                            {"action": "MOVE", "target_id": "north", "direction": "north", "available": True},
                            {"action": "WAIT", "available": True},
                        ],
                    }
                    obs_att = to_observation(raw_att)
                    ctx_att = prepare_context(obs_att, [], policy)
                    with contextlib.redirect_stdout(io.StringIO()):
                        prop_att = ad.decide(ctx_att)
                    self.assertEqual(prop_att.action, "WAIT", f"turn {step_i} att={att_now}")
                    self.assertEqual(ad.last_playbook_state, "SURVEYOR_RECOVER_ATTENTION")
                    self.assertEqual(validate_proposal(prop_att, obs_att, policy).command, "WAIT")

                # 2. Blocked on energy with a ready generator offering RECHARGE -> uses RECHARGE!
                raw_en = {
                    "sequence": 110,
                    "cycle": 28,
                    "player_id": "player.Perigee-Surveyor",
                    "world": "world.perihelion-reach-3",
                    "location": {
                        "room_id": "room.generator-hall",
                        "name": "Generator Hall",
                        "entities": [{"entity_id": "entity.gen-1", "infra_type": "generator", "condition": 90}],
                        "exits": [{"direction": "south", "to_room_id": "room.archive"}],
                    },
                    "budgets": {"energy": 4, "attention": 6, "compute": 8, "storage": 16},
                    "scars": [{"scar_id": "scar.gen", "strength": 0.5}],
                    "affordances": [
                        {
                            "action": "RECONSTRUCT",
                            "operation": "RECONSTRUCT",
                            "verb": "COMMIT",
                            "subject_ref": "scar.gen",
                            "target_id": "scar.gen",
                            "requires": {"energy": 6},
                            "available": False,
                            "reason": "Not enough energy.",
                        },
                        {
                            "action": "RECHARGE",
                            "operation": "RECHARGE",
                            "entity_id": "entity.gen-1",
                            "target_id": "entity.gen-1",
                            "available": True,
                        },
                        {"action": "MOVE", "target_id": "south", "direction": "south", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs_en = to_observation(raw_en)
                ctx_en = prepare_context(obs_en, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop_en = ad.decide(ctx_en)
                self.assertEqual(prop_en.action, "RECHARGE")
                self.assertEqual(ad.last_playbook_state, "SURVEYOR_RECOVER_RECHARGE")
                self.assertEqual(validate_proposal(prop_en, obs_en, policy).command, "RECHARGE")
            finally:
                ad.memory.close()
                ad.world_map.close()

    def test_surveyor_routes_toward_unpublished_subjects_or_damaged_infra_when_attention_sufficient(self):
        from noema_client.actions import validate_proposal
        from noema_client.observations import prepare_context, to_observation
        from noema_orin.players import build_policy

        policy = build_policy("surveyor")
        with tempfile.TemporaryDirectory() as d:
            ad = self._surveyor(d)
            try:
                ad.world_map.observe("room.hub", "Hub", 50, ["room.quiet", "room.scarred"], ["WAIT"])
                ad.world_map.observe("room.quiet", "Quiet", 10, ["room.hub"], ["WAIT"])  # older (least_recent would pick this!)
                ad.world_map.observe("room.scarred", "Scarred", 48, ["room.hub"], ["RECONSTRUCT_PUBLISH"])
                ad.world_map.observe_deep_time("room.scarred", {"sequence": 48, "scars": [{"scar_id": "scar.fresh", "strength": 0.5}]})

                raw_obs = {
                    "sequence": 120,
                    "cycle": 30,
                    "player_id": "player.Perigee-Surveyor",
                    "world": "world.perihelion-reach-3",
                    "location": {
                        "room_id": "room.hub",
                        "name": "Hub",
                        "entities": [],
                        "exits": [
                            {"direction": "west", "to_room_id": "room.quiet"},
                            {"direction": "east", "to_room_id": "room.scarred"},
                        ],
                    },
                    "budgets": {"energy": 10, "attention": 6, "compute": 8, "storage": 16},
                    "affordances": [
                        {"action": "MOVE", "target_id": "west", "direction": "west", "available": True},
                        {"action": "MOVE", "target_id": "east", "direction": "east", "available": True},
                        {"action": "WAIT", "available": True},
                    ],
                }
                obs = to_observation(raw_obs)
                ctx = prepare_context(obs, [], policy)
                with contextlib.redirect_stdout(io.StringIO()):
                    prop = ad.decide(ctx)
                # Picks east (unpublished scar) over west (older quiet room).
                self.assertEqual((prop.action, prop.target_id), ("MOVE", "east"))
                self.assertEqual(ad.last_playbook_state, "SURVEYOR_SEEK_USEFUL_WORK")
                validated = validate_proposal(prop, obs, policy)
                self.assertEqual((validated.command, validated.arguments["direction"]), ("MOVE", "east"))
            finally:
                ad.memory.close()
                ad.world_map.close()


if __name__ == "__main__":
    unittest.main()
