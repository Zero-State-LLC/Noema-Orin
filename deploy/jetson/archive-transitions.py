#!/usr/bin/env python3
"""Copy rotated transition-log segments and the goal planner's capped logs to an NVMe archive (D-157, D-158).

Each Controller keeps only its newest `NOEMA_TRANSITION_LOG_KEEP` (32) gzip segments in `mind/`, so
older rows are deleted after three to six days. This copies every rotated segment
(`transitions-NNNNNN.jsonl.gz`, never the live file or a `.part`) into `<archive>/<member>/`.

- **Never deletes or overwrites.** A name that is already archived is skipped when its size and mtime
  match, or its bytes do. A reused name with new bytes (a member whose mind was reset) is kept apart as
  `transitions-NNNNNN.<sha256[:12]>.jsonl.gz`.
- **Private.** Directories 0700, files 0600. The archive must sit outside the players tree, so nothing
  that globs `mind/` (readers, memory sync) ever sees it, and it never leaves the device.
- **Verified.** Each copy is hashed while written, re-read and compared before it takes its final name.
- **Bounded.** Stops before a copy would leave less than `--min-free-gb` free. One run at a time (flock).
- **Standalone.** Stdlib only, so it runs without the `noema_orin` package or a deploy.

The goal planner's private logs (`goal_boundaries.jsonl`, `goal_proposals.jsonl`) are capped in place: past the cap
the writer keeps only its newest half (`goal_planner._append_bounded`). The archive keeps every complete line, in order:
it appends what follows the last line it archived (`<name>.last` holds that line's sha256), or the whole file when
that line is gone, since a trim only ever drops a prefix. A torn last line waits for the next run.

It prints one JSON line of counts; no row content.
"""
from __future__ import annotations

import argparse
import errno
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import time
from pathlib import Path

SEGMENT_RE = re.compile(r"^transitions-(\d{6})\.jsonl\.gz$")
MEMBER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
CHUNK = 1 << 20
OUTCOMES = ("copied", "kept_apart", "already", "vanished", "skipped")
BOUNDED_LOGS = ("goal_boundaries.jsonl", "goal_proposals.jsonl")  # goal_planner.BOUNDARY_LOG, LOG_NAME


class LowSpace(Exception):
    pass


class ArchiveLock:
    """Non-blocking exclusive lock on `<archive>/.lock`; `__enter__` returns whether it was taken."""

    def __init__(self, archive_root: Path):
        self.path = Path(archive_root) / ".lock"
        self.fd: int | None = None

    def __enter__(self) -> bool:
        _private_dir(self.path.parent)
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EWOULDBLOCK, errno.EAGAIN):
                os.close(self.fd)
                self.fd = None
                return False
            raise
        return True

    def __exit__(self, *exc) -> None:
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None


def _private_dir(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_fd(fd: int) -> str:
    digest = hashlib.sha256()
    os.lseek(fd, 0, os.SEEK_SET)
    while True:
        block = os.read(fd, CHUNK)
        if not block:
            break
        digest.update(block)
    os.lseek(fd, 0, os.SEEK_SET)
    return digest.hexdigest()


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def copy_segment(src: Path, dest_dir: Path, *, min_free_bytes: int = 0) -> str:
    """Archive one segment into `dest_dir`; return one of OUTCOMES. Raises LowSpace before writing."""
    try:
        fd_in = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return "vanished"  # pruned between the listing and the open
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return "skipped"  # a symlink is never a segment this fleet wrote
        raise
    try:
        info = os.fstat(fd_in)
        if not stat.S_ISREG(info.st_mode):
            return "skipped"
        dest = dest_dir / src.name
        outcome = "copied"
        if os.path.lexists(dest):
            have = os.lstat(dest)
            if have.st_size == info.st_size and have.st_mtime_ns == info.st_mtime_ns:
                return "already"
            source_digest = _sha256_fd(fd_in)
            if have.st_size == info.st_size and _sha256_path(dest) == source_digest:
                return "already"
            match = SEGMENT_RE.match(src.name)
            dest = dest_dir / f"transitions-{match.group(1)}.{source_digest[:12]}.jsonl.gz"
            if os.path.lexists(dest):
                return "already"
            outcome = "kept_apart"
        if shutil.disk_usage(dest_dir).free - info.st_size < min_free_bytes:
            raise LowSpace(str(dest_dir))
        part = dest_dir / (dest.name + ".part")
        written = hashlib.sha256()
        fd_out = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd_out, 0o600)
            os.lseek(fd_in, 0, os.SEEK_SET)
            while True:
                block = os.read(fd_in, CHUNK)
                if not block:
                    break
                written.update(block)
                view = memoryview(block)
                while view:
                    view = view[os.write(fd_out, view):]
            os.fsync(fd_out)
        finally:
            os.close(fd_out)
        try:
            if _sha256_path(part) != written.hexdigest() or os.path.getsize(part) != info.st_size:
                raise OSError(errno.EIO, "archived copy does not match what was read", str(part))
            os.utime(part, ns=(info.st_atime_ns, info.st_mtime_ns))
            try:
                os.link(part, dest)  # takes the final name only if nothing holds it: never overwrites
            except FileExistsError:
                return "already"
        finally:
            try:
                os.unlink(part)
            except FileNotFoundError:
                pass
        _fsync_dir(dest_dir)
        return outcome
    finally:
        os.close(fd_in)


