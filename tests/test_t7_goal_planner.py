"""T-7 (#400, v1 SPEC R6): the GoalPlanner proposes the next goal at a goal boundary; a validator gates it.

- The catalog is derived from the agenda goal kinds each role's refresh() creates and the charter objectives.
- A proposal is {goal_id, target, steps, cites, reason_code}. Any rule broken -> rejected, and today's
  deterministic AgendaManager selection stands.
- Proposals are private: mind/goal_proposals.jsonl, mode 0600, size-bounded. Only counts leave the mind.
"""
from __future__ import annotations

import importlib.util
import json
import re
import stat
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock

from noema_orin.agenda import MAX_AGENDA_STEPS, ROLE_GOAL_KINDS, AgendaManager, AgendaStep
from noema_orin.goal_planner import (
    CATALOG_VERSION, FACT_MAX_AGE_SEQS, LOG_MAX_BYTES, LOG_NAME, MAX_CITES, MAX_STEPS, ROLE_STEPS, RULES, GoalPlanner, GoalProposal,
    catalog, from_env, goal_schema, observation_cite, validate,
)
from noema_orin.grounded_speech import Fact

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
SRC = Path(__file__).resolve().parents[1] / "src" / "noema_orin"
SEQ = 1000
FRESH = Fact("f11", "The relay infra.relay-7 in room.archive is damaged.", SEQ - 10)
STALE = Fact("f12", "The conduit infra.conduit-2 was damaged.", SEQ - FACT_MAX_AGE_SEQS - 1)
UNDATED = Fact("f13", "Someone mentioned infra.pump-1.", None)
FACTS = [FRESH, STALE, UNDATED]
CANONICAL = {
    "self": "player.Rivet-Custodian", "sequence": SEQ, "cycle": 24665,
    "location": {"room_id": "room.civic-exchange", "exits": [{"direction": "down", "to_room_id": "room.archive"}],
                 "entities": [{"entity_id": "infra.relay-3", "entity_type": "INFRASTRUCTURE"}]},
    "resources": {"energy": 3, "attention": 8, "storage": 16},
    "affordances": [{"action": "REPAIR", "available": False, "target_id": "infra.relay-3", "reason": "materials"}],
}
OBS = observation_cite(CANONICAL)


def _raw(**kw):
    base = {"goal_id": "REPAIR_INFRA", "target": {"id": "infra.relay-3"}, "steps": ["EQUIPMENT_UPKEEP"],
            "cites": [OBS], "reason_code": "role_work"}
    base.update(kw)
    return {k: v for k, v in base.items() if v is not None}


def _validate(raw, **kw):
    kw.setdefault("role", "custodian")
    kw.setdefault("facts", FACTS)
    kw.setdefault("current_seq", SEQ)
    kw.setdefault("canonical", CANONICAL)
    return validate(raw, **kw)


class CatalogTests(unittest.TestCase):
    def test_derived_from_goal_kinds_and_charter_objectives(self):
        cat = catalog("custodian")
        self.assertEqual(set(cat), {"REPAIR_INFRA", "CRAFT_FOR_FLEET"})
        self.assertEqual(cat["REPAIR_INFRA"].target, "entity")
        self.assertIn("serviceability", cat["REPAIR_INFRA"].objectives)
        self.assertIsNone(cat["CRAFT_FOR_FLEET"].target)
        self.assertEqual(catalog("archivist")["INSPECT_SCAR"].target, "room")

    def test_every_role_goal_is_allowed_for_that_role(self):
        from noema_orin.roles import role_for

        for role in ROLE_GOAL_KINDS:
            allow = set(role_for(role)["allow"])
            for spec in catalog(role).values():
                self.assertTrue(set(spec.verbs) & allow, (role, spec.goal_id))
                self.assertIn(spec.goal_id, ROLE_GOAL_KINDS[role])

    def test_no_catalog_for_maintenance_or_unknown(self):
        self.assertEqual(catalog("maintenance"), {})
        self.assertEqual(catalog("nobody"), {})


class DriftTests(unittest.TestCase):
    def test_role_goal_kinds_match_what_refresh_creates(self):
        class Map:
            def active_claims(self, *_a, **_k):
                return []

            def shared_work(self, *_a, **_k):
                return [{"room_id": "room.a", "target_id": "infra.x", "condition": 40}]

            def scarred_rooms(self, **_k):
                return ["room.b"]

        for role, kinds in ROLE_GOAL_KINDS.items():
            mgr = AgendaManager()
            steps = mgr.refresh(role=role, canonical={"location": {"room_id": "room.a"}}, world_map=Map(),
                                traits={}, current_seq=SEQ)
            self.assertEqual({s.goal_kind for s in steps}, set(kinds), role)

    def test_every_known_step_is_a_playbook_state(self):
        sources = {p.stem: p.read_text() for p in (SRC / "playbooks").glob("*.py")}
        for role, steps in ROLE_STEPS.items():
            for step in steps:
                self.assertTrue(any(f'"{step}"' in sources[f] for f in ("common", role)), (role, step))


