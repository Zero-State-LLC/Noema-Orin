#!/usr/bin/env python3
"""#337's native run (D-142): one reading, appended to readings.jsonl as one JSON line.

Read-only, except that a D-142 stop rule starts the end unit (noema-337-end.service):
  1. receipts-summary used_pct >= 90;
  2. a stuck fail-closed hold: chat calls requested but none DONE over the summary's 15-minute
     window (residents totals, which leave embeddings out), confirmed by two receipts-summary
     reads 2 minutes apart with held == 1 both times and every other count unchanged.
Only aggregates are written: state counts, shares and per-member call counts.
"""
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
PY = str(HOME / "noema-players/.venv/bin/python")
ROOT = str(HOME / "noema-players")
OUT = HOME / "noema-native-337" / "readings.jsonl"


def run(*args):
    p = subprocess.run([PY, "-m", "noema_orin.inference_scheduler", *args, "--root", ROOT],
                       capture_output=True, text=True, timeout=120)
    try:
        return p.returncode, json.loads(p.stdout)
    except ValueError:
        return p.returncode, {"status": "UNPARSED", "stderr_lines": len(p.stderr.splitlines())}


def receipts():
    return run("receipts-summary", "--limit", "100000")


UNITS = ["noema-player@m0%d" % i for i in range(1, 7)] + ["noema-maint-patrol"]


def unit_health():
    """Per unit: active state, NRestarts and Traceback lines since the start's log marks (counts only)."""
    marks = {}
    try:
        for line in Path((HOME / "noema-native-337" / "marks").read_text().strip()).read_text().splitlines():
            name, off = line.split()
            marks[name] = int(off)
    except (OSError, ValueError):
        pass
    out = {}
    for u in UNITS:
        show = subprocess.run(["systemctl", "--user", "show", "-p", "ActiveState,NRestarts", u],
                              capture_output=True, text=True).stdout
        props = dict(line.split("=", 1) for line in show.splitlines() if "=" in line)
        log = HOME / "noema-players" / "logs" / (u + ".log")
        tb, rotated = None, False
        try:
            size, off = log.stat().st_size, marks.get(u, 0)
            if size < off:
                off, rotated = 0, True
            with log.open("rb") as f:
                f.seek(off)
                tb = f.read().count(b"Traceback")
        except OSError:
            pass
        n = props.get("NRestarts", "")
        out[u] = {"active": props.get("ActiveState"), "nrestarts": int(n) if n.isdigit() else None,
                  "tracebacks_since_mark": tb, "log_rotated": rotated}
    return out


def main():
    final = "--final" in sys.argv
    dry = "--dry" in sys.argv  # print the record; never append, never start the end unit
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rc, rs = receipts()
    _, sm = run("summary", "--window-s", "900")
    res = sm.get("residents") or {}
    requested = sum(int(v.get("requested", 0)) for v in res.values())
    done = sum(int(v.get("done", 0)) for v in res.values())
    units = unit_health()
    rec = {"ts": now, "final": final, "receipts_rc": rc, "receipts": rs, "chat_15m": {"requested": requested, "done": done},
           "units": units, "summary": sm}
    stop = None
    if isinstance(rs.get("used_pct"), (int, float)) and rs["used_pct"] >= 90:
        stop = "used_pct_ge_90"
    elif any(isinstance(u.get("nrestarts"), int) and u["nrestarts"] >= 2 for u in units.values()):
        stop = "restart_loop"
    elif requested > 0 and done == 0 and not final and not dry:
        time.sleep(120)
        rc2, rs2 = receipts()
        rec["confirm"] = {"receipts_rc": rc2, "receipts": rs2}
        keys = [k for k in rs if k not in ("held",)]
        same = all(rs.get(k) == rs2.get(k) for k in keys)
        if rs.get("held") == 1 and rs2.get("held") == 1 and same:
            stop = "stuck_hold"
        else:
            rec["note"] = "chat requested with none DONE, not a stuck hold (held %s then %s)" % (rs.get("held"), rs2.get("held"))
    rec["stop"] = stop
    if dry:
        print(json.dumps(rec, sort_keys=True))
        return 0
    with OUT.open("a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")
    if stop and not final:
        subprocess.run(["systemctl", "--user", "start", "--no-block", "noema-337-end.service"], check=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
