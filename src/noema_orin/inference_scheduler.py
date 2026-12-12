"""One host-wide class scheduler for local model calls (T-2, #395; v1 SPEC R3; D-129 option B).

The six residents are separate processes that share one llama-server slot (`--parallel 1`). Behind
`NOEMA_INFERENCE_SCHEDULER=1`, every local model call a resident makes waits in one SQLite queue on the
host. One call runs at a time; a queued higher class always starts before a lower one; a running call is
never cancelled. Each class has a deadline and a token cap. A call that misses its deadline ends and its
caller abstains (`SchedulerAbstain`). Admission (R4, `admission_signals`) gates which classes may start.

The rows are TELEMETRY, not receipts, and their state names are not the receipt words. D-129 deferred the #337
terminal receipts to T-13 (#411, D-141): only with `NOEMA_SCHED_RECEIPTS=1` as well (default off) does a call run
in the supervised worker under a `TerminalReservationStore` receipt (`inference_receipts`). With it off this
module never touches the store and behaves exactly as T-2 shipped it.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import time
import uuid
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from . import stall_measures
from .admission_signals import AMBER, PRIORITY_CLASSES, admits

CLASS_ORDER = PRIORITY_CLASSES  # survival, turn, goal, speech, reflection, batch: highest first
UNTIMED_CLASSES = ("embed",)  # recorded, never queued (O-1: embeddings run on their own server, :8082)
DEFAULT_LIMITS = {"survival": (2.0, 60), "turn": (2.0, 60), "goal": (6.0, 400), "speech": (6.0, 200),
                  "reflection": (30.0, 240), "batch": (120.0, 512)}
TERMINAL_STATES = ("DONE", "NO_RESULT", "CALL_ERROR", "DEADLINE_MISSED", "ABANDONED")
DEFAULT_WINDOW_S = 900.0
_FLAG = "NOEMA_INFERENCE_SCHEDULER"
_RECEIPTS_FLAG = "NOEMA_SCHED_RECEIPTS"  # T-13 (D-141): effective only with _FLAG; default off

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sched_v1 (
    id TEXT PRIMARY KEY,
    member TEXT NOT NULL,
    cls TEXT NOT NULL,
    rank INTEGER NOT NULL,
    pid INTEGER NOT NULL,
    state TEXT NOT NULL,
    enqueued REAL NOT NULL,
    deadline REAL NOT NULL,
    started REAL,
    finished REAL,
    reason TEXT,
    held INTEGER NOT NULL DEFAULT 0,
    duration_ms REAL
);
CREATE INDEX IF NOT EXISTS sched_v1_state ON sched_v1 (state, rank, enqueued);
CREATE INDEX IF NOT EXISTS sched_v1_enqueued ON sched_v1 (enqueued);
"""
_DEFAULT_PROBE: Any = object()  # D-144: `stall_probe` default, resolved at construction


class SchedulerAbstain(RuntimeError):
    """The call did not finish inside its class deadline. The caller abstains; it never takes a free action."""

    def __init__(self, reason: str, cls: str) -> None:
        super().__init__(f"{cls}: {reason}")
        self.reason = reason
        self.cls = cls


@dataclass(frozen=True)
class ClassLimit:
    deadline_s: float
    max_tokens: int


def class_limits(env: Mapping[str, str], *, overrides: Mapping[str, tuple[float, int]] | None = None
                 ) -> dict[str, ClassLimit]:
    """The class table (R3), with `NOEMA_SCHED_<CLASS>_DEADLINE_S` / `_MAX_TOKENS` overrides. Fails closed."""
    base = {**DEFAULT_LIMITS, **(overrides or {})}
    out: dict[str, ClassLimit] = {}
    for cls in CLASS_ORDER:
        deadline, cap = base[cls]
        key = f"NOEMA_SCHED_{cls.upper()}_"
        raw_deadline = env.get(key + "DEADLINE_S")
        raw_cap = env.get(key + "MAX_TOKENS")
        try:
            deadline = float(raw_deadline) if raw_deadline is not None else float(deadline)
            cap = int(raw_cap) if raw_cap is not None else int(cap)
        except ValueError as exc:
            raise ValueError(f"{key}*: not a number") from exc
        if not math.isfinite(deadline) or deadline <= 0 or cap <= 0:
            raise ValueError(f"{key}*: deadline and token cap must be positive")
        out[cls] = ClassLimit(deadline, cap)
    return out


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # it exists, under another user
    except (OSError, ValueError, OverflowError):
        return False
    return True


