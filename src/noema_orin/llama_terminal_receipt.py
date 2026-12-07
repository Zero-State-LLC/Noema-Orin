"""Isolated, non-resident llama.cpp candidate harness with scheduler-owned terminal receipts (#337).

Design invariants:
- The scheduler/harness owns subprocess lifecycle and terminal-state attribution; child
  self-reports on stdout/stderr are untrusted and never used to classify terminal state.
- Strictly non-resident: refuses resident slots (`m01`–`m06`), `maint`, and live Orin
  systemd unit/service names before spawning any process.
- Fail-closed OOM attribution: `OOM_KILL` requires SIGKILL (`-9` or `137`) corroborated by
  an observed positive delta in cgroup v2 `memory.events` (`oom_kill` or `oom_group_kill`).
  Plain `SIGKILL` without corroborating OOM evidence fails closed to `SIGKILL_UNATTRIBUTED`
  (with `NOT_COMPUTABLE` when cgroup evidence is absent, unreadable, or malformed, or
  `NO_OOM_DELTA_OBSERVED` when cgroup counters were observed with zero delta).
- Symlinked cgroup or receipt output paths are rejected via component-by-component
  `O_NOFOLLOW` traversal.
- Bounded output capture (drains pipes without unbounded RAM) and secret-redacted receipts;
  no live tokens or credentials are passed to the candidate subprocess or emitted in receipts.
- Optional `#333` `TerminalReservationStore` integration follows `D-124`: never records
  `COMPLETED` on any non-clean exit; retains the hold fail-closed on timeout/crash/signal.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import errno
import hashlib
import json
import math
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import sys
import threading
import time
from typing import Any, Mapping, Sequence

from .receipts import SOURCE_SHA
from .terminal_reservation import TerminalReservationStore, WorkKey

SCHEMA_VERSION = "noema.llama_terminal_receipt.v1"
ISSUE_REF = "Noema-Orin#337"

DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_GRACE_SECONDS = 2.0
DEFAULT_MAX_OUTPUT_BYTES = 4096
HARD_MAX_OUTPUT_BYTES = 65536
_CGROUP_MAX_BYTES = 65536
_POLL_SECONDS = 0.02

TERMINAL_STATES = frozenset({
    "CLEAN_EXIT",
    "NONZERO_EXIT",
    "TIMEOUT",
    "SIGTERM",
    "OOM_KILL",
    "SIGKILL_UNATTRIBUTED",
    "SIGNAL_EXIT",
})

_SLOT_RE = re.compile(r"^[A-Za-z0-9._:@-]{1,128}$")
_RESIDENT_SLOTS = frozenset({"m01", "m02", "m03", "m04", "m05", "m06", "maint"})
_RESIDENT_SLOT_TOKEN_RE = re.compile(
    r"(?:^|[@:._/-])(?:m0[1-6]|maint)(?:$|[@:._/-])", re.IGNORECASE
)
_UNIT_SUFFIXES = (".service", ".timer", ".target", ".socket")
_RESIDENT_SERVICE_PREFIXES = (
    "noema-player@",
    "noema-players",
    "noema-maint-patrol",
    "noema-llama-server",
    "noema-memory-sync",
    "noema-dashboard",
    "noema-embed",
)
_FORBIDDEN_ARGV_TOKENS = frozenset({
    "systemctl",
    "noema-players.target",
    "noema-maint-patrol",
    "noema-llama-server",
    "noema-memory-sync",
})
_SYSTEMCTL_TOKEN_RE = re.compile(r"\bsystemctl\b", re.IGNORECASE)
_MAX_FINAL_DRAIN_BYTES = 262_144
_MAX_FINAL_DRAIN_SECONDS = 0.05

_SAFE_ENV_KEYS = frozenset({
    "PATH",
    "PYTHONPATH",
    "PYTHONHOME",
    "VIRTUAL_ENV",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "HOME",
    "USER",
    "CUDA_VISIBLE_DEVICES",
    "GGML_CUDA_ENABLE_UNIFIED_MEMORY",
})
_SECRET_ENV_KEY_RE = re.compile(
    r"(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|AUTH|COOKIE|CREDENTIAL|PRIVATE_KEY)",
    re.IGNORECASE,
)

_SECRET_TEXT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._~+/=-]{4,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\b(Authorization\s*:\s*)(?:Bearer\s+|Basic\s+)?\S+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\b(Cookie\s*:\s*)[^\r\n]+"), r"\1[REDACTED]"),
    (
        re.compile(
            r"""(?i)(["']?[A-Z0-9_-]*(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|AUTH_KEY|COOKIE|CREDENTIAL|PRIVATE_KEY|AUTHORIZATION)["']?\s*[=:]\s*)(["'])(?:\\.|(?!\2).)*\2"""
        ),
        r"\1\2[REDACTED]\2",
    ),
    (
        re.compile(
            r"""(?i)(["']?[A-Z0-9_-]*(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|AUTH_KEY|COOKIE|CREDENTIAL|PRIVATE_KEY)["']?\s*[=:]\s*)[^\s"',}]+"""
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{12,}\b"), "[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"), "[REDACTED]"),
)


class IsolationViolationError(ValueError):
    """Raised fail-closed when a candidate invocation violates non-resident or path isolation."""


@dataclass(frozen=True)
class CgroupMemoryEventsSnapshot:
    oom_kill: int
    oom_group_kill: int
    oom: int
    keys: tuple[str, ...]


@dataclass(frozen=True)
class OomEvidence:
    attribution: str
    evidence_grade: str
    cgroup_events_probed: bool
    oom_kill_before: int | None
    oom_kill_after: int | None
    oom_kill_delta: int | None
    oom_group_kill_before: int | None
    oom_group_kill_after: int | None
    oom_group_kill_delta: int | None
    probe_error: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "attribution": self.attribution,
            "evidence_grade": self.evidence_grade,
            "cgroup_events_probed": self.cgroup_events_probed,
            "oom_kill_before": self.oom_kill_before,
            "oom_kill_after": self.oom_kill_after,
            "oom_kill_delta": self.oom_kill_delta,
            "oom_group_kill_before": self.oom_group_kill_before,
            "oom_group_kill_after": self.oom_group_kill_after,
            "oom_group_kill_delta": self.oom_group_kill_delta,
            "probe_error": self.probe_error,
        }


@dataclass(frozen=True)
class BoundedStreamSummary:
    bytes_total: int
    bytes_captured: int
    truncated: bool
    sha256: str
    preview: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "bytes_total": self.bytes_total,
            "bytes_captured": self.bytes_captured,
            "truncated": self.truncated,
            "sha256": self.sha256,
            "preview": self.preview,
        }


@dataclass(frozen=True)
class LlamaTerminalReceipt:
    schema_version: str
    issue_ref: str
    source_sha: str
    candidate_slot: str
    terminal_state: str
    evidence_grade: str
    scheduler_owned: bool
    non_resident: bool
    command_basename: str
    argc: int
    pid: int
    returncode: int
    signal_num: int | None
    signal_name: str | None
    wall_time_ms: float
    timeout_seconds: float
    grace_seconds: float
    timed_out: bool
    stop_requested: bool
    escalation_sent_sigterm: bool
    escalation_sent_sigkill: bool
    termination_cause: str
    oom_evidence: OomEvidence
    stdout: BoundedStreamSummary
    stderr: BoundedStreamSummary
    reservation_state: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "issue_ref": self.issue_ref,
            "source_sha": self.source_sha,
            "candidate_slot": self.candidate_slot,
            "terminal_state": self.terminal_state,
            "evidence_grade": self.evidence_grade,
            "scheduler_owned": self.scheduler_owned,
            "non_resident": self.non_resident,
            "command_basename": self.command_basename,
            "argc": self.argc,
            "pid": self.pid,
            "returncode": self.returncode,
            "signal_num": self.signal_num,
            "signal_name": self.signal_name,
            "wall_time_ms": self.wall_time_ms,
            "timeout_seconds": self.timeout_seconds,
            "grace_seconds": self.grace_seconds,
            "timed_out": self.timed_out,
            "stop_requested": self.stop_requested,
            "escalation_sent_sigterm": self.escalation_sent_sigterm,
            "escalation_sent_sigkill": self.escalation_sent_sigkill,
            "termination_cause": self.termination_cause,
            "oom_evidence": self.oom_evidence.to_dict(),
            "stdout": self.stdout.to_dict(),
            "stderr": self.stderr.to_dict(),
            "reservation_state": self.reservation_state,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, allow_nan=False)


def redact_secrets(text: str) -> str:
    """Scrub credential/token patterns from bounded receipt text previews."""
    redacted = text
    for pattern, repl in _SECRET_TEXT_PATTERNS:
        redacted = pattern.sub(repl, redacted)
    return redacted


def _is_resident_identifier(value: str) -> bool:
    normalized = value.strip().lower()
    for suffix in _UNIT_SUFFIXES:
        if normalized.endswith(suffix):
            normalized = normalized[: -len(suffix)]
            break
    if normalized in _RESIDENT_SLOTS:
        return True
    if any(prefix in normalized for prefix in _RESIDENT_SERVICE_PREFIXES):
        return True
    if _RESIDENT_SLOT_TOKEN_RE.search(normalized):
        return True
    return False


def validate_candidate_slot(candidate_slot: str) -> str:
    """Validate that candidate_slot is a legal, strictly non-resident identifier."""
    if type(candidate_slot) is not str or not _SLOT_RE.fullmatch(candidate_slot):
        raise IsolationViolationError("invalid_candidate_slot")
    if _is_resident_identifier(candidate_slot):
        raise IsolationViolationError(f"resident_slot_forbidden:{candidate_slot}")
    return candidate_slot


def _validate_argv(argv: Sequence[str]) -> tuple[str, ...]:
    if isinstance(argv, (str, bytes)) or not argv:
        raise ValueError("argv must be a non-empty sequence of strings")
    items: list[str] = []
    for arg in argv:
        if type(arg) is not str or not arg:
            raise ValueError("argv entries must be non-empty strings")
        lowered = arg.strip().lower()
        base = os.path.basename(lowered)
        if (
            base in _FORBIDDEN_ARGV_TOKENS
            or _SYSTEMCTL_TOKEN_RE.search(lowered)
            or any(prefix in lowered for prefix in _RESIDENT_SERVICE_PREFIXES)
        ):
            raise IsolationViolationError(f"resident_service_reference_forbidden:{base}")
        items.append(arg)
    return tuple(items)


def _validate_positive_finite(value: float, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if allow_zero:
        if value < 0:
            raise ValueError(f"{name} must be >= 0")
    else:
        if value <= 0:
            raise ValueError(f"{name} must be > 0")
    return float(value)


def _build_isolated_env(extra_env: Mapping[str, str] | None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k in _SAFE_ENV_KEYS}
    if extra_env is not None:
        for k, v in extra_env.items():
            if type(k) is not str or type(v) is not str or not k:
                raise ValueError("extra_env keys and values must be strings")
            if _SECRET_ENV_KEY_RE.search(k):
                raise IsolationViolationError(f"secret_env_key_forbidden:{k}")
            env[k] = v
    return env


def _is_symlink_at(name: str, dir_fd: int) -> bool:
    try:
        st = os.lstat(name, dir_fd=dir_fd)
        return stat.S_ISLNK(st.st_mode)
    except OSError:
        return False


def _open_parent_dir_nofollow(path: Path) -> tuple[int, str]:
    """Traverse every directory component from `/` using `O_NOFOLLOW`, returning `(dir_fd, leaf)`."""
    if not path.is_absolute() or ".." in path.parts or len(path.parts) < 2:
        raise IsolationViolationError("explicit_absolute_path_required")
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open("/", dir_flags)
    try:
        for part in path.parts[1:-1]:
            try:
                child = os.open(part, dir_flags, dir_fd=fd)
            except OSError as exc:
                if exc.errno in (errno.ELOOP, errno.EMLINK) or _is_symlink_at(part, fd):
                    raise IsolationViolationError("path_symlink_rejected") from None
                raise
            os.close(fd)
            fd = child
        parent_fd, fd = fd, None
        return parent_fd, path.parts[-1]
    finally:
        if fd is not None:
            os.close(fd)


def _open_regular_file_nofollow(path: Path) -> int:
    """Open an existing regular file with strict `O_NOFOLLOW | O_NONBLOCK` on every component."""
    parent_fd, leaf = _open_parent_dir_nofollow(path)
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
        try:
            file_fd = os.open(leaf, flags, dir_fd=parent_fd)
        except OSError as exc:
            if exc.errno in (errno.ELOOP, errno.EMLINK) or _is_symlink_at(leaf, parent_fd):
                raise IsolationViolationError("path_symlink_rejected") from None
            if exc.errno == errno.ENXIO:
                raise IsolationViolationError("non_regular_file_rejected") from None
            raise
        try:
            st = os.fstat(file_fd)
            if not stat.S_ISREG(st.st_mode):
                raise IsolationViolationError("non_regular_file_rejected")
            return file_fd
        except Exception:
            os.close(file_fd)
            raise
    finally:
        os.close(parent_fd)


def parse_cgroup_memory_events(raw_text: str) -> CgroupMemoryEventsSnapshot:
    """Parse cgroup v2 `memory.events` text strictly; raise ValueError on malformed content."""
    if not raw_text or not raw_text.isascii():
        raise ValueError("cgroup_parse_error")
    parsed: dict[str, int] = {}
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split()
        if len(parts) != 2:
            raise ValueError("cgroup_parse_error")
        key, raw_val = parts
        if not re.fullmatch(r"[a-z0-9_]{1,64}", key):
            raise ValueError("cgroup_parse_error")
        if not raw_val.isdigit():
            raise ValueError("cgroup_parse_error")
        val = int(raw_val)
        if key in parsed:
            raise ValueError("cgroup_parse_error")
        parsed[key] = val
    if "oom_kill" not in parsed:
        raise ValueError("cgroup_oom_kill_key_missing")
    return CgroupMemoryEventsSnapshot(
        oom_kill=parsed["oom_kill"],
        oom_group_kill=parsed.get("oom_group_kill", 0),
        oom=parsed.get("oom", 0),
        keys=tuple(sorted(parsed)),
    )


def read_cgroup_memory_events(
    path: Path,
) -> tuple[CgroupMemoryEventsSnapshot | None, str | None]:
    """Read and parse cgroup v2 `memory.events` without following symlinks.

    Returns `(snapshot, None)` on success, or `(None, safe_error_code)` fail-closed.
    """
    fd: int | None = None
    try:
        fd = _open_regular_file_nofollow(Path(path))
        chunks = bytearray()
        while len(chunks) <= _CGROUP_MAX_BYTES:
            chunk = os.read(fd, 4096)
            if not chunk:
                break
            chunks.extend(chunk)
        if len(chunks) > _CGROUP_MAX_BYTES:
            return None, "cgroup_file_too_large"
        text = chunks.decode("ascii")
        return parse_cgroup_memory_events(text), None
    except IsolationViolationError as exc:
        msg = str(exc)
        if "symlink" in msg:
            return None, "cgroup_path_symlink_rejected"
        if "non_regular" in msg:
            return None, "cgroup_non_regular_file"
        return None, "cgroup_path_invalid"
    except FileNotFoundError:
        return None, "cgroup_file_missing"
    except PermissionError:
        return None, "cgroup_file_unreadable"
    except OSError:
        return None, "cgroup_file_unreadable"
    except (UnicodeDecodeError, ValueError) as exc:
        code = str(exc) if str(exc).startswith("cgroup_") else "cgroup_parse_error"
        return None, code
    finally:
        if fd is not None:
            os.close(fd)


def write_receipt_file(path: Path, receipt: LlamaTerminalReceipt) -> Path:
    """Write a receipt JSON file with strict `O_NOFOLLOW | O_NONBLOCK` and enforced mode 0600."""
    target = Path(path)
    parent_fd, leaf = _open_parent_dir_nofollow(target)
    try:
        if _is_symlink_at(leaf, parent_fd):
            raise IsolationViolationError("receipt_path_symlink_rejected")
        flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
        try:
            fd = os.open(leaf, flags, 0o600, dir_fd=parent_fd)
        except OSError as exc:
            if exc.errno in (errno.ELOOP, errno.EMLINK) or _is_symlink_at(leaf, parent_fd):
                raise IsolationViolationError("receipt_path_symlink_rejected") from None
            if exc.errno == errno.ENXIO:
                raise IsolationViolationError("receipt_non_regular_file_rejected") from None
            raise
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise IsolationViolationError("receipt_non_regular_file_rejected")
            os.fchmod(fd, 0o600)
            os.ftruncate(fd, 0)
            data = (receipt.to_json() + "\n").encode("utf-8")
            view = memoryview(data)
            while view:
                written = os.write(fd, view)
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        os.close(parent_fd)
    return target


class _BoundedStreamCollector:
    def __init__(self, max_bytes: int) -> None:
        self._max_bytes = max_bytes
        self._captured = bytearray()
        self._bytes_total = 0
        self._hasher = hashlib.sha256()

    def feed(self, chunk: bytes) -> None:
        if not chunk:
            return
        self._bytes_total += len(chunk)
        self._hasher.update(chunk)
        remaining = self._max_bytes - len(self._captured)
        if remaining > 0:
            self._captured.extend(chunk[:remaining])

    def summary(self) -> BoundedStreamSummary:
        raw_preview = self._captured.decode("utf-8", errors="replace")
        return BoundedStreamSummary(
            bytes_total=self._bytes_total,
            bytes_captured=len(self._captured),
            truncated=self._bytes_total > len(self._captured),
            sha256=self._hasher.hexdigest(),
            preview=redact_secrets(raw_preview),
        )


def _signal_process_group(proc: subprocess.Popen[bytes], sig: int) -> bool:
    """Deliver signal to the isolated process group, falling back to direct PID."""
    try:
        os.killpg(proc.pid, sig)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        try:
            proc.send_signal(sig)
            return True
        except ProcessLookupError:
            return False


def _signal_name_for(signum: int) -> str:
    try:
        return signal.Signals(signum).name
    except ValueError:
        return f"SIG{signum}"


def _leader_has_exited(proc: subprocess.Popen[bytes]) -> bool:
    """Check whether the leader exited without reaping it (prevents PID reuse before pgid kill)."""
    if proc.returncode is not None:
        return True
    if hasattr(os, "waitid") and hasattr(os, "WNOWAIT"):
        try:
            info = os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            return info is not None
        except ChildProcessError:
            return True
    return proc.poll() is not None


def _drain_pipes_until(
    proc: subprocess.Popen[bytes],
    stdout_collector: _BoundedStreamCollector,
    stderr_collector: _BoundedStreamCollector,
    *,
    deadline: float,
    stop_event: threading.Event | None = None,
) -> tuple[bool, bool]:
    """Drain stdout/stderr non-blockingly until leader exit, deadline, or stop_event.

    Returns `(timed_out, stop_requested)`. Uses `selectors.DefaultSelector` to avoid
    the 1024-FD `select.select` ceiling and checks `_leader_has_exited(proc)` so an
    inherited grandchild pipe cannot deadlock or misclassify leader exit as TIMEOUT.
    """
    assert proc.stdout is not None and proc.stderr is not None
    out_fd = proc.stdout.fileno()
    err_fd = proc.stderr.fileno()
    os.set_blocking(out_fd, False)
    os.set_blocking(err_fd, False)

    with selectors.DefaultSelector() as sel:
        sel.register(out_fd, selectors.EVENT_READ, stdout_collector)
        sel.register(err_fd, selectors.EVENT_READ, stderr_collector)
        while True:
            if stop_event is not None and stop_event.is_set():
                return False, True
            if _leader_has_exited(proc):
                return False, False
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return True, False
            if not sel.get_map():
                time.sleep(min(_POLL_SECONDS, remaining))
                continue

            events = sel.select(timeout=min(_POLL_SECONDS, remaining))
            for key, _ in events:
                fd = key.fd
                collector = key.data
                try:
                    chunk = os.read(fd, 4096)
                except BlockingIOError:
                    continue
                except OSError:
                    chunk = b""
                if not chunk:
                    sel.unregister(fd)
                else:
                    collector.feed(chunk)


def _drain_remaining_nonblocking(
    proc: subprocess.Popen[bytes],
    stdout_collector: _BoundedStreamCollector,
    stderr_collector: _BoundedStreamCollector,
    *,
    max_bytes: int = _MAX_FINAL_DRAIN_BYTES,
    max_seconds: float = _MAX_FINAL_DRAIN_SECONDS,
) -> None:
    """Bounded non-blocking drain of buffered pipe bytes after child exit."""
    deadline = time.monotonic() + max_seconds
    for stream, collector in ((proc.stdout, stdout_collector), (proc.stderr, stderr_collector)):
        if stream is None or stream.closed:
            continue
        fd = stream.fileno()
        drained = 0
        while drained < max_bytes and time.monotonic() < deadline:
            try:
                chunk = os.read(fd, min(4096, max_bytes - drained))
            except (BlockingIOError, OSError):
                break
            if not chunk:
                break
            drained += len(chunk)
            collector.feed(chunk)


def _evaluate_oom_evidence(
    *,
    cgroup_configured: bool,
    before: CgroupMemoryEventsSnapshot | None,
    before_error: str | None,
    after: CgroupMemoryEventsSnapshot | None,
    after_error: str | None,
    is_sigkill: bool,
) -> OomEvidence:
    if not cgroup_configured:
        if is_sigkill:
            return OomEvidence(
                attribution="NOT_COMPUTABLE",
                evidence_grade="NOT_COMPUTABLE",
                cgroup_events_probed=False,
                oom_kill_before=None,
                oom_kill_after=None,
                oom_kill_delta=None,
                oom_group_kill_before=None,
                oom_group_kill_after=None,
                oom_group_kill_delta=None,
                probe_error="cgroup_path_unconfigured",
            )
        return OomEvidence(
            attribution="NOT_APPLICABLE",
            evidence_grade="NOT_COMPUTABLE",
            cgroup_events_probed=False,
            oom_kill_before=None,
            oom_kill_after=None,
            oom_kill_delta=None,
            oom_group_kill_before=None,
            oom_group_kill_after=None,
            oom_group_kill_delta=None,
            probe_error=None,
        )

    probe_error = before_error or after_error
    if before is None or after is None:
        return OomEvidence(
            attribution="NOT_COMPUTABLE",
            evidence_grade="NOT_COMPUTABLE",
            cgroup_events_probed=True,
            oom_kill_before=before.oom_kill if before else None,
            oom_kill_after=after.oom_kill if after else None,
            oom_kill_delta=None,
            oom_group_kill_before=before.oom_group_kill if before else None,
            oom_group_kill_after=after.oom_group_kill if after else None,
            oom_group_kill_delta=None,
            probe_error=probe_error or "cgroup_probe_failed",
        )

    oom_delta = after.oom_kill - before.oom_kill
    group_delta = after.oom_group_kill - before.oom_group_kill
    if oom_delta < 0 or group_delta < 0:
        return OomEvidence(
            attribution="NOT_COMPUTABLE",
            evidence_grade="NOT_COMPUTABLE",
            cgroup_events_probed=True,
            oom_kill_before=before.oom_kill,
            oom_kill_after=after.oom_kill,
            oom_kill_delta=None,
            oom_group_kill_before=before.oom_group_kill,
            oom_group_kill_after=after.oom_group_kill,
            oom_group_kill_delta=None,
            probe_error="cgroup_counter_regressed",
        )

    if is_sigkill:
        if oom_delta > 0 or group_delta > 0:
            return OomEvidence(
                attribution="OOM_KILL_CORROBORATED",
                evidence_grade="OBSERVED",
                cgroup_events_probed=True,
                oom_kill_before=before.oom_kill,
                oom_kill_after=after.oom_kill,
                oom_kill_delta=oom_delta,
                oom_group_kill_before=before.oom_group_kill,
                oom_group_kill_after=after.oom_group_kill,
                oom_group_kill_delta=group_delta,
                probe_error=None,
            )
        return OomEvidence(
            attribution="NO_OOM_DELTA_OBSERVED",
            evidence_grade="OBSERVED",
            cgroup_events_probed=True,
            oom_kill_before=before.oom_kill,
            oom_kill_after=after.oom_kill,
            oom_kill_delta=oom_delta,
            oom_group_kill_before=before.oom_group_kill,
            oom_group_kill_after=after.oom_group_kill,
            oom_group_kill_delta=group_delta,
            probe_error=None,
        )

    return OomEvidence(
        attribution="NOT_APPLICABLE",
        evidence_grade="OBSERVED",
        cgroup_events_probed=True,
        oom_kill_before=before.oom_kill,
        oom_kill_after=after.oom_kill,
        oom_kill_delta=oom_delta,
        oom_group_kill_before=before.oom_group_kill,
        oom_group_kill_after=after.oom_group_kill,
        oom_group_kill_delta=group_delta,
        probe_error=None,
    )


def _classify_terminal_state(
    *,
    returncode: int,
    timed_out: bool,
    stop_requested: bool,
    sent_sigterm: bool,
    sent_sigkill: bool,
    oom_evidence: OomEvidence,
) -> tuple[str, str, str, int | None, str | None]:
    """Derive `(terminal_state, evidence_grade, termination_cause, signal_num, signal_name)`."""
    sig_num: int | None = None
    sig_name: str | None = None
    if returncode < 0:
        sig_num = -returncode
        sig_name = _signal_name_for(sig_num)
    elif returncode == 128 + int(signal.SIGTERM):
        sig_num = int(signal.SIGTERM)
        sig_name = "SIGTERM"
    elif returncode == 128 + int(signal.SIGKILL):
        sig_num = int(signal.SIGKILL)
        sig_name = "SIGKILL"

    if timed_out:
        if sent_sigkill:
            cause = "scheduler_timeout_sigkill_escalation"
        elif sent_sigterm:
            cause = "scheduler_timeout_sigterm"
        else:
            cause = "scheduler_timeout_already_exited"
        return "TIMEOUT", "OBSERVED", cause, sig_num, sig_name

    if stop_requested:
        if sent_sigkill:
            return (
                "SIGKILL_UNATTRIBUTED",
                "OBSERVED",
                "scheduler_stop_sigkill_escalation",
                sig_num,
                sig_name,
            )
        if sent_sigterm:
            if returncode == 0:
                # Candidate caught SIGTERM and exited 0: attribute SIGTERM, never CLEAN_EXIT/COMPLETED (D-124).
                return (
                    "SIGTERM",
                    "OBSERVED",
                    "scheduler_stop_sigterm_graceful_exit",
                    int(signal.SIGTERM),
                    "SIGTERM",
                )
            if returncode in (-int(signal.SIGTERM), 128 + int(signal.SIGTERM)):
                return (
                    "SIGTERM",
                    "OBSERVED",
                    "scheduler_stop_sigterm",
                    int(signal.SIGTERM),
                    "SIGTERM",
                )
        # If stop was requested after the child already exited (not sent_sigterm) or the
        # child exited with an unrelated status/signal, classify honestly from returncode.

    if returncode == 0:
        return "CLEAN_EXIT", "OBSERVED", "clean_exit", None, None

    if returncode == -int(signal.SIGKILL) or returncode == 128 + int(signal.SIGKILL):
        direct_signal = returncode == -int(signal.SIGKILL)
        if oom_evidence.attribution == "OOM_KILL_CORROBORATED":
            grade = "OBSERVED" if direct_signal else "INFERRED"
            return "OOM_KILL", grade, "cgroup_oom_kill", int(signal.SIGKILL), "SIGKILL"
        if oom_evidence.attribution == "NO_OOM_DELTA_OBSERVED":
            grade = "OBSERVED" if direct_signal else "INFERRED"
            return "SIGKILL_UNATTRIBUTED", grade, "sigkill_no_oom_delta", int(signal.SIGKILL), "SIGKILL"
        return (
            "SIGKILL_UNATTRIBUTED",
            "NOT_COMPUTABLE",
            "sigkill_oom_not_computable",
            int(signal.SIGKILL),
            "SIGKILL",
        )

    if returncode == -int(signal.SIGTERM):
        return "SIGTERM", "OBSERVED", "external_sigterm", int(signal.SIGTERM), "SIGTERM"

    if returncode == 128 + int(signal.SIGTERM):
        return "SIGTERM", "INFERRED", "external_sigterm_exit_code", int(signal.SIGTERM), "SIGTERM"

    if returncode < 0:
        assert sig_num is not None
        return "SIGNAL_EXIT", "OBSERVED", f"signal_{sig_name or sig_num}", sig_num, sig_name

    return "NONZERO_EXIT", "OBSERVED", "nonzero_exit", None, None


def run_candidate_command(
    argv: Sequence[str],
    *,
    candidate_slot: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    grace_seconds: float = DEFAULT_GRACE_SECONDS,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    cgroup_memory_events_path: Path | str | None = None,
    receipt_output_path: Path | str | None = None,
    stop_event: threading.Event | None = None,
    cwd: Path | str | None = None,
    extra_env: Mapping[str, str] | None = None,
    reservation_store: TerminalReservationStore | None = None,
    work_key: WorkKey | None = None,
) -> LlamaTerminalReceipt:
    """Execute one non-resident candidate command and return a scheduler-owned terminal receipt."""
    slot = validate_candidate_slot(candidate_slot)
    cmd = _validate_argv(argv)
    timeout = _validate_positive_finite(timeout_seconds, "timeout_seconds")
    grace = _validate_positive_finite(grace_seconds, "grace_seconds", allow_zero=True)
    if (
        isinstance(max_output_bytes, bool)
        or not isinstance(max_output_bytes, int)
        or not 1 <= max_output_bytes <= HARD_MAX_OUTPUT_BYTES
    ):
        raise ValueError(f"max_output_bytes must be an int in [1, {HARD_MAX_OUTPUT_BYTES}]")
    env = _build_isolated_env(extra_env)

    if (reservation_store is None) != (work_key is None):
        raise ValueError("reservation_store and work_key must both be provided or both omitted")

    cgroup_path = Path(cgroup_memory_events_path) if cgroup_memory_events_path is not None else None
    before_snap: CgroupMemoryEventsSnapshot | None = None
    before_err: str | None = None
    if cgroup_path is not None:
        before_snap, before_err = read_cgroup_memory_events(cgroup_path)
        if before_err == "cgroup_path_symlink_rejected":
            raise IsolationViolationError("cgroup_path_symlink_rejected")

    receipt_path = Path(receipt_output_path) if receipt_output_path is not None else None
    if receipt_path is not None:
        parent_fd, leaf = _open_parent_dir_nofollow(receipt_path)
        try:
            try:
                st = os.lstat(leaf, dir_fd=parent_fd)
            except FileNotFoundError:
                st = None
            if st is not None:
                if stat.S_ISLNK(st.st_mode):
                    raise IsolationViolationError("receipt_path_symlink_rejected")
                if not stat.S_ISREG(st.st_mode):
                    raise IsolationViolationError("receipt_non_regular_file_rejected")
        finally:
            os.close(parent_fd)

    if reservation_store is not None and work_key is not None:
        if not reservation_store.reserve(work_key):
            raise RuntimeError("terminal_reservation_denied")
        if not reservation_store.claim(work_key):
            raise RuntimeError("terminal_reservation_claim_failed")

    stdout_collector = _BoundedStreamCollector(max_output_bytes)
    stderr_collector = _BoundedStreamCollector(max_output_bytes)

    started = time.monotonic()
    deadline = started + timeout
    timed_out = False
    stop_requested = False
    sent_sigterm = False
    sent_sigkill = False
    proc: subprocess.Popen[bytes] | None = None

    try:
        proc = subprocess.Popen(
            list(cmd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            close_fds=True,
            start_new_session=True,
            cwd=str(cwd) if cwd is not None else None,
            env=env,
        )
        timed_out, stop_requested = _drain_pipes_until(
            proc,
            stdout_collector,
            stderr_collector,
            deadline=deadline,
            stop_event=stop_event,
        )

        if timed_out or stop_requested:
            if not _leader_has_exited(proc):
                sent_sigterm = _signal_process_group(proc, signal.SIGTERM)
                if grace > 0 and not _leader_has_exited(proc):
                    _drain_pipes_until(
                        proc,
                        stdout_collector,
                        stderr_collector,
                        deadline=time.monotonic() + grace,
                        stop_event=None,
                    )
                if not _leader_has_exited(proc):
                    sent_sigkill = _signal_process_group(proc, signal.SIGKILL)
        # Unconditionally terminate any surviving grandchildren in the isolated process
        # group BEFORE reaping the leader (prevents PID-reuse races and orphan leaks).
        _signal_process_group(proc, signal.SIGKILL)
        if proc.returncode is None:
            proc.wait()
        _drain_remaining_nonblocking(proc, stdout_collector, stderr_collector)
    finally:
        if proc is not None:
            _signal_process_group(proc, signal.SIGKILL)
            if proc.returncode is None:
                proc.wait()
            if proc.stdout is not None:
                proc.stdout.close()
            if proc.stderr is not None:
                proc.stderr.close()

    wall_time_ms = round(max(0.0, (time.monotonic() - started) * 1000.0), 2)
    assert proc is not None and proc.returncode is not None
    returncode = int(proc.returncode)

    after_snap: CgroupMemoryEventsSnapshot | None = None
    after_err: str | None = None
    if cgroup_path is not None:
        after_snap, after_err = read_cgroup_memory_events(cgroup_path)

    is_sigkill = (
        not timed_out
        and not sent_sigkill
        and returncode in (-int(signal.SIGKILL), 128 + int(signal.SIGKILL))
    )
    oom_evidence = _evaluate_oom_evidence(
        cgroup_configured=cgroup_path is not None,
        before=before_snap,
        before_error=before_err,
        after=after_snap,
        after_error=after_err,
        is_sigkill=is_sigkill,
    )
    terminal_state, evidence_grade, termination_cause, sig_num, sig_name = _classify_terminal_state(
        returncode=returncode,
        timed_out=timed_out,
        stop_requested=stop_requested,
        sent_sigterm=sent_sigterm,
        sent_sigkill=sent_sigkill,
        oom_evidence=oom_evidence,
    )

    reservation_state: str | None = None
    if reservation_store is not None and work_key is not None:
        if terminal_state == "CLEAN_EXIT":
            committed = reservation_store.record_terminal(work_key, "COMPLETED")
            reservation_state = "COMPLETED" if committed else reservation_store.status(work_key)
        else:
            # D-124: never publish COMPLETED on non-clean exit; retain hold fail-closed.
            reservation_state = reservation_store.status(work_key)

    receipt = LlamaTerminalReceipt(
        schema_version=SCHEMA_VERSION,
        issue_ref=ISSUE_REF,
        source_sha=SOURCE_SHA,
        candidate_slot=slot,
        terminal_state=terminal_state,
        evidence_grade=evidence_grade,
        scheduler_owned=True,
        non_resident=True,
        command_basename=os.path.basename(cmd[0]),
        argc=len(cmd),
        pid=proc.pid,
        returncode=returncode,
        signal_num=sig_num,
        signal_name=sig_name,
        wall_time_ms=wall_time_ms,
        timeout_seconds=timeout,
        grace_seconds=grace,
        timed_out=timed_out,
        stop_requested=stop_requested,
        escalation_sent_sigterm=sent_sigterm,
        escalation_sent_sigkill=sent_sigkill,
        termination_cause=termination_cause,
        oom_evidence=oom_evidence,
        stdout=stdout_collector.summary(),
        stderr=stderr_collector.summary(),
        reservation_state=reservation_state,
    )

    if receipt_path is not None:
        write_receipt_file(receipt_path, receipt)

    return receipt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Non-resident llama.cpp candidate harness emitting one scheduler-owned terminal receipt JSON (#337)."
    )
    parser.add_argument("--candidate-slot", required=True, help="Non-resident candidate slot ID (e.g. candidate-llama-01)")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS, help="Wall-clock timeout in seconds")
    parser.add_argument("--grace", type=float, default=DEFAULT_GRACE_SECONDS, help="SIGTERM-to-SIGKILL grace window in seconds")
    parser.add_argument("--max-output-bytes", type=int, default=DEFAULT_MAX_OUTPUT_BYTES, help="Max captured bytes per stream")
    parser.add_argument("--cgroup-memory-events", type=Path, default=None, help="Optional cgroup v2 memory.events path")
    parser.add_argument("--receipt-out", type=Path, default=None, help="Optional receipt JSON output path (no symlinks)")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Candidate command after `--`")
    args = parser.parse_args(argv)

    cmd = list(args.command)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        parser.error("candidate command is required after `--`")

    stop_event = threading.Event()
    prev_sigterm = None
    prev_sigint = None
    is_main_thread = threading.current_thread() is threading.main_thread()

    def _handle_stop(signum: int, frame: Any) -> None:
        stop_event.set()

    if is_main_thread:
        prev_sigterm = signal.getsignal(signal.SIGTERM)
        prev_sigint = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGTERM, _handle_stop)
        signal.signal(signal.SIGINT, _handle_stop)

    try:
        receipt = run_candidate_command(
            cmd,
            candidate_slot=args.candidate_slot,
            timeout_seconds=args.timeout,
            grace_seconds=args.grace,
            max_output_bytes=args.max_output_bytes,
            cgroup_memory_events_path=args.cgroup_memory_events,
            receipt_output_path=args.receipt_out,
            stop_event=stop_event,
        )
    finally:
        if is_main_thread:
            if prev_sigterm is not None:
                signal.signal(signal.SIGTERM, prev_sigterm)
            if prev_sigint is not None:
                signal.signal(signal.SIGINT, prev_sigint)
    sys.stdout.write(receipt.to_json() + "\n")
    return 0 if receipt.terminal_state == "CLEAN_EXIT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
