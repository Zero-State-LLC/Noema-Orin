"""Cooperative controllers make no progress on claims alone."""
import importlib.util
import unittest
from copy import deepcopy

PEERS = dict(founder="player.f", steward="player.s", receiver="player.r")
ORG = "org.example"
WORKS = "office.works"
PROFILE = "OPERATE_RESOURCE_ACCOUNT"
NAME = "Annex Cooperative"
CHARTER = "Provide one unit of cargo to commission the workshop annex."


def packet(role, phase="observe"):
    actor = PEERS[role]
    obs = dict(sequence=14, cycle=1, player_id=actor, in_world=True,
               budgets=dict(storage=16, energy=40, influence=40, compute=40),
               location=dict(room_id="room.start", exits=[], entities=[
                   dict(entity_id="project.1", label="annex gantry", entity_type="PROJECT"),
                   dict(entity_id="entity.ore", stock_resource="materials", stock_amount=2.3, harvestable=True)]),
               trades=[], material_lots=[], messages=[], players_here=[
                   dict(player_id=p, handle=p[-1]) for p in PEERS.values() if p != actor],
               organizations=[], affordances=[
                   dict(action="BUILD", verb="BUILD", operation="BUILD_CONTRIBUTE",
                        target_id="project.1", target_label="annex gantry", direction="up", player_id="player.a",
                        requires=dict(energy=2, compute=1, storage=1), available=False,
                        reason="You do not have materials in hold."),
                   dict(action="ORG_CREATE", verb="COMMIT", operation="ORG_CREATE", available=True,
                        requires=dict(influence=5, compute=2))])
    data = dict(world_id="w", genesis_id="g", role=role, peers=PEERS, observation=obs)
    if phase == "observe":
        return data
    org = dict(org_id=ORG, name=NAME, charter=CHARTER, created_cycle=0, status="ACTIVE",
               members=[], my_role=None, offices=[])
    obs["organizations"].append(org)
    if phase != "proposal":
        data["memory"] = dict(version=1, scope=["w", "g", actor, *PEERS.values(), role], sequence=12,
                              cycle=1, origin="room.start", phase=phase, project="project.1", org=ORG)
    if role != "receiver" and phase != "proposal":
        org.update(creator_id=PEERS["founder"], my_role="founder" if role == "founder" else "member",
                   members=[dict(agent_id=PEERS["founder"], role="founder")])
        if phase != "invited":
            org["members"].append(dict(agent_id=PEERS["steward"], role="member"))
    if phase in ("accepted", "stocked", "requested"):
        org["offices"].append(dict(office_id=WORKS, status="OCCUPIED", display_name="Works",
                                   authority_profile=PROFILE, holder_handle="s"))
        data["memory"]["office"] = WORKS
        if role == "steward":
            org["offices"][0]["holder_player_id"] = actor
            org["treasury"] = {"storage": int(phase == "stocked")}
    return data


def message(sender, text):
    return dict(sender_id=PEERS[sender], message_id="msg.1", delivered_cycle=1, text=text + ORG)


