#!/usr/bin/env python3
"""The T-9 bake-off window (#402, D-140, D-153) as one detached job on the Orin.

`start --apply` hands the batch to a transient systemd user unit. The unit, not an ssh session, owns the window:
it ends after 2 h at most, and its `ExecStopPost` runs `close` however the batch ends (done, failed, timed out,
killed). `close` restores the clocks and starts exactly the units `open` stopped. Runbook: T9-BAKEOFF-WINDOW.md.

  check [--hash]     read-only: is everything ready? --hash also reads both candidate files (3.6 GB)
  selftest           a 2 s unit that stops nothing: proves ExecStopPost runs after a timeout, with sudo and systemctl
  start [--apply] [--runs A,B]   check with hashes, then launch; without --apply it only prints the command.
                     --runs does only the named runs, in the batch's order, under a limit sized to them (D-175)
  verify RUN_DIR     after the window: every resident took a fresh turn, and the clocks are dynamic again
  summary RUN_DIR    the aggregates that may leave the Orin (OPERATIONS.md section 4)
  run | close RUN_DIR   what the unit itself calls; `close` is safe to run by hand, and to run again
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]  # the harness copy; its src/ shadows the installed package for our children
HOME = Path.home()
PY = HOME / "noema-players" / ".venv" / "bin" / "python"
SERVER = HOME / "llama.cpp" / "build" / "bin" / "llama-server"
BENCH = ROOT / "scripts" / "benchmark_inference_backends.py"
LOGS = HOME / "noema-players" / "logs"
BASE_DIR = HOME / "noema-bakeoff"
UNIT = "noema-t9-window"
PORT = 8091
URL = f"http://127.0.0.1:{PORT}"

# The llama-server first: the residents call it. Embeddings (:8082), maint-patrol and the dashboard stay up.
RESIDENT_SERVER = "noema-llama-server"
PAUSED = (RESIDENT_SERVER, *(f"noema-player@m0{i}" for i in range(1, 7)))

BASE = HOME / "models" / "Qwen2.5-3B-Instruct-Q4_K_M.gguf"
CAND = HOME / "models" / "cand"
APPROVED = {  # D-140: name -> (bytes, sha256)
    "Qwen3-4B-Instruct-2507-Q4_K_M.gguf":
        (2_497_281_120, "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"),
    "Qwen3-1.7B-Q4_K_M.gguf":
        (1_107_409_472, "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897"),
}

WINDOW_S = 7200        # the approved window, at most
HEALTH_S = 180         # a candidate loads its model
LIVE_TIMEOUT_S = 200   # 12 requests of 10 s and 2 of 5 s, at worst
MAX_CASES = 90         # held-out goal cases per candidate, shared by the members
GOAL_TIMEOUT_S = 15    # per case; the live planner's own bound
SERVER_TIMEOUT_S = 1800
NSYS_S = 300
OVERHEAD_S = 500       # bounds a run without its goal cases: load, live benchmark, stop (and the profile)

RESIDENT_FLAGS = ("-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "--cache-ram", "1024", "--cache-reuse", "256")


class WindowError(RuntimeError):
    """A step failed: the batch stops here and the unit's ExecStopPost closes the window."""


@dataclass(frozen=True)
class Run:
    name: str
    gguf: Path
    flags: tuple[str, ...]
    goal: bool = False
    max_clocks: bool = False
    nsys: bool = False


RUNS = (
    Run("base-fa-on", BASE, RESIDENT_FLAGS, goal=True),       # the resident config, flash attention set explicitly
    Run("base-fa-off", BASE, ("-fa", "off")),                 # f16 KV: a quantized V cache needs flash attention
    Run("base-clocks-max", BASE, RESIDENT_FLAGS, max_clocks=True),
    # Qwen3-1.7B thinks by default on this build and would spend the 400-token goal budget on it.
    Run("qwen3-4b", CAND / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", (*RESIDENT_FLAGS, "--reasoning", "off"), goal=True),
    Run("qwen3-1.7b", CAND / "Qwen3-1.7B-Q4_K_M.gguf", (*RESIDENT_FLAGS, "--reasoning", "off"), goal=True),
    Run("base-nsys", BASE, RESIDENT_FLAGS, nsys=True),
)


def _sh(argv: list[Any], *, timeout: float = 150.0) -> Any:
    return subprocess.run([str(a) for a in argv], capture_output=True, text=True, timeout=timeout, check=False)


def _try(sh: Callable[..., Any], argv: list[Any]) -> bool:
    try:
        return sh(argv).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _must(sh: Callable[..., Any], argv: list[Any]) -> Any:
    try:
        done = sh(argv)
    except (OSError, subprocess.SubprocessError) as exc:
        raise WindowError(f"{argv[0]}: {type(exc).__name__}") from None
    if done.returncode != 0:
        raise WindowError(f"{shlex.join(map(str, argv[:4]))}: exit {done.returncode}")
    return done


def _say(text: str) -> None:
    print(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), text, flush=True)


