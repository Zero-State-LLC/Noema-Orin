"""D-144: named stall measures (no PSI) from counters the stock Orin kernel exposes without root."""
from __future__ import annotations

import io
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path


def make_proc(root: Path, *, boot_id="boot-a", cpus=((1000, 100), (2000, 200)), vmstat=None, disks=None,
              pids=None, schedstat=True, version="15") -> Path:
    """A fake /proc tree. cpus: (run_ns, wait_ns) per CPU. disks: name -> (io_ticks_ms, time_in_queue_ms)."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "sys/kernel/random").mkdir(parents=True, exist_ok=True)
    if boot_id is not None:
        (root / "sys/kernel/random/boot_id").write_text(boot_id + "\n")
    if schedstat:
        lines = [f"version {version}", "timestamp 4300000000"]
        for i, (run, wait) in enumerate(cpus):
            lines.append(f"cpu{i} 0 0 0 0 0 0 {run} {wait} 7")
            lines.append(f"domain{i} 3f 1 2 3")
        (root / "schedstat").write_text("\n".join(lines) + "\n")
    (root / "vmstat").write_text("".join(f"{k} {v}\n" for k, v in {"nr_free_pages": 5, **(vmstat or {})}.items()))
    rows = []
    for name, (io_ticks, tiq) in (disks or {}).items():
        rows.append(f" 259 0 {name} 1 2 3 4 5 6 7 8 9 {io_ticks} {tiq} 0 0 0 0")
    (root / "diskstats").write_text("\n".join(rows) + ("\n" if rows else ""))
    for pid, (run, wait) in (pids or {}).items():
        (root / str(pid)).mkdir(exist_ok=True)
        (root / str(pid) / "schedstat").write_text(f"{run} {wait} 3\n")
    return root


VM_ALL = {"allocstall_dma": 1, "allocstall_normal": 10, "allocstall_movable": 100, "allocstall_device": 0,
          "pgscan_direct": 1000, "pgsteal_direct": 500, "compact_stall": 5, "workingset_refault_anon": 20,
          "workingset_refault_file": 30, "pgmajfault": 40, "pswpin": 8}


def _walk_strings(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _walk_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _walk_strings(v)
    elif isinstance(obj, str):
        yield obj


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "proc"

    def test_parses_everything(self):
        from noema_orin.stall_measures import snapshot

        make_proc(self.root, vmstat=VM_ALL, disks={"nvme0n1": (500, 900), "nvme0n1p1": (1, 1), "mmcblk0": (7, 8),
                                                   "mmcblk0p2": (3, 3), "loop0": (9, 9)},
                  pids={42: (111, 22)})
        s = snapshot(self.root, pids=(42,), clock=lambda: 123)
        self.assertEqual((s.boot_id, s.mono_ns, s.ncpu), ("boot-a", 123, 2))
        self.assertEqual((s.cpu_run_ns, s.cpu_wait_ns), (3000, 300))
        self.assertEqual(s.vmstat, VM_ALL)
        self.assertEqual(s.disks, {"nvme0n1": (500, 900), "mmcblk0": (7, 8)})
        self.assertEqual(s.pids, {42: (111, 22)})
        with self.assertRaises(Exception):
            s.ncpu = 9  # frozen

    def test_missing_or_malformed_gives_none(self):
        from noema_orin.stall_measures import snapshot

        make_proc(self.root / "a", schedstat=False)
        self.assertIsNone(snapshot(self.root / "a"))
        make_proc(self.root / "b", boot_id=None)
        self.assertIsNone(snapshot(self.root / "b"))
        make_proc(self.root / "c")
        (self.root / "c/schedstat").write_text("version 15\ncpu0 1 2 three\n")
        self.assertIsNone(snapshot(self.root / "c"))
        (self.root / "c/schedstat").write_text("version 15\n")  # no cpu lines
        self.assertIsNone(snapshot(self.root / "c"))
        self.assertIsNone(snapshot(self.root / "nowhere"))

    def test_missing_vmstat_name_is_absent(self):
        from noema_orin.stall_measures import snapshot

        make_proc(self.root, vmstat={"pgscan_direct": 4})
        self.assertEqual(snapshot(self.root).vmstat, {"pgscan_direct": 4})

    def test_gone_pid_left_out(self):
        from noema_orin.stall_measures import snapshot

        make_proc(self.root, pids={5: (1, 2)})
        self.assertEqual(snapshot(self.root, pids=(5, 99)).pids, {5: (1, 2)})
        (self.root / "5/schedstat").write_text("garbage")
        self.assertEqual(snapshot(self.root, pids=(5,)).pids, {})


def snap(root, **kw):
    from noema_orin.stall_measures import snapshot

    return snapshot(root, pids=kw.pop("pids_wanted", ()), clock=kw.pop("clock"))


class ReduceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def pair(self, a_kw, b_kw, dt_ns=2_000_000_000, **snap_kw):
        a = snap(make_proc(self.base / "a", **a_kw), clock=lambda: 10_000_000_000, **snap_kw)
        b = snap(make_proc(self.base / "b", **b_kw), clock=lambda: 10_000_000_000 + dt_ns, **snap_kw)
        return a, b

    def test_every_measure(self):
        from noema_orin.stall_measures import reduce

        vm_b = {k: v + 20 for k, v in VM_ALL.items()}
        a, b = self.pair(dict(cpus=((1000, 100), (2000, 200)), vmstat=VM_ALL, disks={"nvme0n1": (500, 900)},
                              pids={7: (100, 10)}),
                         dict(cpus=((1_000_001_000, 1_000_100), (3_000_002_000, 3_000_200)), vmstat=vm_b,
                              disks={"nvme0n1": (1500, 4900)}, pids={7: (200, 1_000_010)}),
                         pids_wanted=(7,))
        out = reduce(a, b)
        self.assertEqual(out["label"], "TELEMETRY")
        self.assertEqual(out["interval_s"], 2.0)
        self.assertEqual(out["runq_wait_share"], 0.002)  # 4_000_000 ns waited / 2e9 ns
        self.assertEqual(out["cpu_busy_share"], 1.0)  # 4e9 ns run / (2e9 ns * 2 cpus)
        self.assertEqual(out["allocstall_per_s"], 40.0)  # four names, +20 each over 2 s
        self.assertEqual(out["pgscan_direct_per_s"], 10.0)
        self.assertEqual(out["pgsteal_direct_per_s"], 10.0)
        self.assertEqual(out["compact_stall_per_s"], 10.0)
        self.assertEqual(out["workingset_refault_per_s"], 20.0)
        self.assertEqual(out["pgmajfault_per_s"], 10.0)
        self.assertEqual(out["pswpin_per_s"], 10.0)
        self.assertEqual(out["disks"], {"nvme0n1": {"busy_share": 0.5, "queue_depth": 2.0}})
        self.assertEqual(out["pid_wait_share"], {7: 0.0005})
        self.assertEqual(out["reset"], [])

    def test_not_computable_reasons(self):
        from noema_orin.stall_measures import reduce

        a, b = self.pair(dict(), dict())
        self.assertEqual(reduce(None, b), {"label": "TELEMETRY", "status": "NOT_COMPUTABLE", "reason": "no_snapshot"})
        self.assertEqual(reduce(a, None)["reason"], "no_snapshot")
        a, b = self.pair(dict(boot_id="x"), dict(boot_id="y"))
        self.assertEqual(reduce(a, b)["reason"], "boot_changed")
        a, b = self.pair(dict(), dict(), dt_ns=0)
        self.assertEqual(reduce(a, b)["reason"], "no_interval")
        a, b = self.pair(dict(), dict(), dt_ns=-5)
        self.assertEqual(reduce(a, b)["reason"], "no_interval")

    def test_reset_nulls_only_its_measure(self):
        from noema_orin.stall_measures import reduce

        vm_a = {"pgscan_direct": 1000, "pgsteal_direct": 100}
        vm_b = {"pgscan_direct": 5, "pgsteal_direct": 300}
        a, b = self.pair(dict(vmstat=vm_a, cpus=((10, 10),)), dict(vmstat=vm_b, cpus=((10, 5),)))
        out = reduce(a, b)
        self.assertIsNone(out["pgscan_direct_per_s"])
        self.assertEqual(out["pgsteal_direct_per_s"], 100.0)
        self.assertIsNone(out["runq_wait_share"])
        self.assertEqual(out["cpu_busy_share"], 0.0)
        self.assertEqual(sorted(out["reset"]), ["pgscan_direct_per_s", "runq_wait_share"])

    def test_absent_vmstat_name_gives_none_not_reset(self):
        from noema_orin.stall_measures import reduce

        a, b = self.pair(dict(vmstat={}), dict(vmstat={}))
        out = reduce(a, b)
        self.assertIsNone(out["pswpin_per_s"])
        self.assertEqual(out["reset"], [])

    def test_naming_rule(self):
        from noema_orin.stall_measures import reduce

        a, b = self.pair(dict(vmstat=VM_ALL, disks={"nvme0n1": (1, 1)}, pids={7: (1, 1)}),
                         dict(vmstat={k: 0 for k in VM_ALL}, disks={"nvme0n1": (0, 0)}, pids={7: (0, 0)}),
                         pids_wanted=(7,))
        for out in (reduce(a, b), reduce(None, b), reduce(b, a)):
            for text in _walk_strings(out):
                self.assertNotIn("psi", text.lower())
                self.assertNotIn("pressure", text.lower())


class CliTests(unittest.TestCase):
    def test_sample_prints_one_json_line_per_interval(self):
        from noema_orin import stall_measures

        with tempfile.TemporaryDirectory() as tmp:
            root = make_proc(Path(tmp) / "proc", pids={3: (1, 1)})
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = stall_measures.main(["sample", "--interval-s", "0.01", "--count", "2", "--pid", "3",
                                          "--proc-root", str(root)])
            self.assertEqual(rc, 0)
            lines = buf.getvalue().strip().splitlines()
            self.assertEqual(len(lines), 2)
            for line in lines:
                row = json.loads(line)
                self.assertIn("t", row)
                self.assertEqual(row["label"], "TELEMETRY")
                for text in _walk_strings(row):
                    self.assertNotIn("psi", text.lower())
                    self.assertNotIn("pressure", text.lower())
            self.assertNotIn(tmp, buf.getvalue())  # no paths


# ----------------------------------------------------------------------------------------- the scheduler
OLD_SCHEMA = """
CREATE TABLE IF NOT EXISTS sched_v1 (
    id TEXT PRIMARY KEY, member TEXT NOT NULL, cls TEXT NOT NULL, rank INTEGER NOT NULL, pid INTEGER NOT NULL,
    state TEXT NOT NULL, enqueued REAL NOT NULL, deadline REAL NOT NULL, started REAL, finished REAL,
    reason TEXT, held INTEGER NOT NULL DEFAULT 0, duration_ms REAL
);
CREATE INDEX IF NOT EXISTS sched_v1_state ON sched_v1 (state, rank, enqueued);
CREATE INDEX IF NOT EXISTS sched_v1_enqueued ON sched_v1 (enqueued);
"""
FAST = {"survival": (5.0, 60), "turn": (5.0, 60), "goal": (5.0, 400), "speech": (5.0, 200),
        "reflection": (5.0, 240), "batch": (5.0, 512)}


class FakeProbe:
    """Returns snapshots whose counters grow on each call, one second apart."""

    def __init__(self, *, fail_on=()):
        self.n = 0
        self.fail_on = set(fail_on)

    def __call__(self):
        from noema_orin.stall_measures import Snapshot

        self.n += 1
        if self.n in self.fail_on:
            raise RuntimeError("probe boom")
        n = self.n
        return Snapshot(boot_id="b", mono_ns=n * 1_000_000_000, ncpu=2, cpu_run_ns=n * 1_000_000_000,
                        cpu_wait_ns=n * 500_000_000, vmstat={"allocstall_normal": n * 10}, disks={},
                        pids={})


def _sched(db, probe, clock=None, **kw):
    from noema_orin.inference_scheduler import InferenceScheduler, class_limits

    extra = {"clock": clock} if clock else {}
    return InferenceScheduler(db, member="m01", admission=lambda: "GREEN", limits=class_limits({}, overrides=FAST),
                              poll_s=0.001, stall_probe=probe, **extra, **kw)


def _stalls(db):
    with sqlite3.connect(db) as con:
        return con.execute("SELECT state, stall FROM sched_v1 ORDER BY enqueued").fetchall()


class SchedulerStallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "s.db"

    def test_done_writes_stall(self):
        s = _sched(self.db, FakeProbe())
        self.assertEqual(s.run("turn", lambda t, m: {"ok": 1}, max_tokens=10), {"ok": 1})
        (state, stall), = _stalls(self.db)
        self.assertEqual(state, "DONE")
        got = json.loads(stall)
        self.assertEqual(got["label"], "TELEMETRY")
        self.assertEqual(got["runq_wait_share"], 0.5)
        self.assertEqual(got["allocstall_per_s"], 10.0)

    def test_call_error_and_deadline_missed_write_stall(self):
        s = _sched(self.db, FakeProbe())
        with self.assertRaises(ValueError):
            s.run("turn", lambda t, m: (_ for _ in ()).throw(ValueError("x")), max_tokens=10)
        t = [1000.0]
        late = _sched(self.db, FakeProbe(), clock=lambda: t[0])

        def slow(timeout, max_tokens):
            t[0] += 60
            return {"ok": 1}

        from noema_orin.inference_scheduler import SchedulerAbstain
        with self.assertRaises(SchedulerAbstain):
            late.run("turn", slow, max_tokens=10)
        rows = _stalls(self.db)
        self.assertEqual(sorted(r[0] for r in rows), ["CALL_ERROR", "DEADLINE_MISSED"])
        for _state, stall in rows:
            self.assertEqual(json.loads(stall)["label"], "TELEMETRY")

    def test_probe_exception_changes_nothing(self):
        for fail_on in ({1}, {2}, {1, 2}):
            with self.subTest(fail_on=fail_on):
                db = Path(self.tmp.name) / f"p{sorted(fail_on)}.db"
                s = _sched(db, FakeProbe(fail_on=fail_on))
                self.assertEqual(s.run("turn", lambda t, m: {"ok": 1}, max_tokens=10), {"ok": 1})
                (state, stall), = _stalls(db)
                self.assertEqual(state, "DONE")
                if 2 in fail_on:
                    self.assertIsNone(stall)

    def test_no_probe_stores_null(self):
        s = _sched(self.db, None)
        s.run("turn", lambda t, m: {"ok": 1}, max_tokens=10)
        self.assertEqual(_stalls(self.db), [("DONE", None)])

    def test_default_probe_follows_proc_schedstat(self):
        from noema_orin import stall_measures
        from noema_orin.inference_scheduler import InferenceScheduler

        s = InferenceScheduler(self.db, member="m01")
        if Path("/proc/schedstat").exists():
            self.assertIs(s._stall_probe, stall_measures.snapshot)
        else:
            self.assertIsNone(s._stall_probe)

    def test_receipted_path_writes_stall(self):
        from types import SimpleNamespace

        class Receipts:
            def reap(self):
                pass

            def execute(self, member, row_id, request, timeout):
                return SimpleNamespace(abstain=None, receipt="COMPLETED", result={"ok": 1}, reason=None)

        s = _sched(self.db, FakeProbe(), receipts=Receipts())
        out = s.run("turn", lambda t, m: None, max_tokens=10,
                    llama_request={"base_url": "u", "model": "m", "system": "s", "user": "u"})
        self.assertEqual(out, {"ok": 1})
        (state, stall), = _stalls(self.db)
        self.assertEqual(state, "DONE")
        self.assertIsNotNone(stall)

    def test_migration_adds_column_to_old_db(self):
        with sqlite3.connect(self.db) as con:
            con.executescript(OLD_SCHEMA)
            con.execute("INSERT INTO sched_v1 (id, member, cls, rank, pid, state, enqueued, deadline) "
                        "VALUES ('old','m01','turn',1,1,'DONE',?,?)", (time.time() - 5, time.time() - 4))
        self.assertNotIn("stall", [r[1] for r in sqlite3.connect(self.db).execute("PRAGMA table_info(sched_v1)")])
        _sched(self.db, FakeProbe()).run("turn", lambda t, m: {"ok": 1}, max_tokens=10)
        cols = [r[1] for r in sqlite3.connect(self.db).execute("PRAGMA table_info(sched_v1)")]
        self.assertEqual(cols.count("stall"), 1)
        self.assertEqual(_stalls(self.db)[0], ("DONE", None))  # the old row

    def test_new_and_old_databases_converge(self):
        old = Path(self.tmp.name) / "old.db"
        with sqlite3.connect(old) as con:
            con.executescript(OLD_SCHEMA)
        _sched(old, None)._open().close()
        _sched(self.db, None)._open().close()
        shape = lambda p: [r[1:3] for r in sqlite3.connect(p).execute("PRAGMA table_info(sched_v1)")]
        self.assertEqual(sorted(shape(old)), sorted(shape(self.db)))

    def test_concurrent_migrations_both_succeed(self):
        with sqlite3.connect(self.db) as con:
            con.executescript(OLD_SCHEMA)
        errors, barrier = [], threading.Barrier(2)

        def go():
            try:
                barrier.wait(5)
                _sched(self.db, None)._open().close()
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=go) for _ in range(2)]
        [t.start() for t in threads]
        [t.join(10) for t in threads]
        self.assertEqual(errors, [])
        cols = [r[1] for r in sqlite3.connect(self.db).execute("PRAGMA table_info(sched_v1)")]
        self.assertEqual(cols.count("stall"), 1)

    def test_duplicate_column_error_is_ignored(self):
        """The race: another process adds the column between our table_info and our ALTER."""
        from noema_orin import inference_scheduler as mod

        with sqlite3.connect(self.db) as con:
            con.executescript(OLD_SCHEMA)
        real = mod._connect

        def racing(path):
            con = real(path)

            class Wrap:
                def execute(self, sql, *a):
                    if sql.startswith("ALTER TABLE"):
                        real(path).execute(sql)  # the rival wins first
                    return con.execute(sql, *a)

                def __getattr__(self, name):
                    return getattr(con, name)

            return Wrap()

        from unittest.mock import patch
        with patch.object(mod, "_connect", racing):
            _sched(self.db, None)._open().close()
        cols = [r[1] for r in sqlite3.connect(self.db).execute("PRAGMA table_info(sched_v1)")]
        self.assertEqual(cols.count("stall"), 1)


def _insert(con, i, *, state="DONE", cls="turn", enq=1000.0, lat=1.0, run=None, stall=None, column=True):
    run = lat / 2 if run is None else run
    cols, marks = ("id, member, cls, rank, pid, state, enqueued, deadline, started, finished", "?," * 9 + "?")
    vals = [f"r{i}", "m01", cls, 1, 1, state, enq, enq + 50, enq + lat - run, enq + lat]
    if column:
        cols, marks, vals = cols + ", stall", marks + ",?", vals + [json.dumps(stall) if stall is not None else None]
    con.execute(f"INSERT INTO sched_v1 ({cols}) VALUES ({marks})", vals)


def _st(runq, alloc=1.0, scan=2.0, busy=0.1):
    return {"label": "TELEMETRY", "interval_s": 1.0, "runq_wait_share": runq, "allocstall_per_s": alloc,
            "pgscan_direct_per_s": scan, "disks": {"nvme0n1": {"busy_share": busy, "queue_depth": 0.0},
                                                   "mmcblk0": {"busy_share": 0.01, "queue_depth": 0.0}}}


class SummarizeStallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "s.db"

    def mk(self):
        con = sqlite3.connect(self.db)
        con.executescript(OLD_SCHEMA)
        con.execute("ALTER TABLE sched_v1 ADD COLUMN stall TEXT")
        return con

    def test_spearman_with_ties_hand_computed(self):
        from noema_orin.inference_scheduler import summarize

        con = self.mk()
        # x = runq: 1,2,2,3,5 -> ranks 1,2.5,2.5,4,5 ; y = latency 10,20,30,30,50 -> ranks 1,2,3.5,3.5,5
        # sum(dx*dy)=8.75, sxx=syy=9.5, rho=8.75/9.5=0.9211
        for i, (x, y) in enumerate([(1, 10), (2, 20), (2, 30), (3, 30), (5, 50)]):
            _insert(con, i, lat=float(y), run=float(y) / 2, stall=_st(x, alloc=float(i), busy=0.5))
        con.commit()
        out = summarize(self.db, now=1100.0)["classes"]["turn"]["stall"]
        self.assertEqual(out["label"], "INFERRED")
        self.assertEqual(out["measured"], 5)
        self.assertEqual(out["runq_wait_share"]["spearman"]["total_latency"], 0.9211)
        self.assertEqual(out["runq_wait_share"]["spearman"]["running_time"], 0.9211)
        self.assertEqual(out["runq_wait_share"]["p50"], 2.0)
        self.assertEqual(out["runq_wait_share"]["p95"], 5.0)
        # allocstall 0..4 against latency ranks 1,2,3.5,3.5,5 is computable; busy is constant: zero variance
        self.assertNotEqual(out["allocstall_per_s"]["spearman"]["total_latency"], "NOT_COMPUTABLE")
        self.assertEqual(out["max_disk_busy_share"]["spearman"]["total_latency"], "NOT_COMPUTABLE")
        self.assertEqual(out["max_disk_busy_share"]["p50"], 0.5)

    def test_not_computable_under_five_and_by_outcome(self):
        from noema_orin.inference_scheduler import summarize

        con = self.mk()
        for i in range(4):
            _insert(con, i, lat=float(i + 1), stall=_st(float(i)))
        _insert(con, 9, state="CALL_ERROR", stall=None)  # null stall: not measured
        _insert(con, 10, state="NO_RESULT", stall={"label": "TELEMETRY", "status": "NOT_COMPUTABLE",
                                                   "reason": "boot_changed"})
        con.commit()
        out = summarize(self.db, now=1100.0)["classes"]["turn"]["stall"]
        self.assertEqual(out["measured"], 4)
        self.assertEqual(out["runq_wait_share"]["p95"], "NOT_COMPUTABLE")
        self.assertEqual(out["runq_wait_share"]["spearman"]["total_latency"], "NOT_COMPUTABLE")
        self.assertEqual(out["by_outcome"]["DEADLINE_MISSED"], "NOT_COMPUTABLE")

    def test_by_outcome_means(self):
        from noema_orin.inference_scheduler import summarize

        con = self.mk()
        for i in range(5):
            _insert(con, i, state="DONE", lat=1.0 + i, stall=_st(1.0 + i))      # mean 3.0
            _insert(con, 10 + i, state="DEADLINE_MISSED", lat=1.0 + i, stall=_st(10.0 + i))  # mean 12.0
        con.commit()
        out = summarize(self.db, now=1100.0)["classes"]["turn"]["stall"]
        self.assertEqual(out["by_outcome"], {"DEADLINE_MISSED": 12.0, "DONE": 3.0})

    def test_old_database_without_column(self):
        from noema_orin.inference_scheduler import summarize

        with sqlite3.connect(self.db) as con:
            con.executescript(OLD_SCHEMA)
            _insert(con, 1, lat=1.0, column=False)
        out = summarize(self.db, now=1100.0)
        self.assertEqual(out["classes"]["turn"]["states"], {"DONE": 1})
        self.assertEqual(out["classes"]["turn"]["stall"]["measured"], 0)
        with sqlite3.connect(self.db) as con:  # still read-only: no column was added
            self.assertNotIn("stall", [r[1] for r in con.execute("PRAGMA table_info(sched_v1)")])

    def test_naming_rule(self):
        from noema_orin.inference_scheduler import summarize

        con = self.mk()
        for i in range(6):
            _insert(con, i, lat=float(i + 1), stall=_st(float(i)))
        con.commit()
        for text in _walk_strings(summarize(self.db, now=1100.0)):
            self.assertNotIn("psi", text.lower())
            self.assertNotIn("pressure", text.lower())


class HardwareStallTests(unittest.TestCase):
    def test_with_and_without_stall_samples(self):
        from noema_orin.replay_eval import hardware_summary

        base = dict(mem_total_mib=7620, useful_outcomes=1, load=None)
        samples = [{"t": 0.0, "mem_available_mib": 2000, "watts": 9.0}]
        plain = hardware_summary(samples, **base)
        self.assertEqual(plain["stall"], {"status": "NOT_COMPUTABLE", "reason": "no stall samples"})
        self.assertEqual(plain["label"], "OBSERVED")
        stall = [{"t": i, "label": "TELEMETRY", "runq_wait_share": float(i), "allocstall_per_s": 0.0,
                  "pgscan_direct_per_s": None, "disks": {"nvme0n1": {"busy_share": 0.1 * i}}}
                 for i in range(1, 6)]
        stall.append({"t": 9, "label": "TELEMETRY", "status": "NOT_COMPUTABLE", "reason": "boot_changed"})
        out = hardware_summary(samples, **base, stall_samples=iter(stall))
        self.assertEqual(out["label"], "OBSERVED")
        self.assertEqual(out["stall"]["samples"], 5)
        self.assertEqual(out["stall"]["runq_wait_share"], {"p50": 3.0, "p95": 5.0, "max": 5.0})
        self.assertEqual(out["stall"]["allocstall_per_s"], {"p50": 0.0, "p95": 0.0, "max": 0.0})
        self.assertEqual(out["stall"]["pgscan_direct_per_s"]["status"], "NOT_COMPUTABLE")
        self.assertEqual(out["stall"]["max_disk_busy_share"], {"p50": 0.3, "p95": 0.5, "max": 0.5})
        none = hardware_summary(samples, **base, stall_samples=[{"status": "NOT_COMPUTABLE"}])
        self.assertEqual(none["stall"], {"status": "NOT_COMPUTABLE", "reason": "no stall samples"})
        self.assertEqual(hardware_summary(samples, **base, stall_samples=[])["stall"]["status"], "NOT_COMPUTABLE")


if __name__ == "__main__":
    unittest.main()
