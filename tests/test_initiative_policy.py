"""Selection uses only overlapping personal observations and paid receipts."""
from copy import deepcopy
import importlib.util
import json
import unittest

if __package__:
    from .test_annex_policy import add_exit, packet, survey
    from .test_relief_policy import receipt
else:
    from test_annex_policy import add_exit, packet, survey
    from test_relief_policy import receipt


def resident(actor="player.A", people=("player.A", "player.B", "player.C"), stock=11, project=False):
    data = packet("resident")
    obs = data["observation"]
    obs["player_id"] = actor
    obs["players_here"] = [dict(player_id=p) for p in reversed(people) if p != actor]
    obs["location"]["entities"][0]["stock_amount"] = stock
    if project:
        obs["location"]["entities"].append(dict(entity_id="project.deck", label="annex gantry", entity_type="PROJECT"))
        obs["affordances"].append(dict(action="BUILD", verb="BUILD", operation="BUILD_CONTRIBUTE",
            target_id="project.deck", target_label="annex gantry", player_id="player.A", direction="up",
            available=False, reason="You do not have materials in hold.", requires=dict(energy=2, compute=1, storage=1)))
    else:
        survey(data)
    return data


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires SDK")
class InitiativeTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.initiative_policy import decide
        self.choose = decide

    def test_one_surveys_only_under_local_need(self):
        from noema_client.policy import ClientPolicy
        can_survey = ClientPolicy(allowed_actions=["SURVEY_SITE"]).permits("SURVEY_SITE")
        for stock in (8.99, 9, 14.9, 15):
            decisions = [self.choose(resident("player."+p, stock=stock)) for p in "CBA"]
            expected = 1 if can_survey and 9 <= stock < 15 else 0
            self.assertEqual(sum(bool(d["proposal"]) for d in decisions), expected)
            if expected:
                self.assertEqual(decisions[-1]["proposal"]["arguments"]["operation"], "SURVEY_SITE")
                self.assertEqual(decisions[-1]["memory"]["phase"], "architect")
        self.assertIsNone(self.choose(resident(people=("player.A", "player.C"), stock=9))["proposal"])

    def test_resident_never_acts_on_bad_presence_or_host_assignment(self):
        for presence in [[], None, ["claim"], [{"player_id": "player.A"}],
                         [{"player_id": "player.C"}]*2, [{"player_id": "player.C"}, {}]]:
            p = resident()
            p["observation"]["players_here"] = presence
            self.assertIsNone(self.choose(p)["proposal"])
        self.assertIsNone(self.choose(dict(resident(), role="architect"))["proposal"])

    def test_fallback_builder_only_after_preferred_leaves(self):
        previous = self.choose(resident("player.C", project=True))
        self.assertIsNone(previous["proposal"])
        group = ("player.A", "player.C")
        p = resident("player.C", people=group, project=True, stock=1)
        p["observation"].update(sequence=5, cycle=1)
        result = self.choose(dict(p, memory=previous["memory"]))
        self.assertEqual(result["proposal"]["arguments"]["amount"], 1)
        self.assertEqual(result["memory"]["phase"], "builder")
        self.assertIsNone(self.choose(resident("player.A", people=group, project=True))["proposal"])
        self.assertEqual(self.choose(dict(p, memory=result["memory"]))["reason"], "pending")

    def test_handoff_requires_same_room_and_link_even_after_return(self):
        p = resident("player.C")
        obs = p["observation"]
        add_exit(obs)
        ready = self.choose(p)
        self.assertEqual(ready["reason"], "workshop_ready")
        for key, value in [("two_way", False), ("to_room_id", "room.wrong"), ("to_room_name", "An Annex")]:
            changed = deepcopy(p)
            changed["observation"]["location"]["exits"][0][key] = value
            self.assertNotEqual(self.choose(dict(changed, memory=ready["memory"]))["reason"], "workshop_ready")
        obs["location"]["room_id"] = "room.other"
        away = self.choose(dict(p, memory=ready["memory"]))
        self.assertNotEqual(away["reason"], "workshop_ready")
        obs["location"]["room_id"] = "room.hub"
        obs["sequence"] = 12
        self.assertEqual(self.choose(dict(p, memory=away["memory"]))["reason"], "workshop_ready")

    def test_verified_builder_chooses_new_steward_goal(self):
        p = resident("player.B", stock=6, project=True)
        gather = self.choose(p)
        obs = p["observation"]
        obs.update(sequence=6, material_lots=[dict(amount=1)], budgets=dict(energy=78, compute=63, storage=15))
        obs["location"]["entities"][0]["stock_amount"] = 5
        obs["affordances"][-1].update(available=True, reason=None)
        result = receipt(gather, deepcopy(obs), [
            ("BUDGET_CONSUMED", dict(player_id="player.B", cost_paid=dict(energy=2, compute=1), reason="HARVEST")),
            ("RESOURCE_TRANSFER", dict(kind="harvest", resource="materials", from_id="entity.cache",
                                       to_id="player.B", amount=1)),
            ("ENTITY_UPDATE", dict(entity_id="entity.cache", operation="HARVEST", field="stock_amount"))])
        for case in ("rank", "owner"):
            interrupted = deepcopy(p)
            if case == "rank":
                interrupted["observation"]["players_here"].append(dict(player_id="player.A1"))
            else:
                interrupted["observation"]["affordances"][-1]["player_id"] = "player.new"
            held = self.choose(dict(interrupted, memory=gather["memory"], outcome=result))
            self.assertIsNone(held["proposal"])
            self.assertEqual(held["memory"]["active"]["loaded"], 1)
            self.assertNotIn("pending", held["memory"]["active"])
        assist = self.choose(dict(p, memory=gather["memory"], outcome=result))
        self.assertEqual(assist["reason"], "build_contribute")
        obs.update(sequence=9, material_lots=[], budgets=dict(energy=76, compute=62, storage=16))
        obs["affordances"].pop()
        add_exit(obs)
        commission = receipt(assist, deepcopy(obs), [
            ("BUDGET_CONSUMED", dict(player_id="player.B", reason="BUILD_CONTRIBUTE",
                                     cost_paid=dict(energy=2, compute=1, storage=1))),
            ("ENTITY_UPDATE", dict(operation="BUILD_CONTRIBUTE", entity_id="project.deck", actor_id="player.B",
                                   room_id="room.hub", completed=True, set=dict(in_progress=False))),
            ("ROOM_COMMISSIONED", dict(actor_id="player.B", project_id="project.deck", direction="up",
                                       room_id="room.deck", parent_room_id="room.hub"))])
        memory = json.loads(json.dumps(assist["memory"]))
        for bad in [dict(commission, settled=False), dict(commission, events=commission["events"][:-1])]:
            blocked = self.choose(dict(p, memory=memory, outcome=bad))
            self.assertIsNone(blocked["proposal"])
            self.assertEqual(blocked["memory"], memory)
        follow = self.choose(dict(p, memory=memory, outcome=commission))
        self.assertEqual(follow["memory"]["phase"], "steward")
        self.assertEqual(follow["memory"]["active"]["scope"][-2:], ["player.B", "steward"])
        self.assertEqual(follow["proposal"]["arguments"]["amount"], 3)
        self.assertTrue(any(e["status"] == "commissioned" and e["sequence"] == 9 for e in follow["memory"]["history"]))
        for patch in (dict(genesis_id="elsewhere"), dict(world_id="other")):
            self.assertIsNone(self.choose(dict(p, memory=follow["memory"], **patch))["proposal"])

    def test_rejection_and_scope_drift_prevent_automatic_retry(self):
        from noema_client.policy import ClientPolicy
        first = self.choose(resident())
        if not ClientPolicy(allowed_actions=["SURVEY_SITE"]).permits("SURVEY_SITE"):
            self.assertIsNone(first["proposal"])
            self.assertNotIn("request_id", first)
            self.assertEqual(first["reason"], "invalid_input")
            self.assertEqual(first["memory"]["phase"], "observing")
            return
        for changed in [dict(resident(), world_id="other"), resident("player.B")]:
            held = self.choose(dict(changed, memory=first["memory"]))
            self.assertEqual(held["reason"], "scope_conflict")
            self.assertEqual(held["memory"], first["memory"])
        rejection = dict(request_id=first["request_id"], ok=False, settled=False)
        denied = self.choose(dict(resident(), memory=first["memory"], outcome=rejection))
        self.assertEqual(denied["memory"]["history"][-1]["status"], "rejected")
        self.assertEqual(self.choose(dict(resident(), memory=denied["memory"]))["reason"], "rejected")

    def test_conflicting_site_or_ambiguous_material_evidence_blocks_survey(self):
        for case in ("stock", "site", "project"):
            data = resident(stock=9)
            obs = data["observation"]
            if case == "stock":
                obs["location"]["entities"][0]["stock_amount"] = 5
                obs["location"]["entities"].append(deepcopy(obs["location"]["entities"][0]))
                obs["location"]["entities"].append(dict(entity_id="entity.other", harvestable=True,
                                                       stock_resource="materials", stock_amount=4))
            elif case == "site":
                obs["affordances"].append(dict(obs["affordances"][1], target_id="site.other", available=False))
            else:
                obs["location"]["entities"].append(dict(
                    entity_id="project.unfinished", label="annex gantry", entity_type="PROJECT"))
            self.assertIsNone(self.choose(data)["proposal"], case)

    def _observe(self, data, cycle, seq, old=None):
        data["observation"].update(cycle=cycle, sequence=seq)
        memory = json.loads(json.dumps(old["memory"])) if old else None
        return self.choose(dict(data, memory=memory))

    def test_each_visible_candidate_has_one_distinct_window_before_final_reserve(self):
        people = tuple("player."+a for a in "ABCDE")
        for rank, actor in enumerate(people[1:]):
            p = resident(actor, people=people, project=True)
            result = None
            for offset in range(2*rank+1):
                for tick in range(2):
                    result = self._observe(p, 7+offset, 3+2*offset+tick, result)
                    expected = people[1+offset//2]
                    self.assertEqual(result["memory"]["evidence"]["selected"], expected)
                    if offset == 2*rank:
                        self.assertEqual(result["proposal"]["arguments"]["amount"], 1)
                        self.assertEqual(result["memory"]["relay"]["first_seen"], 7)
                        self.assertEqual(result["memory"]["history"][-1]["evidence"]["selected"], actor)
                        self.assertEqual(self._observe(p, 8+offset, 30, result)["reason"], "pending")
                        break
                    self.assertIsNone(result["proposal"])

    def test_third_candidate_restarts_after_gap_or_change_outside_first_pair(self):
        for case in ("roster", "gap", "target"):
            p = resident("player.D", people=tuple("player."+a for a in "ABCDE"), project=True)
            result = None
            for cycle in range(3):
                result = self._observe(p,cycle,cycle+2,result)
            if case == "roster":
                p["observation"]["players_here"][0]["player_id"] = "player.F"
            if case == "target":
                p["observation"]["location"]["entities"][-1]["condition"] = 72
            start = 4 if case == "gap" else 3
            for cycle in range(start,start+4):
                result = self._observe(p,cycle,cycle+2,result)
                self.assertIsNone(result["proposal"])
                self.assertEqual(result["memory"]["relay"]["first_seen"],start)

    def test_late_reserve_cannot_race_a_later_candidate(self):
        p = resident("player.C", people=tuple("player."+a for a in "ABCD"), project=True)
        result = self._observe(p,0,3)
        for cycle in range(2,12):
            # Reordering the same people must not restart the clock.
            p["observation"]["players_here"].reverse()
            result = self._observe(p,cycle,cycle+3,result)
            self.assertIsNone(result["proposal"])
            relay = result["memory"]["relay"]
            self.assertEqual((relay["earliest"],relay["first_seen"]),(0,2))
            self.assertEqual(len(relay["roster"]),64)
            if cycle >= 6:
                self.assertEqual(result["memory"]["evidence"]["selected"],"player.D")

    def test_legacy_pair_cannot_authorize_unobserved_successors(self):
        p = resident("player.D", people=tuple("player."+a for a in "ABCD"), project=True)
        result = self._observe(p,0,3)
        for cycle in range(1,4):
            result = self._observe(p,cycle,cycle+3,result)
        relay = result["memory"]["relay"]
        del relay["earliest"], relay["roster"]
        for cycle in range(4,8):
            result = self._observe(p,cycle,cycle+3,result)
            self.assertIsNone(result["proposal"])
            self.assertEqual(result["memory"]["relay"]["first_seen"],4)
        self.assertEqual(self._observe(p,8,11,result)["reason"],"harvest")

    def test_relay_restarts_only_on_consistent_consecutive_observations(self):
        for case in ("condition", "project", "owner", "rank", "offer", "away", "gap", "ambiguous", "completed"):
            p = resident("player.C", project=True)
            first = self._observe(p, 0, 3)
            middle = deepcopy(p)
            obs = middle["observation"]
            project = obs["location"]["entities"][-1]
            offer = obs["affordances"][-1]
            if case == "condition":
                project["condition"] = 80
            elif case == "project":
                project["entity_id"] = offer["target_id"] = "project.new"
            elif case == "owner":
                offer["player_id"] = "player.Z"
            elif case == "rank":
                obs["players_here"][1]["player_id"] = "player.A1"
            elif case == "offer":
                obs["affordances"].pop()
            elif case == "away":
                obs["location"]["room_id"] = "room.other"
            elif case == "ambiguous":
                obs["location"]["entities"].append(dict(project, entity_id="project.second"))
            elif case == "completed":
                project["in_progress"] = False
            second = first if case == "gap" else self._observe(middle, 1, 4, first)
            self.assertIsNone(second["proposal"], case)
            result = self._observe(p, 2, 5, second)
            self.assertIsNone(result["proposal"], case)
            self.assertEqual(result["memory"]["relay"]["first_seen"], 2, case)

    def test_relay_rechecks_before_contribution_and_late_primary_stands_down(self):
        for actor in ("player.B", "player.C"):
            p = resident(actor, project=True)
            gather = self._observe(p, 0, 3)
            if actor == "player.C":
                gather = self._observe(p, 1, 4, gather)
                gather = self._observe(p, 2, 5, gather)
            self.assertEqual(gather["reason"], "harvest")
            obs = p["observation"]
            obs.update(sequence=8, cycle=2, material_lots=[dict(amount=1)], budgets=dict(energy=78, compute=63, storage=15))
            obs["affordances"][-1].update(available=True, reason=None)
            obs["location"]["entities"][0]["stock_amount"] -= 1
            result = receipt(gather, deepcopy(obs), [
                ("BUDGET_CONSUMED", dict(player_id=actor, cost_paid=dict(energy=2, compute=1), reason="HARVEST")),
                ("RESOURCE_TRANSFER", dict(kind="harvest", resource="materials", from_id="entity.cache",
                                           to_id=actor, amount=1)),
                ("ENTITY_UPDATE", dict(entity_id="entity.cache", operation="HARVEST", field="stock_amount"))])
            reply = self.choose(dict(p, memory=gather["memory"], outcome=result))
            if actor == "player.B":
                self.assertIsNone(reply["proposal"])
                self.assertEqual(reply["memory"]["active"]["loaded"], 1)
                self.assertIsNone(self._observe(p, 3, 9, reply)["proposal"])
                # A legacy harvest has no observations establishing a timeout.
                legacy = deepcopy(gather["memory"])
                legacy.pop("relay")
                legacy["evidence"].pop("condition")
                for condition in (None, 90):
                    if condition is not None:
                        obs["location"]["entities"][-1]["condition"] = condition
                    migrated = self.choose(dict(p, memory=legacy, outcome=result))
                    self.assertEqual(migrated["reason"], "build_contribute")
                    self.assertEqual(migrated["memory"]["evidence"]["condition"], condition)
            else:
                self.assertEqual(reply["reason"], "build_contribute")
                obs["location"]["entities"][-1]["condition"] = 70
                held = self.choose(dict(p, memory=gather["memory"], outcome=result))
                self.assertIsNone(held["proposal"])
                self.assertEqual(held["memory"]["active"]["loaded"], 1)
