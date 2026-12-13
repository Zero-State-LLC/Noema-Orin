"""A route lesson must be justified by payments and delivered to the intended resident."""
from copy import deepcopy
import importlib.util
import json
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_peer_policy import steward, settle, draw, tick, QUOTE, GEN, policy as peer
else:
    from test_peer_policy import steward, settle, draw, tick, QUOTE, GEN, policy as peer

from noema_orin import tutor_owner as teacher, yard_policy as yard

HOME = "room.civic-exchange"
DEST = HOME+".yard"
ATLAS, LUMEN = "player.Atlas", "player.Lumen"
TEXT = "Power route v1 room.civic-exchange.yard infra.entry.yard.generator 2 2"


def ready():
    p = steward()
    for i in range(5):
        p = settle(p, peer.decide(p), i)
    p["observation"]["affordances"].append(QUOTE)
    for _ in range(3):
        p = draw(p, peer.decide(p))
        p = tick(dict(p, memory=peer.decide(p)["memory"], outcome=None), 3)
    p = json.loads(json.dumps(p).replace("room.origin", HOME))
    m, o = p["memory"], p["observation"]
    m["restart"].update(
        flags=dict(preventive_repair=True), initial=m["exchange"]["balance"], started=21, online=22,
        delivered=21, sequence=113, cycle=22, draws=0, harvests=0, fuel_units=0, message_id="msg.111.abcdef12",
        receipts=[dict(op="RESTORE", generator=GEN, sequence=112, cycle=22, cost=yard.grid.PRICE),
                  dict(op="REPAIR", generator=GEN, sequence=113, cycle=22, cost=yard.grid.REPAIR)])
    rows = [dict(op="EXTEND", room=HOME, cost=yard.EXTEND, sequence=114, cycle=23),
            dict(op="MOVE", room=DEST, cost=dict(energy=2), sequence=116, cycle=24),
            dict(op="RECHARGE", generator=yard.POWER, gained=4, condition=98, sequence=117, cycle=24),
            dict(op="RECHARGE", generator=yard.POWER, gained=4, condition=96, sequence=118, cycle=27),
            dict(op="MOVE", room=HOME, cost=dict(energy=2), sequence=119, cycle=27)]
    m["yard"].update(home=HOME, room=HOME, destination=DEST, generator=yard.POWER, project=yard.PROJECT,
                     site=yard.SITE, loaded=0, receipts=rows, harvests=0, draws=2, gained=8, spent=10,
                     initial=dict(m["exchange"]["balance"], energy=78), balance=m["exchange"]["balance"],
                     fuel_units=0, fuel_energy=0, arrival=24, last_draw=27, sequence=119, cycle=27,
                     access_sequence=115)
    o["players_here"].append(dict(player_id=LUMEN, handle="Lumen"))
    o["location"]["exits"] = [dict(direction="south", to_room_id=DEST, to_room_name="Solar Yard", two_way=True)]
    o["affordances"].extend([
        dict(action="MOVE", verb="MOVE", target_id="south", available=True, requires=dict(energy=2)),
        dict(action="MESSAGE", verb="MESSAGE", target_id=LUMEN, available=True, requires=dict(compute=1))])
    return draw(p, peer.decide(p))


def delivered():
    p = ready()
    a = teacher.decide(p)
    o = p["observation"]
    o["budgets"]["compute"] -= 1
    o["sequence"] += 2
    seq = o["sequence"]
    mid = f"msg.{seq-1}.abc123de"
    events = [dict(event_type="MESSAGE", sequence=seq-1, payload=dict(sender_id=ATLAS, recipient_id=LUMEN,
                   text=TEXT, message_id=mid, cost_paid=dict(compute=1), delayed=False)),
              dict(event_type="MESSAGE_DELIVERED", sequence=seq,
                   payload=dict(message_id=mid, recipient_id=LUMEN, delivered_cycle=o["cycle"]))]
    p.update(memory=a["memory"], outcome=dict(ok=True, settled=True, observation=deepcopy(o), events=events,
             request_id=a["request_id"], provenance=dict(player_id=ATLAS)))
    return p


