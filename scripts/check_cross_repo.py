"""Verify D-160 engine excerpts and render Orin workflow pins from Noema's manifest."""
import argparse
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile

from noema_orin.engine_rules import ENGINE_PIN

ROOT = Path(__file__).resolve().parents[1]
SRC = "workers/noema/src/"
WORKFLOWS = {"ci.yml": (3, 2), "route-candidate.yml": (2, 1)}


def release(manifest):
    pin = manifest["client_ci_pin"]
    sha, version = pin["commit"], pin["version"]
    if (pin["repository"] != "https://github.com/Zero-State-LLC/noema-client"
            or not re.fullmatch(r"[a-f0-9]{40}", sha)
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
            or manifest["hosted_live"]["official_client"] != f"noema-client=={version}"):
        raise ValueError("Noema client_ci_pin is invalid or disagrees with hosted_live. Review before qualifying.")
    return sha, version


def render(file, text, sha, version):
    checkouts, assertions = WORKFLOWS[file]
    fields = [
        (r"(repository: Zero-State-LLC/noema-client\n +ref: )[a-f0-9]{40}$", sha, checkouts),
        (r'(test "\$\(git -C client-[a-z]+ rev-parse HEAD\)" = )[a-f0-9]{40}$', sha, checkouts),
        (r"(__version__ == ')[0-9.]+(?=')", version, assertions),
    ]
    if file == "ci.yml":
        fields.append((r"(^ +name: .*, (?:noema-)?client )[0-9.]+(?=\)$)", version, 2))
    for pattern, value, expected in fields:
        text, found = re.subn(pattern, lambda m: m[1] + value, text, flags=re.M)
        if found != expected:
            raise ValueError(f"{file}: expected {expected} fields matching {pattern}, found {found}")
    return text


def citations():
    rules = (ROOT / "src/noema_orin/engine_rules.py").read_text()
    return [(name, int(start), int(end or start)) for name, start, end in
            re.findall(r"([\w-]+\.ts):(\d+)(?:-(\d+))?", rules)]


def drift(pinned, current, spans):
    """Allow moves and indentation changes. Compare whole lines, including string literals."""
    if not spans:
        raise ValueError("No D-160 citations")
    sources = ["\n" + "\n".join(line.strip() for line in text.splitlines()) + "\n"
               for text in current.values()]
    changed = []
    for file, start, end in spans:
        lines = pinned.get(file, "").splitlines()
        label = f"{file}:{start}-{end}"
        if not 1 <= start <= end <= len(lines):
            raise ValueError(f"Invalid D-160 citation {label}")
        block = "\n".join(line.strip() for line in lines[start - 1:end])
        if not any(f"\n{block}\n" in source for source in sources):
            changed.append(label)
    return changed


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def worker(repo, ref):
    # Read committed Worker source only. Ignore untracked files and never run upstream code.
    data = git(repo, "archive", ref, SRC)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        return {item.name[len(SRC):]: archive.extractfile(item).read().decode()
                for item in archive if item.isfile() and item.name.endswith(".ts")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("noema", type=Path, help="Noema checkout containing ENGINE_PIN and the candidate HEAD")
    parser.add_argument("--write", action="store_true", help="regenerate client fields in both workflows")
    args = parser.parse_args()
    head = git(args.noema, "rev-parse", "HEAD").decode().strip()
    sha, version = release(json.loads(git(args.noema, "show", f"{head}:spec-compat.json")))
    print(f"OBSERVED Noema {head}, engine baseline {ENGINE_PIN}, client {version} at {sha}")
    old = worker(args.noema, ENGINE_PIN)
    changed = drift(old, old if head == ENGINE_PIN else worker(args.noema, head), citations())
    if changed:
        raise SystemExit(f"Review Noema changes against engine_rules.py at {ENGINE_PIN}: {', '.join(changed)}")
    updates = {}
    for file in WORKFLOWS:
        path = ROOT / ".github/workflows" / file
        text = path.read_text()
        rendered = render(file, text, sha, version)
        if text != rendered:
            updates[path] = rendered
    if updates and not args.write:
        raise SystemExit(f"Client pin drift in {', '.join(p.name for p in updates)}. Review and rerun with --write.")
    for path, rendered in updates.items():
        path.write_text(rendered)


if __name__ == "__main__":
    main()
