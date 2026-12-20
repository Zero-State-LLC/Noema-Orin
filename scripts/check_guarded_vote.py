"""Exercise reviewed local draft revisions, without contacting a hosted world."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

FIXTURE = Path(__file__).resolve().with_name("guarded_vote")


def revision(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError("supply a full reviewed commit ID")
    return value


def check_compatibility(main, candidate):
    for key in ("world_id", "genesis_id", "official_client"):
        if (
            not main["hosted_live"][key]
            or candidate["hosted_live"][key] != main["hosted_live"][key]
        ):
            raise ValueError(f"hosted identity mismatch: {key}")
    pin = main["client_ci_pin"]
    if main["hosted_live"]["official_client"] != "noema-client==" + pin["version"]:
        raise ValueError("release and CI client versions differ")
    for key in ("version", "commit"):
        if pin[key] != candidate["client_ci_pin"][key]:
            raise ValueError(f"client CI mismatch: {key}")
    return revision(pin["commit"])


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def extract(repo, sha, destination, *paths):
    if (
        git(repo, "rev-parse", "--verify", revision(sha) + "^{commit}").decode().strip()
        != sha
    ):
        raise ValueError("expected a commit, not a tag")
    archive = destination.with_suffix(".zip")
    subprocess.run(
        [
            "git",
            "-C",
            repo,
            "archive",
            "--format=zip",
            "-o",
            archive,
            sha,
            "--",
            *paths,
        ],
        check=True,
    )
    with ZipFile(archive) as files:
        files.extractall(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root", type=Path, help="parent of Noema, Noema-Orin and noema-client clones"
    )
    for name in ("baseline", "worker", "resident", "sdk"):
        parser.add_argument("--" + name, type=revision, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    engine = root / "Noema"
    sdk = root / "noema-client"
    pins = [
        json.loads(git(engine, "show", sha + ":spec-compat.json"))
        for sha in (args.baseline, args.worker)
    ]
    released = check_compatibility(*pins)
    lock = "workers/noema/package-lock.json"
    expected = git(engine, "show", args.worker + ":" + lock)
    if expected != (engine / lock).read_bytes():
        raise ValueError("install the candidate Worker lock in an isolated checkout")
    modules = engine / "workers/noema/node_modules"
    if not (modules / ".bin/vitest").is_file():
        raise ValueError("run npm ci in workers/noema first")
    with tempfile.TemporaryDirectory(prefix="guarded-vote-") as tmp:
        stage = Path(tmp).resolve()
        extract(
            engine, args.worker, stage / "worker", "spec-compat.json", "workers/noema"
        )
        extract(root / "Noema-Orin", args.resident, stage / "resident", "src")
        extract(sdk, args.sdk, stage / "sdk", "src")
        extract(sdk, released, stage / "release", "src")
        worker = stage / "worker/workers/noema"
        (worker / "node_modules").symlink_to(modules, target_is_directory=True)
        shutil.copyfile(FIXTURE / "vote.test.ts", worker / "test/suite-vote.test.ts")
        sources = [
            FIXTURE / "vote.py",
            FIXTURE / "vote.test.ts",
            worker / "package-lock.json",
            worker / "test/current-vote.test.ts",
            worker / "test/agent-http-do-fixture.ts",
        ]
        manifest = {
            k: getattr(args, k) for k in ("baseline", "worker", "resident", "sdk")
        }
        manifest["released_sdk"] = released
        manifest["sha256"] = {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources
        }
        print(json.dumps(manifest, sort_keys=True), flush=True)

        def paths(which):
            return os.pathsep.join(
                str(stage / slot / "src") for slot in ("resident", which)
            )

        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(stage),
            "PROBE_PY": sys.executable,
            "PROBE_FILE": str(FIXTURE / "vote.py"),
            "OLD_PATH": paths("release"),
            "NEW_PATH": paths("sdk"),
        }
        subprocess.run(
            [
                modules / ".bin/vitest",
                "run",
                "test/suite-vote.test.ts",
                "test/current-vote.test.ts",
                "--maxWorkers=1",
            ],
            cwd=worker,
            env=env,
            check=True,
            timeout=150,
        )


if __name__ == "__main__":
    main()
