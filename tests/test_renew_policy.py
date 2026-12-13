"""A generator visit is authorized only by a new delivered request and paid prior work."""
from copy import deepcopy
import importlib.util
import json
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_call_policy import request, settle, GEN
else:
    from test_call_policy import request, settle, GEN

from noema_orin import renew_policy as renew, call_policy


def lapse(previous, visit):
    p = deepcopy(previous)
    o = p["observation"]
    o.update(sequence=o["sequence"]+30, cycle=o["cycle"]+12,
             unclaimed_lines=["The generator is unclaimed."], affordances=request()["observation"]["affordances"])
    o["messages"].append(dict(message_id=f"msg.{o['sequence']-1}.abcdef12", sender_id="player.Guest",
                              text=f"Request generator service for {GEN} visit {visit}", delivered_cycle=o["cycle"]))
    o["location"]["entities"][0]["condition"] = 49
    o["location"]["entities"][1]["stock_amount"] = 12  # regenerated before next lapse
    return p


def complete(p):
    for step in range(5):
        action = renew.decide(p)
        if not action["proposal"]:
            raise AssertionError((step, action["reason"]))
        p = json.loads(json.dumps(settle(p, action, step)))
    done = renew.decide(p)
    if done["reason"] != "call_complete":
        raise AssertionError(done["reason"])
    return dict(p, outcome=None, memory=done["memory"])


class Renew(unittest.TestCase):
    def test_three_ordered_visits_across_restarts_with_no_self_charge(self):
        p = request()
        for n in range(1, 4):
            p = complete(p if n == 1 else lapse(p, n))
            current = p["memory"]["call"]
            jobs = p["memory"]["call_history"] + [current]
            self.assertEqual([j["visit"] for j in jobs], list(range(1, n + 1)))
            self.assertEqual(current["balance"]["energy"], 76-16*n)
            self.assertEqual(current["condition"], 91-6*n)
            self.assertEqual([r["op"] for r in current["receipts"]],
                             ["HARVEST", "HARVEST", "RESTORE", "REPAIR", "REPAIR"])
            self.assertIsNone(renew.decide(p)["proposal"])
        self.assertIsNone(renew.decide(lapse(p, 4))["proposal"])

    def test_old_once_only_entrypoint_does_not_renew(self):
        p = request()
        for index in range(5):
            p = settle(p, call_policy.decide(p), index)
        done = call_policy.decide(p)
        next_input = lapse(dict(p, memory=done["memory"], outcome=None), 2)
        self.assertIsNone(call_policy.decide(next_input)["proposal"])

    def test_new_message_cannot_override_lapse_or_past_accounting(self):
        done = complete(request())
        for case in ("old", "wrong", "reordered", "forged", "not_lapsed", "wrong_sender",
                     "duplicate", "wrong_owner", "scarred", "compute", "busy", "stale_tool", "failed"):
            p = lapse(done, 2)
            m, o = p["memory"], p["observation"]
            msg = o["messages"][-1]
            if case == "old":
                msg["delivered_cycle"] -= 5
            elif case == "wrong":
                msg["text"] = msg["text"][:-1]+"3"
            elif case == "reordered":
                msg["message_id"] = "msg.204.aaaabbbb"
            elif case == "forged":
                m["call"]["receipts"][-1]["cost"]["energy"] = 0
            elif case == "not_lapsed":
                o["unclaimed_lines"].clear()
            elif case == "wrong_sender":
                msg["sender_id"] = "player.Mimic"
            elif case == "duplicate":
                o["messages"].append(msg)
            elif case == "wrong_owner":
                m["grid"]["builder"] = False
            elif case == "scarred":
                o["location"]["entities"][0]["scar"] = True
            elif case == "compute":
                o["budgets"]["compute"] = 8
            elif case == "busy":
                m["call"]["phase"] = "deferred"
            elif case == "stale_tool":
                o["equipment"]["TOOL_SLOT"]["condition"] -= 1
            else:
                m["call"]["receipts"][-1]["condition"] = 1
            self.assertIsNone(renew.decide(p)["proposal"], case)

    def test_recovery_rejects_tampered_prior_visits(self):
        done = complete(lapse(complete(request()), 2))
        for key, value in (("visit", 2), ("scope", ["w", "g", "player.other", "resident"]),
                           ("receipts", []), ("message_id", "msg.300.deadbeef"), ("initial", {}),
                           ("condition", 100), ("phase", "deferred"), ("fuel_energy", 4)):
            p = lapse(done, 3)
            p["memory"]["call_history"][0][key] = value
            self.assertIsNone(renew.decide(p)["proposal"], key)

    def test_changed_third_visit_energy_and_pending_retry(self):
        p = lapse(complete(lapse(complete(request()), 2)), 3)
        low = deepcopy(p)
        low["observation"]["budgets"]["energy"] = 27
        self.assertIsNone(renew.decide(low)["proposal"])
        decision = renew.decide(p)
        self.assertEqual(decision["memory"]["call"]["visit"], 3)
        held = renew.decide(dict(p, memory=decision["memory"]))
        self.assertIsNone(held["proposal"])
        self.assertEqual(held["reason"], "pending")
