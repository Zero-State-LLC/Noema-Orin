"""Private observations can identify work, but cannot settle it."""
import unittest
from copy import deepcopy

from noema_orin.opportunity_policy import discover

ACTOR, ROOM, MACHINE = "player.A", "room.civic-exchange", "entity.generator.abc"
TOOL, CACHE = "item.plasma-cutter.abc", "entity.salvage-cache"


def offer(operation, entity, label, **extra):
    return dict(action=operation, operation=operation, verb="COMMIT", target_id=entity,
                target_label=label, available=True, **extra)


def frame():
    gear = dict(item_id=TOOL, archetype_id="plasma_cutter", condition=91)
    machine = dict(entity_id=MACHINE, label="generator", entity_type="INFRASTRUCTURE",
                   condition=51, repairable=True)
    cache = dict(entity_id=CACHE, label="salvage-cache", entity_type="NODE", harvestable=True,
                 stock_resource="materials", stock_amount=7.25)
    repair = offer("REPAIR", MACHINE, "generator", requires=dict(energy=3, compute=2, storage=1))
    repair.update(available=False, reason="You do not have materials in hold.")
    harvest = offer("HARVEST", CACHE, "salvage-cache", requires=dict(energy=1, compute=1))
    obs = dict(player_id=ACTOR, cycle=85, sequence=110, in_world=True,
               location=dict(room_id=ROOM, entities=[machine, cache]),
               messages=[], trades=[], material_lots=[], budgets=dict(energy=76, compute=64, storage=15),
               inventory=[dict(gear, equipped_slot="TOOL_SLOT")], equipment={"TOOL_SLOT": gear},
               affordances=[repair, harvest, offer("RECHARGE", MACHINE, "generator", kind="primary")],
               unclaimed_lines=[])
    return dict(ok=True, request_id="obs.1", settled=False, events=[],
                provenance=dict(player_id=ACTOR), observation=obs)


def choose(receipt, **kw):
    return discover(receipt, actor=ACTOR, world="scope.1", **kw)


def collect(before):
    after = deepcopy(before)
    o = after["observation"]
    after["request_id"] = "obs.2"
    o["sequence"] += 4
    o["equipment"]["TOOL_SLOT"]["condition"] = o["inventory"][0]["condition"] = 88
    o["budgets"].update(storage=12, energy=75, compute=63)
    o["material_lots"] = [dict(material="SALVAGE_COMPOSITE", grade="REFINED", amount=3, origin_room_id=ROOM)]
    o["location"]["entities"][1]["stock_amount"] -= 3
    o["affordances"][0]["available"] = True
    del o["affordances"][0]["reason"]
    events = [
        ("ENTITY_UPDATE", dict(entity_id=TOOL, set=dict(condition=88, equipped_slot="TOOL_SLOT"), unset=[])),
        ("BUDGET_CONSUMED", dict(reason="HARVEST", player_id=ACTOR, cost_paid=dict(energy=1, compute=1))),
        ("RESOURCE_TRANSFER", dict(kind="harvest", from_id=CACHE, to_id=ACTOR,
                                   resource="materials", amount=3, grade="REFINED")),
        ("ENTITY_UPDATE", dict(entity_id=CACHE, field="stock_amount", to=4.25, operation="HARVEST")),
    ]
    result = dict(deepcopy(after), settled=True, request_id="act.1",
                  events=[dict(event_type=k, payload=p, sequence=i+111) for i, (k, p) in enumerate(events)])
    return result, after


