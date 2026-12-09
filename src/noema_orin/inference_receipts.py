"""#337 terminal receipts for scheduled local model calls (T-13, #411, D-141; D-124 rules).

Behind `NOEMA_SCHED_RECEIPTS=1`, effective only with `NOEMA_INFERENCE_SCHEDULER=1`; both default off. With it on,
each scheduled chat call runs in the standalone supervised worker (`inference_deadline.run_llama_call`), never
in-process, and ends in one receipt in a `TerminalReservationStore` (schema 2):

- reserve the WorkKey (scope = member, a fixed backend, a stable generation label, request_id = the scheduler
  row). Any hold anywhere (D-124 "Global single hold") means the caller abstains and the call never runs.
- the worker starts; its start identity is recorded durably; only then is the key claimed (RUNNING), and only
  then is the request written to the worker. A worker that never got the request ends `NEVER_STARTED`.
- a whole HTTP 2xx answer: `COMPLETED` is committed, and only then is the result returned. If that commit
  fails, the caller abstains: an HTTP 200 never counts (D-124 "HTTP is not completion").
- an explicit HTTP error status from the server: `CANCELLED_EXECUTION_ENDED`.
- a deadline miss, or any other end: `FAILED`, written only after the worker process is confirmed gone
  (D-124 "Timeout hold release"). If that cannot be confirmed, the hold stays RUNNING and the caller abstains.

FAILED describes local worker termination only. It never claims that remote GPU work was cancelled.

A small ledger table (`sched_receipts_v1`, in the scheduler database, created only with the flag on) records each
key's owner and worker identity, so `reap()` in any resident can finish a receipt whose owner died: RESERVED
becomes NEVER_STARTED (the request is written only after the claim), RUNNING becomes FAILED once the worker is
confirmed gone. A live owner's open receipt is never touched, even past its deadline: that hold stays (fail
closed), and every other call abstains until the owner finishes it. The store is bounded and, once full, every
call abstains.

Pruning (D-143) runs only when `NOEMA_SCHED_RECEIPTS_KEEP_S` is set (a whole number of seconds, at least 3600).
In the throttled reaper, after the dead-owner pass and never in its way, one batch of at most 500 ledger rows
resolved more than KEEP seconds ago (wall clock, the ledger's own `resolved` clock) is handled:
1. under the store's write lock, each present terminal row is counted by UTC hour of `resolved` and state into
   `sched_receipts_pruned` (scheduler DB), and its ledger row is marked `pruning`, in one ledger transaction;
2. the store deletes those terminal rows (`TerminalReservationStore.prune_terminal`), never a held one;
3. the ledger rows whose store row is now absent are deleted.
A ledger row already marked `pruning` is never counted again, so a crash between any two steps neither double
counts nor leaves an orphan after the next pass; a ledger row whose store row is absent is deleted uncounted,
so totals can be short after such a crash. A store row with no ledger row, or not terminal, is never pruned.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3
import time
from typing import Any, Callable, Mapping

from .process_identity import IdentityUnknown, confirmed_gone, identity as process_identity
from .terminal_reservation import _LIMIT, TerminalReservationStore, WorkKey

FLAG = "NOEMA_SCHED_RECEIPTS"
BACKEND = "llama-server-resident"
DEFAULT_GENERATION = "resident-v1"
TERMINAL = ("COMPLETED", "CANCELLED_EXECUTION_ENDED", "FAILED", "NEVER_STARTED")
_LEDGER = """
CREATE TABLE IF NOT EXISTS sched_receipts_v1 (
    request_id TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    generation TEXT NOT NULL,
    owner_pid INTEGER NOT NULL,
    owner_identity TEXT,
    worker_pid INTEGER,
    worker_identity TEXT,
    phase TEXT NOT NULL,
    created REAL NOT NULL,
    resolved REAL
);
CREATE INDEX IF NOT EXISTS sched_receipts_v1_phase ON sched_receipts_v1 (phase);
"""
_PRUNED = """
CREATE TABLE IF NOT EXISTS sched_receipts_pruned (
    hour TEXT NOT NULL,
    state TEXT NOT NULL,
    n INTEGER NOT NULL,
    PRIMARY KEY (hour, state)
);
"""
KEEP_MIN_S = 3600
PRUNE_BATCH = 500
PRUNE_LEDGER_WAIT_S = 0.2  # the ledger wait while the store write lock is held: the store's own reservation wait


def _keep(value: Any) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < KEEP_MIN_S:
        raise ValueError(f"NOEMA_SCHED_RECEIPTS_KEEP_S: a whole number of seconds, at least {KEEP_MIN_S}")
    return value
_LABEL_OK = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:-")


def label(value: str) -> str:
    """A WorkKey-safe label: ASCII letters, digits and `._:-`, at most 128 characters."""
    text = "".join(c if c in _LABEL_OK else "-" for c in str(value))[:128]
    return text or "-"


@dataclass(frozen=True)
class Outcome:
    receipt: str | None  # the committed terminal word, or None when none was committed
    result: Any = None
    abstain: str | None = None  # set: the caller abstains with this reason
    reason: str | None = None  # telemetry detail


def _default_runner(request: dict, *, timeout: float, on_spawn: Callable[[int], None]) -> dict:
    from .inference_deadline import run_llama_call

    return run_llama_call(request, timeout=timeout, on_spawn=on_spawn)


class SchedulerReceipts:
    """One resident's view of the host's receipt store. The store and the ledger are shared by all residents."""

    def __init__(self, store: TerminalReservationStore, ledger_path: str | os.PathLike, *,
                 generation: str = DEFAULT_GENERATION, runner: Callable[..., dict] | None = None,
                 commit_attempts: int = 5, reap_every_s: float = 0.5, keep_s: int | None = None) -> None:
        self.store = store
        self.store_path: Path | None = None  # set by from_env; for the operator view only
        self._ledger_path = Path(ledger_path)
        self.generation = label(generation)
        self._runner = runner or _default_runner
        self._commit_attempts = max(1, int(commit_attempts))
        self._reap_every_s = float(reap_every_s)
        self._last_reap = 0.0
        self._ledger_ready = False
        self._store_ready = False
        self._owner_identity: list[str] | None = None
        self._keep_s = _keep(keep_s)  # D-143: None means no pruning, exactly as before

    @classmethod
    def from_env(cls, env: Mapping[str, str], *, root: str | os.PathLike,
                 ledger_path: str | os.PathLike) -> "SchedulerReceipts":
        """Open (never create) the store. A bad limit stops the resident at start-up rather than guess."""
        path = env.get("NOEMA_SCHED_RECEIPTS_DB", "").strip() or Path(root) / "shared" / "inference-receipts.db"
        raw = env.get("NOEMA_SCHED_RECEIPTS_LIMIT", "").strip()
        try:
            limit = int(raw) if raw else _LIMIT
        except ValueError as exc:
            raise ValueError("NOEMA_SCHED_RECEIPTS_LIMIT: not a whole number") from exc
        store = TerminalReservationStore(Path(path), limit=limit)  # raises ValueError out of range
        gen = env.get("NOEMA_SCHED_RECEIPTS_GENERATION", "").strip() or DEFAULT_GENERATION
        raw_keep = env.get("NOEMA_SCHED_RECEIPTS_KEEP_S", "").strip()
        try:
            keep = int(raw_keep) if raw_keep else None
        except ValueError as exc:
            raise ValueError("NOEMA_SCHED_RECEIPTS_KEEP_S: not a whole number") from exc
        out = cls(store, ledger_path, generation=gen, keep_s=keep)
        out.store_path = Path(path)
        return out

    # -- the ledger ------------------------------------------------------------------------------------------
    def _ledger(self, busy_s: float = 5.0) -> sqlite3.Connection:
        con = sqlite3.connect(str(self._ledger_path), timeout=busy_s, isolation_level=None)
        con.execute(f"PRAGMA busy_timeout={int(busy_s * 1000)}")
        con.execute("PRAGMA synchronous=FULL")  # a lost worker identity would hold the slot forever
        if not self._ledger_ready:
            con.executescript(_LEDGER)
            self._ledger_ready = True
        return con

    def _owner(self) -> list[str] | None:
        if self._owner_identity is None:
            try:
                ident = process_identity(os.getpid())
            except IdentityUnknown:
                return None
            self._owner_identity = list(ident) if ident is not None else None
        return self._owner_identity

    def _set(self, key: WorkKey, **fields: Any) -> None:
        sets = ", ".join(f"{name}=?" for name in fields)
        with closing(self._ledger()) as con:
            con.execute(f"UPDATE sched_receipts_v1 SET {sets} WHERE request_id=?", (*fields.values(), key.request_id))

    def _resolve(self, key: WorkKey) -> None:
        try:
            self._set(key, phase="resolved", resolved=time.time())
        except sqlite3.Error:
            pass  # the store is the truth; a stale ledger row is re-read and resolved by the next reap

    def _end(self, key: WorkKey) -> None:
        """The owner gives the receipt to `reap()`: it is finished once its worker is confirmed gone."""
        try:
            self._set(key, phase="ended")
        except sqlite3.Error:
            pass  # the row stays `open`; it is reaped when this owner dies

    def _commit(self, key: WorkKey, outcome: str) -> bool:
        for attempt in range(self._commit_attempts):
            if self.store.record_terminal(key, outcome):
                return True
            if self.store.status(key) in TERMINAL:
                return False  # another terminal word is already durable
            time.sleep(0.02 * (attempt + 1))
        return False

    def _ready(self) -> bool:
        if not self._store_ready:
            self._store_ready = self.store.supports_failed()  # schema 2 only: a deadline must be able to end
        return self._store_ready

    # -- one call ---------------------------------------------------------------------------------------------
    def execute(self, member: str, request_id: str, request: dict, *, timeout: float) -> Outcome:
        """Run one call in the worker under one receipt. Never runs it without a held reservation."""
        key = WorkKey(label(member), BACKEND, self.generation, label(request_id))
        if not self._ready():
            return Outcome(None, abstain="receipt_unavailable")
        try:
            with closing(self._ledger()) as con:
                owner = self._owner()
                con.execute("INSERT INTO sched_receipts_v1 (request_id, scope, generation, owner_pid, owner_identity, "
                            "phase, created) VALUES (?, ?, ?, ?, ?, 'open', ?)",
                            (key.request_id, key.scope, key.generation, os.getpid(),
                             json.dumps(owner) if owner is not None else None, time.time()))
        except sqlite3.Error:
            return Outcome(None, abstain="receipt_unavailable")
        if not self.store.reserve(key):
            self.reap(force=True)  # a dead owner's hold may be ready to finish
            if not self.store.reserve(key):
                self._end(key)
                return Outcome(None, abstain="receipt_unavailable")

        spawned: dict[str, Any] = {}

        def on_spawn(pid: int) -> None:
            ident = process_identity(pid)  # raises IdentityUnknown: no claim, no upload
            if ident is None:
                raise IdentityUnknown("worker vanished")
            spawned["worker"] = (pid, list(ident))
            self._set(key, worker_pid=pid, worker_identity=json.dumps(list(ident)))  # durable before the claim
            if not self.store.claim(key):
                raise RuntimeError("claim refused")
            spawned["claimed"] = True

        from .inference_deadline import DeadlineError

        out = error = None
        reaped = False
        try:
            out = self._runner(request, timeout=timeout, on_spawn=on_spawn)
            reaped = True
        except DeadlineError as exc:
            reaped, error = True, str(exc)  # the runner killed and reaped its worker before raising
        except Exception:
            error = "worker_error"

        if not spawned.get("claimed"):
            # The request is written only after the claim, so no byte of it reached the worker.
            if self._commit(key, "NEVER_STARTED"):
                self._resolve(key)
                return Outcome("NEVER_STARTED", abstain="never_started")
            self._end(key)
            return Outcome(None, abstain="receipt_unresolved")

        if error is None and type(out) is dict and out.get("outcome") == "completed":
            if self._commit(key, "COMPLETED"):
                self._resolve(key)
                return Outcome("COMPLETED", result=out.get("result"))
            self._end(key)
            return Outcome(None, abstain="receipt_commit_failed")
        if error is None and type(out) is dict and out.get("outcome") == "server_error":
            if self._commit(key, "CANCELLED_EXECUTION_ENDED"):
                self._resolve(key)
                return Outcome("CANCELLED_EXECUTION_ENDED", reason="server_error")
            self._end(key)
            return Outcome(None, abstain="receipt_commit_failed")

        # Deadline miss, transport error or worker failure: FAILED only once the worker is confirmed gone.
        pid, ident = spawned["worker"]
        if reaped:
            # The runner killed and waitpid-reaped its own child before returning or raising: kernel proof of
            # exit. The identity check must not contradict it; a matching live identity fails closed.
            try:
                current = process_identity(pid)
                gone = current is None or list(current) != ident
            except IdentityUnknown:
                gone = True
        else:
            gone = confirmed_gone(pid, ident)
        if gone and self._commit(key, "FAILED"):
            self._resolve(key)
            if error == "inference_deadline_exceeded":
                return Outcome("FAILED", abstain="deadline_missed")
            return Outcome("FAILED", reason=error or str(out.get("outcome") if type(out) is dict else "worker_failed"))
        self._end(key)
        return Outcome(None, abstain="receipt_unresolved")

    # -- recovery ---------------------------------------------------------------------------------------------
    def reap(self, *, force: bool = False) -> None:
        """Finish receipts whose owner died or gave them up. Never touches a live owner's open receipt."""
        now = time.monotonic()
        if not force and now - self._last_reap < self._reap_every_s:
            return
        self._last_reap = now
        try:
            with closing(self._ledger()) as con:
                rows = con.execute("SELECT request_id, scope, generation, owner_pid, owner_identity, worker_pid, "
                                   "worker_identity, phase FROM sched_receipts_v1 "
                                   "WHERE phase NOT IN ('resolved', 'pruning')").fetchall()
        except sqlite3.Error:
            return
        for request_id, scope, generation, owner_pid, owner_ident, worker_pid, worker_ident, phase in rows:
            key = WorkKey(scope, BACKEND, generation, request_id)
            if phase == "open":
                if owner_ident is None or not confirmed_gone(int(owner_pid), json.loads(owner_ident)):
                    continue  # a live (or unreadable) owner still answers for it: the hold stays
            state = self.store.status(key)
            if state == "UNKNOWN":
                if "status" in self.store.summary() or self.store.status(key) != "UNKNOWN":
                    continue  # the store is unreadable now; try again later
                self._resolve(key)  # never reserved: nothing is held under this key
            elif state in TERMINAL:
                self._resolve(key)
            elif state == "RESERVED":
                # Never claimed, so the worker never received the request. The tombstone also beats a late claim.
                if self.store.record_terminal(key, "NEVER_STARTED"):
                    self._resolve(key)
            elif state == "RUNNING":
                if worker_pid is None or worker_ident is None:
                    continue  # cannot happen (identity is recorded before the claim); fail closed regardless
                if confirmed_gone(int(worker_pid), json.loads(worker_ident)) and \
                        self.store.record_terminal(key, "FAILED"):
                    self._resolve(key)
        if self._keep_s is not None:
            try:
                self._prune()
            except Exception:
                pass  # pruning never blocks the reap; a half-done batch is finished by the next pass

    # -- pruning (D-143) ----------------------------------------------------------------------------------------
    def _prune(self) -> None:
        cutoff = time.time() - self._keep_s  # `resolved` is wall clock (time.time()), so compare on that clock
        with closing(self._ledger()) as con:
            con.executescript(_PRUNED)
            rows = con.execute("SELECT request_id, resolved FROM sched_receipts_v1 WHERE phase = 'pruning' "
                               "OR (phase = 'resolved' AND resolved < ?) ORDER BY resolved LIMIT ?",
                               (cutoff, PRUNE_BATCH)).fetchall()
        if not rows:
            return
        resolved_at = {request_id: resolved for request_id, resolved in rows}
        seen: dict[str, str] = {}

        def count(present: dict[str, str]) -> None:
            """Under the store's lock: count each newly pruned terminal row once, and mark its ledger row."""
            seen.update(present)
            tally: dict[tuple[str, str], int] = {}
            # Under the store's write lock: wait for the ledger no longer than a reservation waits for the store
            # (0.2 s). A busy ledger raises here, the store rolls the batch back, and the next pass retries it.
            with closing(self._ledger(busy_s=PRUNE_LEDGER_WAIT_S)) as led:
                led.execute("BEGIN IMMEDIATE")
                try:
                    for request_id, state in present.items():
                        if state in TERMINAL and led.execute(
                                "UPDATE sched_receipts_v1 SET phase = 'pruning' WHERE request_id = ? "
                                "AND phase = 'resolved' AND resolved < ?", (request_id, cutoff)).rowcount == 1:
                            hour = time.strftime("%Y-%m-%dT%H:00Z", time.gmtime(resolved_at[request_id]))
                            tally[(hour, state)] = tally.get((hour, state), 0) + 1
                    for (hour, state), n in tally.items():
                        led.execute("INSERT INTO sched_receipts_pruned (hour, state, n) VALUES (?, ?, ?) "
                                    "ON CONFLICT (hour, state) DO UPDATE SET n = n + excluded.n", (hour, state, n))
                    led.execute("COMMIT")
                except BaseException:
                    led.execute("ROLLBACK")
                    raise

        if self.store.prune_terminal(list(resolved_at), before_delete=count) is None:
            return  # the store could not be read: nothing was deleted
        self._drop_pruned_ledger_rows([request_id for request_id in resolved_at
                                       if seen.get(request_id) is None or seen[request_id] in TERMINAL])

    def _drop_pruned_ledger_rows(self, request_ids: list[str]) -> None:
        """Delete ledger rows whose store row is gone: just pruned, pruned before a crash, or never reserved."""
        if not request_ids:
            return
        with closing(self._ledger()) as con:
            con.execute("DELETE FROM sched_receipts_v1 WHERE phase IN ('pruning', 'resolved') AND request_id IN (%s)"
                        % ",".join("?" * len(request_ids)), request_ids)
