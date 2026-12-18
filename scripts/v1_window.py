#!/usr/bin/env python3
"""The v1 flag windows (flags 2 to 4) and the finalist swap, each a 24 h window that minds itself on the Orin.

D-140 approved them; D-178 sets how they run. An hourly reader appends aggregates and, on a stop rule, starts a
rollback with no one attending. A window that ends clean leaves its change on. Runbook: V1-FLAG-WINDOWS.md.

  start NAME [--apply]         pre-check; with --apply, turn the change on, mark the logs, set the timers and roll
  read NAME [--final] [--dry]  one reading to readings.jsonl; a stop rule starts the rollback unit
  rollback NAME --reason R     turn the change off and roll; safe to run again
  end NAME                     the +24 h end: a final reading, then the reader and the sampler stop
  summary NAME                 the aggregates that may leave the Orin (OPERATIONS.md section 4)

NAME is flag2, flag3, flag4 or swap. `start --apply` copies this file to ~/noema-window-NAME/, and the window's units
run that copy, so a later checkout cannot change a running window. Only counts, shares, labels and file names are
written: never a log line, a message, an environment value or a prompt.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


class WindowError(RuntimeError):
    pass


@dataclass(frozen=True)
class Window:
    name: str
    kind: str                # "flag": a line in runtime-overrides.env; "swap": the finalist on the resident server
    key: str = ""            # the flag's key: its line is KEY=1, and KEY=0 after a rollback
    measure_class: str = ""  # the scheduler class the flag adds calls to
    log_pattern: str = ""    # session-line counts, one per captured label


WINDOWS = {
    "flag2": Window("flag2", "flag", "NOEMA_REFLECT_LOCAL_FALLBACK", "reflection", r'"reflection_route": "([a-z_]*)"'),
    "flag3": Window("flag3", "flag", "NOEMA_GOAL_PLANNER", "goal", r'"(goal_planner)":'),
    "flag4": Window("flag4", "flag", "NOEMA_GROUNDED_SPEECH", "speech"),
    "swap": Window("swap", "swap"),
}

RESIDENTS = tuple(f"noema-player@m0{i}" for i in range(1, 7)) + ("noema-maint-patrol",)
SERVER_UNIT = "noema-llama-server"
SERVER_HEALTH = "http://127.0.0.1:8081/health"
WINDOW_S = 24 * 3600
TERMINAL = ("DONE", "NO_RESULT", "CALL_ERROR", "DEADLINE_MISSED", "ABANDONED")

# Stop rules (D-178). Flag 2's rule (V1-FLAG-WINDOWS.md), which flags 3 and 4 and the swap use too, counted from
# the moment the change took effect: at least 20 finished `turn` calls, with a DEADLINE_MISSED share above 10% and
# above twice flag 1's 24 h share, which was 0 of 239 (V1-FLAG-1-2026-12-13.md).
STOP_MIN_TURN = 20
STOP_TURN_SHARE = 0.10
FLAG1_TURN_SHARE = 0.0
STOP_NRESTARTS = 2       # a restart loop in any resident unit
MEM_FLOOR_MIB = 1536     # the swap: MemAvailable below the floor at a reading
MAX_ROLLBACK_ATTEMPTS = 3  # an incomplete rollback is retried at the next readings, this many times in all
ROLLED_BACK = ("flag_off", "server_back", "already_off")

# The swap (D-140, D-172). The resident server's unit reads llama-server.env, and its settings override the unit's
# own Environment= lines. T-9 measured the finalist with flash attention on and reasoning off; these lines match it.
SWAP_GGUF = "Qwen3-1.7B-Q4_K_M.gguf"
SWAP_BYTES = 1_107_409_472
SWAP_SHA256 = "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897"
HEALTH_S = 180

_LABEL = re.compile(r"^[A-Za-z_][\w.:-]{0,63}$")
_TEGRA = re.compile(r"RAM (\d+)/(\d+)MB .*?VDD_IN (\d+)mW")


def _sh(argv: list[Any], *, timeout: float = 120.0) -> Any:
    return subprocess.run([str(a) for a in argv], capture_output=True, text=True, timeout=timeout, check=False)


def _healthy(url: str = SERVER_HEALTH) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:
            return resp.status == 200
    except (OSError, ValueError):
        return False


@dataclass
class Host:
    """Where things are and how commands run. Tests replace all of it."""

    home: Path = field(default_factory=Path.home)
    sh: Callable[..., Any] = _sh
    healthy: Callable[[], bool] = _healthy
    proc: Path = Path("/proc")
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.time

    @property
    def conf(self) -> Path:
        return self.home / ".config" / "noema-orin"

    @property
    def runtime(self) -> Path:
        return self.conf / "runtime-overrides.env"

    @property
    def swap_env(self) -> Path:
        return self.conf / "llama-server.env"

    @property
    def logs(self) -> Path:
        return self.home / "noema-players" / "logs"

    @property
    def db(self) -> Path:
        return self.home / "noema-players" / "shared" / "inference-scheduler.db"

    @property
    def py(self) -> Path:
        return self.home / "noema-players" / ".venv" / "bin" / "python"

    @property
    def src(self) -> Path:
        return self.home / "noema-orin-src"

    @property
    def backups(self) -> Path:
        return self.home / "backups"

    @property
    def candidate(self) -> Path:
        return self.home / "models" / "cand" / SWAP_GGUF

    def dir(self, window: Window) -> Path:
        return self.home / f"noema-window-{window.name}"


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _write_json(path: Path, value: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _replace_text(path: Path, text: str) -> None:
    """Write an override file in place of the old one, keeping its mode."""
    tmp = path.with_name(path.name + ".v1-window.tmp")
    tmp.write_text(text, encoding="utf-8")
    shutil.copymode(path, tmp)
    tmp.replace(path)


# ---- the change itself ----------------------------------------------------------------------------------------------

def flag_on(text: str, key: str) -> str:
    """The override file with KEY=1: appended, or a rolled-back KEY=0 turned back on. Anything else is refused."""
    if text and not text.endswith("\n"):
        raise WindowError("the override file does not end in a newline")
    lines = text.splitlines(keepends=True)
    mine = [i for i, line in enumerate(lines) if line.startswith(key + "=")]
    if not mine:
        return text + f"{key}=1\n"
    if len(mine) == 1 and lines[mine[0]].rstrip("\n") == f"{key}=0":
        lines[mine[0]] = f"{key}=1\n"
        return "".join(lines)
    raise WindowError(f"{key} is already set")  # never print the value


def flag_off(text: str, key: str) -> tuple[str, bool]:
    """KEY=1 becomes KEY=0 (D-140's rollback). The bool says whether anything changed."""
    lines = text.splitlines(keepends=True)
    changed = False
    for i, line in enumerate(lines):
        if line.rstrip("\n") == f"{key}=1":
            lines[i] = f"{key}=0" + ("\n" if line.endswith("\n") else "")
            changed = True
    return "".join(lines), changed


def swap_env_text(home: Path) -> str:
    return ("# The finalist swap (D-140, D-172, D-178). Rollback: move this file aside, restart noema-llama-server.\n"
            f"NOEMA_GGUF_MODEL={home}/models/cand/{SWAP_GGUF}\n"
            "LLAMA_ARG_REASONING=off\n"
            "LLAMA_ARG_FLASH_ATTN=on\n")


# ---- what a reading reads -------------------------------------------------------------------------------------------

def rotated_mtime(log: Path) -> float | None:
    try:
        return log.with_name(log.name + ".1.gz").stat().st_mtime
    except OSError:
        return None


def read_new(log: Path, cursor: dict[str, Any]) -> tuple[bytes, dict[str, Any]]:
    """What a unit wrote since the cursor, in whole lines, and the next cursor.

    noema-logrotate copies a log past 8 MB to <log>.1.gz and truncates it. A rotation since the cursor shows as a new
    mtime on the rotated file, or as a file shorter than the cursor: then the rotated file's tail and all of the new
    file are new. Readings come hourly, and a log would have to rotate twice between two of them to lose lines.
    """
    offset = int(cursor.get("offset", 0))
    rot = rotated_mtime(log)
    try:
        size = log.stat().st_size
    except OSError:
        return b"", {"offset": 0, "rotated_mtime": rot}
    old = b""
    if (rot is not None and rot != cursor.get("rotated_mtime")) or size < offset:
        try:
            with gzip.open(log.with_name(log.name + ".1.gz"), "rb") as fh:
                old = fh.read()[offset:]
        except OSError:
            old = b""
        offset = 0
    with log.open("rb") as fh:
        fh.seek(offset)
        new = fh.read(size - offset)
    back = len(new) - (new.rfind(b"\n") + 1)  # leave a line still being written for the next reading
    if back < len(new):
        new = new[:len(new) - back]
    else:
        back = 0
    return old + new, {"offset": size - back, "rotated_mtime": rot}


def traceback_shapes(text: str, inside: bool = False) -> tuple[Counter, bool]:
    """Per raise: the exception class and whether it is a 1011 keepalive drop. Never the message.

    `inside` carries a traceback that a reading cut in two over to the next one."""
    out: Counter = Counter()
    for line in text.splitlines():
        if "Traceback" in line:
            inside = True
            continue
        if inside and line[:1] not in ("", " ", "\t"):
            name = line.split(":", 1)[0].strip()
            kind = "1011-keepalive" if "1011" in line and "keepalive" in line else "other"
            out[f"{name if _LABEL.match(name) else 'unparsed'} {kind}"] += 1
            inside = False
    return out, inside


def pattern_counts(text: str, pattern: str) -> dict[str, int]:
    out = Counter(m.group(1) for m in re.finditer(pattern, text))
    return {(k if _LABEL.match(k) else "unparsed"): v for k, v in sorted(out.items())}


def tegra_extremes(path: Path) -> dict[str, int] | None:
    """Min free RAM (total less used) and peak VDD_IN over the sampler's log: the memory-power-budget row."""
    samples = []
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = _TEGRA.search(line)
                if m:
                    used, total, mw = map(int, m.groups())
                    samples.append((total - used, mw))
    except OSError:
        return None
    if not samples:
        return None
    return {"samples": len(samples), "min_free_ram_mib": min(s[0] for s in samples),
            "peak_vdd_in_mw": max(s[1] for s in samples)}


def class_counts(db: Path, since: float) -> dict[str, Any] | None:
    """Finished chat calls since `since`, per class, state and reason. Read-only; embeddings left out."""
    if not db.exists():
        return None
    marks = ",".join("?" * len(TERMINAL))
    with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5.0)) as con:
        rows = con.execute(f"SELECT cls, state, COALESCE(reason, ''), count(*) FROM sched_v1 WHERE enqueued >= ? "
                           f"AND cls != 'embed' AND state IN ({marks}) GROUP BY 1, 2, 3", (since, *TERMINAL)).fetchall()
    out: dict[str, Any] = {}
    for cls, state, reason, n in rows:
        entry = out.setdefault(str(cls), {"states": {}, "reasons": {}})
        entry["states"][state] = entry["states"].get(state, 0) + n
        if reason:
            label = f"{state} {reason if _LABEL.match(str(reason)) else 'other'}"
            entry["reasons"][label] = entry["reasons"].get(label, 0) + n
    return out