@unittest.skipUnless(importlib.util.find_spec("noema_client"), "requires SDK")
class CooperativeTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.cooperative_policy import decide
        self.decide = decide

    def test_founding_requires_unpaid_project_and_no_duplicate(self):
        data = packet("founder")
        first = self.decide(data)
        self.assertEqual(first["proposal"], dict(command="COMMIT", arguments=dict(
            operation="ORG_CREATE", name=NAME, charter=CHARTER)))
        self.assertEqual(self.decide(data), first)
        self.assertEqual(self.decide(dict(data, memory=first["memory"]))["reason"], "pending")
        data["observation"]["affordances"].pop(0)
        self.assertIsNone(self.decide(data)["proposal"])
        self.assertIsNone(self.decide(packet("founder", "proposal"))["proposal"])

    def test_invitation_needs_exact_consent_and_sender(self):
        data = packet("founder", "invited")
        obs = data["observation"]
        obs["affordances"].append(dict(action="ORG_INVITE", operation="ORG_MEMBER_ADD", verb="COMMIT",
            org_id=ORG, target_id=ORG, role="member", agent_id=PEERS["steward"], available=True,
            requires=dict(influence=1, compute=2)))
        for sender, text in [("receiver", "I accept Works for "), ("steward", "I accept Works for other")]:
            obs["messages"] = [message(sender, text)]
            self.assertIsNone(self.decide(data)["proposal"])
        obs["messages"] = [message("steward", "I accept Works for ")]
        self.assertEqual(self.decide(data)["proposal"]["arguments"]["agent_id"], PEERS["steward"])

    def test_steward_requires_founder_proposal(self):
        data = packet("steward", "proposal")
        obs = data["observation"]
        obs["affordances"].append(dict(action="MESSAGE", verb="MESSAGE", target_id=PEERS["founder"],
                                      available=True, requires=dict(compute=1)))
        self.assertIsNone(self.decide(data)["proposal"])
        obs["messages"].append(message("founder", "Please serve Works for "))
        self.assertEqual(self.decide(data)["proposal"], dict(command="MESSAGE", arguments=dict(
            recipient_id=PEERS["founder"], text="I accept Works for " + ORG)))

    def test_steward_never_uses_personal_harvest_or_unrequested_service(self):
        data = packet("steward", "accepted")
        obs = data["observation"]
        personal = dict(action="HARVEST", operation="HARVEST", verb="COMMIT", target_id="entity.ore",
                        available=True, requires=dict(energy=2, compute=1))
        obs["affordances"] += [personal, dict(personal, acting_for=ORG, office_id=WORKS)]
        self.assertIsNone(self.decide(data)["proposal"])
        obs["messages"] = [message("receiver", "I request one material for ")]
        choice = self.decide(data)
        self.assertEqual(choice["proposal"]["arguments"], dict(operation="HARVEST", amount=1,
                         acting_for=ORG, office_id=WORKS, entity_id="entity.ore"))
        obs["affordances"].pop()
        self.assertIsNone(self.decide(data)["proposal"])

    def test_receiver_needs_request_fresh_delta_local_lot_and_occupied_office(self):
        data = packet("receiver", "requested")
        data["memory"]["free"] = 16
        obs = data["observation"]
        obs["budgets"]["storage"] = 15
        obs["material_lots"] = [dict(material="SALVAGE_COMPOSITE", grade="SOUND", amount=1, origin_room_id="room.start")]
        obs["affordances"][0].update(available=True, reason=None)
        choice = self.decide(data)
        self.assertEqual(choice["proposal"], dict(command="BUILD", arguments=dict(
            operation="BUILD_CONTRIBUTE", entity_id="project.1")))
        for key in ("phase", "storage", "origin", "office", "trades", "peer"):
            modified = deepcopy(data)
            current = modified["observation"]
            if key == "phase":
                modified["memory"]["phase"] = "observe"
            if key == "storage":
                current["budgets"]["storage"] = 16
            if key == "origin":
                current["material_lots"][0]["origin_room_id"] = "room.elsewhere"
            if key == "office":
                current["organizations"][0]["offices"][0]["holder_handle"] = "unknown"
            if key == "trades":
                current["trades"].append({"trade_id": "unrelated"})
            if key == "peer":
                modified["peers"]["steward"] = "player.other"
            self.assertIsNone(self.decide(modified)["proposal"], key)

    def test_supply_credit_needs_receiver_transfer_debit_and_treasury_drawdown(self):
        data = packet("steward", "stocked")
        obs = data["observation"]
        obs["messages"] = [message("receiver", "I request one material for ")]
        obs["affordances"].append(dict(action="SUPPLY", verb="COMMIT", operation="SUPPLY",
              target_id=PEERS["receiver"], player_id=PEERS["receiver"], acting_for=ORG, office_id=WORKS,
              resource="storage", available=True, requires=dict(compute=1)))
        choice = self.decide(data)
        rid = choice["request_id"]
        after = deepcopy(obs)
        after["sequence"] += 2
        after["budgets"]["compute"] -= 1
        after["organizations"][0]["treasury"]["storage"] = 0
        transfer = dict(transfer_id="supply." + rid, from_id=ORG, to_id=PEERS["receiver"], resource="storage", amount=1)
        debit = dict(player_id=PEERS["steward"], cost_paid=dict(compute=1), reason="SUPPLY")
        outcome = dict(request_id=rid, ok=True, settled=True, provenance=dict(player_id=PEERS["steward"]),
                       observation=after, events=[
                           dict(sequence=15, event_type="BUDGET_CONSUMED", payload=debit),
                           dict(sequence=16, event_type="RESOURCE_TRANSFER", payload=transfer)])
        settled = dict(data, memory=choice["memory"], observation=after, outcome=outcome)
        self.assertEqual(self.decide(settled)["memory"]["phase"], "supplied")
        for key in ("transfer", "debit", "treasury", "settled"):
            bad = deepcopy(settled)
            result = bad["outcome"]
            if key == "transfer":
                result["events"][1]["payload"]["to_id"] = PEERS["founder"]
            if key == "debit":
                result["observation"]["budgets"]["compute"] += 1
            if key == "treasury":
                result["observation"]["organizations"][0]["treasury"]["storage"] = 1
            if key == "settled":
                result["settled"] = False
            self.assertEqual(self.decide(bad)["memory"], choice["memory"])
        denied = self.decide(dict(settled, outcome=dict(request_id=rid, ok=False, settled=False)))
        self.assertEqual(denied["memory"]["phase"], "rejected")
        self.assertIsNone(self.decide(dict(data, observation=after, memory=denied["memory"]))["proposal"])
