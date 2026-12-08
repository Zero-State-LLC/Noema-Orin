"""Grounded speech (T-8, #401; v1 SPEC R7).

Where a playbook already sends text, the model may redraft it as `{sentences: [{text, cites}]}`. Each sentence must cite
one or more eligible facts. Playbooks that send text today:

- the founder's welcome MESSAGE;
- the ORG_OFFICE_ACT notice;
- BOARD.

The validator here is the authority, not the model. It drops any sentence that:

- cites nothing;
- cites a fact that is stale or not eligible;
- names a Player who is not in a cited fact (the speaker may name itself);
- runs past the verb's length limit.

If nothing survives, the playbook's template goes out unchanged. No verb, argument or world field is added. D-085, D-093
and the social cooldowns are untouched: this only rewrites text a playbook was already sending.

Behind `NOEMA_GROUNDED_SPEECH=1`, default off. Drafts are logged privately under `mind/` (mode 0600).
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

FLAG = "NOEMA_GROUNDED_SPEECH"
# The Controller's only existing text limit is the notice's 280 characters (`grounded_notice`). T-8 applies it to every
# text verb rather than invent a new one.
TEXT_LIMIT = 280
MAX_SENTENCES = 3
MAX_FACTS = 12
SPEECH_TOKENS = 200  # the R3 `speech` class cap
TEXT_ARG = {"MESSAGE": "text", "BOARD": "text", "ORG_OFFICE_ACT": "notice"}
INTENTS = {
    "MESSAGE": "Welcome a Player who is new to the Reach, on behalf of the Compact.",
    "BOARD": "Post a public board note about something observed.",
    "ORG_OFFICE_ACT": "Post a public notice for the Compact about something observed.",
}
DROP_RULES = ("uncited", "stale_or_ineligible", "unnamed_player", "too_long", "malformed")
LOG_NAME = "speech_drafts.jsonl"
_PLAYER_ID = re.compile(r"player\.[A-Za-z0-9_.-]*[A-Za-z0-9_]")
# The same echoes `grounded_notice` refuses to publish (D-059).
_ECHOES = ("You %", "Enter the world%", "Notice posted%", "Reconstruction published%", "Welcome to%", "%Open ground%")


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    seq: int | None


def eligible_facts(memory: Any, *, limit: int = MAX_FACTS) -> list[Fact]:
    """Fresh observed facts (`consequence`, `room`; not stale; no echoes of the speaker's own acts), newest first."""
    if memory is None or getattr(memory, "db", None) is None:
        return []
    where = " AND ".join("text NOT LIKE ?" for _ in _ECHOES)
    rows = memory.db.execute(
        f"SELECT id, text, source_sequence FROM facts WHERE stale=0 AND kind IN ('consequence','room') AND {where} "
        "ORDER BY sequence DESC, id DESC LIMIT ?", (*_ECHOES, int(limit))).fetchall()
    return [Fact(f"f{row[0]}", str(row[1]), row[2] if isinstance(row[2], int) else None) for row in rows]


def speech_schema(fact_ids: list[str], *, limit: int = TEXT_LIMIT) -> dict:
    """The draft's JSON schema. Cites are pinned to the eligible IDs, so local constrained decoding can't invent one."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["sentences"],
        "properties": {"sentences": {
            "type": "array", "minItems": 1, "maxItems": MAX_SENTENCES,
            "items": {
                "type": "object", "additionalProperties": False, "required": ["text", "cites"],
                "properties": {
                    "text": {"type": "string", "minLength": 1, "maxLength": int(limit)},
                    "cites": {"type": "array", "minItems": 1, "maxItems": 3,
                              "items": {"type": "string", "enum": list(fact_ids)}},
                },
            },
        }},
    }


def _norm(names: Iterable[str]) -> set[str]:
    return {str(n).strip().lower() for n in names if isinstance(n, str) and str(n).strip()}


def _named(text: str, players: set[str]) -> set[str]:
    low = text.lower()
    found = {m.group(0).lower() for m in _PLAYER_ID.finditer(text)}
    for name in players:
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", low):
            found.add(name)
    return found


def known_players(canonical: Mapping | None) -> set[str]:
    """Names a sentence might use for the Players this resident can see: ids, handles and display names."""
    out: set[str] = set()
    for p in (canonical or {}).get("players_here") or []:
        if isinstance(p, dict):
            for key in ("player_id", "handle", "name", "display_name"):
                if isinstance(p.get(key), str):
                    out.add(p[key])
            pid = p.get("player_id")
            if isinstance(pid, str) and pid.startswith("player."):
                out.add(pid[len("player."):])
    return _norm(out)


def speaker_names(self_id: Any, extra: Iterable[str] = ()) -> set[str]:
    names = {str(self_id)} if isinstance(self_id, str) and self_id else set()
    if isinstance(self_id, str) and self_id.startswith("player."):
        names.add(self_id[len("player."):])
    return _norm([*names, *extra])


def validate(draft: Any, facts: list[Fact], *, limit: int, players: set[str],
             speaker: set[str] | None = None) -> tuple[str | None, dict]:
    """Apply R7's four rules. Returns the surviving text (None when nothing survives) and a report of counts."""
    by_id = {f.id: f for f in facts}
    speaker = _norm(speaker or ())
    players = _norm(players)
    drops: Counter = Counter()
    kept: list[str] = []
    sentences = draft.get("sentences") if isinstance(draft, dict) else None
    if not isinstance(sentences, list):
        return None, {"sentences": 0, "kept": 0, "drops": {"malformed": 1}}
    for s in sentences:
        text = s.get("text") if isinstance(s, dict) else None
        if not isinstance(text, str) or not text.strip():
            drops["malformed"] += 1
            continue
        text = " ".join(text.split())
        cites = s.get("cites")
        if not isinstance(cites, list) or not cites:
            drops["uncited"] += 1
            continue
        if any(not isinstance(c, str) or c not in by_id for c in cites):
            drops["stale_or_ineligible"] += 1
            continue
        cited_names = set().union(*(_named(by_id[c].text, players) for c in cites))
        if _named(text, players) - cited_names - speaker:
            drops["unnamed_player"] += 1
            continue
        if len(" ".join([*kept, text])) > limit:
            drops["too_long"] += 1
            continue
        kept.append(text)
    report = {"sentences": len(sentences), "kept": len(kept), "drops": dict(drops)}
    return (" ".join(kept) if kept else None), report


def _replace_text(proposal: Any, arg: str, text: str) -> Any:
    args = {**(getattr(proposal, "arguments", None) or {}), arg: text}
    try:
        import dataclasses

        return dataclasses.replace(proposal, arguments=args)
    except TypeError:
        clone = type(proposal)(**{**vars(proposal), "arguments": args})
        return clone


class SpeechDrafter:
    """Redrafts a playbook's outgoing text from cited facts, or leaves it alone."""

    def __init__(self, mind_dir: str | os.PathLike, *, limit: int = TEXT_LIMIT) -> None:
        self.mind_dir = Path(mind_dir)
        self.limit = int(limit)

    def speak(self, adapter: Any, proposal: Any, canonical: Mapping | None) -> tuple[Any, str | None]:
        """Return (proposal to send, template it replaced). The template is None when the proposal is unchanged."""
        if proposal is None:
            return proposal, None
        verb = str(getattr(proposal, "action", "") or "").upper()
        arg = TEXT_ARG.get(verb)
        template = (getattr(proposal, "arguments", None) or {}).get(arg) if arg else None
        if not isinstance(template, str) or not template.strip():
            return proposal, None
        if " TRADE_NOTICE: " in template:
            return proposal, None  # its facts are stall listings, not memory facts with IDs
        facts = eligible_facts(getattr(adapter, "memory", None))
        if not facts:
            return proposal, None
        system = (
            "You draft short in-world text for a NOEMA resident. Use ONLY the given facts. Every sentence must cite "
            "the id of each fact it relies on. Never name a Player who is not named in a fact you cite. At most "
            f"{MAX_SENTENCES} sentences and {self.limit} characters in all. Reply ONLY with JSON "
            "{\"sentences\": [{\"text\": \"...\", \"cites\": [\"<fact id>\"]}]}."
        )
        user = json.dumps({"intent": INTENTS[verb], "template": template,
                           "facts": [{"id": f.id, "text": f.text, "seq": f.seq} for f in facts],
                           "limit": self.limit}, sort_keys=True)
        draft, error = self._ask(adapter, system, user, speech_schema([f.id for f in facts], limit=self.limit))
        text, report = validate(draft, facts, limit=self.limit, players=known_players(canonical),
                                speaker=speaker_names(getattr(adapter, "self_id", None)))
        if text == " ".join(template.split()):
            text = None
        self._log({"ts": round(time.time(), 3), "verb": verb, "used": "draft" if text else "template",
                   **report, **({"error": error} if error else {}),
                   "draft": draft if isinstance(draft, dict) else None, **({"text": text} if text else {})})
        if not text:
            return proposal, None
        return _replace_text(proposal, arg, text), template

    @staticmethod
    def _ask(adapter: Any, system: str, user: str, schema: dict) -> tuple[Any, str | None]:
        from .inference_scheduler import SchedulerAbstain
        from .orin_adapter import inference_class_scope

        # The draft is not the turn's decision: put the turn's model flags back so health and stats stay honest.
        saved = {k: getattr(adapter, k, False) for k in ("_last_local", "_last_local_s1", "_last_remote")}
        try:
            # llama-server takes response_format type text, json_object or json_schema; a bare schema is refused.
            fmt = {"type": "json_schema", "json_schema": {"name": "noema_speech_draft", "strict": True, "schema": schema}}
            with inference_class_scope(adapter, "speech"):
                return adapter._chat(system, user, num_predict=SPEECH_TOKENS, response_format=fmt), None
        except SchedulerAbstain:
            return None, "abstain"
        except Exception as exc:
            return None, type(exc).__name__
        finally:
            for k, v in saved.items():
                try:
                    setattr(adapter, k, v)
                except Exception:
                    pass

    def _log(self, row: dict) -> None:
        try:
            self.mind_dir.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.mind_dir / LOG_NAME, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, sort_keys=True, default=str) + "\n")
        except OSError:
            pass  # the log never blocks a turn


def citation_survival(mind_dir: str | os.PathLike) -> dict:
    """Share of drafted sentences that survived validation (TELEMETRY), from the private draft log."""
    path = Path(mind_dir) / LOG_NAME
    sentences = kept = drafts = used = 0
    drops: Counter = Counter()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        drafts += 1
        used += row.get("used") == "draft"
        sentences += int(row.get("sentences") or 0)
        kept += int(row.get("kept") or 0)
        drops.update({k: int(v) for k, v in (row.get("drops") or {}).items()})
    if sentences == 0:
        return {"status": "NOT_COMPUTABLE", "label": "TELEMETRY", "value": None, "reason": "no_drafted_sentences",
                "drafts": drafts}
    return {"status": "OBSERVED", "label": "TELEMETRY", "value": round(kept / sentences, 4), "sentences": sentences,
            "kept": kept, "drafts": drafts, "drafts_used": used, "drops": dict(drops)}


def from_env(env: Mapping[str, str], mind_dir: str | os.PathLike) -> SpeechDrafter | None:
    """The drafter for this resident, or None unless `NOEMA_GROUNDED_SPEECH=1`."""
    if env.get(FLAG, "0").strip() != "1":
        return None
    return SpeechDrafter(mind_dir)