def _connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
    con.execute("PRAGMA busy_timeout=5000")
    return con


class InferenceScheduler:
    """A host-wide priority queue over one model slot. Each process holds its own instance; the DB is shared."""

    def __init__(self, db_path: str | os.PathLike, *, member: str,
                 admission: Callable[[], str] | None = None,
                 limits: Mapping[str, ClassLimit] | None = None,
                 poll_s: float = 0.02, grace_s: float = 5.0, retain_s: float = 86400.0,
                 admission_ttl_s: float = 1.0, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, receipts: Any = None,
                 stall_probe: Callable[[], Any] | None = _DEFAULT_PROBE) -> None:
        self.db_path = Path(db_path)
        self.member = str(member)
        self._admission = admission
        self.limits = dict(limits) if limits is not None else class_limits({})
        self._poll_s = float(poll_s)
        self._grace_s = float(grace_s)
        self._retain_s = float(retain_s)
        self._admission_ttl_s = float(admission_ttl_s)
        self._clock = clock
        self._sleep = sleep
        self._level_cache: tuple[float, str] | None = None
        self._ready = False
        self._receipts = receipts  # T-13 (D-141): an `inference_receipts.SchedulerReceipts`, or None (flag off)
        if stall_probe is _DEFAULT_PROBE:  # D-144: named stall measures, where the kernel offers them
            stall_probe = stall_measures.snapshot if stall_measures.default_available() else None
        self._stall_probe = stall_probe

    # -- storage ---------------------------------------------------------------------------------------------
    def _open(self) -> sqlite3.Connection:
        if not self._ready:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.db_path, os.O_CREAT | os.O_RDWR, 0o600)  # WAL and SHM files inherit this mode
            os.close(fd)
            # Six residents can start at once. Switching to WAL needs an exclusive lock and fails at once
            # ("database is locked") rather than waiting, so the one-time setup retries with a bounded backoff.
            for attempt in range(50):
                try:
                    with closing(_connect(self.db_path)) as con:
                        if con.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
                            con.execute("PRAGMA journal_mode=WAL")
                        con.executescript(_SCHEMA)
                        # D-144: the `stall` column is added to databases created before it. Two processes can
                        # race here, so a lost race ("duplicate column name") is success. _SCHEMA stays as it was.
                        if "stall" not in [r[1] for r in con.execute("PRAGMA table_info(sched_v1)")]:
                            try:
                                con.execute("ALTER TABLE sched_v1 ADD COLUMN stall TEXT")
                            except sqlite3.OperationalError as exc:
                                if "duplicate column name" not in str(exc):
                                    raise
                    break
                except sqlite3.OperationalError as exc:
                    if "locked" not in str(exc) and "busy" not in str(exc) or attempt == 49:
                        raise
                    time.sleep(0.02 + 0.01 * attempt)
            self._ready = True
        con = _connect(self.db_path)
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    def _level(self) -> str:
        now = time.monotonic()
        if self._level_cache is not None and now - self._level_cache[0] < self._admission_ttl_s:
            return self._level_cache[1]
        try:
            level = self._admission() if self._admission is not None else "GREEN"
            admits(level, "turn")  # validates the level word
        except Exception:
            level = AMBER  # unreadable admission holds the optional classes back, never the turn
        self._level_cache = (now, level)
        return level

    def _stall_snapshot(self) -> Any:
        """Best effort: any probe failure is None, and never touches the call."""
        if self._stall_probe is None:
            return None
        try:
            return self._stall_probe()
        except Exception:
            return None

    def _stall_json(self, first: Any) -> str | None:
        """The reduced measures from `first` to now as JSON, or None (no probe, or the probe raised)."""
        if self._stall_probe is None:
            return None
        try:
            return json.dumps(stall_measures.reduce(first, self._stall_probe()))
        except Exception:
            return None

    def _finish(self, con: sqlite3.Connection, row_id: str, state: str, reason: str | None,
                stall: str | None = None) -> None:
        con.execute("UPDATE sched_v1 SET state=?, reason=?, finished=?, held=0, stall=? WHERE id=?",
                    (state, reason, self._clock(), stall, row_id))

    def _reap(self, con: sqlite3.Connection, now: float) -> None:
        if self._receipts is not None:
            self._receipts.reap()  # a dead owner's receipt: released only once its worker is confirmed gone
        live = con.execute("SELECT id, pid, deadline FROM sched_v1 WHERE state IN ('QUEUED', 'RUNNING')").fetchall()
        dead = [(r[0], "owner_dead") for r in live if not _pid_alive(r[1])]
        dead += [(r[0], "lease_expired") for r in live if r[2] + self._grace_s < now and _pid_alive(r[1])]
        if not dead:
            return
        con.execute("BEGIN IMMEDIATE")
        try:
            for row_id, reason in dead:
                con.execute("UPDATE sched_v1 SET state='ABANDONED', reason=?, finished=? "
                            "WHERE id=? AND state IN ('QUEUED', 'RUNNING')", (reason, now, row_id))
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise

    # -- the queue -------------------------------------------------------------------------------------------
    def run(self, cls: str, call: Callable[[float, int], Any], *, max_tokens: int,
            llama_request: Mapping[str, Any] | None = None) -> Any:
        """Queue `call(timeout, max_tokens)` in `cls`, run it when it is this call's turn, and return its result.

        Raises `SchedulerAbstain` when the deadline passes first, or when the answer arrives after it.
        A call that raises is recorded as CALL_ERROR and re-raised. A None result is returned as None.
        With receipts on (T-13), `call` is not used: `llama_request` (the `call_llama_server` keywords) runs in
        the supervised worker under one #337 receipt, and a call without one abstains unrun.
        """
        if cls not in self.limits:
            raise ValueError(f"unknown inference class: {cls!r}")
        limit = self.limits[cls]
        cap = max(1, min(int(max_tokens), limit.max_tokens))
        rank = CLASS_ORDER.index(cls)
        row_id = uuid.uuid4().hex
        # D-144: the first stall snapshot is taken before the deadline is set and outside the store, so measuring
        # never spends the call's own deadline (CI run 48401343294 missed a 50 ms one) or holds the store open.
        stall_first = self._stall_snapshot()
        with closing(self._open()) as con:
            now = self._clock()
            deadline = now + limit.deadline_s
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM sched_v1 WHERE state IN (%s) AND enqueued < ?"
                        % ",".join("?" * len(TERMINAL_STATES)), (*TERMINAL_STATES, now - self._retain_s))
            con.execute("INSERT INTO sched_v1 (id, member, cls, rank, pid, state, enqueued, deadline) "
                        "VALUES (?, ?, ?, ?, ?, 'QUEUED', ?, ?)",
                        (row_id, self.member, cls, rank, os.getpid(), now, deadline))
            con.execute("COMMIT")
            held = False
            while True:
                now = self._clock()
                # Ask admission before the deadline: a slow enqueue commit can outlast a short deadline, and a call
                # admission blocks must still record not_admitted, not queued.
                admitted = admits(self._level(), cls)
                if admitted == held:  # the held flag lets other processes skip a row admission blocks
                    held = not admitted
                    con.execute("UPDATE sched_v1 SET held=? WHERE id=?", (int(held), row_id))
                if now >= deadline:
                    self._finish(con, row_id, "DEADLINE_MISSED", "not_admitted" if held else "queued",
                                 self._stall_json(stall_first))
                    raise SchedulerAbstain("deadline_missed", cls)
                if admitted and self._try_start(con, row_id, now):
                    break
                self._sleep(self._poll_s)
            if self._receipts is not None:
                return self._run_receipted(con, row_id, cls, deadline, cap, llama_request, stall_first)
            remaining = deadline - self._clock()
            try:
                result = call(max(0.001, remaining), cap)
            except BaseException as exc:
                self._finish(con, row_id, "CALL_ERROR", type(exc).__name__, self._stall_json(stall_first))
                raise
            if self._clock() > deadline:
                self._finish(con, row_id, "DEADLINE_MISSED", "late", self._stall_json(stall_first))
                raise SchedulerAbstain("deadline_missed", cls)
            self._finish(con, row_id, "DONE" if result is not None else "NO_RESULT", None,
                         self._stall_json(stall_first))
            return result

    def _run_receipted(self, con: sqlite3.Connection, row_id: str, cls: str, deadline: float, cap: int,
                       llama_request: Mapping[str, Any] | None, stall_first: Any = None) -> Any:
        """T-13 (D-141): the call holds this row's slot and one #337 receipt; it never runs unreceipted."""
        if llama_request is None:
            self._finish(con, row_id, "CALL_ERROR", "receipt_unavailable", self._stall_json(stall_first))
            raise SchedulerAbstain("receipt_unavailable", cls)
        remaining = max(0.001, deadline - self._clock())
        try:
            request = {"base_url": str(llama_request["base_url"]), "model": str(llama_request["model"]),
                       "system": str(llama_request["system"]), "user": str(llama_request["user"]),
                       "response_format": llama_request.get("response_format"), "max_tokens": cap,
                       "temperature": float(llama_request.get("temperature", 0.3)),
                       "timeout": max(0.001, min(float(llama_request.get("timeout", remaining)), remaining))}
            outcome = self._receipts.execute(self.member, row_id, request, timeout=remaining)
        except BaseException as exc:
            self._finish(con, row_id, "CALL_ERROR", type(exc).__name__, self._stall_json(stall_first))
            raise
        if outcome.abstain is not None:
            if outcome.abstain == "deadline_missed":
                self._finish(con, row_id, "DEADLINE_MISSED", "late", self._stall_json(stall_first))
            else:
                self._finish(con, row_id, "CALL_ERROR", outcome.abstain, self._stall_json(stall_first))
            raise SchedulerAbstain(outcome.abstain, cls)
        if outcome.receipt == "COMPLETED":
            if self._clock() > deadline:
                # the receipt stays COMPLETED: it did run
                self._finish(con, row_id, "DEADLINE_MISSED", "late", self._stall_json(stall_first))
                raise SchedulerAbstain("deadline_missed", cls)
            self._finish(con, row_id, "DONE" if outcome.result is not None else "NO_RESULT", None,
                         self._stall_json(stall_first))
            return outcome.result
        # CANCELLED_EXECUTION_ENDED or FAILED with its worker gone: no answer, as a failed call returned before.
        self._finish(con, row_id, "NO_RESULT", outcome.reason, self._stall_json(stall_first))
        return None

    def _try_start(self, con: sqlite3.Connection, row_id: str, now: float) -> bool:
        head_sql = ("SELECT id FROM sched_v1 WHERE state='QUEUED' AND held=0 "
                    "ORDER BY rank, enqueued, id LIMIT 1")
        running = con.execute("SELECT 1 FROM sched_v1 WHERE state='RUNNING' LIMIT 1").fetchone()
        head = con.execute(head_sql).fetchone()
        if running is not None or head is None or head[0] != row_id:
            self._reap(con, now)
            return False
        con.execute("BEGIN IMMEDIATE")
        try:
            if con.execute("SELECT 1 FROM sched_v1 WHERE state='RUNNING' LIMIT 1").fetchone() is None \
                    and (con.execute(head_sql).fetchone() or (None,))[0] == row_id:
                con.execute("UPDATE sched_v1 SET state='RUNNING', started=? WHERE id=?", (now, row_id))
                con.execute("COMMIT")
                return True
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        return False

    def record_untimed(self, cls: str, *, duration_ms: float, ok: bool) -> None:
        """Record a call that never takes the slot (embeddings). Never waits on the queue."""
        if cls not in UNTIMED_CLASSES:
            raise ValueError(f"not an untimed class: {cls!r}")
        now = self._clock()
        with closing(self._open()) as con:
            con.execute("INSERT INTO sched_v1 (id, member, cls, rank, pid, state, enqueued, deadline, started, "
                        "finished, duration_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (uuid.uuid4().hex, self.member, cls, len(CLASS_ORDER), os.getpid(),
                         "DONE" if ok else "CALL_ERROR", now, now, now, now, float(duration_ms)))