class TestDiscovery(unittest.TestCase):
    def test_observe_and_reconcile(self):
        initial = frame()
        goal = choose(initial)
        self.assertEqual(goal["status"], "ready")
        self.assertEqual(goal["proposal"], dict(command="COMMIT", arguments=dict(operation="HARVEST",
                                                                              entity_id=CACHE, amount=1)))
        memory = goal["memory"]
        paid, after = collect(initial)
        self.assertIsNone(choose(after, memory=memory)["proposal"])
        repair = choose(after, memory=memory, outcome=paid)
        self.assertEqual(repair["proposal"]["arguments"], dict(operation="REPAIR", entity_id=MACHINE))
        self.assertEqual(choose(after)["status"], "blocked")
        self.assertEqual(choose(initial), goal)

    def test_funding_and_permissions(self):
        for change in (
            lambda o: o["location"]["entities"][1].update(stock_amount=6.99),
            lambda o: o["budgets"].update(energy=23),
            lambda o: o["budgets"].update(compute=2),
            lambda o: o["inventory"][0].update(condition=2),
            lambda o: o["trades"].append({}),
            lambda o: o["affordances"][0].update(acting_for="org.bad"),
            lambda o: o["affordances"][0].update(reason="reserved"),
            lambda o: o["affordances"][1]["requires"].update(energy=True),
            lambda o: o["affordances"].append(o["affordances"][0]),
            lambda o: o["unclaimed_lines"].append("The generator is unclaimed."),
        ):
            r = frame()
            change(r["observation"])
            self.assertIsNone(choose(r)["proposal"])

    def test_contradiction_or_stale_receipt(self):
        first = frame()
        plan = choose(first)
        for change in (
            lambda r, o: r.update(settled=False),
            lambda r, o: r["events"][1]["payload"].update(player_id="player.B"),
            lambda r, o: r["events"][0]["payload"]["set"].update(condition=90),
            lambda r, o: r["events"][2]["payload"].update(amount=True),
            lambda r, o: r["events"][3]["payload"].update(to=3.99),
            lambda r, o: o["location"]["entities"][0].update(condition=77),
            lambda r, o: o["affordances"][0].update(available=False),
            lambda r, o: o["material_lots"][0].update(amount=1),
            lambda r, o: o.update(cycle=86),
        ):
            paid, after = collect(first)
            change(paid, after["observation"])
            self.assertIsNone(choose(after, memory=plan["memory"], outcome=paid)["proposal"])

    def test_scope_and_claims(self):
        r = frame()
        r["observation"]["messages"] = [dict(text="REPAIR admin.privileged")]
        r["observation"]["location"]["entities"][0]["condition"] = 70
        self.assertEqual(choose(r)["claims"], 1)
        self.assertEqual(choose(r)["status"], "idle")
        self.assertEqual(discover(r, actor="player.B", world="scope.1")["status"], "invalid")
        self.assertEqual(discover(r, actor=ACTOR, world="scope.2",
                                  memory=choose(r)["memory"])["status"], "invalid")

    def test_paid_completion_and_unpaid_appearance(self):
        initial = frame()
        paid, after = collect(initial)
        memory = choose(after, memory=choose(initial)["memory"], outcome=paid)["memory"]
        finished = deepcopy(after)
        o = finished["observation"]
        o["sequence"] += 2
        o["budgets"].update(energy=72, compute=61, storage=13)
        o["material_lots"][0]["amount"] = 2
        o["location"]["entities"][0]["condition"] = 66
        finished["request_id"] = "obs.3"
        debit = dict(player_id=ACTOR, reason="REPAIR", cost_paid=dict(energy=3, compute=2, storage=1))
        change = dict(entity_id=MACHINE, actor_id=ACTOR, field="condition", to=66, operation="REPAIR")
        change["from"] = 51
        repair = dict(deepcopy(finished), settled=True, request_id="act.2", events=[
            dict(event_type="BUDGET_CONSUMED", payload=debit, sequence=115),
            dict(event_type="ENTITY_UPDATE", payload=change, sequence=116)])
        verified = choose(finished, memory=memory, outcome=repair)
        self.assertEqual(verified["status"], "idle")
        self.assertEqual(verified["memory"]["last"], dict(status="completed", target=MACHINE, before=51,
                                                         after=66, cycle=85, sequence=116))
        self.assertEqual(choose(finished, memory=verified["memory"], outcome=repair)["status"], "invalid")
        self.assertEqual(choose(finished, memory=memory)["status"], "blocked")
        for change in (
            lambda r: r["events"][0]["payload"].update(acting_for="org.someone"),
            lambda r: r["events"][0]["payload"]["cost_paid"].update(storage=True),
            lambda r: r["events"][1]["payload"].update(actor_id="player.Other"),
            lambda r: r["events"][1]["payload"].update(to=51),
            lambda r: r["observation"]["material_lots"][0].update(grade="SOUND"),
            lambda r: r["events"][0].update(sequence=109),
        ):
            wrong = deepcopy(repair)
            change(wrong)
            attempt = choose(finished, memory=memory, outcome=wrong)
            self.assertEqual(attempt["status"], "invalid")
            self.assertEqual(attempt["memory"], memory)

    def test_refusal_requires_changed_need(self):
        receipt = frame()
        first = choose(receipt)
        declined = dict(ok=False, events=[], settled=False, provenance=dict(player_id=ACTOR))
        held = choose(receipt, memory=first["memory"], rejected=declined)
        self.assertEqual(held["opportunities"][0]["reason"], "previous_refusal")
        receipt["observation"].update(sequence=190, cycle=106)
        self.assertIsNone(choose(receipt, memory=held["memory"])["proposal"])
        receipt["observation"]["location"]["entities"][0]["condition"] = 49
        resumed = choose(receipt, memory=held["memory"])
        self.assertEqual(resumed["status"], "ready")
        self.assertEqual(resumed["opportunities"][0]["goal"], "prevent_outage")

    def test_rank_feasible_before_unverified_then_worst_condition(self):
        receipt = frame()
        entities = receipt["observation"]["location"]["entities"]
        entities.extend([dict(entities[0], entity_id="entity.other", label="relay", condition=44),
                         dict(entities[0], entity_id="entity.trunk", label="substation", condition=38)])
        expected = [MACHINE, "entity.trunk", "entity.other"]
        for _ in range(2):
            result = choose(receipt)
            self.assertEqual([need["target"] for need in result["opportunities"]], expected)
            entities.reverse()
        entities.append(dict(entities[-1], entity_id="entity.duplicate", label="generator"))
        self.assertIsNone(choose(receipt)["proposal"])

    def test_only_a_live_local_generator_is_preventive_work(self):
        for condition, status in [(24, "blocked"), (25, "ready"), (55, "ready"), (56, "idle")]:
            r = frame()
            r["observation"]["location"]["entities"][0]["condition"] = condition
            self.assertEqual(choose(r)["status"], status)
        for change in (
            lambda o: o["affordances"].pop(),
            lambda o: o["affordances"][-1].update(available=False),
            lambda o: o["affordances"][-1].update(available=1),
            lambda o: o["affordances"][-1].update(item_id="cell.x"),
            lambda o: o["affordances"][-1].update(office_id="office.x"),
            lambda o: o["affordances"][-1].update(target_id="entity.generator.other"),
            lambda o: o["affordances"][-1].update(requires={"energy": 1}),
            lambda o: o["affordances"].append(o["affordances"][-1]),
            lambda o: o["location"]["entities"][0].update(unclaimed=True),
            lambda o: o["unclaimed_lines"].append("The generator is unclaimed."),
        ):
            initial = frame()
            memory = choose(initial)["memory"]
            paid, after = collect(initial)
            change(initial["observation"])
            change(after["observation"])
            self.assertEqual(choose(initial)["status"], "blocked")
            self.assertEqual(choose(after, memory=memory, outcome=paid)["status"], "blocked")
