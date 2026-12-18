"""Counts only: why the world refuses the quartermaster's and surveyor's actions (flag 1's T-6 open item).

Streams each member's retained turns once. Prints counts keyed by action verb, error code and decision source,
where a code or verb that is not an upper-case token becomes "other". No IDs, targets, text or observations.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

from noema_orin.replay_eval import load_fleet
from noema_orin.transitions import about_action

TOKEN = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
WORLD_ID = re.compile(r"\b[a-z][a-z0-9_]*\.[A-Za-z0-9][A-Za-z0-9._:-]*")
NUMBER = re.compile(r"\d+(\.\d+)?")


def template(message):
    """D-136's message as a template: world IDs and numbers replaced, at most 120 characters."""
    if not isinstance(message, str) or not message.strip():
        return "none"
    return NUMBER.sub("#", WORLD_ID.sub("<id>", " ".join(message.split())))[:120]
MEMBERS = {"m02": "quartermaster", "m06": "surveyor"}


def tok(value):
    return value if isinstance(value, str) and TOKEN.fullmatch(value) else ("none" if value is None else "other")


def main():
    fleet = load_fleet(Path.home() / "noema-players", roles=MEMBERS, stream=True)
    out = {}
    for member, data in fleet.items():
        turns = refused = 0
        by_verb_code, by_source, verbs_all, codes_field = Counter(), Counter(), Counter(), Counter()
        by_message = Counter()
        refused_by_source, turns_by_source = Counter(), Counter()
        for t in data["turns"]:
            turns += 1
            action = t.get("action") or {}
            verb = tok(str(action.get("action") or "").upper() or None)
            source = tok(str(t.get("source") or "").upper() or None)
            verbs_all[verb] += 1
            turns_by_source[source] += 1
            outcome = t.get("outcome")
            if not isinstance(outcome, dict) or outcome.get("ok") is not False or not about_action(outcome):
                continue
            refused += 1
            code = outcome.get("code") if outcome.get("code") is not None else outcome.get("failure")
            codes_field["code" if outcome.get("code") is not None else
                        ("failure" if outcome.get("failure") is not None else "neither")] += 1
            by_verb_code[f"{verb} {tok(code)}"] += 1
            by_message[f"{verb} {tok(code)} {template(outcome.get('message'))} [{source}]"] += 1
            refused_by_source[source] += 1
        out[data["role"]] = {
            "turns": turns, "refused": refused,
            "refused_by_verb_and_code": dict(by_verb_code.most_common(25)),
            "verb_and_code_kinds": len(by_verb_code),
            "refused_by_verb_code_message_source": dict(by_message.most_common(12)),
            "message_kinds": len(by_message),
            "turns_by_verb": dict(verbs_all.most_common(20)),
            "refused_by_source": dict(refused_by_source), "turns_by_source": dict(turns_by_source),
            "code_field": dict(codes_field),
        }
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    sys.exit(main())
