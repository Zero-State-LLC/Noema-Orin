#!/usr/bin/env python3
"""Read-only Controller token expiry check for the start of every session (O4, D-193).

Prints days left per env file from each token's `exp` claim. It never prints a token, never
logs in, never mints, and never writes to the Orin.

Sources (all three by default; pick with --source):
  mac     the Mac's copies, ~/.config/noema-orin/*.env, read in this process (exact `exp`)
  orin    the Orin's installed watchdog, run once over `ssh -4 -o BatchMode=yes orin`. Only its
          JSON line comes back (file, player id, days left); no token leaves the Orin
  record  deploy/token-expiry.json, the earliest expiry written at the last re-mint, so a
          machine with neither of the above still gets an answer

Live sources (mac, orin) decide the verdict; the record is used only when neither answers.
Disagreements between sources are printed as drift.

Exit 0 all fresh, 1 re-mint due (within --warn-days), 2 expired or unreadable, 3 nothing readable.

After a re-mint, refresh the record from the Mac copies and commit it:
  python3 scripts/token_expiry.py --write-record --decision D-NNN
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from noema_orin.token_watch import check as check_env_dir  # noqa: E402

DAY = 86400
CONF = Path.home() / ".config" / "noema-orin"
RECORD = ROOT / "deploy" / "token-expiry.json"
ORIN_COMMAND = "~/noema-players/.venv/bin/python -m noema_orin.token_watch --warn-days {warn}"
SOURCES = ("mac", "orin", "record")
RANK = {"OK": 0, "WARN": 1, "EXPIRED": 2, "UNREADABLE": 2}
# The Orin's watchdog rounds days to 0.1 (2.4 h), so smaller gaps are not drift.
DAYS_TOLERANCE = 0.15
RECORD_TOLERANCE_S = 3600
REMINT_STEPS = (
    "  python3 ~/.config/noema-orin/admin_login.py",
    "  python3 deploy/remint-tokens.py --apply",
    "  python3 scripts/token_expiry.py --write-record --decision D-NNN   # then commit the record",
)


def utc(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def shown(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ts))


def parse_iso(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def status_for(days: float, warn_days: float) -> str:
    return "EXPIRED" if days <= 0 else "WARN" if days <= warn_days else "OK"


def read_mac(directory: Path, warn_days: float, now: float) -> tuple[str, list[dict]]:
    if not directory.is_dir():
        return "absent", []
    _, rows = check_env_dir(directory, warn_days, now=now)
    if not rows:
        return "absent", []
    out = []
    for r in rows:
        row = {"source": "mac", "file": r["file"], "status": r["status"]}
        if "days_left" in r:
            exp = parse_iso(r["expires_utc"])
            row.update(subject=r.get("subject"), days_left=round((exp - now) / DAY, 1), exp=exp)
        out.append(row)
    return "ok", out


def orin_argv(host: str, warn_days: float) -> list[str]:
    return ["ssh", "-4", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host,
            ORIN_COMMAND.format(warn=warn_days)]


def read_orin(host: str, warn_days: float, now: float, run=subprocess.run) -> tuple[str, list[dict]]:
    try:
        proc = run(orin_argv(host, warn_days), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                   timeout=60)
    except subprocess.TimeoutExpired:
        return "timeout", []
    except OSError as exc:
        return f"ssh not runnable ({exc.__class__.__name__})", []
    # The watchdog exits 1 or 2 when it has something to say; those are readings, not failures.
    # stderr is never echoed: it is not ours to print.
    if proc.returncode not in (0, 1, 2):
        return f"ssh exit {proc.returncode}", []
    lines = [line for line in proc.stdout.splitlines() if line.startswith("{")]
    try:
        rows = json.loads(lines[-1])["token_watch"]
    except (IndexError, KeyError, TypeError, ValueError):
        return "unparsable output", []
    out = []
    for r in rows:
        row = {"source": "orin", "file": str(r.get("file")), "status": str(r.get("status"))}
        if isinstance(r.get("days_left"), (int, float)):
            row.update(subject=r.get("subject"), days_left=float(r["days_left"]))
            if isinstance(r.get("expires_utc"), str):
                row["exp"] = parse_iso(r["expires_utc"])
        out.append(row)
    return "ok", out


def read_record(path: Path, warn_days: float, now: float) -> tuple[str, list[dict]]:
    try:
        exp = parse_iso(json.loads(path.read_text())["expires_utc"])
    except FileNotFoundError:
        return "absent", []
    except (KeyError, TypeError, ValueError):
        return "unparsable", []
    days = round((exp - now) / DAY, 1)
    return "ok", [{"source": "record", "file": path.name, "days_left": days, "exp": exp,
                   "status": status_for(days, warn_days)}]


def find_drift(rows: list[dict]) -> list[str]:
    drift = []
    mac = {r["file"]: r for r in rows if r["source"] == "mac" and "days_left" in r}
    orin = {r["file"]: r for r in rows if r["source"] == "orin" and "days_left" in r}
    for name in sorted(mac.keys() & orin.keys()):
        gap = orin[name]["days_left"] - mac[name]["days_left"]
        if abs(gap) > DAYS_TOLERANCE:
            drift.append(f"{name}: the Orin's token has {orin[name]['days_left']} days, the Mac copy "
                         f"{mac[name]['days_left']}. The Orin runs its own copy.")
    record = next((r for r in rows if r["source"] == "record"), None)
    if record:
        if mac:
            earliest = min(r["exp"] for r in mac.values())
            if abs(earliest - record["exp"]) > RECORD_TOLERANCE_S:
                drift.append(f"record says {utc(record['exp'])}, the Mac copies {utc(earliest)}: "
                             "refresh it with --write-record and commit it.")
        elif orin:
            days = min(r["days_left"] for r in orin.values())
            if abs(days - record["days_left"]) > DAYS_TOLERANCE:
                drift.append(f"record says {record['days_left']} days, the Orin {days}: "
                             "refresh it with --write-record on the Mac and commit it.")
    return drift


def summarize(rows: list[dict], sources: dict, warn_days: float, now: float) -> dict:
    live = [r for r in rows if r["source"] != "record"]
    basis = live or [r for r in rows if r["source"] == "record"]
    summary = {"checked_utc": utc(now), "sources": sources, "warn_days": warn_days,
               "basis": "live" if live else "record" if basis else "none",
               "readings": [{k: v for k, v in r.items() if k != "exp"} |
                            ({"expires_utc": utc(r["exp"])} if "exp" in r else {}) for r in rows],
               "drift": find_drift(rows)}
    if not basis:
        return summary | {"status": "NOT_COMPUTABLE", "exit": 3}
    status = max((r["status"] for r in basis), key=lambda s: RANK.get(s, 2))
    timed = [r for r in basis if "days_left" in r]
    if timed:
        days = min(r["days_left"] for r in timed)
        # Prefer an exact `exp`; the Orin's older watchdog gives days only.
        exps = [r["exp"] for r in timed if "exp" in r] or [now + days * DAY]
        earliest = min(exps)
        summary |= {"days_left": days, "earliest_expires_utc": utc(earliest),
                    "window_opens_utc": utc(earliest - warn_days * DAY)}
    return summary | {"status": status, "exit": RANK.get(status, 2)}


def render(summary: dict) -> str:
    lines = ["Controller token expiry, read-only (no token is printed)"]
    for r in summary["readings"]:
        when = r["expires_utc"].replace("T", " ")[:16] + " UTC" if "expires_utc" in r else ""
        days = f"{r['days_left']:.1f} d" if "days_left" in r else ""
        lines.append(f"  {r['source']:<6} {r['file']:<18} {str(r.get('subject') or ''):<28} {when:<20} "
                     f"{days:>8}  {r['status']}")
    for name, state in summary["sources"].items():
        if state != "ok":
            lines.append(f"  {name:<6} {state}")
    for line in summary["drift"]:
        lines.append(f"DRIFT: {line}")
    status = summary["status"]
    if status == "NOT_COMPUTABLE":
        lines.append("NOT_COMPUTABLE: no Mac copies, the Orin did not answer, and no record. "
                     "Read the expiry in FACTS.md and say it was not checked.")
        return "\n".join(lines)
    basis = " (from the record only; no live source answered)" if summary["basis"] == "record" else ""
    if "earliest_expires_utc" in summary:
        earliest = parse_iso(summary["earliest_expires_utc"])
        lines.append(f"Earliest expiry {shown(earliest)}, {summary['days_left']:.1f} days{basis}. "
                     f"The re-mint window opens {shown(parse_iso(summary['window_opens_utc']))}.")
    if status == "OK":
        lines.append("OK: nothing to do before the window opens.")
    elif status in ("WARN", "EXPIRED"):
        head = ("EXPIRED: Controllers restart-loop on NOT_AUTHORIZED until the re-mint." if status == "EXPIRED"
                else "RE-MINT DUE.")
        lines.append(f"{head} It uses the Admin path, so it needs the owner's yes, asked once. "
                     "Then, on the Mac, from main:")
        lines.extend(REMINT_STEPS)
    else:
        lines.append("UNREADABLE: a NOEMA_TOKEN line has no readable `exp`. Check the file's key names only.")
    return "\n".join(lines)


def write_record(path: Path, rows: list[dict], decision: str, now: float) -> str:
    mac = [r for r in rows if r["source"] == "mac"]
    if not mac or any("exp" not in r for r in mac):
        raise ValueError("needs every Mac copy to have a readable exp")
    record = {"expires_utc": utc(min(r["exp"] for r in mac)), "files": len(mac), "decision": decision,
              "recorded_utc": utc(now),
              "note": "Earliest exp of the Controller tokens, from the Mac copies. No token is kept here. "
                      "Refresh after each re-mint: scripts/token_expiry.py --write-record (D-193)."}
    path.write_text(json.dumps(record, indent=2) + "\n")
    return record["expires_utc"]


def main(argv: list[str] | None = None, run=subprocess.run) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", action="append", choices=SOURCES, help="repeat to pick; default all three")
    ap.add_argument("--dir", type=Path, default=CONF, help="the Mac copies")
    ap.add_argument("--host", default="orin")
    ap.add_argument("--record", type=Path, default=RECORD)
    ap.add_argument("--warn-days", type=float, default=7)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--now", type=float, help=argparse.SUPPRESS)
    ap.add_argument("--write-record", action="store_true", help="write the Mac copies' earliest exp to --record")
    ap.add_argument("--decision", help="the D-NNN of the re-mint, with --write-record")
    ns = ap.parse_args(argv)
    if ns.write_record and not ns.decision:
        ap.error("--write-record needs --decision D-NNN")
    now = time.time() if ns.now is None else ns.now

    if ns.write_record:
        _, rows = read_mac(ns.dir, ns.warn_days, now)
        try:
            print(f"recorded earliest expiry {write_record(ns.record, rows, ns.decision, now)} in {ns.record}")
        except ValueError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 2
        return 0

    wanted = ns.source or list(SOURCES)
    sources, rows = {}, []
    if "mac" in wanted:
        sources["mac"], got = read_mac(ns.dir, ns.warn_days, now)
        rows += got
    if "orin" in wanted:
        sources["orin"], got = read_orin(ns.host, ns.warn_days, now, run=run)
        rows += got
    if "record" in wanted:
        sources["record"], got = read_record(ns.record, ns.warn_days, now)
        rows += got
    summary = summarize(rows, sources, ns.warn_days, now)
    print(json.dumps(summary) if ns.json else render(summary))
    return summary["exit"]


if __name__ == "__main__":
    sys.exit(main())