class SchemaTests(unittest.TestCase):
    def test_enums_are_pinned(self):
        fmt = goal_schema(["REPAIR_INFRA"], ["SCAR_ATTEST"], ["f11", OBS])
        self.assertEqual(fmt["type"], "json_schema")
        body = fmt["json_schema"]["schema"]
        self.assertIs(body["additionalProperties"], False)
        self.assertEqual(body["properties"]["goal_id"]["enum"], ["REPAIR_INFRA"])
        self.assertEqual(body["properties"]["steps"]["items"]["enum"], ["SCAR_ATTEST"])
        self.assertEqual(body["properties"]["steps"]["maxItems"], MAX_STEPS)
        self.assertEqual(body["properties"]["cites"]["items"]["enum"], ["f11", OBS])
        self.assertEqual(body["properties"]["cites"]["maxItems"], MAX_CITES)
        from noema_orin.reason_codes import REASON_CODES

        self.assertEqual(body["properties"]["reason_code"]["enum"], list(REASON_CODES))


class ValidatorTests(unittest.TestCase):
    def test_valid_proposal(self):
        got, rule = _validate(_raw())
        self.assertIsNone(rule)
        self.assertEqual(got, GoalProposal("REPAIR_INFRA", "room.civic-exchange", "infra.relay-3",
                                           ("EQUIPMENT_UPKEEP",), (OBS,), "role_work"))

    def test_a_target_named_in_a_cited_fact_is_grounded(self):
        got, rule = _validate(_raw(target={"id": "infra.relay-7", "room": "room.archive"}, cites=["f11"]))
        self.assertIsNone(rule)
        self.assertEqual((got.target_room, got.target_id), ("room.archive", "infra.relay-7"))

    def test_a_fixed_room_goal_takes_its_default_room(self):
        got, rule = _validate(_raw(goal_id="CRAFT_FOR_FLEET", target={"room": "room.elsewhere"}))
        self.assertIsNone(rule)
        self.assertEqual((got.target_room, got.target_id), ("room.civic-exchange", None))

    def test_rule_shape(self):
        for raw in (None, "x", {}, _raw(steps="EQUIPMENT_UPKEEP"), _raw(steps=[]), _raw(cites=[]),
                    _raw(steps=["SCAR_ATTEST"] * (MAX_STEPS + 1)), _raw(cites=[OBS] * (MAX_CITES + 1)),
                    _raw(target="infra.relay-3"), _raw(goal_id=7), _raw(steps=[3])):
            with self.subTest(raw=raw):
                self.assertEqual(_validate(raw), (None, "shape"))

    def test_extra_keys_are_ignored(self):
        got, rule = _validate({**_raw(), "why": "free text"})
        self.assertIsNone(rule)
        self.assertEqual(got.goal_id, "REPAIR_INFRA")

    def test_rule_unknown_goal(self):
        self.assertEqual(_validate(_raw(goal_id="BUILD_EMPIRE")), (None, "unknown_goal"))

    def test_rule_role_not_allowed(self):
        self.assertEqual(_validate(_raw(goal_id="HERALD_DIGEST")), (None, "role_not_allowed"))

    def test_rule_missing_target(self):
        self.assertEqual(_validate(_raw(target=None)), (None, "missing_target"))
        self.assertEqual(_validate(_raw(target={"room": "room.archive"})), (None, "missing_target"))

    def test_rule_unknown_target(self):
        self.assertEqual(_validate(_raw(target={"id": "infra.nowhere"})), (None, "unknown_target"))
        self.assertEqual(_validate(_raw(target={"id": "bad id!"})), (None, "unknown_target"))

    def test_rule_unknown_step(self):
        self.assertEqual(_validate(_raw(steps=["FLY"])), (None, "unknown_step"))
        self.assertEqual(_validate(_raw(steps=["PUBLISH_NOTICE"])), (None, "unknown_step"), "a speaker step")

    def test_rule_bad_cite(self):
        self.assertEqual(_validate(_raw(cites=["f999"])), (None, "bad_cite"), "no such fact")
        self.assertEqual(_validate(_raw(cites=["o999"])), (None, "bad_cite"), "not this observation")

    def test_rule_stale_cite(self):
        self.assertEqual(_validate(_raw(cites=["f12"])), (None, "stale_cite"))
        self.assertEqual(_validate(_raw(cites=["f13"])), (None, "stale_cite"), "an undated fact proves nothing fresh")

    def test_rule_reason_code(self):
        self.assertEqual(_validate(_raw(reason_code="because")), (None, "reason_code"))

    def test_rule_duplicate_pending(self):
        pending = AgendaStep(goal_kind="REPAIR_INFRA", target_room="room.civic-exchange", target_id="infra.relay-3")
        self.assertEqual(_validate(_raw(), agenda_steps=[pending]), (None, "duplicate_pending"))
        done = AgendaStep(goal_kind="REPAIR_INFRA", target_room="room.civic-exchange", target_id="infra.relay-3",
                          status="done")
        self.assertIsNone(_validate(_raw(), agenda_steps=[done])[1], "a finished goal is not pending")
        self.assertEqual(_validate(_raw(), is_pending=lambda goal, target: target == "infra.relay-3"),
                         (None, "duplicate_pending"), "a one-shot still unsettled in the journal")

    def test_every_rule_is_named(self):
        self.assertEqual(set(RULES), {"shape", "unknown_goal", "role_not_allowed", "missing_target", "unknown_target",
                                      "unknown_step", "bad_cite", "stale_cite", "reason_code", "duplicate_pending"})


