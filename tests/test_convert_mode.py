"""D-097 -> D-126: CONVERT affordances carry structured `convert_mode` natively in `noema-client 0.3.2`.

Under `noema-client 0.2.0`, `ARGUMENT_KEYS` omitted `convert_mode` and `orin_adapter._proposal()` had to
patch it manually (including falling back to `cmd` text). `noema-client 0.3.2` preserves `convert_mode`
natively in `proposal_from_affordance`, so `_proposal()` no longer scrapes `cmd`.
"""
from __future__ import annotations

import importlib.util
import unittest

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None
AFF = {"action": "CONVERT", "available": True, "cmd": "convert power", "convert_mode": "power", "kind": "resource",
       "label": "Convert cargo to power", "operation": "CONVERT", "requires": {"compute": 1}, "verb": "COMMIT"}


@unittest.skipUnless(_HAS_CLIENT, "requires noema_client")
class ConvertCarriesItsMode(unittest.TestCase):
    def test_convert_proposal_carries_convert_mode(self):
        from noema_client.affordances import ARGUMENT_KEYS
        from noema_orin.orin_adapter import _proposal

        self.assertIn("convert_mode", ARGUMENT_KEYS)
        p = _proposal({"action": "CONVERT", "raw": AFF}, {})
        self.assertEqual((p.action, (p.arguments or {}).get("convert_mode")), ("CONVERT", "power"))

    def test_cmd_prose_is_not_scraped_for_convert_mode(self):
        from noema_orin.orin_adapter import _proposal

        raw = {k: v for k, v in AFF.items() if k != "convert_mode"}
        raw["cmd"] = "convert compute"
        p = _proposal({"action": "CONVERT", "raw": raw}, {})
        self.assertNotIn("convert_mode", p.arguments or {})

    def test_other_actions_unchanged(self):
        from noema_orin.orin_adapter import _proposal

        p = _proposal({"action": "HARVEST", "raw": {"action": "HARVEST", "operation": "HARVEST", "kind": "resource",
                                                     "target_id": "entity.node", "available": True}}, {})
        self.assertNotIn("convert_mode", p.arguments or {})


if __name__ == "__main__":
    unittest.main()
