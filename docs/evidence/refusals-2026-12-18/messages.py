"""Counts only (D-136's reading): refused turns of m02 and m06 by verb, code, message template and decision source.

A message template has world IDs and numbers replaced and is cut to 120 characters. No IDs, targets or observations.
"""
import json
import re
from collections import Counter
from pathlib import Path

from noema_orin.transitions import OUTCOME_KIND, _rows, about_action

TOKEN = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
WORLD_ID = re.compile(r"\b[a-z][a-z0-9_]*\.[A-Za-z0-9][A-Za-z0-9._:-]*")
NUMBER = re.compile(r"\d+(\.\d+)?")
MEMBERS = {"m02": "quartermaster", "m06": "surveyor"}


def tok(value):
    return value if isinstance(value, str) and TOKEN.fullmatch(value) else ("none" if value is None else "other")


def template(message):
    if not isinstance(message, str) or not message.strip():
        return "none"
    return NUMBER.sub("#", WORLD_ID.sub("<id>", " ".join(message.split())))[:120]


out = {}
for member, role in MEMBERS.items():
    mind = Path.home() / "noema-players" / member / "mind"
    refused = {}
    with_message = 0
    for row in _rows(mind, None):
        if row.get("kind") != OUTCOME_KIND or row.get("ok") is not False or not about_action(row):
            continue
        code = row.get("code") if row.get("code") is not None else row.get("failure")
        with_message += isinstance(row.get("message"), str) and bool(row["message"].strip())
        refused[(row.get("session"), row.get("turn"))] = (tok(code), template(row.get("message")))
    counts, first_seen = Counter(), Counter()
    for row in _rows(mind, None):
        if row.get("kind") is not None:
            continue
        hit = refused.get((row.get("session"), row.get("turn")))
        if hit is None:
            continue
        verb = tok(str((row.get("action") or {}).get("action") or "").upper() or None)
        counts[f"{verb} {hit[0]} | {hit[1]} | {tok(str(row.get('source') or '').upper() or None)}"] += 1
    out[role] = {"refused_outcome_rows": len(refused), "with_message": with_message,
                 "by_verb_code_message_source": dict(counts.most_common(15)), "kinds": len(counts)}
print(json.dumps(out, sort_keys=True))
