"""Survey-based service needs a real return, local delivery and paid draws."""
from copy import deepcopy
import importlib.util
import json
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_survey_policy import start, dispatch, move, tick, EXITS, GEN, ROOM, YARD, ACTOR
    from .test_balance_policy import draw, tick as advance
else:
    from test_survey_policy import start, dispatch, move, tick, EXITS, GEN, ROOM, YARD, ACTOR
    from test_balance_policy import draw, tick as advance

from noema_orin import dispatch_policy as policy

LUMEN = "player.Lumen"
OWNER = "player.Atlas"
TEXT = "Survey power request for "+GEN
QUOTE = dict(action="RECHARGE", operation="RECHARGE", verb="COMMIT", target_id=GEN,
             target_label="generator", available=True)


def home(energy=40, usable=False):
    p = start(energy+6)
    move(p, dispatch(p), [("north", ROOM, 1)], "entity.alt", usable)
    move(p, tick(p), EXITS, GEN)
    move(p, tick(p), [("down", ROOM, 2)])
    move(p, tick(p), EXITS, GEN)
    p = json.loads(json.dumps(p).replace('"'+ACTOR+'"', '"'+LUMEN+'"'))
    o = p["observation"]
    o["players_here"] = [dict(player_id=OWNER, handle="Atlas")]
    o["organizations"][0]["offices"] = [dict(display_name="Works", status="OCCUPIED", holder_handle="Atlas")]
    o["affordances"].append(dict(action="MESSAGE", verb="MESSAGE", target_id=OWNER, available=True,
                                  requires=dict(compute=1)))
    return p


def delivered():
    p = home()
    a = policy.decide(p)
    o = p["observation"]
    o["budgets"]["compute"] -= 1
    o["sequence"] += 2
    seq = o["sequence"]
    mid = f"msg.{seq-1}.12ab34cd"
    events = [dict(event_type="MESSAGE", sequence=seq-1, payload=dict(
        sender_id=LUMEN, recipient_id=OWNER, text=TEXT, message_id=mid, cost_paid=dict(compute=1), delayed=False)),
        dict(event_type="MESSAGE_DELIVERED", sequence=seq, payload=dict(
            recipient_id=OWNER, message_id=mid, delivered_cycle=o["cycle"]))]
    p.update(memory=a["memory"], outcome=dict(ok=True, settled=True, request_id=a["request_id"],
             provenance=dict(player_id=LUMEN), events=events, observation=deepcopy(o)))
    return p


def online(p, condition=80):
    o = p["observation"]
    o.update(unclaimed_lines=[], affordances=[QUOTE], sequence=o["sequence"]+5)
    o["location"]["entities"][0]["condition"] = condition
    return p


class Dispatch(unittest.TestCase):
    def test_local_message_after_paid_outage_survey(self):
        for energy in (12, 40):
            p = home(energy)
            a = policy.decide(p)
            self.assertEqual(a["proposal"], dict(command="MESSAGE", arguments=dict(recipient_id=OWNER, text=TEXT)))
            self.assertEqual(a["memory"]["survey"]["phase"], "complete")
            self.assertEqual(policy.decide(dict(p, memory=a["memory"], outcome=None))["reason"], "pending")
        self.assertIsNone(policy.decide(home(41))["proposal"])
        self.assertIsNone(policy.decide(home(usable=True))["proposal"])

    def test_no_unpaid_or_invalid_alternative(self):
        for case in ("route", "identity", "charge", "cost", "scope", "office", "remote", "cycle"):
            p = home()
            o = p["observation"]
            if case == "scope":
                o["affordances"][-1]["acting_for"] = "org.other"
            elif case == "remote":
                o["players_here"].clear()
            elif case == "office":
                o["organizations"][0]["offices"][0]["holder_handle"] = "Other"
            else:
                o["affordances"].pop()
                base = policy.decide(p)
                p.update(memory=base["memory"], outcome=None)
                o["affordances"].append(home()["observation"]["affordances"][-1])
                alt = p["memory"]["survey"]["sites"][YARD]
                if case == "route":
                    alt["outbound"] = []
                elif case == "identity":
                    alt["generator"] = GEN
                elif case == "charge":
                    alt["usable"] = True
                elif case == "cost":
                    alt["cost"] += 1
                else:
                    alt["cycle"] += 1
            self.assertIsNone(policy.decide(p)["proposal"], case)

    def test_delivery_and_refusal(self):
        p = delivered()
        for key, value in (("text", "other"), ("recipient_id", LUMEN), ("delayed", True)):
            wrong = deepcopy(p)
            wrong["outcome"]["events"][0]["payload"][key] = value
            rejected = policy.decide(wrong)
            self.assertEqual(rejected["reason"], "invalid_input")
            self.assertEqual(rejected["memory"], p["memory"])
        p["outcome"].update(ok=False, settled=False, events=[])
        p["observation"]["budgets"]["compute"] += 1
        refused = policy.decide(p)
        self.assertEqual(refused["memory"]["dispatch"]["stop"], "refused")
        self.assertIsNone(policy.decide(dict(p, memory=refused["memory"], outcome=None))["proposal"])

    def test_wait_for_both_repairs_and_expire(self):
        self.assertIsNone(policy.decide(delivered())["proposal"])
        for condition in (50, 65, 70):
            self.assertIsNone(policy.decide(online(delivered(), condition))["proposal"])
        self.assertIsNotNone(policy.decide(advance(online(delivered(), 78), 15))["proposal"])
        self.assertEqual(policy.decide(advance(online(delivered()), 16))["memory"]["dispatch"]["stop"], "expired")

    def test_bounded_draws_preserve_knowledge_and_verify_personal_payment(self):
        p = online(delivered())
        history = deepcopy(p["memory"]["survey"])
        for _ in range(4):
            a = policy.decide(p)
            self.assertEqual(a["proposal"], dict(command="RECHARGE", arguments=dict(entity_id=GEN)))
            p = json.loads(json.dumps(draw(p, a)))
            wrong = deepcopy(p)
            wrong["outcome"]["events"][0]["payload"]["actor_id"] = OWNER
            self.assertEqual(policy.decide(wrong)["reason"], "invalid_input")
            paid = policy.decide(p)
            self.assertIsNone(paid["proposal"])
            p.update(memory=paid["memory"], outcome=None)
            self.assertIsNone(policy.decide(advance(p, 2))["proposal"])
            p = advance(p, 3)
        self.assertEqual(p["memory"]["survey"], history)
        g = p["memory"]["dispatch"]
        self.assertEqual((g["phase"], g["draws"], g["gained"], g["balance"]["energy"]), ("complete", 4, 16, 56))
        self.assertIsNone(policy.decide(p)["proposal"])
        g["receipts"][0]["text"] = "other"
        self.assertEqual(policy.decide(p)["reason"], "invalid_input")