def _write(path: Path, value: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(value, fh, indent=1, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    tmp.replace(path)


def _port_open(port: int = PORT) -> bool:
    with socket.socket() as s:
        s.settimeout(1.0)
        return s.connect_ex(("127.0.0.1", port)) == 0


# ---------------------------------------------------------------------------- open and close


def open_window(run_dir: Path, *, sh: Callable[..., Any] = _sh) -> None:
    _must(sh, ["sudo", "-n", "jetson_clocks", "--store", run_dir / "clocks-before.conf"])
    up = [u for u in PAUSED if _try(sh, ["systemctl", "--user", "is-active", u])]
    _write(run_dir / "stopped.json", up)  # before the first stop: `close` starts exactly these
    _must(sh, ["systemctl", "--user", "stop", *up])
    _say(f"window open: stopped {len(up)} units")


def close_window(run_dir: Path, *, sh: Callable[..., Any] = _sh, sleep: Callable[[float], None] = time.sleep) -> int:
    """Give back the clocks and the residents. No step's failure skips the next one."""
    try:
        stopped = json.loads((run_dir / "stopped.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stopped = None
    clocks = run_dir / "clocks-before.conf"
    restored = _try(sh, ["sudo", "-n", "jetson_clocks", "--restore", clocks]) if clocks.exists() else None
    if stopped is None:
        _say("nothing was stopped; no unit to start")
        return 0 if restored is not False else 1
    marks = {}
    for unit in stopped:
        try:
            marks[unit] = (LOGS / f"{unit}.log").stat().st_size
        except OSError:
            marks[unit] = 0
    down = [u for u in PAUSED if u in stopped]
    for attempt in range(3):
        if attempt:
            sleep(5.0)
        for unit in down:
            _try(sh, ["systemctl", "--user", "start", unit])
        down = [u for u in down if not _try(sh, ["systemctl", "--user", "is-active", u])]
        if not down:
            break
    _write(run_dir / "close.json", {"clocks_restored": restored, "started": stopped, "not_active": down,
                                    "log_marks": marks, "closed_at": time.time()})
    _say(f"window closed: clocks_restored={restored} not_active={down}")
    return 1 if down or restored is False else 0


# ---------------------------------------------------------------------------- the batch


def server_command(run_dir: Path, run: Run) -> list[Any]:
    server = [SERVER, "-m", run.gguf, "--host", "127.0.0.1", "--port", str(PORT), "--n-gpu-layers", "99",
              "--ctx-size", "4096", "--parallel", "1", "--metrics", *run.flags]
    if run.nsys:  # --duration ends the server and writes the report; the wrapper's 2 s grace is too short for that
        server = ["nsys", "profile", "--trace=cuda,osrt", "--sample=none", "--cpuctxsw=none", f"--duration={NSYS_S}",
                  "--output", run_dir / run.name, *server]
    return [PY, "-m", "noema_orin.llama_terminal_receipt", "--candidate-slot", f"cand-bake-{run.name}",
            "--timeout", str(SERVER_TIMEOUT_S), "--receipt-out", run_dir / f"{run.name}.receipt.json", "--", *server]


def live_command(run: Run) -> list[Any]:
    return [PY, BENCH, "--mode", "live", "--llama-url", f"{URL}/v1", "--llama-model", run.name, "--rounds", "2"]


def goal_command(run: Run) -> list[Any]:
    return [PY, BENCH, "--mode", "goal-replay", "--goal-policy", "endpoint", "--goal-url", f"{URL}/v1",
            "--goal-model", run.name, "--goal-timeout", str(GOAL_TIMEOUT_S), "--max-cases", str(MAX_CASES)]


def _env() -> dict[str, str]:
    return {**os.environ, "PYTHONPATH": str(ROOT / "src")}


def _to_file(argv: list[Any], out: Path, *, timeout: float) -> None:
    with out.open("w", encoding="utf-8") as fh, out.with_suffix(".err").open("w", encoding="utf-8") as err:
        try:
            code = subprocess.run([str(a) for a in argv], stdout=fh, stderr=err, env=_env(), timeout=timeout,
                                  check=False).returncode
        except (OSError, subprocess.SubprocessError) as exc:
            raise WindowError(f"{out.name}: {type(exc).__name__}") from None
    if code != 0:
        raise WindowError(f"{out.name}: exit {code}")


def _wait_healthy(server: subprocess.Popen, *, limit_s: float) -> None:
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise WindowError(f"the candidate server ended before it was healthy: exit {server.returncode}")
        try:
            with urllib.request.urlopen(f"{URL}/health", timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except OSError:
            pass
        time.sleep(1.0)
    raise WindowError(f"the candidate server was not healthy in {limit_s:.0f} s")


def _end(proc: subprocess.Popen | None, *, grace_s: float = 15.0) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=grace_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _samplers(run_dir: Path, run: Run, wrapper_pid: int) -> list[subprocess.Popen]:
    out = [subprocess.Popen(["tegrastats", "--interval", "1000", "--logfile", str(run_dir / f"{run.name}.tegrastats")],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)]
    # The wrapper's own child: the embedding server is a `llama-server` too.
    found = _sh(["pgrep", "-P", wrapper_pid, "-x", "llama-server"]).stdout.split()
    if found:  # D-144, read-only
        with (run_dir / f"{run.name}.stall.jsonl").open("w", encoding="utf-8") as fh:
            out.append(subprocess.Popen([str(PY), "-m", "noema_orin.stall_measures", "sample", "--interval-s", "5",
                                         "--pid", found[0]], stdout=fh, stderr=subprocess.DEVNULL, env=_env()))
    return out


def run_one(run_dir: Path, run: Run, *, health_s: float = HEALTH_S) -> None:
    if _port_open():
        raise WindowError(f"port {PORT} is in use")
    _say(f"{run.name}: start")
    samplers: list[subprocess.Popen] = []
    with (run_dir / f"{run.name}.wrapper.json").open("w", encoding="utf-8") as fh:
        server = subprocess.Popen([str(a) for a in server_command(run_dir, run)], stdout=fh,
                                  stderr=subprocess.STDOUT, env=_env())
    try:
        _wait_healthy(server, limit_s=health_s)
        samplers = _samplers(run_dir, run, server.pid)
        _to_file(live_command(run), run_dir / f"{run.name}.json", timeout=LIVE_TIMEOUT_S)
        if run.goal:
            _to_file(goal_command(run), run_dir / f"{run.name}.goal.json",
                     timeout=MAX_CASES * GOAL_TIMEOUT_S + 30)
        if run.nsys:
            server.wait(timeout=NSYS_S + 120)
    except subprocess.TimeoutExpired:
        raise WindowError(f"{run.name}: the profile did not end") from None
    finally:
        for proc in (*samplers, server):
            _end(proc)
    if run.nsys:
        report = run_dir / f"{run.name}.nsys-rep"
        _must(_sh, ["nsys", "stats", "--report", "cuda_gpu_kern_sum,cuda_api_sum", "--format", "csv",
                    "--output", run_dir / run.name, report])
    _say(f"{run.name}: done")


def select_runs(names: str | None) -> tuple[Run, ...]:
    """The runs to do, in the batch's order: all of `RUNS`, or those named, comma-separated (D-175)."""
    wanted = [n.strip() for n in (names or "").split(",") if n.strip()]
    if not wanted:
        return RUNS
    if unknown := sorted(set(wanted) - {r.name for r in RUNS}):
        raise WindowError(f"unknown run: {', '.join(unknown)}")
    return tuple(r for r in RUNS if r.name in wanted)


def window_limit(runs: tuple[Run, ...]) -> int:
    """RuntimeMaxSec for these runs: each one's worst case, one more OVERHEAD_S for open and close, at most WINDOW_S."""
    worst = sum(OVERHEAD_S + (MAX_CASES * GOAL_TIMEOUT_S + 30 if r.goal else 0) for r in runs) + OVERHEAD_S
    return min(WINDOW_S, worst)


def run_window(run_dir: Path, *, sh: Callable[..., Any] = _sh, runs: tuple[Run, ...] = RUNS) -> None:
    open_window(run_dir, sh=sh)
    for run in runs:
        if run.max_clocks:
            _must(sh, ["sudo", "-n", "jetson_clocks"])
        run_one(run_dir, run)
        if run.max_clocks:
            _must(sh, ["sudo", "-n", "jetson_clocks", "--restore", run_dir / "clocks-before.conf"])
    _say("batch done")


# ---------------------------------------------------------------------------- launch


def launch_command(run_dir: Path, *, unit: str = UNIT, limit_s: int | None = None, main: list[Any] | None = None,
                   post: list[Any] | None = None, runs: tuple[Run, ...] = RUNS) -> list[str]:
    script = Path(__file__).resolve()
    subset = [] if tuple(runs) == RUNS else ["--runs", ",".join(r.name for r in runs)]
    main = main or [PY, script, "run", run_dir, *subset]
    limit_s = window_limit(tuple(runs)) if limit_s is None else limit_s
    post = post or [PY, script, "close", run_dir]
    log = run_dir / "window.log"
    return ["systemd-run", "--user", f"--unit={unit}", "--collect",
            "-p", f"RuntimeMaxSec={limit_s}",
            "-p", "TimeoutStopSec=180",  # also bounds `close` itself
            "-p", f"ExecStopPost={shlex.join(map(str, post))}",
            "-p", f"StandardOutput=append:{log}", "-p", f"StandardError=append:{log}",
            *map(str, main)]


def check(*, hash_files: bool = False, sh: Callable[..., Any] = _sh) -> list[str]:
    bad: list[str] = []
    for name, (size, digest) in APPROVED.items():
        path = CAND / name
        if not path.is_file() or path.stat().st_size != size:
            bad.append(f"{name}: missing or not {size} bytes")
        elif hash_files:
            with path.open("rb") as fh:
                if hashlib.file_digest(fh, "sha256").hexdigest() != digest:
                    bad.append(f"{name}: sha256 differs; delete it and never run it")
    bad += [f"{p}: not readable" for p in (BASE, SERVER, PY, BENCH) if not os.access(p, os.R_OK)]
    bad += [f"{t}: not on PATH" for t in ("nsys", "tegrastats", "jetson_clocks", "systemd-run", "pgrep")
            if not shutil.which(t)]
    if not _try(sh, ["sudo", "-n", "true"]):
        bad.append("sudo needs a password")
    bad += [f"{u}: not active" for u in PAUSED if not _try(sh, ["systemctl", "--user", "is-active", u])]
    if _try(sh, ["systemctl", "--user", "is-active", UNIT]):
        bad.append(f"{UNIT} is already running")
    if _try(sh, ["pgrep", "-f", "[d]eploy/rolling-restart"]):
        bad.append("a rolling restart is running")
    if _port_open():
        bad.append(f"port {PORT} is in use")
    try:
        if "MAXN_SUPER" not in sh(["nvpmodel", "-q"]).stdout:
            bad.append("the power mode is not MAXN_SUPER")
    except (OSError, subprocess.SubprocessError):
        bad.append("the power mode is unreadable")
    if shutil.disk_usage(HOME).free < 10 * 1024 ** 3:
        bad.append("less than 10 GB free")
    sys.path.insert(0, str(ROOT / "src"))
    from noema_orin.jetson_telemetry import collect_jetson_telemetry

    if not isinstance(collect_jetson_telemetry(include_psi=False).get("vdd_in_mw"), (int, float)):
        bad.append("VDD_IN is unreadable, so every live report would be NOT_COMPUTABLE")
    return bad


def start(*, apply: bool, base: Path = BASE_DIR, sh: Callable[..., Any] = _sh, runs: tuple[Run, ...] = RUNS) -> int:
    problems = check(hash_files=apply)
    for p in problems:
        print("not ready:", p)
    run_dir = base / time.strftime("run-%Y%m%dT%H%M%SZ", time.gmtime())
    argv = launch_command(run_dir, runs=runs)
    if not apply:
        print("dry run; with --apply this would run:\n" + shlex.join(argv))
        return 1 if problems else 0
    if problems:
        return 1
    run_dir.mkdir(parents=True)
    _must(sh, argv)
    print(f"started {UNIT}; log {run_dir / 'window.log'}")
    return 0


def selftest(*, base: Path = BASE_DIR, sh: Callable[..., Any] = _sh) -> int:
    run_dir = base / time.strftime("selftest-%Y%m%dT%H%M%SZ", time.gmtime())
    run_dir.mkdir(parents=True)
    proof = run_dir / "stop-post-ran"
    post = f"sudo -n true && systemctl --user is-active {RESIDENT_SERVER} && touch {shlex.quote(str(proof))}"
    _must(sh, launch_command(run_dir, unit=f"{UNIT}-selftest", limit_s=2, main=["/usr/bin/sleep", "60"],
                             post=["/bin/sh", "-c", post]))
    for _ in range(20):
        if proof.exists():
            print("ok: systemd ended the unit at its limit, and ExecStopPost could use sudo and systemctl")
            return 0
        time.sleep(1.0)
    print("FAILED: ExecStopPost did not run, or could not use sudo and systemctl; do not open the window")
    return 1


# ---------------------------------------------------------------------------- after the window


def verify(run_dir: Path, *, sh: Callable[..., Any] = _sh, limit_s: float = 300.0) -> int:
    closed = json.loads((run_dir / "close.json").read_text(encoding="utf-8"))
    waiting = [u for u in closed["started"] if u.startswith("noema-player@")]
    deadline = time.monotonic() + limit_s
    while True:
        for unit in list(waiting):
            with (LOGS / f"{unit}.log").open("rb") as fh:
                mark = closed["log_marks"][unit]
                fh.seek(mark if mark <= os.fstat(fh.fileno()).st_size else 0)  # shorter than its mark: rotated since
                if b'"turn":' in fh.read():
                    waiting.remove(unit)
                    print(unit, "took a turn")
        if not waiting or time.monotonic() >= deadline:
            break
        time.sleep(5.0)
    dynamic = "GPU MinFreq=306000000" in sh(["sudo", "-n", "jetson_clocks", "--show"]).stdout
    print(f"no turn yet: {waiting}; clocks dynamic: {dynamic}; not active: {closed['not_active']}")
    return 0 if dynamic and not waiting and not closed["not_active"] else 1


_TEGRA = re.compile(r"RAM (\d+)/(\d+)MB .*?VDD_IN (\d+)mW")


def _json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def summarize(run_dir: Path) -> dict[str, Any]:
    sys.path.insert(0, str(ROOT / "src"))
    from noema_orin.replay_eval import hardware_summary

    runs: dict[str, Any] = {}
    for run in RUNS:
        receipt = _json(run_dir / f"{run.name}.receipt.json")
        if receipt is None:
            runs[run.name] = {"status": "NOT_COMPUTABLE", "reason": "did not run"}
            continue
        live = _json(run_dir / f"{run.name}.json") or {}
        tegra = [tuple(map(int, m.groups())) for line in _lines(run_dir / f"{run.name}.tegrastats")
                 if (m := _TEGRA.search(line))]
        stall = []
        for line in _lines(run_dir / f"{run.name}.stall.jsonl"):
            try:
                stall.append(json.loads(line))
            except ValueError:
                continue
        runs[run.name] = {
            "terminal_state": receipt.get("terminal_state"),
            "wall_time_ms": receipt.get("wall_time_ms"),
            "claim_label": live.get("claim_label"),
            "backends": live.get("backends"),
            "hardware_telemetry_by_backend": live.get("hardware_telemetry_by_backend"),
            "goal": _json(run_dir / f"{run.name}.goal.json"),
            "tegrastats": {"samples": len(tegra), "min_free_ram_mib": min(t - u for u, t, _ in tegra),
                           "peak_vdd_in_mw": max(w for _, _, w in tegra)} if tegra else None,
            "stall": hardware_summary([], mem_total_mib=7620.0, useful_outcomes=0, load=None,
                                      stall_samples=stall)["stall"],
        }
    closed = _json(run_dir / "close.json")
    return {"schema_version": 1, "run": run_dir.name, "runs": runs,
            "nsys_csv": sorted(p.name for p in run_dir.glob("base-nsys*.csv")),
            "close": {k: closed.get(k) for k in ("clocks_restored", "not_active")} if closed else None}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").add_argument("--hash", action="store_true")
    sub.add_parser("selftest")
    start_p = sub.add_parser("start")
    start_p.add_argument("--apply", action="store_true")
    start_p.add_argument("--runs", default=None, help="comma-separated run names; default: the whole batch")
    for name in ("run", "close", "verify", "summary"):
        one = sub.add_parser(name)
        one.add_argument("run_dir", type=Path)
        if name == "run":
            one.add_argument("--runs", default=None)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "check":
            problems = check(hash_files=args.hash)
            print("\n".join(f"not ready: {p}" for p in problems) or "ready")
            return 1 if problems else 0
        if args.cmd == "selftest":
            return selftest()
        if args.cmd == "start":
            return start(apply=args.apply, runs=select_runs(args.runs))
        if args.cmd == "run":
            run_window(args.run_dir, runs=select_runs(args.runs))
            return 0
        if args.cmd == "close":
            return close_window(args.run_dir)
        if args.cmd == "verify":
            return verify(args.run_dir)
        print(json.dumps(summarize(args.run_dir), sort_keys=True, allow_nan=False))
        return 0
    except WindowError as exc:
        _say(f"FAILED: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