class ScheduledEmbedder:
    """Passes embeddings straight through and records each one as an `embed` row."""

    def __init__(self, inner: Any, scheduler: InferenceScheduler) -> None:
        self._inner = inner
        self._scheduler = scheduler

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def embed(self, text: str) -> list[float] | None:
        t0 = time.monotonic()
        out = None
        try:
            out = self._inner.embed(text)
            return out
        finally:
            try:
                self._scheduler.record_untimed("embed", duration_ms=(time.monotonic() - t0) * 1000.0,
                                               ok=out is not None)
            except Exception:
                pass  # telemetry never breaks memory


def _default_admission(env: Mapping[str, str]) -> Callable[[], str]:
    from . import admission_signals as signals

    try:
        own = Path("/proc/self/cgroup").read_text(encoding="utf-8", errors="replace")
    except OSError:
        own = None
    sampler = signals.AdmissionSampler(units=signals.admission_units(env, own=own),
                                       thresholds=signals.Thresholds.from_env(env))
    return lambda: sampler.sample().level


def from_env(env: Mapping[str, str], *, member: str, root: str | os.PathLike,
             admission: Callable[[], str] | None = None) -> InferenceScheduler | None:
    """The scheduler for this resident, or None when `NOEMA_INFERENCE_SCHEDULER` is not `1`."""
    if env.get(_FLAG, "0").strip() != "1":
        return None
    db = env.get("NOEMA_INFERENCE_SCHEDULER_DB", "").strip() or Path(root) / "shared" / "inference-scheduler.db"
    receipts = None
    if env.get(_RECEIPTS_FLAG, "0").strip() == "1":
        from .inference_receipts import SchedulerReceipts

        receipts = SchedulerReceipts.from_env(env, root=root, ledger_path=db)
    return InferenceScheduler(db, member=member, limits=class_limits(env),
                              admission=admission if admission is not None else _default_admission(env),
                              receipts=receipts)


