"""D-106: the model is asked whenever a verb it may pick is on the menu.

Live (2026-11-29, last 600 turns per member): `planner.focus` hid LOOK, INSPECT, WAIT and OBSERVE whenever any role
verb was on offer, counting verbs that `_ask` then hides because only the planner may send them (D-051, S11, D-059,
D-067, D-085): the speaker's notice (ORG_OFFICE_ACT) after its slot is used, the founder's welcome MESSAGE, TRADE
with any Player beside the surveyor. The model's menu came out empty, `_ask` returned None without asking, and the
generic adapter took the turn: INSPECT of the room's first entity, ranked first by noema-client `_RANK`. That was 420
of m05's 600 turns (70%, 219 INSPECTs of the target it had just inspected), 173 of m01's, 143 of m06's and 47 of
m02's: 783 of 3,600 fleet turns (22%).

The observation below is m05's at 07:13:49Z (ts 1795936429, cycle 23528): Civic Exchange, its notice slot for the
cycle used, every affordance trimmed to the fields the adapter reads.

PARKED (2026-11-29 10:50Z): these tests target the focus() variant. A real-model replay showed the model picks WAIT
on 15 of 15 such menus, and both this variant and the D-042 gate variant on this branch's tip turn the INSPECT churn
into WAIT runs that fire the loop breaker (m05 loop-break MOVEs 2% to 16%). That changes movement, which is grill Q3.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import unittest

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
HOME = "org.reach-compact.34df3bb5"
CX = "room.civic-exchange"


def _aff(action, target=None, *, requires=None, label=None, **extra):
    out = {"action": action, "available": True, "label": label or f"{action.title()} {target or ''}".strip(),
           "requires": requires or {}}
    if target is not None:
        out["target_id"] = target
    out.update(extra)
    return out


def speaker_obs(*, attention=3, energy=80):
    """m05 at 07:13:49Z: notice office held, the cycle's notice already posted, Players beside it."""
    affs = [
        _aff("INSPECT", "entity.salvage-cache", requires={"attention": 2}, cmd="inspect salvage-cache",
             kind="primary", verb="INSPECT"),
        _aff("HARVEST", "entity.salvage-cache", requires={"compute": 1, "energy": 2}, operation="HARVEST",
             cmd="harvest salvage-cache 1", kind="resource", verb="COMMIT"),
        _aff("INSPECT", "entity.relay.15ec525b", requires={"attention": 2}, cmd="inspect relay", kind="primary",
             verb="INSPECT"),
        {"action": "RECHARGE", "operation": "RECHARGE", "target_id": "entity.generator.19719d3a", "available": False,
         "reason": "Your energy is already full.", "verb": "COMMIT"},
        _aff("MOVE", "north", requires={"energy": 1}, cmd="move north", kind="move", verb="MOVE",
             label="Move north \u00b7 Relay Quarter"),
        _aff("MOVE", "down", requires={"energy": 1}, cmd="move down", kind="move", verb="MOVE",
             label="Move down \u00b7 Archive"),
        _aff("MESSAGE", "player.Rivet-Custodian", requires={"compute": 1}, cmd='message Rivet-Custodian "hello"',
             kind="social", verb="MESSAGE"),
        _aff("TRADE", "player.Rivet-Custodian", requires={"compute": 1},
             cmd="trade Rivet-Custodian offer=energy:1 want=energy:1", kind="social", verb="TRADE"),
        _aff("ORG_OFFICE_ACT", HOME, requires={"compute": 1}, operation="ORG_OFFICE_ACT",
             cmd=f'notice {HOME} "posted"', kind="org", authority_profile="PUBLISH_NOTICE",
             label="Post notice for Reach Compact"),
        _aff("LOOK", requires={"attention": 1}, cmd="look", kind="utility", verb="LOOK", label="Look around"),
        _aff("WAIT", cmd="wait", kind="utility", verb="WAIT", label="Wait"),
    ]
    return {
        "self": "player.Cantor-Speaker", "sequence": 97875, "cycle": 23528,
        "location": {"room_id": CX, "name": "Civic Exchange", "entities": [],
                     "exits": [{"direction": "north", "to_room_id": "room.relay-quarter"},
                               {"direction": "down", "to_room_id": "room.archive"}]},
        "resources": {"attention": attention, "compute": 63, "energy": energy, "influence": 40, "storage": 16},
        "last_consequence": "Notice posted for Reach Compact.",
        "players_here": [{"player_id": "player.Rivet-Custodian", "handle": "Rivet-Custodian"}],
        "affordances": affs, "inventory": [], "material_lots": [],
    }


def founder_obs(*, attention=2):
    """m01's commonest empty-menu turn: only its welcome MESSAGE (planner-only) is role work here."""
    return {
        "self": "player.Aphelia-Founder", "sequence": 98100, "cycle": 23540,
        "location": {"room_id": CX, "name": "Civic Exchange", "entities": [],
                     "exits": [{"direction": "north", "to_room_id": "room.relay-quarter"}]},
        "resources": {"attention": attention, "compute": 63, "energy": 78, "influence": 40, "storage": 16},
        "last_consequence": "You wait.",
        "players_here": [{"player_id": "player.device04cb207f6805", "handle": "device04cb207f6805"}],
        "affordances": [
            _aff("INSPECT", "entity.salvage-cache", requires={"attention": 2}, verb="INSPECT"),
            _aff("MOVE", "north", requires={"energy": 1}, verb="MOVE", label="Move north \u00b7 Relay Quarter"),
            _aff("MESSAGE", "player.device04cb207f6805", requires={"compute": 1},
                 cmd='message device04cb207f6805 "hello"', kind="social", verb="MESSAGE"),
            _aff("LOOK", requires={"attention": 1}, verb="LOOK"),
            _aff("WAIT", verb="WAIT"),
        ],
        "inventory": [], "material_lots": [],
    }


