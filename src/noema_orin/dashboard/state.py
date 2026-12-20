"""Read-only fleet state aggregator and incremental JSONL log tailer (D1/#181).

Opens every SQLite database strictly read-only (`?mode=ro`) so the dashboard can never
block an active Orin agent turn. Never reads or returns raw token or credential strings.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import threading
import time
from pathlib import Path
from datetime import datetime
from typing import Any

from ..jetson_telemetry import collect_jetson_telemetry, qualify_psi_kernel
from ..llm_client import fetch_llama_metrics
from ..metrics import digest as metrics_digest
from ..roles import ROLES
from ..rsi import KNOB_SPECS, load_agenda
from ..shop_planner import ROLE_LOADOUTS
from ..token_watch import check as check_tokens
from .controls import ALLOWED_UNITS
from .agency import agency_summary

RESIDENT_MEMBERS = ("m01", "m02", "m03", "m04", "m05", "m06")
_SAFE_OVERRIDE_KEYS = ("NOEMA_INFERENCE_MODE",)
# Alerts that are expected for energy-limited roles: shown muted, never in the banner.
_EXPECTED_ALERT_MARKERS = ("idle_rate",)
# A canary rolled back for fitness regression is the RSI ratchet working (rsi.py): muted. A rollback forced by a hard
# limit (energy-0 streak, broken tool, rejection rate) or with no reason recorded warns. No rollback is crit.
_RSI_ROLLBACK = "rsi_rollback ("
_RSI_ROUTINE_ROLLBACK = "rsi_rollback (fitness_regression("
RAM_WARN_MIB = 1024
SNAPSHOT_TTL_S = 2.0
SCHEDULER_WINDOW_MAX_ROWS = 4096
SCHEDULER_QUEUE_MAX_ROWS = 64
SCHEDULER_READ_TIMEOUT_S = 0.025
ROLE_SPARK_WINDOW = 50
TURN_MAX_AGE_SECONDS = 300
_NC = "NOT_COMPUTABLE"
_TERMINAL_RECEIPT_MAX_BYTES = 65_536
_EVIDENCE_GRADES = frozenset({"OBSERVED", "INFERRED", "SPECULATIVE", "NOT_COMPUTABLE"})
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_CANDIDATE_SLOT_RE = re.compile(r"^[A-Za-z0-9._:@-]{1,128}$")
_SAFE_REASON_RE = re.compile(r"^[a-z0-9_]{1,48}$")


def _safe_reason(code: Any) -> str:
    if isinstance(code, str) and _SAFE_REASON_RE.fullmatch(code):
        return code
    return "not_computable"


def _safe_token(value: Any, *, max_len: int = 48) -> str | None:
    if isinstance(value, str) and 1 <= len(value) <= max_len and _SAFE_TOKEN_RE.fullmatch(value):
        return value
    return None


def _fail_closed_terminal_receipt(reason_code: str) -> dict[str, Any]:
    return {
        "evidence_grade": _NC,
        "terminal_state": _NC,
        "termination_cause": _NC,
        "candidate_slot": _NC,
        "oom_attribution": _NC,
        "reason_code": _safe_reason(reason_code),
    }


def _map_receipt_open_error(exc: OSError) -> str:
    err = exc.errno
    if err in (errno.ELOOP, getattr(errno, "EMLINK", -1)):
        return "symlink_rejected"
    if err == errno.ENOENT:
        return "missing"
    if err in (errno.EACCES, errno.EPERM):
        return "permission_denied"
    if err in (errno.EISDIR, errno.ENOTDIR, errno.ENXIO):
        return "not_regular_file"
    return "unreadable"


def _open_receipt_dir_step(name: str, *, dir_fd: int | None) -> tuple[int | None, str]:
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        fd = os.open(name, flags) if dir_fd is None else os.open(name, flags, dir_fd=dir_fd)
        return fd, "ok"
    except NotADirectoryError:
        try:
            st = os.lstat(name) if dir_fd is None else os.lstat(name, dir_fd=dir_fd)
            if stat.S_ISLNK(st.st_mode):
                return None, "symlink_rejected"
        except OSError:
            pass
        return None, "not_regular_file"
    except OSError as exc:
        return None, _map_receipt_open_error(exc)


def _open_receipt_dir_no_follow(path: Path) -> tuple[int | None, str]:
    if ".." in path.parts:
        return None, "invalid_path"
    if path.is_absolute():
        cur_fd, reason = _open_receipt_dir_step(path.anchor, dir_fd=None)
        parts = path.parts[1:]
    else:
        cur_fd, reason = _open_receipt_dir_step(".", dir_fd=None)
        parts = path.parts
    if cur_fd is None:
        return None, reason
    for part in parts:
        next_fd, reason = _open_receipt_dir_step(part, dir_fd=cur_fd)
        os.close(cur_fd)
        if next_fd is None:
            return None, reason
        cur_fd = next_fd
    return cur_fd, "ok"


def summarize_psi_qualification(
    *,
    probe=None,
    proc_root: str | Path = "/proc",
    kernel_config_path: str | Path | None = None,
) -> dict[str, Any]:
    """Bounded, fail-closed summary of `qualify_psi_kernel()` with zero paths or raw config lines."""
    try:
        raw = qualify_psi_kernel(
            proc_root=proc_root,
            kernel_config_path=kernel_config_path,
            probe=probe,
        )
    except Exception:
        return {
            "status": _NC,
            "evidence_grade": _NC,
            "psi_kernel_qualified": False,
            "reason_code": "probe_error",
        }

    qualified = bool(raw.get("psi_kernel_qualified") is True)
    procfs_ok = raw.get("procfs_status") == "OBSERVED"
    config_psi = raw.get("config_psi")
    config_reason = _safe_reason(raw.get("config_reason"))
    resources = raw.get("resources") if isinstance(raw.get("resources"), dict) else {}

    if qualified:
        reason_code = "ok"
    elif not procfs_ok:
        res_reason = "unreadable"
        for name in ("memory", "cpu", "io"):
            entry = resources.get(name)
            if isinstance(entry, dict) and entry.get("status") != "OBSERVED":
                res_reason = _safe_reason(entry.get("reason"))
                break
        reason_code = _safe_reason(f"procfs_{res_reason}")
    elif config_psi == "n":
        reason_code = "config_psi_disabled"
    else:
        reason_code = _safe_reason(f"config_{config_reason}")

    grade = "OBSERVED" if qualified else _NC
    summary: dict[str, Any] = {
        "status": grade,
        "evidence_grade": grade,
        "psi_kernel_qualified": qualified,
        "reason_code": reason_code,
    }
    if qualified:
        mem = resources.get("memory") if isinstance(resources.get("memory"), dict) else {}
        mem_some = mem.get("some") if isinstance(mem.get("some"), dict) else {}
        avg10 = mem_some.get("avg10")
        if type(avg10) in (int, float) and math.isfinite(avg10) and 0.0 <= float(avg10) <= 100.0:
            summary["mem_some_avg10"] = round(float(avg10), 2)
    return summary


def read_terminal_receipt_summary(path: str | Path | None) -> dict[str, Any]:
    """Read a non-resident backend terminal receipt fail-closed with O_NOFOLLOW | O_NONBLOCK & S_ISREG.

    Traverses parent directory components with O_DIRECTORY | O_NOFOLLOW so intermediate symlinks
    are rejected. Extracts only bounded allowlisted fields; never exposes raw stdout/stderr
    previews or host paths.
    """
    if path is None:
        return _fail_closed_terminal_receipt("missing")
    raw_path = str(path)
    if not raw_path.strip():
        return _fail_closed_terminal_receipt("missing")
    if "\x00" in raw_path:
        return _fail_closed_terminal_receipt("invalid_path")
    p = Path(raw_path)
    if not p.name or ".." in p.parts:
        return _fail_closed_terminal_receipt("invalid_path")

    dir_fd, dir_reason = _open_receipt_dir_no_follow(p.parent)
    if dir_fd is None:
        return _fail_closed_terminal_receipt(dir_reason)

    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | getattr(os, "O_NONBLOCK", 0)
    try:
        try:
            fd = os.open(p.name, flags, dir_fd=dir_fd)
        except OSError as exc:
            return _fail_closed_terminal_receipt(_map_receipt_open_error(exc))
    finally:
        os.close(dir_fd)

    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return _fail_closed_terminal_receipt("not_regular_file")
        buf = bytearray()
        while len(buf) <= _TERMINAL_RECEIPT_MAX_BYTES:
            chunk = os.read(fd, _TERMINAL_RECEIPT_MAX_BYTES + 1 - len(buf))
            if not chunk:
                break
            buf.extend(chunk)
        if len(buf) > _TERMINAL_RECEIPT_MAX_BYTES:
            return _fail_closed_terminal_receipt("too_large")
    except OSError as exc:
        return _fail_closed_terminal_receipt(_map_receipt_open_error(exc))
    finally:
        os.close(fd)

    try:
        text = bytes(buf).decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return _fail_closed_terminal_receipt("malformed")
    if "\x00" in text:
        return _fail_closed_terminal_receipt("malformed")
    try:
        data = json.loads(text)
    except ValueError:
        return _fail_closed_terminal_receipt("malformed")
    if not isinstance(data, dict):
        return _fail_closed_terminal_receipt("malformed")

    grade = data.get("evidence_grade")
    if not isinstance(grade, str) or grade not in _EVIDENCE_GRADES:
        return _fail_closed_terminal_receipt("malformed")

    t_state = _safe_token(data.get("terminal_state"), max_len=48)
    if t_state is None:
        return _fail_closed_terminal_receipt("malformed")

    raw_cause = data.get("termination_cause")
    if raw_cause is None:
        t_cause = _NC
    else:
        t_cause = _safe_token(raw_cause, max_len=64)
        if t_cause is None:
            return _fail_closed_terminal_receipt("malformed")

    raw_slot = data.get("candidate_slot")
    if raw_slot is None:
        c_slot = _NC
    elif type(raw_slot) is int and 0 <= raw_slot <= 1024:
        c_slot = str(raw_slot)
    elif isinstance(raw_slot, str) and _CANDIDATE_SLOT_RE.fullmatch(raw_slot):
        c_slot = raw_slot
    else:
        return _fail_closed_terminal_receipt("malformed")

    raw_oom: Any = None
    if "oom_evidence" in data and data["oom_evidence"] is not None:
        if not isinstance(data["oom_evidence"], dict):
            return _fail_closed_terminal_receipt("malformed")
        raw_oom = data["oom_evidence"].get("attribution")
    if raw_oom is None:
        raw_oom = data.get("oom_attribution")

    if raw_oom is None:
        oom_attr = _NC
    elif type(raw_oom) is bool:
        oom_attr = "oom" if raw_oom else "none"
    else:
        oom_attr = _safe_token(raw_oom, max_len=48)
        if oom_attr is None:
            return _fail_closed_terminal_receipt("malformed")

    return {
        "evidence_grade": grade,
        "terminal_state": t_state,
        "termination_cause": t_cause,
        "candidate_slot": c_slot,
        "oom_attribution": oom_attr,
        "reason_code": "ok" if grade != _NC else "receipt_not_computable",
    }


def _timestamp(value: Any) -> float | None:
    if type(value) in (int, float):
        return float(value) if math.isfinite(value) and value >= 0 else None
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed.timestamp()
        except ValueError:
            pass
        # systemd ActiveEnterTimestamp, never guess a timezone for naive data.
        try:
            return datetime.strptime(value.replace(" UTC", " +0000"), "%a %Y-%m-%d %H:%M:%S %z").timestamp()
        except ValueError:
            pass
    return None


def _turn_freshness(turn: dict, unit: dict, now: float) -> dict:
    timestamp = _timestamp(turn.get("time", turn.get("ts")))
    started = _timestamp(unit.get("since"))
    age = now - timestamp if timestamp is not None else None
    status, reason = "unknown", "missing_or_invalid_turn_time"
    if age is not None:
        if age < 0:
            reason = "future_turn_time"
        elif age > TURN_MAX_AGE_SECONDS:
            status, reason = "stale", "age_exceeded"
        elif started is None or started > now:
            reason = "missing_or_invalid_unit_start"
        elif timestamp < started:
            status, reason = "stale", "before_unit_start"
        elif unit.get("active_state", "unknown") == "unknown":
            reason = "unknown_process_state"
        elif unit.get("active_state") != "active":
            status, reason = "stale", "process_not_active"
        else:
            status, reason = "current", "recent_post_start_turn"
    return {"status": status, "reason": reason,
            "age_seconds": round(age, 2) if age is not None and age >= 0 else None,
            "max_age_seconds": TURN_MAX_AGE_SECONDS, "label": "TELEMETRY"}


_EMPTY_LOG_SUMMARY: dict[str, Any] = {
    "last_turn": None, "recent_turns": [], "last_session": None, "source_counts": {},
    "role_spark": [], "turns_since_role": None, "last_role_action": None,
}


def classify_alerts(raw: list[str], *, hw: dict[str, Any], units: dict[str, dict]) -> list[dict[str, str]]:
    """Tag digest alerts crit/warn/expected and add live health alerts (RAM floor, dead infra units)."""
    out: list[dict[str, str]] = []
    for text in raw:
        t = str(text)
        if any(mk in t for mk in _EXPECTED_ALERT_MARKERS) or _RSI_ROUTINE_ROLLBACK in t:
            level = "expected"
        elif _RSI_ROLLBACK in t:
            level = "warn"
        elif "rollback" in t or "energy 0" in t or "traceback" in t.lower() or "INCIDENT" in t:
            level = "crit"
        else:
            level = "warn"
        out.append({"level": level, "text": t})
    mem = hw.get("mem_avail_mib")
    if isinstance(mem, (int, float)) and mem < RAM_WARN_MIB:
        out.append({"level": "crit" if mem < 512 else "warn", "text": f"RAM available {int(mem)} MiB (< {RAM_WARN_MIB})"})
    for unit, st in (units or {}).items():
        state = (st or {}).get("active_state")
        if state in ("failed", "inactive") and not unit.startswith("noema-player@"):
            out.append({"level": "crit", "text": f"{unit} {state}"})
    return out


def _client_map(map_state: dict[str, Any]) -> dict[str, Any]:
    """Map as sent to browsers: positions/equipment are server-side inputs (agents carry room_id)."""
    return {k: v for k, v in map_state.items() if k not in ("positions", "equipment", "max_seq")}


def _strip_seen(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_seen(v) for k, v in obj.items() if not str(k).endswith("seen_seq")}
    if isinstance(obj, list):
        return [_strip_seen(v) for v in obj]
    return obj


def _map_signature(map_state: dict[str, Any]) -> str:
    """Content hash of what the map draws. Ignores re-observation stamps, which change every turn."""
    body = _strip_seen(_client_map(map_state))
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]


def _ro_connect(path: Path) -> sqlite3.Connection | None:
    if not path.is_file():
        return None
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2.0)
        db.row_factory = sqlite3.Row
        return db
    except sqlite3.Error:
        return None


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (ValueError, OSError):
        return default


def _table_exists(db: sqlite3.Connection, name: str) -> bool:
    row = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def _live_or_stored_gauge(live: Any, stored: Any, *, maximum: float = math.inf) -> tuple[float | None, str | None]:
    for value, source in ((live, "live"), (stored, "stored")):
        if type(value) in (int, float) and 0 <= value <= maximum and value < math.inf:
            return value, source
    return None, None


def _read_scheduler_activity(path: Path, now: float) -> dict[str, int | None]:
    """Read bounded aggregate metadata from the scheduler's existing indexes."""
    activity = dict.fromkeys(("chat_enqueued_60s", "embed_recorded_60s", "waiting", "held", "running"))
    try:
        uri = path.absolute().as_uri() + "?mode=ro"
        with contextlib.closing(sqlite3.connect(uri, uri=True, timeout=SCHEDULER_READ_TIMEOUT_S)) as db:
            deadline = time.monotonic() + SCHEDULER_READ_TIMEOUT_S
            db.set_progress_handler(lambda: time.monotonic() >= deadline, 1000)
            row = db.execute("""
                WITH recent AS (
                    SELECT cls FROM sched_v1 INDEXED BY sched_v1_enqueued
                    WHERE enqueued > ? AND enqueued <= ? LIMIT ?
                ), pending AS (
                    SELECT state, held FROM sched_v1 INDEXED BY sched_v1_state
                    WHERE state IN ('QUEUED', 'RUNNING') LIMIT ?
                ), recent_counts AS (
                    SELECT count(*) AS total, count(CASE WHEN cls = 'embed' THEN 1 END) AS embeds FROM recent
                ), queue_counts AS (
                    SELECT count(*) AS total,
                           count(CASE WHEN state = 'QUEUED' AND held = 0 THEN 1 END) AS waiting,
                           count(CASE WHEN state = 'QUEUED' AND held = 1 THEN 1 END) AS held,
                           count(CASE WHEN state = 'RUNNING' THEN 1 END) AS running
                    FROM pending
                )
                SELECT recent_counts.total, embeds, queue_counts.total, waiting, held, running
                FROM recent_counts CROSS JOIN queue_counts
            """, (now - 60.0, now, SCHEDULER_WINDOW_MAX_ROWS + 1, SCHEDULER_QUEUE_MAX_ROWS + 1)).fetchone()
    except sqlite3.Error:
        return activity
    total, embeds, queued, waiting, held, running = row
    # A quiet or abandoned store cannot establish that any producers are reporting.
    if 0 < total <= SCHEDULER_WINDOW_MAX_ROWS:
        activity.update(chat_enqueued_60s=total - embeds, embed_recorded_60s=embeds)
    if (total or queued) and queued <= SCHEDULER_QUEUE_MAX_ROWS:
        activity.update(waiting=waiting, held=held, running=running)
    return activity