def unit_state(host: Host, unit: str) -> dict[str, Any]:
    out = host.sh(["systemctl", "--user", "show", "-p", "ActiveState,NRestarts,MainPID", unit]).stdout
    props = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    n, pid = props.get("NRestarts", ""), props.get("MainPID", "")
    return {"active": props.get("ActiveState"), "nrestarts": int(n) if n.isdigit() else None,
            "pid": int(pid) if pid.isdigit() and pid != "0" else None}


def env_has(host: Host, pid: int | None, line: str) -> bool | None:
    """Whether a process's environment holds this exact line. Only the answer leaves this function."""
    if not pid:
        return None
    try:
        return line.encode() in (host.proc / str(pid) / "environ").read_bytes().split(b"\0")
    except OSError:
        return None


def served_model(host: Host, pid: int | None) -> str | None:
    """The file name the server loaded, from its command line."""
    if not pid:
        return None
    try:
        args = (host.proc / str(pid) / "cmdline").read_bytes().split(b"\0")
    except OSError:
        return None
    for i, arg in enumerate(args[:-1]):
        if arg in (b"--model", b"-m"):
            return Path(args[i + 1].decode(errors="replace")).name
    return None


def mem_available_mib(host: Host) -> int | None:
    try:
        for line in (host.proc / "meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def roll_status(host: Host, window: Window) -> str:
    try:
        text = (host.dir(window) / "roll.log").read_text(errors="replace")
    except OSError:
        text = ""
    if "[rolling-restart] done" in text:
        return "done"
    state = host.sh(["systemctl", "--user", "is-active", f"noema-{window.name}-roll"]).stdout.strip()
    return "running" if state in ("active", "activating") else "failed"


def change_time(host: Host, window: Window, state: dict[str, Any], roll: str | None) -> float | None:
    """When the change took effect: the end of the flag's roll, or the swapped server's first health check."""
    if window.kind == "swap":
        return state.get("changed_at")
    if roll != "done":
        return None
    try:
        return (host.dir(window) / "roll.log").stat().st_mtime
    except OSError:
        return None


def scheduler_summary(host: Host) -> dict[str, Any]:
    done = host.sh([host.py, "-m", "noema_orin.inference_scheduler", "summary", "--root",
                    host.home / "noema-players", "--window-s", "900"])
    try:
        return json.loads(done.stdout)
    except (ValueError, TypeError):
        return {"status": "UNPARSED", "rc": getattr(done, "returncode", None)}


def stop_reason(window: Window, rec: dict[str, Any]) -> str | None:
    """D-178's stop rules, over one reading. None when the window carries on."""
    rollback = rec.get("rollback")
    if rollback == "incomplete":
        return "rollback_incomplete"
    if rollback:  # running, done, or given up after MAX_ROLLBACK_ATTEMPTS: nothing more to start
        return None
    units = rec.get("units") or {}
    if any(isinstance(u.get("nrestarts"), int) and u["nrestarts"] >= STOP_NRESTARTS for u in units.values()):
        return "restart_loop"
    if window.kind == "flag" and rec.get("roll") == "failed":
        return "roll_failed"
    if window.kind == "swap":
        server = rec.get("server") or {}
        if server.get("active") != "active" or server.get("nrestarts") or server.get("same_pid") is False:
            return "server_restarted"
        mem = rec.get("mem_available_mib")
        if isinstance(mem, int) and mem < MEM_FLOOR_MIB:
            return "mem_below_floor"
    turn = (((rec.get("since_change") or {}).get("turn") or {}).get("states")) or {}
    finished = sum(turn.values())
    missed = turn.get("DEADLINE_MISSED", 0)
    if finished >= STOP_MIN_TURN and missed / finished > max(STOP_TURN_SHARE, 2 * FLAG1_TURN_SHARE):
        return "turn_deadline_misses"
    return None


def rollback_state(host: Host, window: Window) -> str | None:
    """None before any rollback; "running"; the last attempt's result; or "gave_up" after the last allowed attempt."""
    unit = f"noema-{window.name}-rollback"
    if host.sh(["systemctl", "--user", "is-active", unit]).stdout.strip() in ("active", "activating"):
        return "running"
    rb = _read_json(host.dir(window) / "rollback.json")
    if not rb:
        return None
    last = (rb.get("last") or {}).get("result")
    if last == "incomplete" and len(rb.get("attempts") or []) >= MAX_ROLLBACK_ATTEMPTS:
        return "gave_up"
    return last


def reading(host: Host, window: Window, *, final: bool = False, persist: bool = True) -> dict[str, Any]:
    """One reading. Log counts are cumulative since the start's marks; with `persist` the cursors move on."""
    d = host.dir(window)
    state = _read_json(d / "state.json") or {}
    counts = _read_json(d / "counts.json") or {}
    now = host.now()
    rec: dict[str, Any] = {"ts": _iso(now), "window": window.name, "final": final, "units": {}}
    marks = state.get("marks") or {}
    for unit in RESIDENTS:
        st = unit_state(host, unit)
        was = counts.get(unit) or {"cursor": {"offset": int(marks.get(unit, 0)), "rotated_mtime": None}}
        data, cursor = read_new(host.logs / f"{unit}.log", was.get("cursor") or {})
        text = data.decode(errors="replace")
        shapes, inside = traceback_shapes(text, bool(was.get("inside")))
        tracebacks = Counter(was.get("tracebacks") or {})
        tracebacks.update(shapes)
        entry: dict[str, Any] = {"active": st["active"], "nrestarts": st["nrestarts"],
                                 "tracebacks": dict(sorted(tracebacks.items()))}
        counts[unit] = {"cursor": cursor, "inside": inside, "tracebacks": entry["tracebacks"]}
        if window.kind == "flag":
            entry["env_flag_on"] = env_has(host, st["pid"], f"{window.key}=1")
        if window.log_pattern and unit != "noema-maint-patrol":
            session = Counter(was.get("session_counts") or {})
            session.update(pattern_counts(text, window.log_pattern))
            entry["session_counts"] = counts[unit]["session_counts"] = dict(sorted(session.items()))
        rec["units"][unit] = entry
    if persist and d.exists():
        _write_json(d / "counts.json", counts)
    server = unit_state(host, SERVER_UNIT)
    want = state.get("server_pid")
    rec["server"] = {"active": server["active"], "nrestarts": server["nrestarts"],
                     "model": served_model(host, server["pid"]),
                     "same_pid": (server["pid"] == want) if want else None}
    if window.kind == "swap":
        rec["server"]["env_swap"] = all(env_has(host, server["pid"], line) for line in swap_env_text(host.home)
                                        .splitlines()[1:])
    rec["mem_available_mib"] = mem_available_mib(host)
    roll = roll_status(host, window) if window.kind == "flag" else None
    if roll:
        rec["roll"] = roll
    since = change_time(host, window, state, roll)
    rec["since_change_s"] = round(now - since) if since else None
    rec["since_change"] = class_counts(host.db, since) if since else None
    rec["summary_15m"] = scheduler_summary(host)
    rec["tegrastats"] = tegra_extremes(host.dir(window) / "tegrastats")
    rec["rollback"] = rollback_state(host, window)
    rec["stop"] = stop_reason(window, rec)
    return rec


# ---- commands -------------------------------------------------------------------------------------------------------

def _roll_running(host: Host) -> bool:
    return host.sh(["pgrep", "-f", "rolling-restar[t]"]).returncode == 0


def _units_of(host: Host, pattern: str, *, active_only: bool = False) -> list[str]:
    which = ["--state=active"] if active_only else ["--all"]
    out = host.sh(["systemctl", "--user", "list-units", *which, "--plain", "--no-legend", pattern]).stdout
    return [line.split()[0] for line in out.splitlines() if line.strip()]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def precheck(host: Host, window: Window) -> list[str]:
    """Read-only. Every reason not to start, or none."""
    problems = []
    if _roll_running(host):
        problems.append("a rolling restart is running")
    for unit in (*RESIDENTS, SERVER_UNIT):
        if host.sh(["systemctl", "--user", "is-active", unit]).stdout.strip() != "active":
            problems.append(f"{unit} is not active")
    if host.dir(window).exists():
        problems.append(f"{host.dir(window)} exists: a window ran under this name; move it aside first")
    if _units_of(host, f"noema-{window.name}-*"):
        problems.append(f"units named noema-{window.name}-* are loaded: stop them first (an elapsed timer too)")
    # A window is running while its reader's timer is: rollback and the end both stop it (#337's end.sh too).
    others = _units_of(host, "noema-*-read.timer", active_only=True)
    if others:
        problems.append("another window is running (one live change at a time): " + " ".join(sorted(others)))
    mem = mem_available_mib(host)
    if mem is not None and mem < MEM_FLOOR_MIB:
        problems.append(f"MemAvailable {mem} MiB is under the {MEM_FLOOR_MIB} MiB floor")
    if window.kind == "flag":
        try:
            flag_on(host.runtime.read_text(encoding="utf-8"), window.key)
        except (OSError, WindowError) as exc:
            problems.append(f"{host.runtime.name}: {exc if isinstance(exc, WindowError) else type(exc).__name__}")
    else:
        if host.swap_env.exists():
            problems.append(f"{host.swap_env.name} exists: the server already reads an override")
        try:
            if host.candidate.stat().st_size != SWAP_BYTES or _sha256(host.candidate) != SWAP_SHA256:
                problems.append(f"{SWAP_GGUF} is not the approved file (size or sha256)")
        except OSError:
            problems.append(f"{SWAP_GGUF} is missing from models/cand")
    return problems


def _stop_window_units(host: Host, window: Window) -> None:
    for unit in ("read.timer", "end.timer", "tegra.service"):
        host.sh(["systemctl", "--user", "stop", f"noema-{window.name}-{unit}"])


def _start_failed(host: Host, window: Window, what: str, rc: Any) -> int:
    _write_json(host.dir(window) / "start-failed.json", {"ts": _iso(host.now()), "failed": what, "rc": rc})
    print(f"not started: {what} failed (exit {rc}). The override is as it was; move {host.dir(window)} aside to retry")
    return 1


def cmd_start(host: Host, window: Window, *, apply: bool, script: Path) -> int:
    problems = precheck(host, window)
    for p in problems:
        print("not ready:", p)
    if problems:
        return 1
    change = f"{window.key}=1 in {host.runtime.name}" if window.kind == "flag" else f"{host.swap_env.name}: {SWAP_GGUF}"
    print(f"ready: {window.name} turns on {change}, then {'one rolling restart' if window.kind == 'flag' else 'one server restart'}")
    if not apply:
        print("dry run: nothing changed. Add --apply to start the window.")
        return 0
    now = host.now()
    ts, d = _stamp(now), host.dir(window)
    d.mkdir(parents=True)
    copy = d / "v1_window.py"
    shutil.copy2(script, copy)
    marks, counts = {}, {}
    for unit in RESIDENTS:
        log = host.logs / f"{unit}.log"
        try:
            marks[unit] = log.stat().st_size
        except OSError:
            marks[unit] = 0
        counts[unit] = {"cursor": {"offset": marks[unit], "rotated_mtime": rotated_mtime(log)}}
    state = {"window": window.name, "started": _iso(now), "started_at": now, "end_at": _iso(now + WINDOW_S),
             "marks": marks, "server_pid": unit_state(host, SERVER_UNIT)["pid"]}
    _write_json(d / "state.json", state)
    _write_json(d / "counts.json", counts)

    # The watchers come first, and each must exist before anything changes: a window never runs unwatched.
    run = ["systemd-run", "--user", "--quiet"]
    py = [host.py, "-I", copy]
    end = datetime.fromtimestamp(now + WINDOW_S, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    watchers = [
        ("the sampler", [*run, f"--unit=noema-{window.name}-tegra", "--collect", "-p", f"RuntimeMaxSec={WINDOW_S + 7200}",
                         "tegrastats", "--interval", "10000", "--logfile", d / "tegrastats"]),
        ("the reader", [*run, f"--unit=noema-{window.name}-read", "-p", "MemoryMax=400M", "-p", "Nice=10",
                        "--on-active=1h", "--on-unit-active=1h", *py, "read", window.name]),
        ("the end", [*run, f"--unit=noema-{window.name}-end", f"--on-calendar={end}", *py, "end", window.name]),
    ]
    for what, argv in watchers:
        rc = host.sh(argv).returncode
        if rc != 0:
            _stop_window_units(host, window)
            return _start_failed(host, window, what, rc)

    host.backups.mkdir(parents=True, exist_ok=True)
    if window.kind == "flag":
        backup = host.backups / f"runtime-overrides.{ts}.env"
        shutil.copy2(host.runtime, backup)
        _replace_text(host.runtime, flag_on(host.runtime.read_text(encoding="utf-8"), window.key))
        log = d / "roll.log"
        rc = host.sh([*run, f"--unit=noema-{window.name}-roll", "--collect", "-p", f"StandardOutput=append:{log}",
                      "-p", f"StandardError=append:{log}", "bash", "-c",
                      f"cd {host.src} && exec deploy/rolling-restart.sh --apply"]).returncode
        if rc != 0:  # no process took the flag: put the file back as it was
            _replace_text(host.runtime, backup.read_text(encoding="utf-8"))
            _stop_window_units(host, window)
            return _start_failed(host, window, "the roll", rc)
        print(f"started {window.name} at {state['started']}; the roll runs as noema-{window.name}-roll, log {log}")
    else:
        host.swap_env.write_text(swap_env_text(host.home), encoding="utf-8")
        host.swap_env.chmod(0o600)
        host.sh(["systemctl", "--user", "restart", SERVER_UNIT], timeout=300)
        waited = 0
        while not host.healthy() and waited < HEALTH_S:
            host.sleep(5)
            waited += 5
        if not host.healthy():
            print(f"the server was not healthy within {HEALTH_S} s: rolling back")
            return 1 if cmd_rollback(host, window, "swap_not_healthy") == 0 else 2
        server = unit_state(host, SERVER_UNIT)
        state.update(changed_at=host.now(), server_pid=server["pid"], served_model=served_model(host, server["pid"]))
        _write_json(d / "state.json", state)
        print(f"started swap at {state['started']}; the server serves {state['served_model']}")
    print(f"ends at {state['end_at']} (noema-{window.name}-end.timer); readings hourly in {d / 'readings.jsonl'}")
    return 0


def _rollback_unit(host: Host, window: Window, reason: str) -> None:
    copy = host.dir(window) / "v1_window.py"
    host.sh(["systemd-run", "--user", "--quiet", f"--unit=noema-{window.name}-rollback", "--collect",
             host.py, "-I", copy, "rollback", window.name, "--reason", reason])


def cmd_read(host: Host, window: Window, *, final: bool = False, dry: bool = False) -> dict[str, Any]:
    rec = reading(host, window, final=final, persist=not dry)
    if dry:
        print(json.dumps(rec, sort_keys=True))
        return rec
    with (host.dir(window) / "readings.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")
    if rec["stop"]:
        _rollback_unit(host, window, rec["stop"])
    return rec


def cmd_end(host: Host, window: Window) -> int:
    """The +24 h end. A final reading; a stop rule there still rolls back. A clean window keeps its change on."""
    host.sh(["systemctl", "--user", "stop", f"noema-{window.name}-read.timer"])
    rec = cmd_read(host, window, final=True)
    host.sh(["systemctl", "--user", "stop", f"noema-{window.name}-tegra.service"])
    rollback = rec.get("rollback")
    change = ("stays_on" if not rec["stop"] and not rollback else
              "rolled_back" if rollback in ROLLED_BACK else
              "rollback_gave_up" if rollback == "gave_up" else "rolling_back")
    _write_json(host.dir(window) / "end.json", {"ts": _iso(host.now()), "stop": rec["stop"], "change": change})
    return 0


def _flag_still_on(host: Host, window: Window) -> int:
    """How many resident processes still carry the flag line in their environment."""
    return sum(1 for unit in RESIDENTS if env_has(host, unit_state(host, unit)["pid"], f"{window.key}=1"))


def cmd_rollback(host: Host, window: Window, reason: str) -> int:
    """Turn the change off and roll (D-140). It judges by the running processes as well as the file, so a roll that
    stopped partway is resumed on the next try. Every attempt is kept; the watchers stop only once it is all off."""
    d = host.dir(window)
    d.mkdir(parents=True, exist_ok=True)
    prior = (_read_json(d / "rollback.json") or {}).get("attempts") or []
    attempt: dict[str, Any] = {"attempt": len(prior) + 1, "ts_start": _iso(host.now()), "reason": reason}
    ts = _stamp(host.now())
    if window.kind == "flag":
        new, changed = flag_off(host.runtime.read_text(encoding="utf-8"), window.key)
        if not changed and not _flag_still_on(host, window):
            attempt["result"] = "already_off"
        else:
            waited = 0
            while _roll_running(host) and waited < 1800:
                host.sleep(30)
                waited += 30
            if changed:
                host.backups.mkdir(parents=True, exist_ok=True)
                shutil.copy2(host.runtime, host.backups / f"runtime-overrides.{ts}.env")
                _replace_text(host.runtime, new)
            done = host.sh(["bash", "-c", f"cd {host.src} && exec deploy/rolling-restart.sh --apply"], timeout=3600)
            out = (done.stdout or "") + (done.stderr or "")
            (d / f"rollback-roll.{attempt['attempt']}.log").write_text(out, encoding="utf-8")
            still = _flag_still_on(host, window)
            rolled = "[rolling-restart] done" in out
            attempt.update(result="flag_off" if rolled and not still else "incomplete", roll_exit=done.returncode,
                           took_a_turn=out.count("took a turn"), roll_done=rolled, still_on=still)
    else:
        serving = served_model(host, unit_state(host, SERVER_UNIT)["pid"]) == SWAP_GGUF
        if not host.swap_env.exists() and not serving:
            attempt["result"] = "already_off"
        else:
            if host.swap_env.exists():
                host.swap_env.rename(host.swap_env.with_name(f"{host.swap_env.name}.rolledback.{ts}"))
            host.sh(["systemctl", "--user", "restart", SERVER_UNIT], timeout=300)
            waited = 0
            while not host.healthy() and waited < HEALTH_S:
                host.sleep(5)
                waited += 5
            model = served_model(host, unit_state(host, SERVER_UNIT)["pid"])
            healthy = host.healthy()
            attempt.update(result="server_back" if healthy and model != SWAP_GGUF else "incomplete",
                           server_healthy=healthy, model=model)
    attempt["ts_end"] = _iso(host.now())
    _write_json(d / "rollback.json", {"attempts": [*prior, attempt], "last": attempt})
    if attempt["result"] in ROLLED_BACK:
        _stop_window_units(host, window)
    print(json.dumps(attempt, sort_keys=True))
    return 0 if attempt["result"] in ROLLED_BACK else 1


def cmd_summary(host: Host, window: Window) -> dict[str, Any]:
    d = host.dir(window)
    readings = []
    try:
        for line in (d / "readings.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                readings.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    state = _read_json(d / "state.json") or {}
    rows = []
    for r in readings:
        since = r.get("since_change") or {}
        shapes: Counter = Counter()
        for u in (r.get("units") or {}).values():
            shapes.update(u.get("tracebacks") or {})
        rows.append({"ts": r.get("ts"), "final": r.get("final"), "stop": r.get("stop"), "roll": r.get("roll"),
                     "rollback": r.get("rollback"),
                     "since_change_s": r.get("since_change_s"), "turn": (since.get("turn") or {}).get("states"),
                     "measure": since.get(window.measure_class) if window.measure_class else None,
                     "mem_available_mib": r.get("mem_available_mib"),
                     "max_nrestarts": max([u.get("nrestarts") or 0 for u in (r.get("units") or {}).values()] or [0]),
                     "env_flag_on": sum(1 for u in (r.get("units") or {}).values() if u.get("env_flag_on")),
                     "server": r.get("server"), "tracebacks": dict(sorted(shapes.items()))})
    out = {"window": window.name, "kind": window.kind, "key": window.key or None,
           "started": state.get("started"), "end_at": state.get("end_at"),
           "served_model": state.get("served_model"), "readings": len(readings),
           "stops": [r["stop"] for r in rows if r["stop"]], "per_reading": rows,
           "last": readings[-1] if readings else None,
           "rollback": _read_json(d / "rollback.json"), "end": _read_json(d / "end.json"),
           "start_failed": _read_json(d / "start-failed.json")}
    print(json.dumps(out, indent=1, sort_keys=True))
    return out


def main(argv: list[str] | None = None, *, host: Host | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("start", "read", "rollback", "end", "summary"):
        p = sub.add_parser(name)
        p.add_argument("window", choices=sorted(WINDOWS))
        if name == "start":
            p.add_argument("--apply", action="store_true")
        if name == "read":
            p.add_argument("--final", action="store_true")
            p.add_argument("--dry", action="store_true", help="print the reading; append nothing, roll back nothing")
        if name == "rollback":
            p.add_argument("--reason", required=True)
    args = parser.parse_args(argv)
    host = host or Host()
    window = WINDOWS[args.window]
    if args.cmd == "start":
        return cmd_start(host, window, apply=args.apply, script=Path(__file__).resolve())
    if args.cmd == "read":
        cmd_read(host, window, final=args.final, dry=args.dry)
        return 0
    if args.cmd == "rollback":
        return cmd_rollback(host, window, args.reason)
    if args.cmd == "end":
        return cmd_end(host, window)
    cmd_summary(host, window)
    return 0


if __name__ == "__main__":
    sys.exit(main())
