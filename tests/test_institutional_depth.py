"""Source-only institutional projection acceptance, no SDK or world writes."""
import copy
import json
import unittest


def api():
    from noema_orin import strategy
    return getattr(strategy, "institutional_projection", lambda *a, **k: {})


def observation():
    return {"self": "p.1", "world_id": "w.1", "genesis_id": "g.1", "sequence": 10,
            "resources": {"attention": 8, "energy": 8, "compute": 8, "storage": 8},
            "organizations": [{"org_id": "org.1", "my_role": "founder", "offices": []}],
            "open_contracts": [], "scars": [],
            "location": {"room_id": "room.1", "exits": [], "entities": []}}


class InstitutionalDepthTests(unittest.TestCase):
    def test_missing_evidence_is_unknown_not_healthy(self):
        result = api()({}, "founder")
        self.assertEqual(result.get("assessment", {}).get("offices", {}).get("status"), "UNKNOWN")
        self.assertEqual(result["projects"], [])

    def test_quiet_is_successful_monitoring_not_a_generic_contract(self):
        result = api()(observation(), "founder")
        self.assertEqual(result.get("assessment", {}).get("mode"), "QUIET_MONITORING")
        self.assertEqual(result["projects"], [])
        self.assertNotIn("HEALTHY", json.dumps(result))

    def test_actual_offices_and_contracts_have_provenance_no_inferred_completion(self):
        state = observation()
        state["organizations"][0]["offices"] = [{"office_id": "office.1", "status": "VACANT"}]
        state["open_contracts"] = [{"contract_id": "contract.1", "kind": "REPAIR_TARGET", "status": "OPEN"}]
        result = api()(state, "founder")
        self.assertEqual(result.get("assessment", {}).get("offices", {}).get("vacant"), ["office.1"])
        self.assertEqual(result["assessment"]["commitments"]["open"], ["contract.1"])
        self.assertEqual(result["assessment"]["sequence"], 10)
        self.assertNotIn("done", json.dumps(result))

    def test_six_roles_have_distinct_grounded_projects(self):
        state = observation()
        state["location"]["entities"] = [
            {"entity_id": "infra.1", "entity_type": "INFRASTRUCTURE", "condition": 20},
            {"entity_id": "stall.1", "infra_type": "barter_stall", "condition": 90}]
        state["resources"]["storage"] = 0
        state["inventory"] = [{"item_id": "item.1", "archetype": "power_cell", "condition": 90},
                              {"item_id": "item.2", "archetype": "power_cell", "condition": 90}]
        state["scars"] = [{"scar_id": "scar.1"}]
        options = [{"action": action, "target_id": target, "raw": {"requires": {"compute": 1}}}
                   for action, target in [("CONTRACT_POST", "org.1"), ("REPAIR", "infra.1"),
                                          ("TRADE", "stall.1"), ("ATTEST", "scar.1"),
                                          ("BOARD", "room.1"), ("INSPECT", "room.1")]]
        kinds = set()
        for role in ("founder", "quartermaster", "custodian", "archivist", "speaker", "surveyor"):
            result = api()(state, role, options=options)
            self.assertTrue(result.get("projects"), role)
            project = result["projects"][0]
            self.assertEqual(project["eligible_roles"], [role])
            self.assertEqual(project["stage"], "work")
            self.assertEqual(project["milestones"], {"assess": "observed", "work": "pending", "verify": "pending"})
            self.assertEqual(project["goals"][0]["depends_on"], [])
            kinds.add(project["goals"][0]["goal_kind"])
        self.assertEqual(len(kinds), 6)

    def test_projects_stable_across_refresh_input_not_mutated_and_bounded(self):
        state = observation()
        state["location"]["entities"] = [{"entity_id": f"i.{n}", "infra_type": "relay", "condition": 1} for n in range(200)]
        before = copy.deepcopy(state)
        first = api()(state, "custodian")
        self.assertTrue(first.get("projects"))
        state["sequence"] += 1
        second = api()(state, "custodian")
        self.assertEqual([p["project_id"] for p in first["projects"]], [p["project_id"] for p in second["projects"]])
        self.assertLessEqual(len(first["projects"]), 6)
        self.assertEqual(before["location"], state["location"])
        self.assertTrue(all(p["blocked_reason"] for p in first["projects"]))

    def test_unadvertised_unaffordable_and_invented_targets_never_ready(self):
        state = observation()
        state["location"]["entities"] = [{"entity_id": "i.1", "infra_type": "relay", "condition": 1}]
        options = [{"action": "REPAIR", "target_id": "invented", "raw": {"requires": {"energy": 0}}}]
        projects = api()(state, "custodian", options=options).get("projects", [])
        self.assertTrue(projects)
        self.assertEqual(projects[0]["blocked_reason"], "NO_AUTHORIZED_OFFER")
        options[0]["target_id"] = "i.1"
        options[0]["raw"]["requires"] = {"energy": 99}
        self.assertEqual(api()(state, "custodian", options=options)["projects"][0]["blocked_reason"], "INSUFFICIENT_RESOURCES")
        options[0]["raw"]["requires"] = {}
        self.assertEqual(api()(state, "custodian", options=options)["projects"][0]["blocked_reason"], "UNKNOWN_RESOURCE_REQUIREMENTS")

    def test_persona_ties_change_priority_not_targets_or_safety(self):
        state = observation()
        state["location"]["entities"] = [{"entity_id": "i.1", "infra_type": "relay", "condition": 1}]
        state["organizations"][0]["offices"] = [{"office_id": "o.1", "status": "VACANT"}]
        a = api()(state, "founder", {"caution": 1, "sociability": 0})
        b = api()(state, "founder", {"caution": 0, "sociability": 1})
        self.assertTrue(a.get("projects"))
        self.assertNotEqual(a["projects"][0]["need"], b["projects"][0]["need"])
        self.assertEqual({p["project_id"] for p in a["projects"]}, {p["project_id"] for p in b["projects"]})
        self.assertTrue(all(p["blocked_reason"] for p in a["projects"] + b["projects"]))

    def test_missing_sequence_and_malformed_collections_cannot_claim_quiet(self):
        state = observation()
        del state["sequence"]
        self.assertEqual(api()(state, "founder")["assessment"]["mode"], "UNKNOWN")
        state = observation()
        state["organizations"][0]["offices"] = [{"office_id": "office.1"}]
        self.assertEqual(api()(state, "founder")["assessment"]["offices"]["status"], "UNKNOWN")

    def test_real_agenda_roundtrip_preserves_project_and_verified_progress_is_not_invented(self):
        from noema_orin.agenda import AgendaStep
        state = observation()
        state["location"]["entities"] = [{"entity_id": "i.1", "infra_type": "relay", "condition": 20}]
        options = [{"action": "REPAIR", "target_id": "i.1", "raw": {"requires": {"energy": 2}}}]
        goal = api()(state, "custodian", options=options)["projects"][0]["goals"][0]
        step = AgendaStep.from_dict(goal)
        self.assertEqual(step.step_id, goal["step_id"])
        self.assertEqual(step.project, goal["project"])
        self.assertIsNone(step.completed_seq)
        self.assertEqual(step.milestones["verify"], "pending")

    def test_org_changes_cannot_reuse_commission_step_identity(self):
        state = observation()
        state["location"]["entities"] = [{"entity_id": "i.1", "infra_type": "relay", "condition": 20}]
        a = api()(state, "founder")["projects"][0]
        state["organizations"][0]["org_id"] = "org.2"
        b = api()(state, "founder")["projects"][0]
        self.assertNotEqual(a["project_id"], b["project_id"])

    def test_empty_cargo_cannot_be_hidden_by_budget_only_repair_offer(self):
        state = observation()
        state["resources"]["storage"] = 16
        state["location"]["entities"] = [{"entity_id": "i.1", "infra_type": "relay", "condition": 20}]
        options = [{"action": "REPAIR", "target_id": "i.1", "raw": {"requires": {"energy": 2}}}]
        project = api()(state, "custodian", options=options)["projects"][0]
        self.assertEqual(project["blocked_reason"], "INSUFFICIENT_MATERIAL_EVIDENCE")

    def test_quartermaster_preserves_loadout_not_every_unequipped_item_is_surplus(self):
        state = observation()
        state["resources"]["storage"] = 0
        state["location"]["entities"] = [{"entity_id": "stall.1", "infra_type": "barter_stall", "condition": 90}]
        state["inventory"] = [{"item_id": "item.1", "archetype": "plasma_cutter", "condition": 90},
                              {"item_id": "item.2", "archetype": "cargo_rig", "condition": 90}]
        self.assertEqual(api()(state, "quartermaster")["projects"], [])