class AdoptTests(unittest.TestCase):
    def _step(self, kind, status="pending", seq=SEQ):
        return AgendaStep(goal_kind=kind, target_room="room." + kind.lower(), created_seq=seq, expires_seq=seq + 40,
                          status=status)

    def test_adopted_goal_goes_first_and_becomes_active(self):
        mgr = AgendaManager(steps=[self._step("CRAFT_FOR_FLEET", "done")])
        planned = self._step("REPAIR_INFRA")
        self.assertTrue(mgr.adopt(planned, current_seq=SEQ))
        self.assertIs(mgr.steps[0], planned)
        self.assertEqual(planned.status, "active")

    def test_never_duplicates_or_evicts_unfinished_work(self):
        mgr = AgendaManager(steps=[self._step("REPAIR_INFRA")])
        self.assertFalse(mgr.adopt(self._step("REPAIR_INFRA"), current_seq=SEQ))
        full = AgendaManager(steps=[self._step(f"K{i}") for i in range(MAX_AGENDA_STEPS)])
        self.assertFalse(full.adopt(self._step("REPAIR_INFRA"), current_seq=SEQ))

    def test_drops_optional_history_but_keeps_a_dependency(self):
        old = [self._step(f"OLD{i}", "done", seq=SEQ - 10 + i) for i in range(3)]
        child = AgendaStep(goal_kind="CHILD", created_seq=SEQ, expires_seq=SEQ + 40, depends_on=[old[0].step_id])
        mgr = AgendaManager(steps=[child, *old, self._step("X")])
        self.assertTrue(mgr.adopt(self._step("REPAIR_INFRA"), current_seq=SEQ))
        ids = {s.step_id for s in mgr.steps}
        self.assertIn(old[0].step_id, ids, "a prerequisite record stays")
        self.assertEqual(len(mgr.steps), MAX_AGENDA_STEPS)
        self.assertNotIn(old[1].step_id, ids, "the oldest optional record goes")


