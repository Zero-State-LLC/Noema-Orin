"""Compare the real Orin menu against Noema's isolated material outcomes at D-160."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

from noema_orin import orin_adapter
from noema_orin.engine_rules import ENGINE_PIN
from noema_orin.roles import role_for

HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parent / "fixtures/engine-behavior.json"


def in_menu(observation):
    options = orin_adapter._options(observation, frozenset(role_for("custodian")["allow"]))
    return any(option["action"] == "REFINE" for option in options)


def summarize(rows):
    if not rows or len({row["case"] for row in rows}) != len(rows):
        raise ValueError("Expected a nonempty set of distinct engine cases")
    cases = {}
    for row in rows:
        name = row["case"]
        entry = {k: row[k] for k in ("command", "ok", "error", "after", "holdings", "unchanged")}
        if entry["command"] == "REFINE":
            obs = row["canonical"]
            entry["offered"] = any(a.get("available") is True for a in obs["affordances"])
            entry["menu"] = in_menu(obs)
        cases[name] = entry
    return cases


def record(cases):
    payload = json.dumps(cases, sort_keys=True, separators=(",", ":")).encode()
    return {"engine": ENGINE_PIN, "sha256": hashlib.sha256(payload).hexdigest(), "cases": cases}


def differences(expected, actual):
    cases = expected["cases"]
    metadata = record(cases)
    errors = [key for key in ("engine", "sha256") if metadata[key] != expected.get(key)]
    return errors + [name for name in sorted(cases.keys() | actual.keys())
                     if cases.get(name) != actual.get(name)]


def run_engine(repo, revision):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Expected a full lowercase engine commit")
    source = subprocess.check_output(["git", "-C", repo, "archive", revision, "workers/noema/src"])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(source)) as archive:
            for f in archive:
                if not f.isfile() or not f.name.endswith((".ts", ".js", ".json")):
                    continue
                relative = Path(f.name).relative_to("workers/noema/src")
                if ".." in relative.parts:
                    raise ValueError("Invalid engine archive path")
                target = root / "src" / relative
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(archive.extractfile(f).read())
        (root / "package.json").write_text('{"type":"module"}')
        shutil.copyfile(HERE / "engine_probe.mjs", root / "probe.mjs")
        output = subprocess.check_output(
            ["node", "--experimental-transform-types", "probe.mjs"],
            cwd=root, env={"PATH": str(Path(shutil.which("node")).parent)}, timeout=60,
        )
    return summarize(json.loads(output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("noema", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--candidate", metavar="SHA", help="Compare a reviewed local Worker commit")
    mode.add_argument("--write", action="store_true", help="Generate only from ENGINE_PIN")
    args = parser.parse_args()
    revision = args.candidate or ENGINE_PIN
    actual = run_engine(args.noema, revision)
    if args.write:
        FIXTURE.write_text(json.dumps(record(actual), sort_keys=True, indent=2) + "\n")
    errors = differences(json.loads(FIXTURE.read_bytes()), actual)
    if errors:
        raise SystemExit("OBSERVED Engine comparison differed in " + ", ".join(errors))
    print(f"OBSERVED {revision} matched {len(actual)} cases at {ENGINE_PIN}, SHA256 {record(actual)['sha256']}")


if __name__ == "__main__":
    main()
