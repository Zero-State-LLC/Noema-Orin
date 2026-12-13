"""Peer requests and draws must be grounded in distinct Worker receipts."""
from copy import deepcopy
import importlib.util
import json
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_balance_policy import draw, tick, GEN, settle, request
    from .test_continuity_policy import ready, PEERS
else:
    from test_balance_policy import draw, tick, GEN, settle, request
    from test_continuity_policy import ready, PEERS

from noema_orin import peer_policy as policy, care_policy, continuity_policy as continuity

FOUNDER, OWNER = "player.Cinder", "player.Atlas"
TEXT = "Maintenance power request for "+GEN
QUOTE = dict(action="RECHARGE", operation="RECHARGE", verb="COMMIT", target_id=GEN,
             target_label="generator", available=True)


def founder():
    p = json.loads(json.dumps(ready()).replace('"'+PEERS["founder"]+'"', '"'+FOUNDER+'"')
                   .replace('"'+PEERS["steward"]+'"', '"'+OWNER+'"'))
    m = continuity.decide(p)["memory"]
    o, j = p["observation"], m["continuity"]
    m["restart"]["generator"] = GEN
    for trip in range(6):
        cycle = 60 + 10*trip
        seq = 200 + 20*trip
        j["signals"].append(dict(cycle=cycle, recovered=cycle+5, sequence=seq))
        for offset, r in enumerate(m["replenish"]["receipts"][:5]):
            j["receipts"].append(dict(r, sequence=seq+offset+1, cycle=cycle))
        j["burns"].append(dict(cycle=cycle+1, sequence=seq+7, gained=2, purpose="surplus"))
    for index in range(14):
        cycle = 130 + 5*index
        seq = 330 + 10*index
        j["receipts"].append(dict(op="HARVEST", sequence=seq, cycle=cycle, cost=dict(energy=1, compute=1),
                                  source="entity.salvage-cache", purpose="fuel_top_up", received=3))
        j["burns"].extend(dict(cycle=cycle+k, sequence=seq+k, gained=2, purpose="reserve") for k in (1, 2, 3))
    j.update(sequence=500, cycle=201, phase="complete", harvests=20, spent=104, fuel_units=48, fuel_energy=96,
             condition=31, balance=dict(j["balance"], energy=38))
    m.update(sequence=500, cycle=201)
    o["budgets"]["energy"] = 38
    o["equipment"]["TOOL_SLOT"]["condition"] = 31
    o.update(sequence=501, cycle=202, unclaimed_lines=["The generator is unclaimed."],
             players_here=[dict(player_id=OWNER, handle="Atlas")],
             affordances=[dict(action="MESSAGE", verb="MESSAGE", target_id=OWNER,
                               requires=dict(compute=1), available=True)])
    o["location"]["entities"] = [dict(label="generator", entity_type="INFRASTRUCTURE", entity_id=GEN, condition=49)]
    return dict(p, memory=m)


def delivered(initial=49):
    p = founder()
    p["observation"]["location"]["entities"][0]["condition"] = initial
    action = policy.decide(p)
    o = p["observation"]
    o["budgets"]["compute"] -= 1
    o["sequence"] += 2
    events = [dict(event_type="MESSAGE", sequence=502,
                   payload=dict(sender_id=FOUNDER, recipient_id=OWNER, text=TEXT, message_id="msg.502.ab12cd34",
                                cost_paid=dict(compute=1), delayed=False)),
              dict(event_type="MESSAGE_DELIVERED", sequence=503, payload=dict(
                  recipient_id=OWNER, message_id="msg.502.ab12cd34", delivered_cycle=o["cycle"]))]
    p.update(memory=action["memory"], outcome=dict(ok=True, settled=True, request_id=action["request_id"],
             observation=deepcopy(o), provenance=dict(player_id=FOUNDER), events=events))
    return p


def steward():
    p = json.loads(json.dumps(request()).replace('"player.Partner"', '"'+FOUNDER+'"'))
    p["observation"]["players_here"] = [dict(player_id=FOUNDER, handle="Cinder")]
    p["observation"]["messages"][0].update(sender_id=FOUNDER, text=TEXT)
    return p