def attach(adapter: Any, *, member: str, root: str | os.PathLike, embedder: Any,
           env: Mapping[str, str] | None = None) -> Any:
    """Give `adapter` its scheduler (or None) and return the embedder to use."""
    sched = from_env(os.environ if env is None else env, member=member, root=root)
    adapter.inference_scheduler = sched
    if sched is None or embedder is None or getattr(embedder, "model_name", None) == "none":
        return embedder
    return ScheduledEmbedder(embedder, sched)


# -- the operator view -----------------------------------------------------------------------------------------
def _jain(ratios: list[float]) -> dict:
    if not ratios or sum(r * r for r in ratios) == 0:
        return {"status": "NOT_COMPUTABLE", "value": None, "residents": len(ratios)}
    value = sum(ratios) ** 2 / (len(ratios) * sum(r * r for r in ratios))
    return {"status": "OBSERVED", "value": round(value, 4), "residents": len(ratios)}


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)], 1)


_STALL_MIN = 5  # D-144: fewer values than this is NOT_COMPUTABLE
_STALL_MEASURES = ("runq_wait_share", "allocstall_per_s", "pgscan_direct_per_s", "max_disk_busy_share")


def _nearest_rank(ordered: list[float], q: float) -> float:
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def _ranks(values: list[float]) -> list[float]:
    """1-based ranks, ties sharing the average of the ranks they span."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return ranks


def _spearman(xs: list[float], ys: list[float]) -> float | str:
    """Spearman's rho (average ranks, then Pearson). NOT_COMPUTABLE under 5 pairs or with zero variance."""
    if len(xs) != len(ys) or len(xs) < _STALL_MIN:
        return "NOT_COMPUTABLE"
    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return "NOT_COMPUTABLE"
    return round(sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / math.sqrt(sxx * syy), 4)


