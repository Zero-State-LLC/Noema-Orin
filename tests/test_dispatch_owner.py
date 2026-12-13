"""A second resident must independently request the renewed service."""
import unittest
import importlib.util
if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_peer_policy import steward, settle, draw, tick, QUOTE, GEN, policy
    from .test_renew_policy import lapse
else:
    from test_peer_policy import steward, settle, draw, tick, QUOTE, GEN, policy
    from test_renew_policy import lapse

from noema_orin import dispatch_owner as owner


def second():
    p = steward()
    for i in range(5):
        p = settle(p, policy.decide(p), i)
    p["observation"]["affordances"].append(QUOTE)
    for _ in range(4):
        p = draw(p, policy.decide(p))
        p = tick(dict(p, memory=policy.decide(p)["memory"], outcome=None), 3)
    p = lapse(p, 2)
    o = p["observation"]
    o["messages"][-1].update(sender_id="player.Lumen", text="Survey power request for "+GEN)
    o["players_here"].append(dict(player_id="player.Lumen"))
    return p


class Owner(unittest.TestCase):
    def test_two_independent_jobs(self):
        p = second()
        for step in range(5):
            a = owner.decide(p)
            self.assertIsNotNone(a["proposal"], (step, a["reason"]))
            self.assertEqual(a["memory"]["call"]["requester"], "player.Lumen")
            self.assertEqual(a["memory"]["call_history"][0]["gained"], 16)
            p = settle(p, a, step)
        self.assertEqual(owner.decide(p)["memory"]["call"]["phase"], "complete")

    def test_invalid_dispatch(self):
        for case in ("forged", "absent", "replayed", "short", "duplicate", "stale"):
            p = second()
            o = p["observation"]
            msg = o["messages"][-1]
            if case == "forged":
                msg.update(sender_id="player.Guest")
            elif case == "absent":
                o["players_here"].clear()
            elif case == "replayed":
                msg.update(message_id=p["memory"]["call"]["message_id"])
            elif case == "short":
                p["memory"]["call"]["recharges"].pop()
            elif case == "duplicate":
                o["messages"].append(msg.copy())
            else:
                msg["delivered_cycle"] -= 4
            self.assertIsNone(owner.decide(p)["proposal"], case)
