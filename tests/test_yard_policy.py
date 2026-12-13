"""Expansion requires personal evidence of previous service and fresh public offers."""

import importlib.util
import unittest
from copy import deepcopy

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

from noema_client.policy import ClientPolicy
from noema_orin.yard_policy import decide
from noema_orin.keeper import balance

if __package__:
    from .test_stewardship_policy import seller, REPAIR, GEN, ACTOR, ROOM, result
else:
    from test_stewardship_policy import seller, REPAIR, GEN, ACTOR, ROOM, result

SITE = "site.entry.south"
YARD = ROOM + ".yard"


def setup():
    p = seller()
    m, o = p["memory"], p["observation"]
    g = m["restart"]
    g["flags"].update(extend_draws=True)
    g.update(last_draw=38, phase="complete", sequence=290, cycle=55)
    g["receipts"].append(
        dict(op="REPAIR", cost=REPAIR, sequence=251, cycle=42, generator=GEN, before=38, condition=53)
    )
    m.update(sequence=290, cycle=55)
    o.update(sequence=291, cycle=56, unclaimed_lines=["The generator is unclaimed."])
    o["affordances"].append(
        dict(
            action="BUILD",
            verb="BUILD",
            operation="SURVEY_SITE",
            target_id=SITE,
            target_label="Solar Yard",
            direction="south",
            requires=dict(energy=1, compute=1),
            available=True,
        )
    )
    return p


class Compatibility(unittest.TestCase):
    def test_legacy_sdk_must_not_spend(self):
        a = decide(setup())
        supported = ClientPolicy(allowed_actions=["SURVEY_SITE"]).permits("SURVEY_SITE")
        self.assertEqual(bool(a["proposal"]), supported)