def _stall_values(raw: str | None) -> dict[str, float | None] | None:
    """The four summarised measures from one stored stall JSON, or None when it is absent or not computable."""
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("status") == "NOT_COMPUTABLE":
        return None

    def num(v: Any) -> float | None:
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    busy = [num(d.get("busy_share")) for d in (data.get("disks") or {}).values() if isinstance(d, dict)]
    busy = [b for b in busy if b is not None]
    return {"runq_wait_share": num(data.get("runq_wait_share")), "allocstall_per_s": num(data.get("allocstall_per_s")),
            "pgscan_direct_per_s": num(data.get("pgscan_direct_per_s")),
            "max_disk_busy_share": max(busy) if busy else None}


def _stall_summary(rows: list[tuple]) -> dict[str, Any]:
    """rows: (state, enqueued, started, finished, stall) of finished rows in one class (D-144, INFERRED)."""
    measured = []
    for state, enqueued, started, finished, raw in rows:
        values = _stall_values(raw)
        if values is not None and finished is not None:
            measured.append((state, enqueued, started, finished, values))
    out: dict[str, Any] = {"label": "INFERRED", "measured": len(measured)}
    for name in _STALL_MEASURES:
        have = [m for m in measured if m[4][name] is not None]
        vals = sorted(m[4][name] for m in have)
        entry: dict[str, Any] = {"p50": "NOT_COMPUTABLE", "p95": "NOT_COMPUTABLE"}
        if len(vals) >= _STALL_MIN:
            entry = {"p50": round(_nearest_rank(vals, 0.5), 4), "p95": round(_nearest_rank(vals, 0.95), 4)}
        timed = [m for m in have if m[2] is not None]
        entry["spearman"] = {
            "total_latency": _spearman([m[4][name] for m in have], [m[3] - m[1] for m in have]),
            "running_time": _spearman([m[4][name] for m in timed], [m[3] - m[2] for m in timed])}
        out[name] = entry
    by_outcome: dict[str, Any] = {}
    for state in ("DEADLINE_MISSED", "DONE"):
        vals = [m[4]["runq_wait_share"] for m in measured if m[0] == state and m[4]["runq_wait_share"] is not None]
        by_outcome[state] = round(sum(vals) / len(vals), 4) if len(vals) >= _STALL_MIN else "NOT_COMPUTABLE"
    out["by_outcome"] = by_outcome
    return out


