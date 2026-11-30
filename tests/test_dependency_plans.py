"""Dependency plans remain local intentions, settled only by accepted receipts."""
from noema_orin.agenda import AgendaManager, AgendaStep


def step(name, **kw):
    return AgendaStep("REPAIR_INFRA", "r", name, created_seq=1, expires_seq=100, **kw)



import unittest
import tempfile
from pathlib import Path


class DependencyPlanTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.tmp_path = Path(self.directory.name)

    def test_missing_dependency_is_not_runnable(self):
        goal = step("a")
        goal.depends_on = ["missing"]
        manager = AgendaManager(steps=[goal])
        assert manager.active_step(2) is None
        assert goal.status == "blocked"
        assert goal.blocked_reason == "dependency_missing"
    
    
    def test_cycle_and_failed_dependency_fail_closed(self):
        a, b = step("a"), step("b")
        a.depends_on, b.depends_on = [b.step_id], [a.step_id]
        manager = AgendaManager(steps=[a, b])
        assert manager.active_step(2) is None
        assert a.blocked_reason == b.blocked_reason == "dependency_cycle"
        a, b = step("a", status="blocked", blocked_reason="expired"), step("b")
        b.depends_on = [a.step_id]
        assert AgendaManager(steps=[a, b]).active_step(2) is None
        assert b.blocked_reason == "dependency_failed"
    
    
    def test_resource_unknown_shortage_and_observed_budget(self):
        a = step("a")
        a.resource_requirements = {"energy": 2}
        manager = AgendaManager(steps=[a])
        assert manager.active_step(2) is None
        assert a.status == "suspended"
        assert manager.active_step(3, observed_budgets={"energy": 1}) is None
        assert manager.active_step(4, observed_budgets={"energy": 2}) is a
    
    
    def test_dependency_receipt_restart_refresh_exact_once(self):
        a, b = step("a"), step("b", priority=1)
        b.depends_on = [a.step_id]
        b.project = {"project_id": "civic.repair", "role": "custodian"}
        b.milestones = {"repair": "pending"}
        manager = AgendaManager(steps=[b, a])
        assert manager.active_step(2) is a
        assert b.status == "suspended"
        manager.retain_for_receipt(a.step_id)
        manager.refresh(role="founder", canonical={}, world_map=None, traits=None, current_seq=3)
        manager.save(self.tmp_path)
        manager = AgendaManager.from_disk(self.tmp_path)
        a = next(s for s in manager.steps if s.target_id == "a")
        b = next(s for s in manager.steps if s.target_id == "b")
        assert b.depends_on == [a.step_id]
        assert b.project["project_id"] == "civic.repair"
        before = {"sequence": 3, "location": {"room_id": "r", "entities": [{"entity_id": "a", "condition": 1}]}}
        after = {"sequence": 4, "location": {"room_id": "r", "entities": [{"entity_id": "a", "condition": 2}]}}
        args = dict(canonical=after, before=before, action="REPAIR", target_id="a", current_seq=4, step_id=a.step_id, evidence_id="receipt")
        manager.mark_progress(**args)
        assert a.status != "done"
        manager.mark_progress(**args, outcome={"ok": True})
        assert a.status == "done"
        assert manager.active_step(5) is b
        completed = a.to_dict()
        manager.mark_progress(**args, outcome={"ok": True})
        assert a.to_dict() == completed
    
    
    def test_suspend_resume_alternatives_and_fairness(self):
        a, b = step("a", priority=1), step("b", priority=.5)
        manager = AgendaManager(steps=[a, b])
        assert manager.suspend(a.step_id, "alternate")
        assert manager.active_step(2) is b
        assert manager.resume(a.step_id)
        assert a.status == "resumable"
        assert manager.active_step(3) is a
        # Repeated attempts cannot monopolize a same-age lower-priority plan forever.
        a.last_attempt_seq = 60
        assert manager.active_step(61) is b
        manager.save(self.tmp_path)
        restored = AgendaManager.from_disk(self.tmp_path)
        assert {s.step_id for s in restored.steps} == {a.step_id, b.step_id}
    
    
    def test_malformed_plans_and_unobserved_done_fail_closed(self):
        for kwargs in ({"depends_on": ["x"] * 5}, {"depends_on": "x"},
                       {"resource_requirements": {"energy": True}},
                       {"resource_requirements": {"energy": float("nan")}}):
            a = step("a", **kwargs)
            assert a.status == "blocked"
            assert AgendaManager(steps=[a]).active_step(2) is None
        a = step("a", status="done")
        b = step("b", depends_on=[a.step_id])
        assert AgendaManager(steps=[a, b]).active_step(2) is None
        assert b.blocked_reason == "dependency_pending"
    
    
    def test_budget_is_not_cached_and_suspension_does_not_renew_ttl(self):
        a = step("a", resource_requirements={"energy": 2})
        manager = AgendaManager(steps=[a])
        assert manager.active_step(2, observed_budgets={"energy": 3}) is a
        manager.save(self.tmp_path)
        manager = AgendaManager.from_disk(self.tmp_path)
        assert manager.active_step(3) is None
        assert manager.active_step(100, observed_budgets={"energy": 3}) is None
        assert manager.steps[0].blocked_reason == "expired"
        assert not manager.resume(a.step_id)
    
    
    def test_dependency_history_not_evicted_by_repeated_refresh(self):
        a = step("a", status="done", completed_seq=2, evidence={"label": "OBSERVED"})
        b = step("b", depends_on=[a.step_id])
        manager = AgendaManager(steps=[a, b])
        for seq in range(3, 25):
            manager.refresh(role="founder", canonical={}, world_map=None, traits=None, current_seq=seq)
        manager.save(self.tmp_path)
        restored = AgendaManager.from_disk(self.tmp_path)
        assert len(restored.steps) <= 5
        assert not restored.receipt_steps
        assert a.step_id in {s.step_id for s in restored.steps}
        assert next(s for s in restored.steps if s.step_id == b.step_id).status != "blocked"
    
    
    def test_suspended_scope_change_is_not_resumable(self):
        a = step("a")
        manager = AgendaManager(steps=[a], binding={"world_id": "w", "genesis_id": "g"})
        manager.bind({"world_id": "w", "genesis_id": "g"})
        manager.suspend(a.step_id)
        manager.bind({"world_id": "other", "genesis_id": "g"})
        assert a.status == "blocked"
        assert a.blocked_reason == "world_changed"
        assert not manager.resume(a.step_id)
    
    
    def test_delayed_original_receipt_preserves_ttl_and_milestone(self):
        a = step("a", milestones={"repair": "pending"})
        manager = AgendaManager(steps=[a])
        manager.retain_for_receipt(a.step_id)
        manager.active_step(101)
        manager.save(self.tmp_path)
        manager = AgendaManager.from_disk(self.tmp_path)
        before = {"sequence": 2, "location": {"room_id": "r", "entities": [{"entity_id": "a", "condition": 1}]}}
        after = {"sequence": 3, "location": {"room_id": "r", "entities": [{"entity_id": "a", "condition": 2}]}}
        manager.mark_progress(canonical=after, before=before, action="REPAIR", target_id="a",
                              current_seq=3, step_id=a.step_id, outcome={"ok": True}, evidence_id="delayed")
        restored = manager.steps[0]
        assert restored.status == "done"
        assert restored.expires_seq == 100
        assert restored.milestones == {"repair": "observed"}
        assert restored.progress["evidence_id"] == "delayed"
