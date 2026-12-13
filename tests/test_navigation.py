"""A named room is presentation. A typed route still needs a unique personal quote."""
from copy import deepcopy
import importlib.util
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_foundry_policy import entry, ORIGIN, SITE
else:
    from test_foundry_policy import entry, ORIGIN, SITE

from noema_orin import annex_policy as annex, foundry_policy as foundry, yard_policy as yard


def view(role, direction, target, source=ORIGIN):
    o = entry()["observation"]
    o["location"].update(room_id=source, exits=[
        dict(direction=direction, two_way=True, to_room_id=target, destination_kind=role),
    ])
    o["affordances"][0]["target_id"] = direction
    return o


class Wayfinding(unittest.TestCase):
    def test_workshop_and_yard_are_chosen_by_kind(self):
        for name in (None, "Werkstatt", "Solar Yard", "Workshop Annex"):
            p = entry()
            o = p["observation"] = view("workshop", "up", SITE)
            o["location"]["exits"].append(dict(direction="south", two_way=True, to_room_id="room.yard",
                                                destination_kind="solar_yard"))
            if name is not None:
                for e in o["location"]["exits"]:
                    e["to_room_name"] = name
            self.assertEqual(annex._link(o, "up"), SITE)
            self.assertTrue(yard._link(o, "south", "room.yard"))
            self.assertFalse(yard._link(o, "south", "room.other"))
            self.assertEqual(foundry.decide(p)["proposal"], dict(command="MOVE", arguments=dict(direction="up")))

    def test_entry_returns_require_matching_kind_and_identity(self):
        for direction in ("north", "down"):
            o = view("entry", direction, ORIGIN, SITE)
            self.assertTrue(yard._link(o, "north", ORIGIN) if direction == "north" else annex._link(o, "down"))
            self.assertTrue(foundry.route(dict(origin=ORIGIN), o, "origin"))
            self.assertFalse(foundry.route(dict(origin="elsewhere"), o, "origin"))
            o["location"]["exits"][0].update(destination_kind="other", to_room_name="Civic Exchange")
            self.assertFalse(foundry.route(dict(origin=ORIGIN), o, "origin"))
            self.assertFalse(yard._link(o, "north", ORIGIN) if direction == "north" else annex._link(o, "down"))

    def test_discovery_and_reuse_require_affordance_and_consistent_identity(self):
        for key, role, direction in (("junction", "transit", "east"), ("mine", "foundry", "north")):
            o = view(role, direction, "room.destination")
            o["location"]["exits"].extend([
                dict(direction="up", to_room_id="room.a", destination_kind="other", two_way=True),
                dict(direction="down", to_room_id="room.b", destination_kind="other", two_way=True),
            ])
            choice = foundry.route({}, o, key)
            self.assertEqual(choice[3], dict(key=key, dest="room.destination"))
            self.assertEqual(choice, foundry.route({key: "room.destination"}, o, key))
            self.assertFalse(foundry.route({key: "elsewhere"}, o, key))
            for bad in (dict(acting_for="org.other"), dict(office_id="office.test"),
                        dict(available=False), dict(requires=dict(energy=3)), dict(target_id="west")):
                q = deepcopy(o)
                q["affordances"][0].update(bad)
                self.assertFalse(foundry.route({}, q, key))
            o["affordances"].clear()
            self.assertFalse(foundry.route({}, o, key))

    def test_bound_workshop_direction_and_known_id_cannot_change(self):
        job = dict(annex=SITE, origin=ORIGIN)
        self.assertFalse(foundry.route(job, view("workshop", "south", SITE), "annex"))
        self.assertFalse(foundry.route(job, view("entry", "east", ORIGIN, SITE), "origin"))
        self.assertFalse(foundry.route(dict(junction=None), view("transit", "east", "j"), "junction"))
        self.assertTrue(foundry.route(job, view("entry", "down", ORIGIN, SITE), "origin"))

    def test_no_downgrade_when_any_edge_is_tagged(self):
        for kind in ("other", "workshop", None, [], "unexpected"):
            o = view("workshop", "up", SITE)
            edges = o["location"]["exits"]
            edges[0]["to_room_name"] = "Workshop Annex"
            edges.append(dict(direction="north", two_way=True, to_room_id="room.other", destination_kind=kind))
            if kind == "other":
                del edges[0]["destination_kind"]
            self.assertFalse(annex._link(o, "up"))
            self.assertFalse(foundry.route(dict(annex=SITE), o, "annex"))
        o = view("other", "south", "yard")
        o["location"]["exits"][0]["to_room_name"] = "Solar Yard"
        self.assertFalse(yard._link(o, "south", "yard"))

    def test_self_duplicate_and_nonreciprocal_paths(self):
        for bad in (dict(direction="up"), dict(to_room_id=SITE), dict(direction="sideways"),
                    dict(to_room_id=ORIGIN), dict(two_way=False)):
            o = view("workshop", "up", SITE)
            o["location"]["exits"][0]["to_room_name"] = "Workshop Annex"
            extra = dict(direction="north", to_room_id="elsewhere", destination_kind="other", two_way=True)
            extra.update(bad)
            o["location"]["exits"].append(extra)
            self.assertFalse(annex._link(o, "up"), bad)
            self.assertFalse(foundry.route(dict(annex=SITE), o, "annex"), bad)

    def test_untagged_compatibility(self):
        p = entry()
        self.assertEqual(annex._link(p["observation"], "up"), SITE)
        self.assertTrue(foundry.decide(p)["proposal"])
        p["observation"]["location"]["exits"][0]["to_room_name"] = "new name"
        self.assertFalse(annex._link(p["observation"], "up"))
        self.assertFalse(foundry.decide(p)["proposal"])