def summarize(db_path: str | os.PathLike, *, window_s: float = DEFAULT_WINDOW_S, now: float | None = None) -> dict:
    """Queue depth, the running call, state counts, p95 wait and Jain's index over a rolling window."""
    now = time.time() if now is None else float(now)
    out: dict[str, Any] = {"label": "TELEMETRY", "window_s": window_s, "running": None, "classes": {},
                           "residents": {}, "jain_service_ratio": _jain([])}
    path = Path(db_path)
    if not path.exists():
        out["status"] = "NOT_COMPUTABLE"
        out["reason"] = "no_scheduler_db"
        return out
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2.0)) as con:
        has_stall = "stall" in [r[1] for r in con.execute("PRAGMA table_info(sched_v1)")]  # D-144: old DBs lack it
        rows = con.execute("SELECT member, cls, state, enqueued, started, reason, finished, %s FROM sched_v1 "
                           "WHERE enqueued >= ? OR state IN ('QUEUED', 'RUNNING')" % ("stall" if has_stall else "NULL"),
                           (now - window_s,)).fetchall()
    out["status"] = "OBSERVED"
    per_class: dict[str, dict[str, Counter]] = defaultdict(lambda: {"requested": Counter(), "done": Counter()})
    overall = {"requested": Counter(), "done": Counter()}
    for cls in CLASS_ORDER + UNTIMED_CLASSES:
        mine = [r for r in rows if r[1] == cls]
        finished = [r for r in mine if r[2] in TERMINAL_STATES]
        for member, _cls, state, *_ in finished:
            per_class[cls]["requested"][member] += 1
            per_class[cls]["done"][member] += state == "DONE"
            if cls in CLASS_ORDER:
                overall["requested"][member] += 1
                overall["done"][member] += state == "DONE"
        stats = per_class[cls]
        out["classes"][cls] = {
            "states": dict(Counter(r[2] for r in finished)),
            "queued": sum(1 for r in mine if r[2] == "QUEUED"),
            "p95_wait_ms": _p95([(r[4] - r[3]) * 1000.0 for r in mine if r[4] is not None and cls in CLASS_ORDER]),
            "jain_service_ratio": _jain([stats["done"][m] / n for m, n in stats["requested"].items()]),
            "stall": _stall_summary([(r[2], r[3], r[4], r[6], r[7]) for r in finished]),
        }
    for member, n in sorted(overall["requested"].items()):
        out["residents"][member] = {"requested": n, "done": overall["done"][member]}
    out["jain_service_ratio"] = _jain([overall["done"][m] / n for m, n in overall["requested"].items()])
    running = [r for r in rows if r[2] == "RUNNING"]
    if running:
        member, cls, _state, enqueued, started, *_ = running[0]
        out["running"] = {"member": member, "class": cls, "running_ms": round((now - (started or enqueued)) * 1000.0)}
    return out