def _adapter(role):
    from noema_orin.orin_adapter import OrinAdapter
    from noema_orin.roles import role_for

    spec = role_for(role)
    a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
    a.allowed = frozenset(spec["allow"])
    a.verbs = set(spec["verbs"])
    a.supply = set(spec.get("supply") or ())
    a.builds = tuple(spec.get("builds") or ())
    a.focus_tracks = tuple(spec.get("focus_tracks") or ())
    a.default_args = dict(spec.get("args") or {})
    a.held_tracks = list(spec.get("focus_tracks") or ())  # tracks held: FOCUS is not on offer
    a.held_track = a.held_tracks[-1] if a.held_tracks else None
    a.role_handles = {"founder": "Aphelia-Founder", "speaker": "Cantor-Speaker"}
    a.memory, a.world_map = None, None
    a.health.role = f"x-{role}"
    a.explorer = role == "surveyor"
    return a


@unittest.skipUnless(_HAS_CLIENT, "requires noema_client")
class ModelMenuKeepsIdleVerbsBesidePlannerOnlyWork(unittest.TestCase):
    def test_speaker_model_menu_has_look_inspect_wait(self):
        """The live m05 menu: notice posted, nothing else in role. Before D-106 the model's menu was empty."""
        a = _adapter("speaker")
        menu = a._menu({"canonical": speaker_obs()})
        hidden = a._planner_only()
        model_menu = sorted({o["action"] for o in menu if o["action"] not in hidden})
        self.assertEqual(model_menu, ["INSPECT", "LOOK", "WAIT"])

    def test_speaker_menu_still_has_no_move(self):
        """S4 still holds: with role work on offer here (the notice), MOVE stays off the menu (routing is grill Q3)."""
        a = _adapter("speaker")
        menu = a._menu({"canonical": speaker_obs()})
        self.assertNotIn("MOVE", {o["action"] for o in menu})

    def test_speaker_turn_asks_the_model(self):
        a = _adapter("speaker")
        a._notice_slot = (CX, 23528)  # D-093: this cycle's notice is already up, so the planner passes
        seen = []

        def ask(context, options):
            seen.append(sorted({o["action"] for o in options if o["action"] not in a._planner_only()}))
            return None if not seen[-1] else __import__("noema_orin.orin_adapter", fromlist=["_proposal"])._proposal(
                next(o for o in options if o["action"] == "LOOK"), a.default_args, a.memory)

        a._ask = ask
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            p = a.decide({"canonical": speaker_obs()})
        turn = next(json.loads(x) for x in out.getvalue().splitlines() if x.startswith('{"turn"'))
        self.assertEqual(seen, [["INSPECT", "LOOK", "WAIT"]], "the model was asked, with idle perception on offer")
        self.assertEqual((p.action, turn["source"]), ("LOOK", "model"))

    def test_speaker_role_verb_the_model_may_pick_still_focuses(self):
        """ATTEST is role work the model may pick: idle perception stays hidden beside it, as before D-106."""
        a = _adapter("speaker")
        obs = speaker_obs()
        obs["affordances"].append(_aff("ATTEST", "entity.relay.15ec525b", requires={"attention": 1},
                                       operation="ATTEST", verb="COMMIT"))
        menu = a._menu({"canonical": obs})
        model_menu = sorted({o["action"] for o in menu if o["action"] not in a._planner_only()})
        self.assertEqual(model_menu, ["ATTEST"])

    def test_founder_welcome_message_does_not_empty_the_menu(self):
        a = _adapter("founder")
        menu = a._menu({"canonical": founder_obs()})
        model_menu = sorted({o["action"] for o in menu if o["action"] not in a._planner_only()})
        self.assertIn("INSPECT", model_menu)
        self.assertNotIn("MESSAGE", model_menu, "the welcome stays planner-only (S11, D-068)")

    def test_planner_only_is_what_ask_hides(self):
        from noema_orin.orin_adapter import TEXT_VERBS

        for role in ("founder", "quartermaster", "custodian", "archivist", "speaker", "surveyor"):
            a = _adapter(role)
            self.assertEqual(a._planner_only(), set(a._hidden_verbs()) | TEXT_VERBS, role)

    def test_ask_still_hides_planner_only_verbs(self):
        """The model never sees the notice, MESSAGE or TRADE: _ask's own filter is unchanged."""
        a = _adapter("speaker")
        captured = {}

        def chat(instruction, user, **kw):
            captured["user"] = json.loads(user)
            return {"choice": 0}

        a._chat = chat
        a._ask({"canonical": speaker_obs()}, a._menu({"canonical": speaker_obs()}))
        sent = {o["action"] for o in captured["user"]["options"]}
        self.assertEqual(sent, {"INSPECT", "LOOK", "WAIT"})


if __name__ == "__main__":
    unittest.main()
