#!/usr/bin/env python3
"""Re-mint Orin controller tokens (slice S9). Operator Mac only; needs a fresh Admin session.

  1. python3 ~/.config/noema-orin/admin_login.py      # writes ~/.config/noema-orin/admin.jwt (1h)
  2. python3 deploy/remint-tokens.py                   # dry run: shows member -> handle, no network
  3. python3 deploy/remint-tokens.py --apply           # mints 30-day tokens, swaps the token line on both copies
  4. ssh orin ~/noema-orin-src/deploy/rolling-restart.sh --apply

Units in a restart loop pick the new token up on their next automatic restart (RestartSec), so
step 4 is needed only for units that are still running on the old token.

Handles come from the current token's `sub` (player.<handle>), so identities never change.
Tokens are never printed and never put on a command line.

Each copy keeps every line but `NOEMA_TOKEN=`. The Orin's copies hold lines the Mac's do not
(inference mode, local model and embedder URLs, per-unit flags), so the Orin copy is patched in
place over ssh, after a 0600 backup in `~/backups/`, and is never overwritten from the Mac.
"""

import argparse
import base64
import json
import os
import shlex
import subprocess
import sys
import urllib.request
from pathlib import Path

CONF = Path.home() / ".config" / "noema-orin"
SERVER = "https://noema.guru"
TOKEN_PREFIX = "NOEMA_TOKEN="
# Cloudflare in front of the server refuses Python's default User-Agent (HTTP 403, error 1010)
# before the request reaches the app. admin_login.py sends the same one.
USER_AGENT = "noema-orin-ops/1"

# Runs on the Orin as `python3 -I -c REMOTE_PATCH <file name>`, with the new token on stdin.
# It keeps the same rules as replace_token_line(); tests run it against a scratch HOME.
REMOTE_PATCH = r'''
import os, sys, time
from pathlib import Path
name = sys.argv[1]
if "/" in name or not name.endswith(".env"):
    sys.exit("refused: bad file name")
token = sys.stdin.read().strip()
if not token or "\n" in token:
    sys.exit("refused: no token on stdin")
home = Path.home()
path = home / ".config" / "noema-orin" / name
text = path.read_text()
lines = text.splitlines()
hits = [i for i, line in enumerate(lines) if line.startswith("NOEMA_TOKEN=")]
if len(hits) != 1:
    sys.exit(f"refused: {name} has {len(hits)} NOEMA_TOKEN lines")
lines[hits[0]] = "NOEMA_TOKEN=" + token
backups = home / "backups"
backups.mkdir(exist_ok=True)
stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
backup = backups / f"{name}.{stamp}.pre-remint"
fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(text)
tmp = path.with_name(path.name + ".tmp")
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write("\n".join(lines) + "\n")
    f.flush()
    os.fsync(f.fileno())
os.chmod(tmp, 0o600)
os.replace(tmp, path)
print(f"patched {name}; kept {len(lines) - 1} other lines; backup {backup.name}")
'''


def handle_of(env: Path) -> str | None:
    values = dict(line.split("=", 1) for line in env.read_text().splitlines() if "=" in line)
    parts = values.get("NOEMA_TOKEN", "").strip().split(".")
    if len(parts) != 3:
        return None
    data = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    sub = data.get("player_id") or data.get("sub") or ""
    return sub.removeprefix("player.") or None


def replace_token_line(text: str, token: str) -> str:
    """Swap the one NOEMA_TOKEN line for `token`, keeping every other line in place."""
    if not token or "\n" in token:
        raise ValueError("token must be one non-empty line")
    lines = text.splitlines()
    hits = [i for i, line in enumerate(lines) if line.startswith(TOKEN_PREFIX)]
    if len(hits) != 1:
        raise ValueError(f"expected one {TOKEN_PREFIX} line, found {len(hits)}")
    lines[hits[0]] = TOKEN_PREFIX + token
    return "\n".join(lines) + "\n"


def write_private(path: Path, text: str) -> None:
    tmp = path.with_suffix(".env.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def remote_patch_argv(host: str, name: str) -> list[str]:
    """The ssh command that patches the Orin copy. The token goes on stdin, never in argv."""
    remote = f"python3 -I -c {shlex.quote(REMOTE_PATCH)} {shlex.quote(name)}"
    return ["ssh", "-4", "-o", "BatchMode=yes", "-o", "ConnectTimeout=30", host, remote]


def patch_remote(host: str, name: str, token: str) -> str:
    proc = subprocess.run(remote_patch_argv(host, name), input=token + "\n", text=True,
                          capture_output=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"Orin patch of {name} failed: {proc.stderr.strip() or proc.returncode}")
    return proc.stdout.strip()


def mint(admin_jwt: str, handle: str, days: int) -> str:
    req = urllib.request.Request(SERVER + "/v1/admin/controller-token", method="POST",
                                 data=json.dumps({"handle": handle, "controller_type": "agent",
                                                  "expires_in": days * 86400}).encode(),
                                 headers={"authorization": f"Bearer {admin_jwt}", "content-type": "application/json",
                                          "user-agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        token = json.loads(resp.read().decode()).get("access_token")
    if not token:
        raise RuntimeError(f"no access_token for {handle}")
    return token


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--only", nargs="*", help="env names, e.g. m01 maint")
    ap.add_argument("--host", default="orin")
    ns = ap.parse_args()
    envs = [p for p in sorted(CONF.glob("*.env")) if p.stem != "memory-sync" and (not ns.only or p.stem in ns.only)]
    plan = [(p, handle_of(p)) for p in envs]
    for p, h in plan:
        print(f"{'mint' if ns.apply else 'would mint'} {p.stem} -> player.{h} ({ns.days}d)")
    if not ns.apply:
        return 0
    admin_jwt = (CONF / "admin.jwt").read_text().strip()
    for p, h in plan:
        if not h:
            print(f"skip {p.stem}: no current handle", file=sys.stderr)
            continue
        token = mint(admin_jwt, h, ns.days)
        # The Orin first: if its patch fails, the Mac copy still names the token the Orin runs.
        print(patch_remote(ns.host, p.name, token))
        write_private(p, replace_token_line(p.read_text(), token))
        print(f"minted {p.stem}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
