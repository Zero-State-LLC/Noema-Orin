"""D-160 (replaces D-102's lot check): REFINE is offered exactly when the engine marks it available.

D-102 found the engine advertising REFINE on budgets alone, then consuming 2 units "SOUND or better", so m03 spent
REFINED lots to make one REFINED lot. The adapter re-checked the lots itself, copying the engine's lot squaring.
Noema #990 (1d8b3f61, 2026-11-30) fixed it at the source: at ENGINE_PIN, REFINE is listed only when the reconciled
lots hold 2 SOUND units of the material, `available` means it can be paid for (actions.ts:5802), and the command
consumes exactly SOUND (world-actions.ts:6164). The adapter now trusts `available` and copies nothing.
"""
from __future__ import annotations

import importlib.util
import unittest

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None

REFINE = {"action": "REFINE", "available": True, "cmd": "refine salvage_composite", "kind": "utility",
          "material": "SALVAGE_COMPOSITE", "operation": "REFINE", "requires": {"compute": 1, "energy": 2}}
REFINE_UNPAYABLE = {**REFINE, "available": False, "reason": "You need energy 2 and compute 1 to refine."}


def _canonical(refine, lots=(), storage=14):
    return {"resources": {"attention": 8, "compute": 64, "energy": 3, "influence": 40, "storage": storage},
            "material_lots": list(lots), "equipment": {},
            "affordances": [refine, {"action": "WAIT", "available": True}]}


class RefineFollowsTheEngine(unittest.TestCase):
    def _menu(self, canonical):
        from noema_orin.orin_adapter import _options
        from noema_orin.roles import role_for

        return [o["action"] for o in _options(canonical, frozenset(role_for("custodian")["allow"]))]

    def test_available_refine_is_offered(self):
        self.assertEqual(self._menu(_canonical(REFINE)), ["REFINE", "WAIT"])

    def test_unavailable_refine_is_dropped(self):
        self.assertEqual(self._menu(_canonical(REFINE_UNPAYABLE)), ["WAIT"])

    def test_the_adapter_does_not_re_count_the_lots(self):
        """The engine lists REFINE only with 2 SOUND lots after its own reconciliation; the menu does not second-guess
        it from the observed lots or the hold."""
        refined_only = [{"material": "SALVAGE_COMPOSITE", "grade": "REFINED", "amount": 2}]
        self.assertEqual(self._menu(_canonical(REFINE, refined_only, storage=15)), ["REFINE", "WAIT"])
        self.assertEqual(self._menu(_canonical(REFINE, [], storage=16)), ["REFINE", "WAIT"])


@unittest.skipUnless(_HAS_CLIENT, "needs noema-client")
class GenericFallbackRefine(unittest.TestCase):
    """The client's generic adapter reads raw affordances, so a REFINE the menu does not offer becomes WAIT."""

    def _adapter(self, generic_choice):
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for

        spec = role_for("custodian")
        a = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        a.allowed = frozenset(spec["allow"])
        a.verbs = set(spec["verbs"])
        a.default_args = {}
        a.memory = None
        a.recent = [{"action": "WAIT", "target": None}]  # WAIT already tried: the generic adapter is asked

        class Generic:
            def decide(self, _context):
                return generic_choice

        a.fallback = Generic()
        return a

    def test_hidden_refine_becomes_wait(self):
        from noema_client.types import ActionProposal

        a = self._adapter(ActionProposal(action="REFINE", arguments={"material": "SALVAGE_COMPOSITE"}))
        self.assertEqual(a._role_fallback({"canonical": _canonical(REFINE_UNPAYABLE)}, []).action, "WAIT")
        self.assertEqual(a._role_fallback({"canonical": _canonical(REFINE)}, []).action, "REFINE")


if __name__ == "__main__":
    unittest.main()