def _pruned_totals(db_path: Path) -> dict[str, int] | None:
    """D-143: receipts pruned so far, by state (aggregates only). None when there is no database or table."""
    if not Path(db_path).exists():
        return None
    try:
        with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)) as con:
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sched_receipts_pruned'"
                           ).fetchone() is None:
                return None
            return {state: int(n) for state, n in
                    con.execute("SELECT state, SUM(n) FROM sched_receipts_pruned GROUP BY state ORDER BY state")}
    except sqlite3.Error:
        return None


def main(argv: list[str] | None = None) -> int:
    """`python3 -m noema_orin.inference_scheduler summary [--db PATH] [--window-s N]` prints the summary JSON.

    `init-receipts [--receipts-db PATH]` provisions a new schema-2 receipt store (T-13); it never replaces one.
    `receipts-summary [--receipts-db PATH] [--limit N]` prints the store's state counts against its limit
    (D-142): aggregates only, never a key. It exits 1 when the store cannot be read, and never creates one.
    With a scheduler database (`--db`) that holds pruned counts (D-143), it adds `pruned` totals by state.
    """
    import argparse
    import json

    ap = argparse.ArgumentParser(prog="noema_orin.inference_scheduler")
    ap.add_argument("command", choices=["summary", "init-receipts", "receipts-summary"])
    ap.add_argument("--db", type=Path, default=None)
    ap.add_argument("--receipts-db", type=Path, default=None)
    ap.add_argument("--root", type=Path, default=Path.home() / "noema-players")
    ap.add_argument("--window-s", type=float, default=DEFAULT_WINDOW_S)
    ap.add_argument("--limit", type=int, default=None)
    ns = ap.parse_args(argv)
    receipts_path = ns.receipts_db or Path(os.environ.get("NOEMA_SCHED_RECEIPTS_DB", "").strip()
                                           or ns.root / "shared" / "inference-receipts.db")
    if ns.command == "receipts-summary":
        from .terminal_reservation import _LIMIT, TerminalReservationStore

        raw = os.environ.get("NOEMA_SCHED_RECEIPTS_LIMIT", "").strip()
        limit = ns.limit if ns.limit is not None else (int(raw) if raw else _LIMIT)
        counts = TerminalReservationStore(receipts_path, limit=limit).summary()
        out = {"receipts_db": str(receipts_path), "limit": limit, **counts}
        if "status" not in counts:
            out["used_pct"] = round(100.0 * counts["total"] / limit, 3)
        pruned = _pruned_totals(ns.db or Path(os.environ.get("NOEMA_INFERENCE_SCHEDULER_DB", "").strip()
                                              or ns.root / "shared" / "inference-scheduler.db"))
        if pruned is not None:
            out["pruned"] = pruned
        print(json.dumps(out, sort_keys=True))
        return 1 if "status" in counts else 0
    if ns.command == "init-receipts":
        from .terminal_reservation import TerminalReservationStore

        path = receipts_path
        TerminalReservationStore.initialize(path)  # O_EXCL: raises FileExistsError rather than replace
        print(json.dumps({"receipts_db": str(path), "schema": 2}, sort_keys=True))
        return 0
    db = ns.db or Path(os.environ.get("NOEMA_INFERENCE_SCHEDULER_DB", "").strip()
                       or ns.root / "shared" / "inference-scheduler.db")
    print(json.dumps(summarize(db, window_s=ns.window_s), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
