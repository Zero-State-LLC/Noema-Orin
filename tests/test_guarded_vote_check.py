"""No network, checkout writes or draft SDK required."""

import runpy
import unittest
from pathlib import Path

probe = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/check_guarded_vote.py")
)
check_compatibility, revision = probe["check_compatibility"], probe["revision"]


class GuardedVoteCheckTests(unittest.TestCase):
    def setUp(self):
        self.live = {
            "world_id": "world.synthetic",
            "genesis_id": "genesis.synthetic",
            "official_client": "noema-client==1.2.3",
        }
        self.pin = {
            "hosted_live": self.live,
            "client_ci_pin": {"version": "1.2.3", "commit": "a" * 40},
        }

    def test_released_client_is_derived_from_runtime(self):
        self.assertEqual(check_compatibility(self.pin, self.pin), "a" * 40)

    def test_wrong_world_or_sdk_fails_before_launch(self):
        for key in self.live:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_compatibility(
                    self.pin,
                    {**self.pin, "hosted_live": {**self.live, key: "different"}},
                )
        for key in ("commit", "version"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_compatibility(
                    self.pin,
                    {
                        **self.pin,
                        "client_ci_pin": {**self.pin["client_ci_pin"], key: "b" * 40},
                    },
                )

    def test_never_run_an_unpinned_revision(self):
        for name in (
            "HEAD",
            "main",
            "origin/main",
            "--help",
            "0" * 39,
            "X" * 40,
            "a" * 40 + "\n",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                revision(name)