class DashboardStateReader:
    """Aggregates live fleet state from ~/noema-players/ strictly read-only."""

    def __init__(
        self,
        *,
        root: Path,
        config_dir: Path,
        systemd_runner=None,
        llama_base_url: str | None = None,
        sysfs_probe=None,
        terminal_receipt_path: str | Path | None = None,
        psi_proc_root: str | Path = "/proc",
        psi_kernel_config_path: str | Path | None = None,
    ) -> None:
        self.sysfs_probe = sysfs_probe
        self.terminal_receipt_path = terminal_receipt_path
        self.psi_proc_root = psi_proc_root
        self.psi_kernel_config_path = psi_kernel_config_path
        self.root = Path(root)
        self.config_dir = Path(config_dir)
        self.systemd_runner = systemd_runner
        self.llama_base_url = llama_base_url or os.environ.get("NOEMA_LOCAL_LLM_BASE", "http://127.0.0.1:8081/v1")
        self._log_offsets: dict[str, int] = {}
        self._snap_cache: tuple[float, dict[str, Any]] | None = None
        self._snap_lock = threading.Lock()

    def _resolve_terminal_receipt_path(self) -> Path:
        if self.terminal_receipt_path is not None:
            return Path(self.terminal_receipt_path)
        env_path = os.environ.get("NOEMA_TERMINAL_RECEIPT_PATH", "").strip()
        if env_path:
            return Path(env_path)
        return self.root / "shared" / "terminal_receipt.json"

    def cached_snapshot(self, ttl: float = SNAPSHOT_TTL_S) -> dict[str, Any]:
        """One snapshot per TTL shared by every viewer (kiosk + tunnels), so N viewers cost 1 build."""
        with self._snap_lock:
            now = time.monotonic()
            if self._snap_cache is not None and now - self._snap_cache[0] < ttl:
                return self._snap_cache[1]
            snap = self.snapshot()
            self._snap_cache = (now, snap)
            return snap

    def _roles_map(self) -> dict[str, str]:
        p = self.root / "roles.tsv"
        if not p.is_file():
            return {"m01": "founder", "m02": "quartermaster", "m03": "custodian", "m04": "archivist", "m05": "speaker", "m06": "surveyor"}
        out = {}
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if "\t" in line:
                m, r = line.split("\t", 1)
                out[m.strip()] = r.strip()
        return out

    def _cohort_map(self) -> dict[str, str]:
        p = self.root / "shared" / "cohort.tsv"
        if not p.is_file():
            return {}
        out = {}
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if "\t" in line:
                m, pid = line.split("\t", 1)
                out[m.strip()] = pid.strip()
        return out

    def _agent_mode(self, member: str, fleet: dict[str, str]) -> dict[str, Any]:
        """Effective inference mode per agent: runtime-overrides.env loads after mXX.env, so it wins."""
        mode, embed = None, False
        p = self.config_dir / f"{member}.env"
        try:
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if "=" not in line or line.lstrip().startswith("#"):
                    continue
                k, v = (s.strip() for s in line.split("=", 1))
                if k == "NOEMA_INFERENCE_MODE":
                    mode = v.strip('"')
                elif k in ("NOEMA_EMBED_URL", "NOEMA_TRT_EMBED_URL") and v.strip('"'):
                    embed = True
        except OSError:
            pass
        ov_file = self.config_dir / "runtime-overrides.env"
        if ov_file.is_file() and "NOEMA_INFERENCE_MODE" in ov_file.read_text(encoding="utf-8", errors="replace"):
            mode = fleet.get("NOEMA_INFERENCE_MODE", mode)
        return {"inference_mode": mode or "cloud_first", "semantic_memory": embed}

    def _runtime_overrides(self) -> dict[str, str]:
        p = self.config_dir / "runtime-overrides.env"
        out = {
            "NOEMA_INFERENCE_MODE": os.environ.get("NOEMA_INFERENCE_MODE", "cloud_first"),
        }
        if p.is_file():
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    k = k.strip()
                    if k in _SAFE_OVERRIDE_KEYS:
                        out[k] = v.strip().strip('"')
        return out

    def _read_map(self) -> dict[str, Any]:
        empty = {
            "rooms": [],
            "exits": [],
            "positions": {},
            "scars": [],
            "pressure": {},
            "stalls": [],
            "listings": [],
            "shared_work": [],
            "claims": [],
            "equipment": [],
            "max_seq": 0,
        }
        db = _ro_connect(self.root / "shared" / "map.db")
        if db is None:
            return empty
        with contextlib.closing(db):
            rooms = [dict(r) for r in db.execute("SELECT room_id, name, last_seen_seq FROM rooms ORDER BY room_id").fetchall()] if _table_exists(db, "rooms") else []
            exits = [dict(r) for r in db.execute("SELECT room_id, dest FROM exits").fetchall()] if _table_exists(db, "exits") else []
            positions: dict[str, dict] = {}
            if _table_exists(db, "positions"):
                for r in db.execute("SELECT player_id, room_id, energy, free_storage, seen_seq FROM positions").fetchall():
                    positions[str(r["player_id"])] = dict(r)
            scars = [dict(r) for r in db.execute("SELECT room_id, scar_id, domain, strength, confidence, seen_seq FROM room_scars").fetchall()] if _table_exists(db, "room_scars") else []
            pressure: dict[str, dict] = {}
            if _table_exists(db, "room_pressure"):
                for r in db.execute("SELECT room_id, harvest_pressure, protocol_strength, seen_seq FROM room_pressure").fetchall():
                    pressure[str(r["room_id"])] = dict(r)
            stalls = [dict(r) for r in db.execute("SELECT stall_id, room_id, owner_id, condition, open_listings, seen_seq FROM shop_stalls").fetchall()] if _table_exists(db, "shop_stalls") else []
            listings = [dict(r) for r in db.execute("SELECT listing_id, stall_id, room_id, owner_id, listing_kind, offer_json, ask_json, fills_remaining, seen_seq FROM shop_listings WHERE fills_remaining > 0 ORDER BY seen_seq DESC").fetchall()] if _table_exists(db, "shop_listings") else []
            shared_work = [dict(r) for r in db.execute("SELECT room_id, action, target_id, condition, observer_id, seen_seq FROM shared_work ORDER BY coalesce(condition,100) ASC").fetchall()] if _table_exists(db, "shared_work") else []
            max_seq = max(
                [int(r.get("last_seen_seq") or 0) for r in rooms]
                + [int(p.get("seen_seq") or 0) for p in positions.values()],
                default=0,
            )
            claims = []
            if _table_exists(db, "cohort_claims"):
                claims = [
                    dict(r)
                    for r in db.execute(
                        "SELECT target_id, member, action, claimed_seq, expires_seq FROM cohort_claims WHERE expires_seq > ? ORDER BY expires_seq DESC",
                        (max_seq - 1 if max_seq > 0 else -1,),
                    ).fetchall()
                ]
            equipment = [dict(r) for r in db.execute("SELECT player_id, item_id, archetype, category, equip_slot, equipped_slot, condition, max_condition, seen_seq FROM equipment_state").fetchall()] if _table_exists(db, "equipment_state") else []
        return {
            "rooms": rooms,
            "exits": exits,
            "positions": positions,
            "scars": scars,
            "pressure": pressure,
            "stalls": stalls,
            "listings": listings,
            "shared_work": shared_work,
            "claims": claims,
            "equipment": equipment,
            "max_seq": max_seq,
        }

    def _recent_log_summary(self, member: str, max_turns: int = 20, role_verbs: frozenset[str] = frozenset()) -> dict[str, Any]:
        log_path = self.root / "logs" / f"noema-player@{member}.log"
        if not log_path.is_file():
            return dict(_EMPTY_LOG_SUMMARY)
        try:
            with log_path.open("rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                fh.seek(max(0, size - 65536))
                chunk = fh.read().decode("utf-8", errors="replace")
        except OSError:
            return dict(_EMPTY_LOG_SUMMARY)

        turns: list[dict] = []
        last_session: dict | None = None
        sources: dict[str, int] = {}
        for raw in chunk.splitlines():
            if not raw.startswith("{"):
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if "turn" in d and "action" in d:
                turns.append(d)
                src = str(d.get("source") or "unknown")
                sources[src] = sources.get(src, 0) + 1
            elif "stop_reason" in d:
                last_session = d
        recent = turns[-max_turns:]
        window = turns[-ROLE_SPARK_WINDOW:]
        # 1/0 per turn over the last 50: did this turn use a role verb? Drives the card sparkline.
        spark = [1 if str(t.get("action") or "") in role_verbs else 0 for t in window]
        last_role = next((t for t in reversed(turns) if str(t.get("action") or "") in role_verbs), None)
        return {
            "last_turn": recent[-1] if recent else None,
            "recent_turns": recent,
            "last_session": last_session,
            "source_counts": sources,
            "role_spark": spark,
            "turns_since_role": (len(turns) - 1 - turns.index(last_role)) if last_role is not None else None,
            "last_role_action": f"{last_role.get('action')} {last_role.get('target') or ''}".strip() if last_role else None,
        }

    def _read_metrics_digest(self) -> dict[str, Any]:
        db = _ro_connect(self.root / "shared" / "metrics.db")
        if db is not None:
            with contextlib.closing(db):
                try:
                    return metrics_digest(db, hours=24)
                except sqlite3.Error:
                    pass
        return _read_json(self.root / "shared" / "digest.json", {"window_hours": 24, "members": {}, "alerts": []})

    def _read_audit(self, limit: int = 30) -> list[dict]:
        p = self.root / "logs" / "dashboard-audit.jsonl"
        if not p.is_file():
            return []
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
        out = []
        for raw in reversed(lines):
            try:
                row = json.loads(raw)
                if isinstance(row, dict):
                    out.append(row)
            except ValueError:
                continue
        return out

    def snapshot(self) -> dict[str, Any]:
        roles = self._roles_map()
        cohort = self._cohort_map()
        map_state = self._read_map()
        dig = self._read_metrics_digest()
        unit_states = (
            self.systemd_runner.unit_statuses(ALLOWED_UNITS)
            if self.systemd_runner is not None
            else {u: {"active_state": "unknown", "sub_state": "unknown", "since": ""} for u in ALLOWED_UNITS}
        )

        # Hardware telemetry: prefer live sysfs/llama, fall back to latest metrics.db hw_samples
        llama_metrics = fetch_llama_metrics(self.llama_base_url, timeout=0.6) if self.llama_base_url else {}
        live_hw = collect_jetson_telemetry(probe=self.sysfs_probe, llama_metrics=llama_metrics)
        db_hw = dig.get("hw") if isinstance(dig.get("hw"), dict) else {}
        hw = {}
        for key, value in live_hw.items():
            if type(value) not in (int, float) or not -math.inf < value < math.inf:
                value = db_hw.get(key)
            hw[key] = value if type(value) in (int, float) and -math.inf < value < math.inf else _NC
        ts = db_hw.get("ts")
        sample_ts = ts if type(ts) in (int, float) and 0 < ts < 8.64e12 else None
        ratio, kv_source = _live_or_stored_gauge(
            llama_metrics.get("llamacpp:kv_cache_usage_ratio"), db_hw.get("kv_cache_ratio"), maximum=1)
        rate, decode_source = _live_or_stored_gauge(live_hw.get("llama_tps"), db_hw.get("llama_tps"))
        hw["kv_cache"] = {"ratio": ratio, "source": kv_source, "sample_ts": sample_ts if kv_source == "stored" else None}
        hw["decode"] = {"rate": rate, "source": decode_source, "sample_ts": sample_ts if decode_source == "stored" else None}
        hw["kv_cache_ratio"] = ratio if ratio is not None else _NC
        hw["llama_tps"] = rate if rate is not None else _NC

        tok_code, tok_rows = check_tokens(self.config_dir, warn_days=7.0) if self.config_dir.is_dir() else (0, [])

        equip_by_player: dict[str, list[dict]] = {}
        for it in map_state["equipment"]:
            equip_by_player.setdefault(str(it["player_id"]), []).append(it)

        agents = []
        recent_feed: list[dict] = []
        inference_totals = {"planner": 0, "local_s1": 0, "workers_ai": 0, "fallback": 0, "idle_skip": 0}
        for member in sorted(set(RESIDENT_MEMBERS) | set(roles)):
            role = roles.get(member, "unknown")
            if role == "maintenance":
                continue
            mind = self.root / member / "mind"
            persona = _read_json(mind / "persona.json", {"name": member, "role": role, "version": 0, "traits": {}})
            knobs = _read_json(mind / "policy_knobs.json", {})
            agenda = load_agenda(mind)
            rsi_state = _read_json(mind / "rsi_state.json", {})
            pid = cohort.get(member, f"player.{persona.get('name', member)}-{role.capitalize()}")
            pos = map_state["positions"].get(pid, {})
            role_verbs = frozenset((ROLES.get(role) or {}).get("verbs") or ())
            log_sum = self._recent_log_summary(member, max_turns=15, role_verbs=role_verbs)
            last_turn = log_sum["last_turn"] or {}
            last_sess = log_sum["last_session"] or {}
            sess_health = last_sess.get("health") if isinstance(last_sess.get("health"), dict) else {}
            m_dig = (dig.get("members") or {}).get(member, {})
            unit_name = f"noema-player@{member}"
            ust = unit_states.get(unit_name, {})

            items = equip_by_player.get(pid, [])
            min_cond = min((int(it.get("condition") or 0) for it in items if it.get("archetype") != "depleted_cell"), default=None)
            loadout_want = list(ROLE_LOADOUTS.get(role, ()))
            loadout_held = sorted({str(it.get("archetype") or "") for it in items if int(it.get("condition") or 0) > 0})

            cand = rsi_state.get("candidate")
            rsi_status = (
                "PAUSED"
                if rsi_state.get("paused")
                else f"CANARY {len(cand.get('scores') or [])}/3"
                if isinstance(cand, dict)
                else "BASELINE"
            )

            budgets = last_turn.get("budgets") if isinstance(last_turn.get("budgets"), dict) else {}
            if "energy" not in budgets and pos.get("energy") is not None:
                budgets = {**budgets, "energy": pos["energy"]}
            if "storage" not in budgets and pos.get("free_storage") is not None:
                budgets = {**budgets, "storage": pos["free_storage"]}

            for src_k, cnt in log_sum["source_counts"].items():
                if src_k in inference_totals:
                    inference_totals[src_k] += cnt
                elif src_k == "model":
                    inference_totals["workers_ai"] += cnt
            inference_totals["local_s1"] += int(sess_health.get("local_s1_calls") or 0)

            for tr in log_sum["recent_turns"][-6:]:
                recent_feed.append({"member": member, "role": role, "handle": pid.replace("player.", "", 1), **tr})

            agency = agency_summary(mind, role=role)
            active_step = next((s for s in agency['goals'] if s['status'] in ('active', 'pending')), None)

            hw_embed_n = 0
            mdb = _ro_connect(mind / "memory.db")
            if mdb is not None:
                with contextlib.closing(mdb):
                    with contextlib.suppress(sqlite3.Error):
                        if _table_exists(mdb, "fact_embeddings"):
                            hw_embed_n = int(mdb.execute("SELECT count(*) FROM fact_embeddings").fetchone()[0])

            agents.append(
                {
                    "embedding_count": hw_embed_n,
                    "member": member,
                    "unit": unit_name,
                    "role": role,
                    "handle": pid.replace("player.", "", 1),
                    "player_id": pid,
                    "persona_name": persona.get("name", member),
                    "persona_version": int(persona.get("version") or 0),
                    "unit_state": ust.get("active_state", "unknown"),
                    **self._agent_mode(member, self._runtime_overrides()),
                    "unit_since": ust.get("since", ""),
                    "freshness": _turn_freshness(last_turn, ust, time.time()),
                    "agency_activation": {"status": "unsupported", "reason": "no_activation_evidence"},
                    "accepted_work": {"status": "unsupported", "count": None},
                    "room_id": last_turn.get("room") or pos.get("room_id"),
                    "budgets": budgets,
                    "last_action": last_turn.get("action"),
                    "last_target": last_turn.get("target"),
                    "last_source": last_turn.get("source"),
                    "last_tier": last_turn.get("tier"),
                    "held_tracks": [t for t in (agenda.get("held_tracks") or []) if type(t) is str and t in {v for spec in ROLES.values() for v in spec.get('focus_tracks', ())}],
                    "desired_tracks": list((ROLES.get(role) or {}).get("focus_tracks") or ()),
                    "active_step": active_step,
                    "agency": agency,
                    "agenda_epoch": agency['epoch'],
                    "loadout_want": loadout_want,
                    "loadout_held": loadout_held,
                    "min_tool_condition": min_cond,
                    "role_action_rate": m_dig.get("role_action_rate"),
                    "role_spark": log_sum["role_spark"],
                    "role_rate_recent": round(sum(log_sum["role_spark"]) / len(log_sum["role_spark"]), 3) if log_sum["role_spark"] else None,
                    "turns_since_role": log_sum["turns_since_role"],
                    "last_role_action": log_sum["last_role_action"],
                    "idle_rate": m_dig.get("idle_rate", 0.0),
                    "stale_head_rate": m_dig.get("stale_head_rate"),
                    "consequence": m_dig.get("consequence"),  # C4 (#199): INFERRED shadow accuracy; None when shadow is off
                    "turns_24h": m_dig.get("turns", 0),
                    "rejections": (last_sess.get("rejections") or {}).get("by_verb_code") or {},
                    "rsi_status": rsi_status,
                    "rsi_baseline": rsi_state.get("baseline_fitness"),
                    "rsi_paused": bool(rsi_state.get("paused", False)),
                    "knobs": {k: v for k, v in knobs.items() if k in KNOB_SPECS and type(v) in (int, float)},
                }
            )

        home_org_path = self.root / "shared" / "home_org"
        home_org = home_org_path.read_text(encoding="utf-8").strip() if home_org_path.is_file() else ""
        recent_feed.sort(key=lambda r: int(r.get("turn") or 0), reverse=True)
        map_sig = _map_signature(map_state)
        scheduler_db = os.environ.get("NOEMA_INFERENCE_SCHEDULER_DB", "").strip()
        hw["scheduler"] = _read_scheduler_activity(
            Path(scheduler_db) if scheduler_db else self.root / "shared" / "inference-scheduler.db",
            time.time(),
        )

        return {
            "map_sig": map_sig,
            "alert_items": classify_alerts(list(dig.get("alerts") or []), hw=hw, units=unit_states),
            "ts": round(time.time(), 2),
            "home_org": home_org,
            "world_seq": map_state["max_seq"],
            "units": unit_states,
            "agents": agents,
            "map": _client_map(map_state),
            "hw": hw,
            "qualification_health": {
                "psi": summarize_psi_qualification(
                    probe=self.sysfs_probe,
                    proc_root=self.psi_proc_root,
                    kernel_config_path=self.psi_kernel_config_path,
                ),
                "terminal_receipt": read_terminal_receipt_summary(self._resolve_terminal_receipt_path()),
            },
            "tokens": tok_rows,
            "token_status_code": tok_code,
            "alerts": list(dig.get("alerts") or []),
            "inference_totals": inference_totals,
            "runtime_overrides": self._runtime_overrides(),
            "knob_specs": {
                k: {"default": v[0], "min": v[1], "max": v[2], "is_int": v[3]}
                for k, v in KNOB_SPECS.items()
            },
            "recent_turns": recent_feed[:40],
            "audit": self._read_audit(limit=20),
        }

    def agent_detail(self, member: str, *, query: str = "") -> dict[str, Any]:
        """Read-only numeric telemetry. Private intent, memories and relations stay private."""
        if member not in RESIDENT_MEMBERS:
            raise ValueError("unknown member")
        mind = self.root / member / "mind"
        persona = _read_json(mind / "persona.json", {})
        knobs = _read_json(mind / "policy_knobs.json", {})
        agenda = load_agenda(mind)
        rsi_state = _read_json(mind / "rsi_state.json", {})
        versions = sorted(p.name for p in mind.glob("persona.v*.json")) if mind.is_dir() else []
        quarantine: list[dict] = []
        qpath = mind / "quarantine.jsonl"
        if qpath.is_file():
            for line in qpath.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]:
                try:
                    quarantine.append(json.loads(line))
                except ValueError:
                    continue

        fact_count = relation_count = 0
        embed_count = 0
        db = _ro_connect(mind / "memory.db")
        if db is not None:
            with contextlib.closing(db):
                if _table_exists(db, "facts"):
                    fact_count = int(db.execute("SELECT count(*) FROM facts WHERE stale=0").fetchone()[0])
                if _table_exists(db, "relations"):
                    relation_count = int(db.execute("SELECT count(*) FROM relations").fetchone()[0])
                if _table_exists(db, "fact_embeddings"):
                    embed_count = int(db.execute("SELECT count(*) FROM fact_embeddings").fetchone()[0])

        role = self._roles_map().get(member, 'unknown')
        agency = agency_summary(mind, role=role)
        return {
            "agency": agency,
            "member": member,
            "persona": {"name": persona.get('name', member), "role": role, "version": persona.get('version', 0)},
            "persona_versions": versions,
            "knobs": {k: v for k, v in knobs.items() if k in KNOB_SPECS and type(v) in (int, float)},
            "agenda": {"steps": agency['goals']},
            "rsi_state": {k: v for k, v in rsi_state.items() if k in ('baseline_fitness', 'promotions', 'rollbacks') and type(v) in (int, float)},
            "quarantine": [],
            "quarantine_count": len(quarantine),
            "facts": [],
            "fact_count": fact_count,
            "relations": [],
            "relation_count": relation_count,
            "embedding_count": embed_count,
        }

    def poll_new_turns(self, offsets: dict[str, int] | None = None) -> list[dict[str, Any]]:
        """Incrementally tail member log files and return newly appended JSONL turn/session events."""
        events: list[dict[str, Any]] = []
        logs_dir = self.root / "logs"
        if not logs_dir.is_dir():
            return events
        offs = self._log_offsets if offsets is None else offsets
        roles = self._roles_map()
        for log_path in sorted(logs_dir.glob("noema-player@m*.log")):
            name = log_path.name
            member = name.split("@", 1)[1].split(".", 1)[0]
            role = roles.get(member, "unknown")
            role_verbs = (ROLES.get(role) or {}).get("verbs") or ()
            try:
                size = log_path.stat().st_size
            except OSError:
                continue
            if name not in offs:
                # First sight of this log: start at EOF so viewers get live turns, not hours of replay.
                offs[name] = size
                continue
            prev = offs[name]
            if prev > size:
                prev = 0  # rotated or truncated
            if prev == size:
                continue
            try:
                with log_path.open("rb") as fh:
                    fh.seek(prev)
                    raw = fh.read(131072)
                    offs[name] = fh.tell()
            except OSError:
                continue
            for line in raw.decode("utf-8", errors="replace").splitlines():
                if not line.startswith("{"):
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if "turn" in d and "action" in d:
                    events.append({"event": "turn", "member": member, "role": role,
                                   "is_role": str(d.get("action") or "") in role_verbs, **d})
                elif "stop_reason" in d:
                    events.append({"event": "session_end", "member": member, **d})
        return events
