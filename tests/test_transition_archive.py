"""D-157: rotated transition-log segments are copied to an NVMe archive before the KEEP prune deletes them."""
from __future__ import annotations

import gzip
import importlib.util
import io
import json
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "deploy" / "jetson" / "archive-transitions.py"


def _load():
    spec = importlib.util.spec_from_file_location("archive_transitions", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _segment(mind: Path, index: int, text: str) -> Path:
    path = mind / f"transitions-{index:06d}.jsonl.gz"
    path.write_bytes(gzip.compress(text.encode("utf-8"), mtime=0))
    os.chmod(path, 0o600)
    os.utime(path, ns=(1_700_000_000_000_000_000 + index, 1_700_000_000_000_000_000 + index))
    return path


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.players = root / "noema-players"
        self.archive_root = root / "noema-archive" / "transitions"
        self.minds = {}
        for member in ("m01", "maint"):
            mind = self.players / member / "mind"
            mind.mkdir(parents=True)
            self.minds[member] = mind
        self.mod = _load()

    def tearDown(self):
        self.tmp.cleanup()

    def run_archive(self, **kwargs):
        kwargs.setdefault("min_free_bytes", 0)
        return self.mod.archive(self.players, self.archive_root, **kwargs)

    def test_copies_only_rotated_segments_privately_and_exactly(self):
        mind = self.minds["m01"]
        seg = _segment(mind, 50, '{"turn":1}\n')
        (mind / "transitions.jsonl").write_text('{"live":true}\n')
        (mind / "transitions-000051.jsonl.gz.part").write_bytes(b"partial")
        (mind / "memory.db").write_bytes(b"private")
        (mind / "goal_boundaries.jsonl").write_text("{}\n")

        report = self.run_archive()

        self.assertEqual(report["status"], "ok")
        dest_dir = self.archive_root / "m01"
        self.assertEqual(sorted(p.name for p in dest_dir.iterdir()), ["transitions-000050.jsonl.gz"])
        copy = dest_dir / seg.name
        self.assertEqual(copy.read_bytes(), seg.read_bytes())
        self.assertEqual(stat.S_IMODE(copy.stat().st_mode), 0o600)
        self.assertEqual(copy.stat().st_mtime_ns, seg.stat().st_mtime_ns)
        for directory in (self.archive_root, dest_dir):
            self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        self.assertEqual(report["members"]["m01"]["copied"], 1)
        self.assertEqual(report["totals"]["copied"], 1)

    def test_second_run_copies_nothing(self):
        _segment(self.minds["m01"], 50, "a\n")
        _segment(self.minds["maint"], 3, "b\n")
        self.run_archive()
        report = self.run_archive()
        self.assertEqual(report["totals"]["copied"], 0)
        self.assertEqual(report["totals"]["already"], 2)

    def test_archive_keeps_segments_after_the_prune_deletes_them(self):
        seg = _segment(self.minds["m01"], 50, "kept\n")
        data = seg.read_bytes()
        self.run_archive()
        seg.unlink()
        _segment(self.minds["m01"], 51, "next\n")
        self.run_archive()
        names = sorted(p.name for p in (self.archive_root / "m01").iterdir())
        self.assertEqual(names, ["transitions-000050.jsonl.gz", "transitions-000051.jsonl.gz"])
        self.assertEqual((self.archive_root / "m01" / "transitions-000050.jsonl.gz").read_bytes(), data)

    def test_a_reused_name_with_new_content_is_kept_apart_and_never_overwrites(self):
        first = _segment(self.minds["m01"], 1, "before a mind reset\n")
        original = first.read_bytes()
        self.run_archive()
        first.unlink()
        second = _segment(self.minds["m01"], 1, "after a mind reset, different rows\n")
        os.utime(second, ns=(1, 2))

        report = self.run_archive()

        dest_dir = self.archive_root / "m01"
        self.assertEqual((dest_dir / "transitions-000001.jsonl.gz").read_bytes(), original)
        apart = [p for p in dest_dir.iterdir() if p.name != "transitions-000001.jsonl.gz"]
        self.assertEqual(len(apart), 1)
        self.assertRegex(apart[0].name, r"^transitions-000001\.[0-9a-f]{12}\.jsonl\.gz$")
        self.assertEqual(apart[0].read_bytes(), second.read_bytes())
        self.assertEqual(report["members"]["m01"]["kept_apart"], 1)
        again = self.run_archive()
        self.assertEqual(again["totals"]["copied"] + again["totals"]["kept_apart"], 0)

    def test_same_bytes_with_a_different_mtime_is_not_copied_again(self):
        seg = _segment(self.minds["m01"], 7, "same\n")
        self.run_archive()
        os.utime(seg, ns=(5, 5))
        report = self.run_archive()
        self.assertEqual(report["members"]["m01"]["already"], 1)
        self.assertEqual(len(list((self.archive_root / "m01").iterdir())), 1)

    def test_low_space_stops_before_writing(self):
        _segment(self.minds["m01"], 50, "x\n")
        report = self.run_archive(min_free_bytes=1 << 62)
        self.assertEqual(report["status"], "low_space")
        self.assertEqual(report["totals"]["copied"], 0)
        dest_dir = self.archive_root / "m01"
        self.assertFalse(dest_dir.exists() and any(dest_dir.iterdir()))

    def test_a_segment_that_vanishes_is_counted_not_fatal(self):
        dest_dir = self.archive_root / "m01"
        dest_dir.mkdir(parents=True)
        result = self.mod.copy_segment(self.minds["m01"] / "transitions-000099.jsonl.gz", dest_dir)
        self.assertEqual(result, "vanished")

    def test_symlinked_segments_are_skipped(self):
        target = Path(self.tmp.name) / "elsewhere.gz"
        target.write_bytes(gzip.compress(b"secret\n"))
        (self.minds["m01"] / "transitions-000060.jsonl.gz").symlink_to(target)
        report = self.run_archive()
        self.assertEqual(report["members"]["m01"]["skipped"], 1)
        self.assertFalse((self.archive_root / "m01" / "transitions-000060.jsonl.gz").exists())

    def test_refuses_an_archive_inside_the_players_tree(self):
        with self.assertRaises(ValueError):
            self.mod.archive(self.players, self.players / "m01" / "mind" / "archive", min_free_bytes=0)
        with self.assertRaises(ValueError):
            self.mod.archive(self.players, self.players, min_free_bytes=0)

    def test_a_held_lock_makes_a_second_run_step_aside(self):
        _segment(self.minds["m01"], 50, "x\n")
        with self.mod.ArchiveLock(self.archive_root) as held:
            self.assertTrue(held)
            report = self.run_archive()
        self.assertEqual(report["status"], "busy")
        self.assertEqual(report["totals"]["copied"], 0)

    def test_main_prints_one_counts_only_json_line(self):
        _segment(self.minds["m01"], 50, '{"secret_text":"do not print"}\n')
        out = io.StringIO()
        with redirect_stdout(out):
            code = self.mod.main(["--players", str(self.players), "--archive", str(self.archive_root),
                                  "--min-free-gb", "0"])
        self.assertEqual(code, 0)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 1)
        line = json.loads(lines[0])
        self.assertEqual(line["totals"]["copied"], 1)
        self.assertNotIn("secret_text", out.getvalue())

    def test_main_exits_nonzero_on_low_space(self):
        _segment(self.minds["m01"], 50, "x\n")
        with redirect_stdout(io.StringIO()):
            code = self.mod.main(["--players", str(self.players), "--archive", str(self.archive_root),
                                  "--min-free-gb", "100000000"])
        self.assertEqual(code, 3)


class UnitFileTests(unittest.TestCase):
    def test_service_runs_the_script_from_the_deployed_source_at_idle_priority(self):
        unit = (REPO / "deploy/systemd/noema-transition-archive.service").read_text(encoding="utf-8")
        self.assertIn("Type=oneshot", unit)
        self.assertIn("/usr/bin/python3 %h/noema-orin-src/deploy/jetson/archive-transitions.py", unit)
        self.assertIn("--players %h/noema-players", unit)
        self.assertIn("--archive %h/noema-archive/transitions", unit)
        self.assertIn("Nice=19", unit)
        self.assertIn("IOSchedulingClass=idle", unit)
        self.assertIn("UMask=0077", unit)
        self.assertRegex(unit, r"MemoryMax=\d+M")
        self.assertIn("append:%h/noema-players/logs/transition-archive.log", unit)

    def test_timer_runs_hourly_and_catches_up(self):
        timer = (REPO / "deploy/systemd/noema-transition-archive.timer").read_text(encoding="utf-8")
        self.assertIn("OnCalendar=hourly", timer)
        self.assertIn("Persistent=true", timer)
        self.assertIn("WantedBy=timers.target", timer)


if __name__ == "__main__":
    unittest.main()