class _Adapter(types.SimpleNamespace):
    def _chat(self, system, user, num_predict=400, tier=None, *, response_format=None):
        self.calls.append({"class": getattr(self, "_inference_class", None), "num_predict": num_predict,
                           "format": response_format, "user": json.loads(user), "system": system})
        self._last_local = True
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class PlannerTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.memory import Memory

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mind = Path(self.tmp.name)
        self.mem = Memory(self.mind)
        for text, seq in ((FRESH.text, FRESH.seq), (STALE.text, STALE.seq)):
            self.mem.db.execute("INSERT INTO facts(sequence, room, kind, text, source_sequence, stale) "
                                "VALUES (?, 'room.archive', 'consequence', ?, ?, 0)", (seq, text, seq))
        self.mem.db.commit()
        rows = dict(self.mem.db.execute("SELECT text, id FROM facts").fetchall())
        self.fresh_id, self.stale_id = f"f{rows[FRESH.text]}", f"f{rows[STALE.text]}"
        self.mgr = AgendaManager()
        self.planner = GoalPlanner(self.mind)

    def _adapter(self, reply):
        return _Adapter(calls=[], reply=reply, memory=self.mem, system="Role: custodian.", world_map=None,
                        outcome_journal=None, _last_local=False, _last_local_s1=False, _last_remote=False)

    def _propose(self, reply, role="custodian"):
        ad = self._adapter(reply)
        step = self.planner.propose(ad, CANONICAL, self.mgr, role=role, seq=SEQ)
        return ad, step

    def test_accepted_goal_enters_the_agenda_and_is_logged_privately(self):
        ad, step = self._propose(_raw(cites=[self.fresh_id], target={"id": "infra.relay-7", "room": "room.archive"}))
        self.assertIsNotNone(step)
        self.assertIs(self.mgr.steps[0], step)
        self.assertEqual((step.goal_kind, step.target_room, step.target_id), ("REPAIR_INFRA", "room.archive",
                                                                            "infra.relay-7"))
        call = ad.calls[0]
        self.assertEqual((call["class"], call["num_predict"]), ("goal", 400))
        body = call["format"]["json_schema"]["schema"]
        self.assertEqual(body["properties"]["cites"]["items"]["enum"], [self.fresh_id, OBS], "stale facts never offered")
        self.assertEqual(set(body["properties"]["goal_id"]["enum"]), {"REPAIR_INFRA", "CRAFT_FOR_FLEET"})
        self.assertEqual([f["id"] for f in call["user"]["facts"]], [self.fresh_id])
        self.assertEqual(call["user"]["facts"][0]["age"], 10)
        self.assertFalse(ad._last_local, "the turn's own model flags are restored")
        self.assertIsNone(getattr(ad, "_inference_class", None))
        self.assertEqual(self.planner.counts, {"accepted": 1})
        path = self.mind / LOG_NAME
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        row = json.loads(path.read_text().splitlines()[-1])
        self.assertEqual((row["decision"], row["goal_id"], row["cites"]), ("accepted", "REPAIR_INFRA", [self.fresh_id]))
        self.assertNotIn("system", row)
        self.assertNotIn("prompt", row)

    def test_rejected_goal_leaves_the_agenda_to_the_deterministic_selection(self):
        _ad, step = self._propose(_raw(steps=["FLY"]))
        self.assertIsNone(step)
        self.assertEqual(self.mgr.steps, [])
        self.assertEqual(self.planner.counts, {"rejected:unknown_step": 1})
        row = json.loads((self.mind / LOG_NAME).read_text().splitlines()[-1])
        self.assertEqual((row["decision"], row["rule"]), ("rejected", "unknown_step"))

    def test_scheduler_abstain_and_errors_change_nothing(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        for reply, key in ((SchedulerAbstain("queued", "goal"), "abstained"), (OSError("down"), "error"),
                           ({}, "no_reply")):
            with self.subTest(key=key):
                _ad, step = self._propose(reply)
                self.assertIsNone(step)
                self.assertEqual(self.mgr.steps, [])
                self.assertEqual(self.planner.counts.get(key), 1)

    def test_no_catalog_means_no_call(self):
        ad, step = self._propose(_raw(), role="maintenance")
        self.assertIsNone(step)
        self.assertEqual(ad.calls, [])

    def test_the_log_stays_bounded(self):
        path = self.mind / LOG_NAME
        path.write_text("x" * (LOG_MAX_BYTES + 10) + "\n")
        path.chmod(0o600)
        self._propose(_raw(steps=["FLY"]))
        self.assertLessEqual(path.stat().st_size, LOG_MAX_BYTES)
        self.assertEqual(json.loads(path.read_text().splitlines()[-1])["rule"], "unknown_step")


class ValidityTests(unittest.TestCase):
    """The R9 rubric's GoalProposal validity rate, from the private log (T-9 reads it)."""

    def test_not_computable_without_a_model_answer(self):
        from noema_orin.goal_planner import proposal_validity

        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(proposal_validity(d)["status"], "NOT_COMPUTABLE")
            planner = GoalPlanner(Path(d))
            for decision in ("no_reply", "abstained", "error"):
                planner._log({"decision": decision})
            out = proposal_validity(d)
        self.assertEqual((out["status"], out["reason"], out["no_answer"]), ("NOT_COMPUTABLE", "no_model_answers", 3))

    def test_rate_counts_model_answers_only(self):
        from noema_orin.goal_planner import proposal_validity

        with tempfile.TemporaryDirectory() as d:
            planner = GoalPlanner(Path(d))
            rows = [{"decision": "accepted"}, {"decision": "not_adopted"}, {"decision": "rejected", "rule": "stale_cite"},
                    {"decision": "rejected", "rule": "stale_cite"}, {"decision": "no_reply"}]
            for row in rows:
                planner._log(row)
            (Path(d) / LOG_NAME).open("a").write("not json\n")
            out = proposal_validity(d)
        self.assertEqual(out, {"status": "OBSERVED", "label": "TELEMETRY", "value": 0.5, "answers": 4, "valid": 2,
                               "accepted": 1, "rejected": {"stale_cite": 2}, "no_answer": 1,
                               "catalog_version": CATALOG_VERSION})


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.planner = GoalPlanner(Path(tempfile.mkdtemp()))
        self.planner.propose = Mock(return_value=None)

    def _maybe(self, mgr, turn):
        return self.planner.maybe_plan(object(), CANONICAL, mgr, role="custodian", seq=SEQ, turn=turn)

    def test_plans_on_an_empty_agenda_then_waits_out_the_cooldown(self):
        mgr = AgendaManager()
        self._maybe(mgr, 0)
        self._maybe(mgr, 3)
        self.assertEqual(self.planner.propose.call_count, 1, "an empty agenda is a boundary, but not every turn")
        self._maybe(mgr, 10)
        self.assertEqual(self.planner.propose.call_count, 2)

    def test_an_active_goal_is_not_a_boundary_until_one_ends(self):
        step = AgendaStep(goal_kind="REPAIR_INFRA", created_seq=SEQ, expires_seq=SEQ + 40)
        mgr = AgendaManager(steps=[step, AgendaStep(goal_kind="CRAFT_FOR_FLEET", created_seq=SEQ, expires_seq=SEQ + 40)])
        self._maybe(mgr, 0)
        self.assertEqual(self.planner.propose.call_count, 0)
        step.status = "done"
        self._maybe(mgr, 1)
        self.assertEqual(self.planner.propose.call_count, 1, "a goal completing is a boundary, even in the cooldown")

    def test_an_unverified_binding_is_skipped(self):
        mgr = AgendaManager(binding={"world_id": "w", "player_id": "p", "genesis_id": "g", "role": "custodian"})
        self._maybe(mgr, 0)
        self.assertEqual(self.planner.propose.call_count, 0)


class FlagTests(unittest.TestCase):
    def test_off_by_default(self):
        # D-138: by default the planner only captures boundaries (test_t9_goal_replay); it asks a model only when on.
        self.assertFalse(from_env({}, "/tmp/x").ask)
        self.assertFalse(from_env({"NOEMA_GOAL_PLANNER": "0"}, "/tmp/x").ask)
        self.assertIsInstance(from_env({"NOEMA_GOAL_PLANNER": "1"}, "/tmp/x"), GoalPlanner)
        self.assertTrue(from_env({"NOEMA_GOAL_PLANNER": "1"}, "/tmp/x").ask)


@unittest.skipUnless(_HAS_CLIENT, "needs noema_client")
class AdapterTests(unittest.TestCase):
    def test_plan_asks_the_planner_before_the_deterministic_refresh(self):
        from noema_orin.orin_adapter import OrinAdapter

        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        self.assertIsNone(a.goal_planner, "off unless players.py attaches one")
        a.agenda_manager = AgendaManager()
        order = []
        a.goal_planner = Mock()
        a.goal_planner.maybe_plan.side_effect = lambda *x, **k: order.append("plan")
        refresh = a.agenda_manager.refresh
        a.agenda_manager.refresh = lambda **k: order.append("refresh") or refresh(**k)
        a.health = types.SimpleNamespace(role="m03-custodian")
        a._plan({"canonical": CANONICAL}, [])
        self.assertEqual(order[:2], ["plan", "refresh"])
        kwargs = a.goal_planner.maybe_plan.call_args.kwargs
        self.assertEqual((kwargs["role"], kwargs["seq"]), ("custodian", SEQ))

    def test_phase2_never_asks(self):
        from noema_orin.orin_adapter import OrinAdapter

        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        a.agenda_manager, a.goal_planner, a.phase2_enabled = AgendaManager(), Mock(), True
        try:
            a._plan({"canonical": CANONICAL}, [])
        except Exception:
            pass  # phase 2 needs far more state; only the planner call matters here
        a.goal_planner.maybe_plan.assert_not_called()


class PrivacyTests(unittest.TestCase):
    def test_ids_are_bounded_identifiers(self):
        self.assertTrue(re.fullmatch(r"o\d+", OBS))


if __name__ == "__main__":
    unittest.main()
