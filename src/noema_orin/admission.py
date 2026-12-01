"""Bounded advisory admission on the caller's existing scoped WorldMap connection.

No sockets, database paths, implicit scope, world reservations or authority live here.
Connections must not be concurrently shared between threads. Independent connections
and processes coordinate with BEGIN IMMEDIATE, never a process-local mutex.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
import math
import sqlite3
import time
import uuid
from typing import Callable, Mapping

DEFAULT_CAPACITIES = {"inference": 1, "repair": 1}
MAX_ROWS = 512
MAX_WAIT_SECONDS = 5.0
POLL_SECONDS = 0.05
_COMMIT_RETRY_SECONDS = 0.08
_COMMIT_POLL_SECONDS = 0.001


@dataclass(frozen=True)
class Lease:
    scope: str
    resource: str
    owner: str
    request_id: str
    token: str


@dataclass(frozen=True)
class AdmissionResult:
    granted: bool
    reason: str
    lease: Lease | None = None


class _Busy(Exception):
    pass


class _Stopped(Exception):
    pass


def _is_busy_error(exc: sqlite3.Error) -> bool:
    code = getattr(exc, "sqlite_errorcode", 0) & 255
    # Primary SQLite BUSY=5 / LOCKED=6, including Python 3.10.
    return code in (5, 6) or str(exc) in ("database is locked", "database table is locked")


def _text(value, limit=256):
    return isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value


def _number(value, lower, upper):
    return (type(value) in (int, float) and lower <= value <= upper
            and math.isfinite(value))


class SQLiteAdmission:
    """One unrenewable lease and one queue entry per (scope, resource, owner).

    Resource names are an explicit finite allowlist. To gate a repair target pass
    capacities={"repair:target-id": 1}; unknown names are never auto-created.
    All participants in a scope/resource must use identical policy values.
    Capacity/policy mismatch fails closed while outstanding rows exist.
    """

    def __init__(self, db: sqlite3.Connection, *, scope: str,
                 capacities: Mapping[str, int] | None = None, max_rows: int = 128,
                 lease_seconds: float = 30, queue_seconds: float = 30,
                 aging_seconds: float = 1, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep,
                 boot_domain: str | None = None,
                 boot_domain_provider: Callable[[], str] | None = None,
                 require_boot_domain: bool = False):
        if not _text(scope):
            raise ValueError("explicit verified shared scope is required")
        capacities = dict(DEFAULT_CAPACITIES if capacities is None else capacities)
        if (not capacities or len(capacities) > 16
                or any(not _text(k, 128) or type(v) is not int or not 1 <= v <= 16
                       for k, v in capacities.items())
                or type(max_rows) is not int or not 1 <= max_rows <= MAX_ROWS
                or not _number(lease_seconds, .01, 300)
                or not _number(queue_seconds, .01, 300)
                or not _number(aging_seconds, .01, 30)):
            raise ValueError("invalid bounded admission policy")
        if type(require_boot_domain) is not bool or (boot_domain is not None and boot_domain_provider is not None):
            raise ValueError("invalid boot domain policy")
        self.boot_domain = boot_domain
        self.boot_domain_provider = boot_domain_provider
        self.require_boot_domain = require_boot_domain
        self._strict_epoch = require_boot_domain or boot_domain is not None or boot_domain_provider is not None
        self.db, self.scope, self.capacities = db, scope, capacities
        self.max_rows = max_rows
        self.lease_seconds, self.queue_seconds = float(lease_seconds), float(queue_seconds)
        self.aging_seconds, self.clock, self.sleep = float(aging_seconds), clock, sleep
        self._last_clock = None
        self._counts = Counter()
        self._latency = 0.0
        # A busy/failed initialization is retried by acquire, not an exception
        # that can accidentally send the caller down an ungated network path.
        try:
            with self._transaction():
                self._schema()
        except (sqlite3.Error, _Busy):
            pass

    def _commit(self, stop=None) -> None:
        """Commit an already-acquired RESERVED transaction across brief SHARED lock races.

        In rollback-journal SQLite, a contending BEGIN IMMEDIATE briefly holds SHARED
        before failing RESERVED. With busy_timeout=0, COMMIT upgrading RESERVED->EXCLUSIVE
        raises SQLITE_BUSY and rolls back the winner unless retried briefly while PENDING
        blocks new SHARED locks. Non-busy errors propagate immediately; stop aborts.
        """
        deadline = None
        while True:
            try:
                self.db.commit()
                return
            except sqlite3.Error as exc:
                if not _is_busy_error(exc):
                    raise
                if self._stopped(stop):
                    raise _Stopped() from None
                now = time.monotonic()
                if deadline is None:
                    deadline = now + _COMMIT_RETRY_SECONDS
                remaining = deadline - now
                if remaining <= 0:
                    raise
                time.sleep(min(_COMMIT_POLL_SECONDS, remaining))

    @contextmanager
    def _transaction(self, *, stop=None):
        if self.db.in_transaction:
            raise _Busy()
        timeout = self.db.execute("PRAGMA busy_timeout").fetchone()[0]
        begun = False
        try:
            # Do not let SQLite's application timeout defeat a human stop.
            self.db.execute("PRAGMA busy_timeout=0")
            self.db.execute("BEGIN IMMEDIATE")
            begun = True
            yield
            self._commit(stop=stop)
        except BaseException:
            if begun:
                self.db.rollback()
            raise
        finally:
            self.db.execute(f"PRAGMA busy_timeout={int(timeout)}")

    def _schema(self):
        self.db.execute("""CREATE TABLE IF NOT EXISTS orin_admission_v1 (
            seq INTEGER PRIMARY KEY,
            scope TEXT NOT NULL, resource TEXT NOT NULL, owner TEXT NOT NULL,
            request_id TEXT NOT NULL, token TEXT NOT NULL,
            created REAL NOT NULL, expires REAL NOT NULL,
            priority INTEGER NOT NULL CHECK(priority BETWEEN 0 AND 3),
            active INTEGER NOT NULL CHECK(active IN (0,1)),
            policy TEXT NOT NULL,
            UNIQUE(scope,resource,owner))""")

    def _epoch_error(self):
        """Check before interpreting ANY persisted monotonic timestamp.

        Singleton domain covers the entire admission table, not merely a scope.
        Never adopt legacy outstanding rows or erase rows after a reboot.
        """
        exists = self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                 "AND name='orin_admission_epoch_v1'").fetchone()
        if not self._strict_epoch:
            return "boot_domain_unknown" if exists else None
        try:
            domain = self.boot_domain_provider() if self.boot_domain_provider else self.boot_domain
        except Exception:
            return "boot_domain_unknown"
        if not _text(domain) or any(ord(c) < 33 or ord(c) > 126 for c in domain):
            return "boot_domain_unknown"
        if not exists:
            if self.db.execute("SELECT 1 FROM orin_admission_v1 LIMIT 1").fetchone():
                return "boot_domain_unknown"
            self.db.execute("CREATE TABLE orin_admission_epoch_v1 "
                            "(singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL, domain TEXT NOT NULL)")
            self.db.execute("INSERT INTO orin_admission_epoch_v1 VALUES (1,1,?)", (domain,))
            return None
        rows = self.db.execute("SELECT singleton,version,domain FROM orin_admission_epoch_v1").fetchall()
        if (len(rows) != 1 or tuple(rows[0])[:2] != (1, 1)
                or type(rows[0][1]) is not int or not _text(rows[0][2])):
            return "boot_domain_unknown"
        if rows[0][2] != domain:
            return "boot_domain_mismatch"
        return None

    def _policy(self, resource):
        return repr((self.capacities[resource], self.lease_seconds,
                     self.queue_seconds, self.aging_seconds))

    @staticmethod
    def _stopped(stop):
        if stop is None:
            return False
        try:
            return bool(stop() if callable(stop) else stop.is_set())
        except Exception:
            return True  # Unknown stop state is not permission to start work.

    def _now(self):
        now = self.clock()
        if (not _number(now, 0, 1e15)
                or (self._last_clock is not None and now < self._last_clock)):
            raise ValueError("invalid or regressing monotonic clock")
        self._last_clock = now
        return now

    def _attempt(self, resource, owner, request_id, priority, *, stop=None):
        with self._transaction(stop=stop):
            self._schema()
            epoch_error = self._epoch_error()
            if epoch_error:
                return AdmissionResult(False, epoch_error)
            now = self._now()
            # Global bounded table: scopes cannot grow separate unbounded queues.
            self.db.execute("DELETE FROM orin_admission_v1 WHERE expires<=?", (now,))
            args = (self.scope, resource)
            if self.db.execute("SELECT 1 FROM orin_admission_v1 WHERE scope=? AND resource=? "
                               "AND (policy<>? OR created>?) LIMIT 1",
                               (*args, self._policy(resource), now)).fetchone():
                return AdmissionResult(False, "policy_conflict")
            row = self.db.execute("SELECT request_id,token,active FROM orin_admission_v1 "
                                  "WHERE scope=? AND resource=? AND owner=?",
                                  (*args, owner)).fetchone()
            if row and row[0] != request_id:
                return AdmissionResult(False, "owner_busy")
            if not row:
                count = self.db.execute("SELECT count(*) FROM orin_admission_v1").fetchone()[0]
                if count >= self.max_rows or count >= MAX_ROWS:
                    return AdmissionResult(False, "queue_full")
                token = uuid.uuid4().hex
                self.db.execute("INSERT INTO orin_admission_v1 "
                                "(scope,resource,owner,request_id,token,created,expires,priority,active,policy) "
                                "VALUES (?,?,?,?,?,?,?,?,0,?)",
                                (*args, owner, request_id, token, now,
                                 now + self.queue_seconds, priority, self._policy(resource)))
                row = (request_id, token, 0)
            lease = Lease(self.scope, resource, owner, request_id, row[1])
            if row[2]:
                return AdmissionResult(True, "admitted", lease)
            active = self.db.execute("SELECT count(*) FROM orin_admission_v1 "
                                     "WHERE scope=? AND resource=? AND active=1", args).fetchone()[0]
            available = self.capacities[resource] - active
            # Priority is a bounded head start, not an unbounded privilege.
            # Every new request loses to work older than 3 * aging_seconds.
            winners = self.db.execute("SELECT owner FROM orin_admission_v1 WHERE scope=? AND resource=? "
                                      "AND active=0 ORDER BY created-priority*?,seq LIMIT ?",
                                      (*args, self.aging_seconds, max(0, available))).fetchall()
            if (owner,) not in [tuple(w) for w in winners]:
                return AdmissionResult(False, "queued")
            self.db.execute("UPDATE orin_admission_v1 SET active=1,expires=? "
                            "WHERE scope=? AND resource=? AND owner=? AND token=?",
                            (now + self.lease_seconds, *args, owner, row[1]))
            return AdmissionResult(True, "admitted", lease)

    def _record(self, result, started):
        self._counts[result.reason] += 1
        try:
            if started is not None:
                self._latency += max(0, self._now() - started)
        except (ValueError, TypeError):
            pass
        return result

    def acquire(self, resource: str, owner: str, request_id: str, *, priority: int = 0,
                wait_seconds: float = 0, stop=None, pressure: float | None = None) -> AdmissionResult:
        """Poll at most five seconds. Zero wait preserves queued position for retry.

        Pressure is caller-observed normalized [0,1]; 1 blocks. Missing/unknown/invalid
        observations abstain. Stop and bounded-wait timeout cancel this exact
        request, never another request by that owner. Caller must recheck stop
        before a network request and release an admitted lease in finally.
        """
        if not _text(resource, 128) or resource not in self.capacities:
            return self._record(AdmissionResult(False, "invalid_resource"), None)
        if (not _text(owner) or not _text(request_id) or type(priority) is not int
                or not 0 <= priority <= 3 or not _number(wait_seconds, 0, MAX_WAIT_SECONDS)):
            return self._record(AdmissionResult(False, "invalid_request"), None)
        if not _number(pressure, 0, 1):
            return self._record(AdmissionResult(False, "unknown_pressure"), None)
        if pressure == 1:
            return self._record(AdmissionResult(False, "pressure"), None)
        try:
            started = self._now()
        except (ValueError, TypeError):
            return AdmissionResult(False, "invalid_clock")
        # Iteration budget also bounds waits with a stalled injected clock.
        iterations = math.ceil(wait_seconds / POLL_SECONDS) + 1
        for index in range(iterations):
            if self._stopped(stop):
                self.cancel(resource, owner, request_id)
                return self._record(AdmissionResult(False, "stopped"), started)
            try:
                result = self._attempt(resource, owner, request_id, priority, stop=stop)
            except _Stopped:
                self.cancel(resource, owner, request_id)
                return self._record(AdmissionResult(False, "stopped"), started)
            except _Busy:
                result = AdmissionResult(False, "storage_busy")
            except sqlite3.Error as exc:
                reason = "storage_busy" if _is_busy_error(exc) else "storage_error"
                result = AdmissionResult(False, reason)
            except (ValueError, TypeError):
                result = AdmissionResult(False, "invalid_clock")
            if result.granted:
                if self._stopped(stop):
                    self.release(result.lease)
                    result = AdmissionResult(False, "stopped")
                return self._record(result, started)
            if not wait_seconds or result.reason not in ("queued", "storage_busy"):
                return self._record(result, started)
            try:
                remaining = started + wait_seconds - self._now()
            except (ValueError, TypeError):
                self.cancel(resource, owner, request_id)
                return self._record(AdmissionResult(False, "invalid_clock"), started)
            if remaining <= 0 or index == iterations - 1:
                break
            self.sleep(min(POLL_SECONDS, remaining))
        self.cancel(resource, owner, request_id)
        return self._record(AdmissionResult(False, "timeout"), started)

    def release(self, lease: Lease) -> bool:
        """Fenced exact-owner release. A stale lease cannot release its successor."""
        if not isinstance(lease, Lease) or lease.scope != self.scope:
            return False
        try:
            with self._transaction():
                if self._epoch_error():
                    return False
                return bool(self.db.execute("DELETE FROM orin_admission_v1 WHERE scope=? AND resource=? "
                                            "AND owner=? AND request_id=? AND token=?",
                                            (lease.scope, lease.resource, lease.owner,
                                             lease.request_id, lease.token)).rowcount)
        except (sqlite3.Error, _Busy):
            return False

    def cancel(self, resource: str, owner: str, request_id: str) -> bool:
        """Cancel only a waiting request. Active work requires its lease token."""
        try:
            with self._transaction():
                if self._epoch_error():
                    return False
                return bool(self.db.execute("DELETE FROM orin_admission_v1 WHERE scope=? AND resource=? "
                                            "AND owner=? AND request_id=? AND active=0",
                                            (self.scope, resource, owner, request_id)).rowcount)
        except (sqlite3.Error, _Busy):
            return False

    def telemetry(self) -> dict:
        """Scoped aggregate observations only. Never expose identities or tokens."""
        result = {"active": 0, "queued": 0, "rows": 0, "blocked_reasons": dict(self._counts),
                  "wait_seconds_total": round(self._latency, 6), "status": "OBSERVED"}
        try:
            with self._transaction():
                if self._epoch_error():
                    result.update(active=None, queued=None, rows=None, status="NOT_COMPUTABLE")
                    return result
                now = self._now()
                rows = self.db.execute("SELECT active,count(*) FROM orin_admission_v1 "
                                       "WHERE scope=? AND expires>? GROUP BY active", (self.scope, now)).fetchall()
            for active, count in rows:
                result["active" if active else "queued"] = count
                result["rows"] += count
        except (sqlite3.Error, _Busy, ValueError, TypeError):
            result.update(active=None, queued=None, rows=None, status="NOT_COMPUTABLE")
        return result