class Power(unittest.TestCase):
    def test_request_is_opt_in_and_personal(self):
        p = founder()
        self.assertIsNone(care_policy.decide(p)["proposal"])
        a = policy.decide(p)
        self.assertEqual(a["proposal"], dict(command="MESSAGE", arguments=dict(recipient_id=OWNER, text=TEXT)))
        self.assertEqual(policy.decide(dict(p, memory=a["memory"]))["reason"], "pending")
        for case in ("office", "quote", "peer", "generator", "assignment", "history"):
            q = deepcopy(p)
            o = q["observation"]
            if case == "office":
                o["organizations"][0]["offices"][0]["holder_player_id"] = "player.Other"
            elif case == "quote":
                o["affordances"][0]["acting_for"] = "org.example"
            elif case == "peer":
                o["players_here"].clear()
            elif case == "generator":
                o["unclaimed_lines"].clear()
            elif case == "assignment":
                q["memory"]["restart"]["generator"] = "entity.other"
            else:
                q["memory"]["continuity"]["signals"].pop()
            self.assertIsNone(policy.decide(q)["proposal"], case)

    def test_delivery_must_be_local_and_exact(self):
        for key, value in [("sender_id", OWNER), ("text", "other"), ("delayed", True), ("recipient_id", FOUNDER)]:
            p = delivered()
            p["outcome"]["events"][0]["payload"][key] = value
            self.assertEqual(policy.decide(p)["reason"], "invalid_input")
        p = delivered()
        a = policy.decide(p)
        self.assertEqual(a["memory"]["peer"]["phase"], "waiting")
        self.assertIsNone(a["proposal"])
        p.update(memory=a["memory"], outcome=None)
        self.assertIsNone(policy.decide(tick(p, 1))["proposal"])
        p["observation"].update(unclaimed_lines=[], affordances=[QUOTE])
        p["observation"]["location"]["entities"][0]["condition"] = 79
        self.assertIsNotNone(policy.decide(tick(p, 15))["proposal"])
        self.assertEqual(policy.decide(tick(p, 16))["memory"]["peer"]["phase"], "deferred")

    def test_observed_initial_and_restore_cap_determine_first_draw(self):
        for initial in (25, 39, 49, 50, 90):
            p = delivered(initial)
            o = p["observation"]
            o.update(unclaimed_lines=[], affordances=[QUOTE])
            for gain, eligible in [(0, False), (15, False), (20, False), (28, True), (30, True),
                                   (33, True), (35, True), (38, True), (40, True), (42, False)]:
                o["location"]["entities"][0]["condition"] = min(50, initial)+gain
                result = policy.decide(p)
                self.assertEqual(result["proposal"] is not None, eligible, (initial, gain))
            p["memory"]["peer"]["initial_condition"] += 1
            self.assertEqual(policy.decide(p)["reason"], "invalid_input")

    def test_refusal_prevents_repeat(self):
        p = delivered()
        p["outcome"].update(ok=False, settled=False, events=[])
        p["observation"]["budgets"]["compute"] += 1
        stopped = policy.decide(p)
        self.assertEqual(stopped["memory"]["peer"]["stop"], "refused")
        p.update(memory=stopped["memory"], outcome=None)
        self.assertIsNone(policy.decide(tick(p, 1))["proposal"])

    def test_receipt_bound_draws_and_restart(self):
        p = delivered()
        p["observation"].update(unclaimed_lines=[], affordances=[QUOTE])
        p["observation"]["location"]["entities"][0]["condition"] = 79
        history = deepcopy(p["memory"]["continuity"])
        for i in range(4):
            action = policy.decide(p)
            self.assertEqual(action["proposal"], dict(command="RECHARGE", arguments=dict(entity_id=GEN)))
            p = json.loads(json.dumps(draw(p, action)))
            wrong = deepcopy(p)
            wrong["outcome"]["events"][0]["payload"]["energy_delta"] = 5
            self.assertEqual(policy.decide(wrong)["reason"], "invalid_input")
            paid = policy.decide(p)
            self.assertIsNone(paid["proposal"])
            p.update(memory=paid["memory"], outcome=None)
            self.assertIsNone(policy.decide(tick(p, 2))["proposal"])
            p = tick(p, 3)
        g = p["memory"]["peer"]
        self.assertEqual((g["phase"], g["draws"], g["gained"], g["balance"]["energy"]), ("complete", 4, 16, 54))
        self.assertEqual(p["memory"]["continuity"], history)
        self.assertIsNone(policy.decide(p)["proposal"])
        g["receipts"][1]["gained"] += 1
        self.assertEqual(policy.decide(p)["reason"], "invalid_input")

    def test_no_guest_fallback(self):
        self.assertIsNone(policy.decide(request())["proposal"])
        for case in ("sender", "remote", "expired", "duplicate", "wrong", "recipient"):
            p = steward()
            o = p["observation"]
            msg = o["messages"][0]
            if case == "sender":
                msg["sender_id"] = "player.Guest"
            elif case == "remote":
                o["players_here"].clear()
            elif case == "expired":
                msg["delivered_cycle"] -= 4
            elif case == "duplicate":
                o["messages"].append(msg.copy())
            elif case == "wrong":
                msg["text"] += " visit 2"
            else:
                msg["recipient_id"] = FOUNDER
            self.assertIsNone(policy.decide(p)["proposal"], case)

    def test_steward_service_and_four_draws(self):
        p = steward()
        for i in range(5):
            a = policy.decide(p)
            self.assertEqual(a["memory"]["call"]["requester"], FOUNDER)
            p = settle(p, a, i)
        p["observation"]["affordances"].append(QUOTE)
        for _ in range(4):
            a = policy.decide(p)
            self.assertEqual(a["proposal"]["command"], "RECHARGE")
            p = draw(p, a)
            paid = policy.decide(p)
            p = tick(dict(p, memory=paid["memory"], outcome=None), 3)
        self.assertEqual(p["memory"]["call"]["gained"], 16)
        self.assertIsNone(policy.decide(p)["proposal"])
