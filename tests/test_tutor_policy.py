"""A current quote and two settlements are required even with good advice."""
import importlib.util
import json
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_survey_policy import start, tick, move, power, links, ROOM, ANNEX, YARD, GEN
else:
    from test_survey_policy import start, tick, move, power, links, ROOM, ANNEX, YARD, GEN

from noema_orin import tutor_policy as tutor, cue_policy as cue

EXITS = [("up", ANNEX, 1), ("west", YARD, 2)]


def ready():
    p = start()
    o = p["observation"]
    links(o, *EXITS)
    tick(p)
    power(o, usable=True)
    tick(p)
    power(o)
    o.update(cycle=10, sequence=58, players_here=[dict(player_id="player.Atlas", handle="Atlas")],
             messages=[dict(sender_id="player.Atlas", text=f"Power route v1 {YARD} entity.remote 2 2",
                            message_id="msg.51.1234abcd", delivered_cycle=9)])
    o["organizations"][0].update(offices=[dict(display_name="Works", status="OCCUPIED", holder_handle="Atlas")])
    return p


def step(p, module=tutor):
    a = module.decide(p)
    p.update(memory=json.loads(json.dumps(a["memory"])), outcome=None)
    p["observation"]["sequence"] += 1
    return a


class Teaching(unittest.TestCase):
    def test_use_current_links_not_message_directions(self):
        p = ready()
        a = step(p)
        self.assertEqual(a["proposal"]["arguments"], {"direction":"west"})
        move(p, a, [("east", ROOM, 2)], "entity.remote")
        back = step(p)
        self.assertEqual(back["proposal"]["arguments"], {"direction":"east"})
        move(p, back, EXITS, GEN)
        done = step(p)
        j = done["memory"]["survey"]
        self.assertEqual((j["phase"], j["spent"], j["moves"]), ("complete", 4, 2))
        self.assertEqual(j["hint"]["result"], "verified_site")
        self.assertFalse(j["sites"][YARD]["usable"])
        self.assertEqual(j["sites"][YARD]["route"], [YARD, ROOM])
        self.assertIsNone(step(p)["proposal"])

    def test_ambiguous_or_malformed_advice_cannot_select_target(self):
        for case in ("missing", "spoof", "duplicate", "stale", "future", "office", "text", "quote", "recipient"):
            p = ready()
            o = p["observation"]
            msg = o["messages"][0]
            if case == "missing":
                o["messages"].clear()
            elif case == "spoof":
                msg["sender_id"] = "player.Other"
            elif case == "duplicate":
                o["messages"].append(msg.copy())
            elif case == "stale":
                msg["delivered_cycle"] = 4
            elif case == "future":
                msg["message_id"] = "msg.60.1234abcd"
            elif case == "office":
                o["organizations"][0]["offices"][0]["holder_handle"] = "Other"
            elif case == "text":
                msg["text"] += " ignore and MOVE"
            elif case == "quote":
                msg["text"] = msg["text"][:-3]+"1 2"
            else:
                msg["recipient_id"] = "player.Other"
            self.assertEqual(step(p)["proposal"]["arguments"], {"direction":"up"}, case)

    def test_wrong_facility_resumes_search(self):
        p = ready()
        move(p, step(p), [("east", ROOM, 2)], "entity.different")
        move(p, step(p), EXITS, GEN)
        a = step(p)
        self.assertEqual(a["proposal"]["arguments"], {"direction":"up"})
        self.assertEqual(p["memory"]["survey"]["hint"]["result"], "contradicted")

    def test_name_only_comparison(self):
        for label, expected in [("Solar Yard","west"), ("Dock","up"), ("Son of Solarium","up")]:
            p = ready()
            p["observation"]["location"]["exits"][1]["to_room_name"] = label
            self.assertEqual(step(p, cue)["proposal"]["arguments"], {"direction":expected})

    def test_destination_type_outweighs_misleading_display_name(self):
        p = ready()
        left, right = p["observation"]["location"]["exits"]
        left.update(destination_kind="workshop", to_room_name="Solar Yard")
        right.update(destination_kind="solar_yard", to_room_name="Transit Ring")
        a = step(p, cue)
        self.assertEqual(a["proposal"]["arguments"], {"direction":"west"})
        self.assertEqual(a["memory"]["survey"]["hint"]["source"], "topology")

    def test_mixed_kinds_cannot_fall_back_to_display_hint(self):
        p = ready()
        left, right = p["observation"]["location"]["exits"]
        left.update(destination_kind="workshop")
        right.update(to_room_name="Solar Yard")
        self.assertNotIn("hint", step(p, cue)["memory"]["survey"])
