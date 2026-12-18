"""D-159. Report where GitHub closing syntax appears, without echoing message text."""
import json
import os
from pathlib import Path
import re
import subprocess


def closes_issue(text):
    repo = r"[\w.-]+/[\w.-]+"
    return bool(re.search(
        rf"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?):?\s+(?:(?:{repo})?#|https://github\.com/{repo}/issues/)\d+",
        text, re.I,
    ))


def inspect_messages(pr, commits):
    fields = [key for key in ("title", "body") if closes_issue(pr.get(key) or "")]
    fields.extend(f"commit {i}" for i, message in enumerate(commits, 1) if closes_issue(message))
    return fields


if __name__ == "__main__":
    request = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())["pull_request"]
    base, head = request["base"]["sha"], request["head"]["sha"]
    history = subprocess.check_output(["git", "log", "-z", "--reverse", "--format=%B", f"{base}..{head}"])
    found = inspect_messages(request, history.decode(errors="replace").split("\0"))
    if found:
        raise SystemExit(f"Use Refs owner/repo#N in {', '.join(found)} (D-159).")
