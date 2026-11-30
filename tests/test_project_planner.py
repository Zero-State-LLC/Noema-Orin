"""Actual local project projection, persistence and current-menu admission."""
from types import SimpleNamespace
from noema_orin.agenda import AgendaManager, AgendaStep


def api():
    from noema_orin import project_planner
    return project_planner


def project(kind="REPAIR_INFRA", target="t", **overrides):
    goal = dict(goal_kind=kind, target_room="r", target_id=target, step_id="goal."+kind,
                created_seq=1, expires_seq=41, project={"project_id": "p."+kind},
                milestones={"work": "pending"}, resource_requirements={"energy": 2})
    goal.update(overrides)
    return {"project_id": "p."+kind, "goals": [goal], "blocked_reason": None}



import unittest
import tempfile
from pathlib import Path


class ProjectPlannerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.tmp_path = Path(self.directory.name)

    def test_projection_installs_real_goal_and_selects_one(self):
        manager = AgendaManager()
        api().install_projects(manager, [project()], 2)
        assert len(manager.steps) == 1
        assert api().project_goal(manager, 2, {"energy": 2}) is manager.steps[0]
    
    
    def _check_goal_family(self, kind, action):
        step = AgendaStep(kind, "r", "t", project={"project_id": "p"})
        proposal = {"action": action, "target_id": "t", "arguments": {}}
        options = [{"action": action, "target_id": "t", "raw": {"available": True}}]
        assert api().proposal_matches_goal(step, proposal, options)
        assert api().proposal_matches_goal(step, SimpleNamespace(**proposal), options)
        try:
            from noema_client.types import ActionProposal
        except ImportError:
            ActionProposal = None
        if ActionProposal is not None:
            assert api().proposal_matches_goal(step, ActionProposal(**proposal), options)
        for invalid in ({**proposal, "action": "WAIT"}, {**proposal, "target_id": "other"},
                        {**proposal, "target_id": None}):
            assert not api().proposal_matches_goal(step, invalid, options)
        assert not api().proposal_matches_goal(step, proposal, [])
        assert not api().proposal_matches_goal(step, proposal, [{"action": action, "target_id": None}])
        assert not api().proposal_matches_goal(step, proposal, [{**options[0], "raw": {"available": False}}])
    
    
    def test_reprojection_restart_preserves_ids_ttl_dependencies_progress_and_receipts(self):
        original = AgendaStep("REPAIR_INFRA", "r", "t", created_seq=1, expires_seq=20,
                              depends_on=["parent"], progress={"label": "NOT_COMPUTABLE"})
        parent = AgendaStep("SURVEY_FRONTIER", step_id="parent", status="done", evidence={"label": "OBSERVED"})
        manager = AgendaManager(steps=[original, parent])
        manager.retain_for_receipt(original.step_id)
        api().install_projects(manager, [project()], 2)
        assert original.project["project_id"] == "p.REPAIR_INFRA"
        original.last_attempt_seq = 3
        manager.save(self.tmp_path)
        restored = AgendaManager.from_disk(self.tmp_path)
        api().install_projects(restored, [project(created_seq=8, expires_seq=48)], 8)
        goal = next(s for s in restored.steps if s.step_id == original.step_id)
        assert goal.expires_seq == 20 and goal.created_seq == 1
        assert goal.last_attempt_seq == 3 and goal.depends_on == ["parent"]
        assert goal.progress == original.progress
        assert restored.receipt_steps[0] is goal
        assert len(restored.steps) == 2
    
    
    def test_resource_missing_prerequisite_and_assessment_only_failclosed(self):
        manager = AgendaManager()
        api().install_projects(manager, [project()], 2)
        assert api().project_goal(manager, 2, {}) is None
        assert api().project_goal(manager, 2, {"energy": 1}) is None
        assert api().project_goal(manager, 2, {"energy": 2}) is not None
        manager = AgendaManager()
        api().install_projects(manager, [project(depends_on=["absent"])], 2)
        assert api().project_goal(manager, 2, {"energy": 2}) is None
        manager = AgendaManager()
        api().install_projects(manager, [{"project_id": "office", "goals": [], "blocked_reason": "NO_EXISTING_GOAL_MAPPING"}], 2)
        assert not manager.steps
    
    
    def test_blocked_stale_projection_resume_and_terminal_state(self):
        manager = AgendaManager()
        blocked = project()
        blocked["blocked_reason"] = "UNKNOWN_RESOURCE_REQUIREMENTS"
        api().install_projects(manager, [blocked], 2)
        assert api().project_goal(manager, 2, {"energy": 9}) is None
        api().install_projects(manager, [project()], 3)
        assert api().project_goal(manager, 3, {"energy": 9}) is not None
        api().install_projects(manager, [], 4)
        assert api().project_goal(manager, 4, {"energy": 9}) is None
        api().install_projects(manager, [project()], 5)
        manager.steps[0].status = "done"
        manager.steps[0].evidence = {"label": "OBSERVED"}
        api().install_projects(manager, [project()], 6)
        assert manager.steps[0].status == "done"
    
    
    def test_capacity_does_not_evict_meaningful_existing_goals(self):
        steps = [AgendaStep("SURVEY_FRONTIER", target_id=str(i)) for i in range(5)]
        manager = AgendaManager(steps=steps)
        api().install_projects(manager, [project()], 2)
        assert manager.steps == steps
    

    def test_six_supported_goal_families_and_strict_menu(self):
        for kind, action in [("REPAIR_INFRA", "REPAIR"), ("POST_CONTRACT", "CONTRACT_POST"),
                             ("RESTOCK_STALL", "TRADE"), ("INSPECT_SCAR", "RECONSTRUCT"),
                             ("HERALD_DIGEST", "BOARD"), ("SURVEY_FRONTIER", "INSPECT")]:
            with self.subTest(kind=kind):
                self._check_goal_family(kind, action)

    def test_actual_six_role_projection_install_restart_and_match(self):
        from noema_orin.institutional import propose_projects
        c = {"sequence": 2, "self": "player.fixture", "world_id": "w", "genesis_id": "g",
             "resources": {"energy": 8, "compute": 8, "storage": 0},
             "location": {"room_id": "r", "exits": [], "entities": [
                 {"entity_id": "t", "infra_type": "relay", "condition": 20},
                 {"entity_id": "stall", "infra_type": "barter_stall", "condition": 100}]},
             "organizations": [{"org_id": "org", "my_role": "founder", "offices": []}],
             "open_contracts": [], "scars": [{"scar_id": "scar"}],
             "inventory": [{"item_id": str(i), "archetype": "power_cell", "condition": 100} for i in range(2)]}
        pairs = [("founder", "CONTRACT_POST", "org"), ("custodian", "REPAIR", "t"),
                 ("quartermaster", "TRADE", "stall"), ("archivist", "ATTEST", "scar"),
                 ("speaker", "BOARD", "r"), ("surveyor", "INSPECT", "r")]
        for role, action, target in pairs:
            with self.subTest(role=role):
                options = [{"action": action, "target_id": target, "raw": {"requires": {"energy": 1}}}]
                projects = propose_projects(c, role, options=options)
                assert projects and not projects[0]["blocked_reason"]
                manager = AgendaManager()
                api().install_projects(manager, projects, 2)
                goal = api().project_goal(manager, 2, c["resources"])
                assert goal is not None and goal.project["role"] == role
                goal.last_attempt_seq = 2
                path = self.tmp_path / role
                path.mkdir()
                manager.save(path)
                manager = AgendaManager.from_disk(path)
                fresh = {**c, "sequence": 3}
                api().install_projects(manager, propose_projects(fresh, role, options=options), 3)
                restored = api().project_goal(manager, 3, c["resources"])
                assert restored.step_id == goal.step_id
                assert restored.expires_seq == goal.expires_seq and restored.last_attempt_seq == 2
                assert api().proposal_matches_goal(restored, {"action": action, "target_id": target}, options)