def _line_digest(line: bytes) -> str:
    return hashlib.sha256(line).hexdigest()


def append_new_lines(src: Path, dest_dir: Path, *, min_free_bytes: int = 0) -> int:
    """Append the complete lines of a capped log that the archive does not hold yet. Returns how many."""
    try:
        fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return 0
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return 0
        raise
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            return 0
        lines = handle.read().splitlines(keepends=True)
    if lines and not lines[-1].endswith(b"\n"):
        lines.pop()  # the writer is mid-line
    marker = dest_dir / (src.name + ".last")
    try:
        last = marker.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        last = ""
    start = 0
    if last:
        for index in range(len(lines) - 1, -1, -1):
            if _line_digest(lines[index]) == last:
                start = index + 1
                break
    new = lines[start:]
    if not new:
        return 0
    payload = b"".join(new)
    if shutil.disk_usage(dest_dir).free - len(payload) < min_free_bytes:
        raise LowSpace(str(dest_dir))
    out = os.open(dest_dir / src.name, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(out, 0o600)
        view = memoryview(payload)
        while view:
            view = view[os.write(out, view):]
        os.fsync(out)
    finally:
        os.close(out)
    # Lines first, then the marker: a crash in between repeats a batch on the next run but never loses one.
    tmp = marker.with_name(marker.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, (_line_digest(new[-1]) + "\n").encode("ascii"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, marker)
    _fsync_dir(dest_dir)
    return len(new)


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def archive(players: Path, archive_root: Path, *, min_free_bytes: int) -> dict:
    """Archive every member's rotated segments and capped goal logs. Returns a counts-only report."""
    players = Path(players).expanduser().resolve()
    archive_root = Path(archive_root).expanduser().resolve()
    if _inside(archive_root, players) or _inside(players, archive_root):
        raise ValueError(f"the archive must sit outside the players tree: {archive_root}")
    report = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "status": "ok", "members": {},
              "logs": {}, "totals": {**dict.fromkeys(OUTCOMES, 0), "lines": 0}}
    with ArchiveLock(archive_root) as held:
        if not held:
            report["status"] = "busy"
            return report
        members = sorted(p for p in players.iterdir()
                         if MEMBER_RE.match(p.name) and not p.is_symlink() and (p / "mind").is_dir())
        try:
            for member in members:
                counts = dict.fromkeys(OUTCOMES, 0)
                report["members"][member.name] = counts
                lines = report["logs"][member.name] = dict.fromkeys(BOUNDED_LOGS, 0)
                mind = member / "mind"
                segments = sorted(p for p in mind.iterdir() if SEGMENT_RE.match(p.name))
                logs = [name for name in BOUNDED_LOGS if os.path.lexists(mind / name)]
                if not segments and not logs:
                    continue
                dest_dir = archive_root / member.name
                _private_dir(dest_dir)
                for name in logs:
                    lines[name] = append_new_lines(mind / name, dest_dir, min_free_bytes=min_free_bytes)
                    report["totals"]["lines"] += lines[name]
                for segment in segments:
                    outcome = copy_segment(segment, dest_dir, min_free_bytes=min_free_bytes)
                    counts[outcome] += 1
                    report["totals"][outcome] += 1
        except LowSpace:
            report["status"] = "low_space"
    report["free_gb"] = round(shutil.disk_usage(archive_root).free / (1 << 30), 1)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--players", default="~/noema-players", help="the fleet root holding <member>/mind/")
    parser.add_argument("--archive", default="~/noema-archive/transitions", help="archive root, outside --players")
    parser.add_argument("--min-free-gb", type=float, default=20.0, help="stop before free space drops below this")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        report = archive(Path(args.players), Path(args.archive), min_free_bytes=int(args.min_free_gb * (1 << 30)))
    except ValueError as exc:
        print(json.dumps({"status": "refused", "error": str(exc)}), flush=True)
        return 2
    print(json.dumps(report, sort_keys=True), flush=True)
    return 3 if report["status"] == "low_space" else 0


if __name__ == "__main__":
    sys.exit(main())