class Lesson(unittest.TestCase):
    def test_paid_lesson_only_once(self):
        p = ready()
        a = teacher.decide(p)
        self.assertEqual(a["proposal"], dict(command="MESSAGE", arguments=dict(recipient_id=LUMEN, text=TEXT)))
        self.assertEqual(a["memory"]["lesson"]["support"]["sequences"], [116, 117, 118, 119])
        self.assertEqual(a["memory"]["call"]["gained"], 16)
        self.assertEqual(teacher.decide(dict(p, memory=a["memory"], outcome=None))["reason"], "pending")
        p = delivered()
        done = teacher.decide(p)
        self.assertEqual(done["memory"]["lesson"]["phase"], "complete")
        self.assertEqual(done["memory"]["lesson"]["receipts"][0]["text"], TEXT)
        for key in ("yard", "call", "restart", "mutual"):
            self.assertEqual(done["memory"][key], p["memory"][key])
        self.assertIsNone(teacher.decide(tick(dict(p, memory=done["memory"], outcome=None), 3))["proposal"])

    def test_no_unsupported_route_or_nonpersonal_action(self):
        packet = ready()
        for case in ("move", "condition", "generator", "cost", "order", "return", "link", "quote",
                     "scope", "remote", "duplicate", "unsettled", "later"):
            p = deepcopy(packet)
            o, y = p["observation"], p["memory"]["yard"]
            if case == "move":
                y["receipts"].pop()
            elif case == "condition":
                y["receipts"][3]["condition"] = 98
            elif case == "generator":
                y["receipts"][2]["generator"] = "entity.other"
            elif case == "cost":
                y["receipts"][-1]["cost"]["energy"] = 1
            elif case == "order":
                y["receipts"][1]["sequence"] = 117
            elif case == "return":
                y["receipts"][-1]["room"] = DEST
            elif case == "link":
                o["location"]["exits"][0]["two_way"] = False
            elif case == "quote":
                o["affordances"][-2]["requires"]["energy"] = 1
            elif case == "scope":
                o["affordances"][-1]["acting_for"] = "org.mutual"
            elif case == "remote":
                o["players_here"].pop()
            elif case == "duplicate":
                o["affordances"].append(o["affordances"][-1])
            elif case == "unsettled":
                p["outcome"]["settled"] = False
            else:
                p = tick(p, 1)
            self.assertIsNone(teacher.decide(p)["proposal"], case)

    def test_delivery_or_refusal_is_scoped(self):
        packet = delivered()
        for case in ("recipient", "owner", "receipt", "world", "text", "cost", "delayed", "balance"):
            p = deepcopy(packet)
            r = p["outcome"]
            if case == "recipient":
                r["events"][1]["payload"]["recipient_id"] = ATLAS
            elif case == "owner":
                r["provenance"]["player_id"] = LUMEN
            elif case == "receipt":
                r["request_id"] = "other"
            elif case == "world":
                r["observation"]["genesis_id"] = "other"
            elif case == "text":
                r["events"][0]["payload"]["text"] += " extra"
            elif case == "cost":
                r["events"][0]["payload"]["cost_paid"] = {}
            elif case == "delayed":
                r["events"][0]["payload"]["delayed"] = True
            else:
                r["observation"]["budgets"]["compute"] -= 1
            result = teacher.decide(p)
            self.assertEqual(result["reason"], "invalid_input", case)
            self.assertEqual(result["memory"], p["memory"])
        packet["outcome"].update(ok=False, settled=False, events=[])
        packet["observation"]["budgets"]["compute"] += 1
        denied = teacher.decide(packet)
        self.assertEqual(denied["memory"]["lesson"]["phase"], "deferred")
        self.assertFalse(denied["memory"]["lesson"]["receipts"])
        self.assertIsNone(teacher.decide(dict(packet, memory=denied["memory"], outcome=None))["proposal"])