@unittest.skipUnless(
    ClientPolicy(allowed_actions=["SURVEY_SITE"]).permits("SURVEY_SITE"),
    "candidate SDK required for survey",
)
class Yard(unittest.TestCase):
    def test_second_outage_only_with_personal_offer(self):
        p = setup()
        a = decide(p)
        self.assertEqual(
            a["proposal"], dict(command="BUILD", arguments=dict(operation="SURVEY_SITE", entity_id=SITE))
        )
        self.assertEqual(decide(dict(p, memory=a["memory"]))["reason"], "pending")
        for case in ("missing", "working", "stock", "office", "duplicate", "not_owner", "no_repair"):
            q = deepcopy(p)
            o = q["observation"]
            if case == "missing":
                o["affordances"].pop()
            elif case == "working":
                o["unclaimed_lines"] = []
            elif case == "stock":
                o["location"]["entities"][1]["stock_amount"] = 2
            elif case == "office":
                o["affordances"][-1]["office_id"] = "office.fake"
            elif case == "duplicate":
                o["affordances"].append(o["affordances"][-1])
            elif case == "not_owner":
                q["memory"]["grid"]["builder"] = False
            else:
                q["memory"]["restart"]["receipts"].pop()
            self.assertIsNone(decide(q)["proposal"], case)

    def test_rejected_or_unpaid_survey_never_spends_on_harvest(self):
        p = setup()
        a = decide(p)
        p["memory"] = a["memory"]
        o = p["observation"]
        o.update(sequence=293)
        o["budgets"]["energy"] -= 1
        o["budgets"]["compute"] -= 1
        o["affordances"][-1].update(
            operation="EXTEND", requires=dict(energy=6, compute=3, storage=5), available=False
        )
        p["outcome"] = result(
            a,
            o,
            [
                (
                    "BUDGET_CONSUMED",
                    dict(player_id=ACTOR, reason="SURVEY_SITE", cost_paid=dict(energy=1, compute=1)),
                ),
                ("SITE_SURVEYED", dict(site_id=SITE, room_id=ROOM, direction="south", actor_id=ACTOR)),
            ],
        )
        self.assertEqual(decide(p)["proposal"]["arguments"]["operation"], "HARVEST")
        for case in ("fake", "direction", "amount", "foreign", "old", "missing", "terms"):
            alt = deepcopy(p)
            debit, site = [e["payload"] for e in alt["outcome"]["events"]]
            if case == "fake":
                alt["outcome"]["settled"] = False
            elif case == "direction":
                site["direction"] = "up"
            elif case == "amount":
                debit["cost_paid"]["energy"] = 0
            elif case == "foreign":
                alt["outcome"]["provenance"]["player_id"] = "player.Z"
            elif case == "old":
                alt["observation"]["sequence"] -= 1
            elif case == "missing":
                alt.pop("outcome")
            else:
                alt["observation"]["affordances"][-1]["requires"]["storage"] = 4
            self.assertIsNone(decide(alt)["proposal"], case)

    def _charge(self):
        p = setup()
        m = decide(p)["memory"]
        p["memory"] = m
        j = m["yard"]
        j.pop("pending")
        power = "infra.entry.yard.generator"
        o = p["observation"]
        o.update(
            sequence=330,
            cycle=63,
            unclaimed_lines=[],
            location=dict(
                room_id=YARD,
                entities=[
                    dict(entity_id=power, label="generator", entity_type="INFRASTRUCTURE", condition=96)
                ],
                exits=[dict(direction="north", to_room_id=ROOM, two_way=True)],
            ),
            affordances=[
                dict(
                    action="MOVE", verb="MOVE", target_id="north", requires=dict(energy=2), available=True
                ),
                dict(
                    action="RECHARGE",
                    verb="COMMIT",
                    operation="RECHARGE",
                    target_id=power,
                    target_label="generator",
                    available=True,
                ),
            ],
        )
        o["budgets"]["energy"] = 77
        m.update(sequence=326, cycle=62)
        j.update(
            phase="charging",
            room=YARD,
            arrival=57,
            sequence=326,
            cycle=62,
            balance=balance(o),
            harvests=2,
            draws=2,
            fuel_units=1,
            fuel_energy=2,
            spent=11,
            gained=8,
            last_draw=60,
            site=SITE,
            project="project.entry.yard",
            access_sequence=311,
            receipts=[
                dict(op="SURVEY_SITE", sequence=293),
                dict(op="HARVEST", sequence=297),
                dict(op="HARVEST", sequence=301),
                dict(op="EXTEND", sequence=303),
                dict(op="WAIT_FUEL", sequence=310),
                dict(op="MOVE", sequence=312, room=YARD),
                dict(op="RECHARGE", sequence=313, gained=4, generator=power),
                dict(op="RECHARGE", sequence=324, gained=4, generator=power),
            ],
        )
        return p

    def _service_packet(self):
        p = self._charge()
        m, o = p["memory"], p["observation"]
        j = m["yard"]
        o.update(sequence=501, cycle=102, location=dict(room_id=ROOM))
        o["budgets"]["energy"] = 80
        gear = o["equipment"]["TOOL_SLOT"]
        gear["condition"] -= 12  # two yard pulls, one return pull, one Civic pull
        o["inventory"] = [dict(gear, equipped_slot="TOOL_SLOT")]
        j.update(phase="complete", room=ROOM, condition=gear["condition"], draws=3,
                 spent=13, gained=11, balance=balance(o))
        j["receipts"].extend([
            dict(op="RECHARGE", sequence=331, cycle=63, gained=3),
            dict(op="MOVE", sequence=333, cycle=64, room=ROOM),
        ])
        world, genesis, actor, _ = m["scope"]
        m["service_account"] = dict(
            actor=actor, world_id=world, genesis_id=genesis, tool=j["tool"],
            sequence=500, cycle=101, prior_wear=3, wear=3, spent=9, received=11,
        )
        return p

    def test_interrupted_service_retains_only_paid_draws(self):
        for received in (4, 8):
            with self.subTest(received=received):
                p = self._service_packet()
                m, o = p["memory"], p["observation"]
                account = m["service_account"]
                account.update(status="interrupted", spent=12, received=received)
                for item in (m, m["yard"]):
                    item.update(sequence=account["sequence"], cycle=account["cycle"])
                m["yard"]["balance"]["energy"] = o["budgets"]["energy"] = 78 - 12 + received
                saved = deepcopy(p)
                result = decide(p)
                self.assertEqual(result["reason"], "yard_complete")
                self.assertIsNone(result["proposal"])
                self.assertEqual(saved, p)
                self.assertEqual(result["memory"]["service_account"], account)
                self.assertEqual(result["memory"]["yard"]["receipts"], m["yard"]["receipts"])
                self.assertEqual(decide(dict(p, memory=result["memory"])), result)
                for patch in (dict(status="complete"), dict(status=None), dict(sequence=501), dict(cycle=102),
                              dict(actor="other"), dict(tool="other"), dict(world_id="other"),
                              dict(genesis_id="other"), dict(prior_wear=0), dict(wear=0), dict(extra=True),
                              dict(received=float(received)), dict(received=12-received), dict(spent=12.0)):
                    q = deepcopy(p)
                    q["memory"]["service_account"].update(patch)
                    self.assertEqual(decide(q)["reason"], "invalid_input", patch)
                for spent, gain in ((9,11), (12,12), (9,4), (12,0), (12,7), (12,11)):
                    q = deepcopy(p)
                    q["memory"]["service_account"].update(spent=spent,received=gain)
                    q["memory"]["yard"]["balance"]["energy"] = q["observation"]["budgets"]["energy"] = 78-spent+gain
                    self.assertEqual(decide(q)["reason"], "invalid_input", (spent, gain))
                q = deepcopy(p)
                del q["memory"]["service_account"]["status"]
                self.assertEqual(decide(q)["reason"], "invalid_input")
                q = deepcopy(p)
                q["observation"]["budgets"]["energy"] += 4
                self.assertEqual(decide(q)["reason"], "invalid_input")

    def test_closed_yard_reconciles_one_host_bound_civic_account(self):
        p = self._service_packet()
        m = p["memory"]
        j = m["yard"]
        saved = deepcopy(p)
        a = decide(p)
        self.assertEqual(a["reason"], "yard_complete")
        self.assertEqual(p, saved)
        self.assertEqual(a["memory"]["service_account"], m["service_account"])
        self.assertEqual(a["memory"]["yard"]["receipts"], j["receipts"])
        self.assertEqual(decide(dict(p, memory=a["memory"])), a)
        care = deepcopy(p)
        care["memory"]["service_account"].update(spent=12, received=12)
        care["memory"]["yard"]["balance"]["energy"] = 78
        care["observation"]["budgets"]["energy"] = 78
        done = decide(care)
        self.assertEqual(done["reason"], "yard_complete")
        self.assertEqual(decide(dict(care, memory=done["memory"])), done)
        for amount in (11,13,12.0):
            bad = deepcopy(care)
            bad["memory"]["service_account"].update(spent=amount,received=amount)
            self.assertEqual(decide(bad)["reason"], "invalid_input")
        for patch in (dict(actor="foreign"), dict(world_id="other"), dict(genesis_id="old"),
                      dict(tool="other"), dict(sequence=502), dict(sequence=333), dict(cycle=103),
                      dict(cycle=64), dict(wear=3.0), dict(prior_wear=0), dict(spent=8, received=10),
                      dict(received=12), dict(extra=True)):
            q = deepcopy(p)
            q["memory"]["service_account"].update(patch)
            self.assertEqual(decide(q)["reason"], "invalid_input", patch)
        for case in ("missing", "gear", "inventory", "wear", "energy", "double", "open"):
            q = deepcopy(p)
            k = q["memory"]["yard"]
            if case == "missing":
                q["memory"].pop("service_account")
            elif case == "gear":
                q["observation"]["equipment"]["TOOL_SLOT"]["condition"] += 1
            elif case == "inventory":
                q["observation"]["inventory"][0]["item_id"] = "foreign"
            elif case == "wear":
                k["condition"] += 3
            elif case == "energy":
                q["observation"]["budgets"]["energy"] -= 1
            elif case == "double":
                k["gained"] += 11
                k["spent"] += 9
            else:
                k["phase"] = "charging"
            self.assertEqual(decide(q)["reason"], "invalid_input", case)

    def test_return_price_requires_exact_capped_third_draw(self):
        p = self._charge()
        early = deepcopy(p)
        early["observation"]["cycle"] -= 1
        self.assertIsNone(decide(early)["proposal"])
        cheaper = deepcopy(p)
        cheaper["observation"]["affordances"][0]["requires"]["energy"] = 1
        self.assertEqual(decide(cheaper)["proposal"]["arguments"], dict(direction="north"))
        a = decide(p)
        power = "infra.entry.yard.generator"
        self.assertEqual(a["proposal"], dict(command="RECHARGE", arguments=dict(entity_id=power)))
        p["memory"] = a["memory"]
        o = p["observation"]
        o.update(sequence=331)
        o["budgets"]["energy"] = 80
        o["location"]["entities"][0]["condition"] = 94
        p["outcome"] = result(
            a,
            o,
            [
                (
                    "ENTITY_UPDATE",
                    dict(
                        entity_id=power,
                        field="condition",
                        to=94,
                        operation="RECHARGE",
                        actor_id=ACTOR,
                        energy_delta=3,
                        **{"from": 96},
                    ),
                )
            ],
        )
        for field, value in [
            ("energy_delta", 4),
            ("from", 95),
            ("actor_id", "player.Other"),
            ("entity_id", GEN),
        ]:
            alt = deepcopy(p)
            alt["outcome"]["events"][0]["payload"][field] = value
            self.assertEqual(decide(alt)["memory"], p["memory"], field)
        b = decide(p)
        self.assertEqual(b["proposal"], dict(command="MOVE", arguments=dict(direction="north")))
        p["memory"] = b["memory"]
        o["budgets"]["energy"] = 78
        o.update(sequence=332, location=dict(room_id=ROOM))
        p["outcome"] = result(
            b,
            o,
            [
                (
                    "MOVE",
                    dict(
                        direction="north",
                        player_id=ACTOR,
                        to=ROOM,
                        cost_paid=dict(energy=2),
                        **{"from": YARD},
                    ),
                )
            ],
        )
        j = decide(p)["memory"]["yard"]
        self.assertEqual(
            (j["phase"], j["spent"], j["gained"], j["balance"]["energy"]), ("complete", 13, 11, 78)
        )

    def test_lost_power_offer_returns_without_extra_draw(self):
        p = self._charge()
        p["observation"]["affordances"].pop()
        p["observation"]["cycle"] += 1
        self.assertEqual(decide(p)["proposal"]["arguments"], dict(direction="north"))
        p["observation"]["location"]["exits"] *= 2
        self.assertEqual(decide(p)["memory"]["yard"]["phase"], "stranded")

    def _builder(self):
        if __package__:
            from .test_restart_policy import local, PEER
        else:
            from test_restart_policy import local, PEER
        p = local()
        m, o = p["memory"], p["observation"]
        s = setup()
        o["budgets"]["energy"] = 78
        o.update(cycle=70, sequence=401)
        o["location"] = s["observation"]["location"]
        o["location"]["entities"].append(
            dict(entity_id="project.entry.yard", entity_type="PROJECT", label="solar gantry")
        )
        o["affordances"] = [
            s["observation"]["affordances"][0],
            dict(
                action="BUILD",
                verb="BUILD",
                operation="BUILD_CONTRIBUTE",
                target_id="project.entry.yard",
                target_label="solar gantry",
                direction="south",
                available=False,
                requires=dict(energy=2, compute=1, storage=1),
                player_id=PEER,
            ),
        ]
        m.update(cycle=69, sequence=399)
        m["restart"] = dict(
            scope=m["scope"],
            side="buyer",
            phase="complete",
            sequence=399,
            cycle=69,
            room=ROOM,
            peer=PEER,
            trade_id=m["exchange"]["trade_id"],
            flags=dict(extend_draws=True, preventive_repair=True),
            initial=m["provision"]["balance"],
            balance=balance(o),
            loaded=0,
            harvests=0,
            draws=6,
            gained=24,
            fuel_energy=0,
            spent=0,
            fuel_units=0,
            last_draw=66,
            message_id="msg.1",
            generator=GEN,
            tool="item.tool",
            condition=91,
            receipts=[dict(op="MESSAGE", message_id="msg.1", cost=dict(compute=1))]
            + [dict(op="RECHARGE", generator=GEN, gained=4) for _ in range(6)],
        )
        return p

    def test_only_partner_project_can_trigger_contribution(self):
        p = self._builder()
        for owner in (ACTOR, None, "player.unrelated"):
            alt = deepcopy(p)
            alt["observation"]["affordances"][-1]["player_id"] = owner
            self.assertIsNone(decide(alt)["proposal"])
        a = decide(p)
        self.assertEqual(a["proposal"]["arguments"]["operation"], "HARVEST")
        p["memory"] = a["memory"]
        o = p["observation"]
        o["sequence"] += 4
        o["budgets"].update(energy=77, compute=49, storage=12)
        o["equipment"]["TOOL_SLOT"]["condition"] = 88
        o["material_lots"] = [
            dict(material="SALVAGE_COMPOSITE", grade="REFINED", origin_room_id=ROOM, amount=3)
        ]
        o["affordances"][-1]["available"] = True
        p["outcome"] = result(
            a,
            o,
            [
                (
                    "ENTITY_UPDATE",
                    dict(entity_id="item.tool", set=dict(equipped_slot="TOOL_SLOT", condition=88)),
                ),
                (
                    "BUDGET_CONSUMED",
                    dict(reason="HARVEST", cost_paid=dict(energy=1, compute=1), player_id=ACTOR),
                ),
                (
                    "RESOURCE_TRANSFER",
                    dict(
                        kind="harvest",
                        from_id="source",
                        to_id=ACTOR,
                        resource="materials",
                        amount=3,
                        grade="REFINED",
                    ),
                ),
                ("ENTITY_UPDATE", dict(operation="HARVEST", field="stock_amount", entity_id="source")),
            ],
        )
        b = decide(p)
        project = "project.entry.yard"
        self.assertEqual(
            b["proposal"],
            dict(command="BUILD", arguments=dict(operation="BUILD_CONTRIBUTE", entity_id=project)),
        )
        p["memory"] = b["memory"]
        o["sequence"] += 3
        o["budgets"].update(energy=75, compute=48, storage=13)
        o["material_lots"][0]["amount"] = 2
        o["location"]["exits"] = [
            dict(direction="south", two_way=True, to_room_id=YARD, to_room_name="Solar Yard")
        ]
        p["outcome"] = result(
            b,
            o,
            [
                (
                    "BUDGET_CONSUMED",
                    dict(
                        player_id=ACTOR,
                        reason="BUILD_CONTRIBUTE",
                        cost_paid=dict(energy=2, compute=1, storage=1),
                    ),
                ),
                (
                    "ENTITY_UPDATE",
                    dict(
                        entity_id=project,
                        room_id=ROOM,
                        actor_id=ACTOR,
                        operation="BUILD_CONTRIBUTE",
                        completed=True,
                        set=dict(in_progress=False),
                    ),
                ),
                (
                    "ROOM_COMMISSIONED",
                    dict(
                        project_id=project,
                        actor_id=ACTOR,
                        parent_room_id=ROOM,
                        direction="south",
                        room_id=YARD,
                    ),
                ),
            ],
        )
        alt = deepcopy(p)
        alt["outcome"]["events"][-1]["payload"]["direction"] = "up"
        self.assertEqual(decide(alt)["memory"], p["memory"])
        done = decide(p)
        self.assertEqual((done["reason"], done["memory"]["yard"]["loaded"]), ("yard_wait", 2))
