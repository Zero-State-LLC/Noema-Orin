"""D-160: the engine rules this Controller copies live in one module, pinned to one engine commit.

The cross-repo drift report (row 1) found engine rules copied across the adapter with no engine pin, and the engine had
changed under three of them. These tests pin the copied values, so changing one is a deliberate edit with its D-entry.
"""
from __future__ import annotations

import pathlib
import re
import unittest

from noema_orin import engine_rules

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "noema_orin"


class EngineRules(unittest.TestCase):
    def test_pinned_to_one_full_engine_commit(self):
        self.assertRegex(engine_rules.ENGINE_PIN, r"^[0-9a-f]{40}$")
        self.assertEqual(engine_rules.ENGINE_PIN, "acfac76f5070f826e7ff382357aa92141df45321")

    def test_copied_values_at_the_pin(self):
        self.assertEqual(engine_rules.STORAGE_CAPACITY, 16)
        self.assertEqual(engine_rules.CARGO_RIG_BONUS, 6, "a rig makes the hold 22, not 24")
        self.assertEqual((engine_rules.WAIT_FUEL_ENERGY, engine_rules.WAIT_FUEL_BELOW), (2, 80))
        self.assertEqual(engine_rules.MOVE_BASE_COST, 1)
        self.assertEqual((engine_rules.HARVEST_WORN_BELOW, engine_rules.HARVEST_REFINED_AT), (50, 85))
        self.assertEqual(engine_rules.DEEP_TIME_EPOCH_CYCLES, 40)
        self.assertEqual(engine_rules.COMMEMORATED_ALREADY, "That memory has already been commemorated here.")

    def test_cargo_aboard_is_capacity_minus_free_storage(self):
        self.assertEqual(engine_rules.cargo_aboard(16), 0)
        self.assertEqual(engine_rules.cargo_aboard(10), 6)
        self.assertEqual(engine_rules.cargo_aboard(0), 16)

    def test_no_literal_hold_of_16_left_in_the_hold_rules(self):
        """The hold arithmetic reads STORAGE_CAPACITY or cargo_aboard, never a bare 16."""
        pattern = re.compile(r"\b16\s*-\s*\w|\bstorage\s*[<>]=?\s*16\b")
        for name in ("orin_adapter.py", "strategy.py", "institutional.py"):
            for n, line in enumerate((SRC / name).read_text().splitlines(), 1):
                self.assertIsNone(pattern.search(line), f"{name}:{n}: {line.strip()}")

    def test_retired_material_filters_are_gone(self):
        """D-160 retires the D-100 and D-102 copies: the engine's `available` checks the hold since Noema #990."""
        from noema_orin import orin_adapter

        for name in ("_convert_has_material", "_refine_has_sound", "_GRADE_RANK"):
            self.assertFalse(hasattr(orin_adapter, name), name)


if __name__ == "__main__":
    unittest.main()
