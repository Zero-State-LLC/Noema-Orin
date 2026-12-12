"""Orin's release gate and the excerpts of Noema worker source it relies on."""
import pathlib
import runpy
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


class CrossRepo(unittest.TestCase):
    @property
    def guard(self):
        return runpy.run_path(str(ROOT / "scripts/check_cross_repo.py"))

    def test_loopback_and_isolated_share_one_support_table(self):
        from noema_orin import official_client, official_isolated

        self.assertIs(official_client.SUPPORTED_CLIENT_VERSIONS, official_isolated.SUPPORTED_CLIENT_VERSIONS)

    def test_generator_replaces_every_exact_pin_and_is_idempotent(self):
        render = self.guard["render"]
        for file, count, assertions in [("ci.yml", 3, 2), ("route-candidate.yml", 2, 1)]:
            with self.subTest(file=file):
                old = (WORKFLOWS / file).read_text()
                generated = render(file, old, "a" * 40, "9.9.9")
                self.assertEqual(generated.count("a" * 40), count * 2)
                self.assertEqual(generated.count("__version__ == '9.9.9'"), assertions)
                self.assertEqual(render(file, generated, "a" * 40, "9.9.9"), generated)

    def test_generator_refuses_missing_checkout_or_assertion(self):
        original = (WORKFLOWS / "ci.yml").read_text()
        for token in ("repository: Zero-State-LLC/noema-client", "rev-parse HEAD", "__version__ =="):
            with self.subTest(token=token), self.assertRaises(ValueError):
                self.guard["render"]("ci.yml", original.replace(token, "removed", 1), "b" * 40, "1.2.3")

    def test_release_requires_client_repo_exact_commit_and_live_match(self):
        parse = self.guard["release"]
        good = {"commit": "b" * 40, "version": "1.2.3", "repository": "https://github.com/Zero-State-LLC/noema-client"}
        live = {"official_client": "noema-client==1.2.3"}
        self.assertEqual(parse({"client_ci_pin": good, "hosted_live": live}), ("b" * 40, "1.2.3"))
        for delta in [{"commit": "main"}, {"version": "1.2.4"}, {"repository": "other"}]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                parse({"client_ci_pin": good | delta, "hosted_live": live})
        with self.assertRaises(ValueError):
            parse({"client_ci_pin": good | {"version": "latest"}, "hosted_live": {"official_client": "noema-client==latest"}})

    def test_source_citations_cover_every_copied_rule_family(self):
        citations = self.guard["citations"]()
        self.assertEqual({name for name, _, _ in citations}, {
            "actions.ts", "cargo.ts", "construction.ts", "deep-time.ts", "items.ts",
            "lots.ts", "transport.ts", "world-actions.ts",
        })
        self.assertIn(("world-actions.ts", 5325, 5325), citations)
        self.assertIn(("items.ts", 203, 209), citations)

    def test_source_move_or_unrelated_edit_is_not_rule_drift(self):
        old = {"foo.ts": "before\nvalue = 1\nreturn value\n"}
        moved = {"foo.ts": "changed", "domain/bar.ts": "  value = 1\n  return value\n"}
        self.assertEqual(self.guard["drift"](old, moved, [("foo.ts", 2, 3)]), [])

    def test_source_change_or_removal_is_drift(self):
        old = {"foo.ts": "before\nvalue = 1\nreturn value\n"}
        for new in [{}, {"foo.ts": "before\nvalue = 2\nreturn value\n"}, {"foo.ts": "value = 1\nreturn other"}]:
            with self.subTest(new=new):
                self.assertEqual(self.guard["drift"](old, new, [("foo.ts", 2, 3)]), ["foo.ts:2-3"])

    def test_bad_citations_cannot_pass_vacuously(self):
        for spans in [[], [("foo.ts", 1, 3)], [("foo.ts", 0, 1)], [("foo.ts", 2, 1)], [("absent.ts", 1, 1)]]:
            with self.subTest(spans=spans), self.assertRaises(ValueError):
                self.guard["drift"]({"foo.ts": "a\nb"}, {}, spans)
