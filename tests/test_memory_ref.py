"""D-163: a COMMEMORATE or REMEDIATE names its memory where the engine reads it.

The pinned client sends a COMMIT proposal's target as `entity_id`. The engine's COMMEMORATE reads its memory only from
`attractor_id` or `scar_id`, and REMEDIATE only from `scar_id` (world-actions.ts:5254 and :5325 at acfac76f). A bare
target was lost, so COMMEMORATE checked the room's first crystallized lore instead: all 27 of m01's model-chosen
COMMEMORATEs in the #355 soak named one offered, uncommemorated scar and were refused "already commemorated here".
"""
import contextlib
import io
import unittest
from types import SimpleNamespace as NS

try:
    from noema_client.types import ActionProposal
    _HAS_CLIENT = True
except ImportError:
    _HAS_CLIENT = False


class WithMemoryRef(unittest.TestCase):
    def ref(self, proposal):
        from noema_orin.orin_adapter import _with_memory_ref
        return _with_memory_ref(proposal)

    def test_a_bare_target_becomes_scar_id(self):
        for verb in ("COMMEMORATE", "REMEDIATE"):
            with self.subTest(verb=verb):
                p = NS(action=verb, target_id="scar.x", arguments={"kind": "utility", "operation": verb})
                out = self.ref(p)
                self.assertEqual(out.arguments["scar_id"], "scar.x")
                self.assertEqual(out.target_id, "scar.x")
                self.assertEqual(out.arguments["kind"], "utility")
                self.assertNotIn("scar_id", p.arguments, "the caller's proposal is not changed in place")

    def test_a_commit_carrying_the_operation_is_named_too(self):
        out = self.ref(NS(action="COMMIT", target_id="lore.a", arguments={"operation": "COMMEMORATE"}))
        self.assertEqual(out.arguments["scar_id"], "lore.a")

    def test_an_explicit_ref_is_kept(self):
        for args in ({"attractor_id": "lore.a", "target_id": "lore.a"}, {"scar_id": "scar.y", "target_id": "scar.y"}):
            with self.subTest(args=args):
                p = NS(action="COMMEMORATE", target_id="scar.x", arguments=dict(args))
                self.assertIs(self.ref(p), p)

    def test_other_verbs_and_targetless_proposals_are_untouched(self):
        for p in (NS(action="REPAIR", target_id="entity.a", arguments={}),
                  NS(action="COMMEMORATE", target_id=None, arguments={}),
                  NS(action="WAIT", target_id=None, arguments={}),
                  None):
            with self.subTest(p=p):
                self.assertIs(self.ref(p), p)

    def test_the_named_ref_is_the_one_the_journal_marks(self):
        from noema_orin.outcome_memory import _markers
        out = self.ref(NS(action="COMMEMORATE", target_id="scar.x", arguments={"operation": "COMMEMORATE"}))
        self.assertEqual(_markers({"location": {"room_id": "room.a"}}, out, {}), [["scar.x", "commemorated", "room.a"]])


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class DecideNamesTheMemory(unittest.TestCase):
    def test_decide_returns_the_named_ref(self):
        """decide() fills scar_id whatever chose the proposal; here the planner is stubbed to a bare target."""
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        spec = role_for("founder")
        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        a.allowed = frozenset(spec["allow"]) | {"COMMEMORATE"}
        a.verbs = set(spec["verbs"]) | {"COMMEMORATE"}
        a.supply = set(spec.get("supply") or ())
        a.default_args = dict(spec.get("args") or {})
        a.memory = None
        a._plan = lambda *_a, **_k: ActionProposal(action="COMMEMORATE", target_id="scar.x",
                                                    arguments={"operation": "COMMEMORATE", "kind": "utility"})
        canonical = {
            "sequence": 5, "self": "player.m01",
            "location": {"room_id": "room.a", "exits": []},
            "resources": {"energy": 40, "attention": 10, "influence": 5, "compute": 2, "storage": 16},
            "available_actions": [{"action": "COMMEMORATE", "verb": "COMMIT", "operation": "COMMEMORATE",
                                   "target_id": "scar.x", "available": True, "kind": "utility"}],
        }
        with contextlib.redirect_stdout(io.StringIO()):
            out = a.decide({"canonical": canonical})
        self.assertEqual(out.action, "COMMEMORATE")
        self.assertEqual(out.arguments.get("scar_id"), "scar.x")


if __name__ == "__main__":
    unittest.main()
