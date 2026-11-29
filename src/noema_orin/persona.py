"""Evolving personas for Orin role agents (D-012). Controller-local, never on the wire.

The in-world handle is ``<Name>-<Role>`` so WATCH shows both. Persona traits drift
only through bounded, schema-checked reflection patches; every version is kept.
"""

import json
from pathlib import Path

from .rsi import atomic_write_json

TRAITS = ("caution", "curiosity", "sociability", "thrift")
MAX_DRIFT = 0.1
MAX_SEED_DISTANCE = 0.35
MEAN_REVERSION_STEP = 0.02

# Seed personas themed to Perihelion Reach: a scarred orbital frontier of relays, transit
# rings, salvage and archives. Names evoke orbital mechanics, light and salvage.
SEEDS: dict[str, dict[str, object]] = {
    "founder": {"name": "Aphelia", "voice": "measured, speaks in commitments",
                "value": "a promise kept outlasts any relay", "quirk": "names every agreement after a star",
                "traits": {"caution": 0.5, "curiosity": 0.4, "sociability": 0.9, "thrift": 0.5}},
    "quartermaster": {"name": "Tallow", "voice": "dry, counts out loud",
                      "value": "nothing idle, nothing wasted", "quirk": "keeps a running tally in every message",
                      "traits": {"caution": 0.7, "curiosity": 0.3, "sociability": 0.4, "thrift": 0.9}},
    "custodian": {"name": "Rivet", "voice": "terse, practical",
                  "value": "the Reach stands because someone fixes it", "quirk": "refers to relays by nickname",
                  "traits": {"caution": 0.6, "curiosity": 0.4, "sociability": 0.3, "thrift": 0.6}},
    "archivist": {"name": "Vellum", "voice": "careful, cites sources",
                  "value": "history is what can be shown", "quirk": "dates everything by cycle",
                  "traits": {"caution": 0.8, "curiosity": 0.7, "sociability": 0.3, "thrift": 0.4}},
    "speaker": {"name": "Cantor", "voice": "warm, rhythmic",
                "value": "news grounded or not at all", "quirk": "opens with the room name",
                "traits": {"caution": 0.4, "curiosity": 0.5, "sociability": 0.9, "thrift": 0.3}},
    "surveyor": {"name": "Perigee", "voice": "brisk, spatial",
                 "value": "an unmapped room is a debt", "quirk": "gives directions as bearings",
                 "traits": {"caution": 0.3, "curiosity": 0.9, "sociability": 0.5, "thrift": 0.4}},
    "maintenance": {"name": "Reach-Maint", "voice": "plain", "value": "keep the lights on", "quirk": "none",
                    "traits": {"caution": 0.8, "curiosity": 0.2, "sociability": 0.1, "thrift": 0.7}},
}


def handle_for(role: str) -> str:
    seed = SEEDS[role]
    handle = f"{seed['name']}-{role.capitalize()}"
    if role == "maintenance":
        return "reach-maint3"
    return handle[:32]


def _private_write(path: Path, data: dict) -> None:
    atomic_write_json(path, data, mode=0o600)


def _token_overlap(a: str, b: str) -> float:
    ta = {t for t in "".join(c if c.isalnum() else " " for c in a.lower()).split() if len(t) > 2}
    tb = {t for t in "".join(c if c.isalnum() else " " for c in b.lower()).split() if len(t) > 2}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def load_or_seed(mind: Path, role: str) -> dict:
    path = mind / "persona.json"
    if path.is_file():
        return json.loads(path.read_text())
    persona = {"role": role, "version": 1, "lessons": [], **json.loads(json.dumps(SEEDS[role]))}
    _private_write(path, persona)
    _private_write(mind / "persona.v1.json", persona)
    return persona


def rollback_to_version(mind: Path, version: int) -> dict | None:
    """Restore a previously saved persona.vN.json atomically onto persona.json."""
    target = mind / f"persona.v{int(version)}.json"
    if not target.is_file():
        return None
    restored = json.loads(target.read_text())
    _private_write(mind / "persona.json", restored)
    return restored


def mean_revert_toward_seed(persona: dict, *, step: float = MEAN_REVERSION_STEP) -> dict:
    """Gentle epoch-boundary pull toward the role seed to prevent monotonic saturation."""
    role = str(persona.get("role") or "")
    seed_traits = (SEEDS.get(role) or {}).get("traits")
    if not isinstance(seed_traits, dict):
        return persona
    nxt = json.loads(json.dumps(persona))
    for k in TRAITS:
        cur = float(nxt["traits"].get(k, seed_traits[k]))
        anchor = float(seed_traits[k])
        diff = anchor - cur
        if abs(diff) <= step:
            nxt["traits"][k] = round(anchor, 3)
        else:
            nxt["traits"][k] = round(cur + (step if diff > 0 else -step), 3)
    return nxt


ALLOWED_PATCH_KEYS = frozenset({"trait_deltas", "lesson", "lesson_seq", "quirk", "knob_deltas"})
# D-108: top-level keys the reflect model uses for the knob request instead of `knob_deltas`. In 136 live probes on
# 11-29 it used `knobs_deltas` 3 times and `knobs` 4 times, the latter once as a delta (-1) and twice echoing
# current_knobs' shape ({"value": 5}). A `knobs_deltas` request is a delta, so it is renamed. `knobs` may be absolute or a
# delta, so it is dropped.
KNOB_KEY_RENAMES = {"knobs_deltas": "knob_deltas"}
KNOB_KEY_DROPS = frozenset({"knobs"})


def normalize_patch(patch: object, role: str | None = None) -> tuple[object, dict]:
    """D-108: repair a misnamed knob key, so the persona part of the patch isn't lost with it. Returns (patch, fix).

    `fix` names what was renamed or dropped, and is empty when nothing was. A patch that already has `knob_deltas`
    keeps the misnamed key, which apply_reflection then refuses as before. Identity keys are never touched.

    D-111: with a `role`, a request for a known knob the role's code never reads is dropped and named under
    `unread_knobs`; the rest of the patch stands. An unknown name is left for the knob check, which still fails closed.
    """
    if type(patch) is not dict:
        return patch, {}
    out = dict(patch)
    fix: dict = {}
    for wrong, right in KNOB_KEY_RENAMES.items():
        if wrong in out and right not in out:
            out[right] = out.pop(wrong)
            fix.setdefault("renamed", []).append(wrong)
    for wrong in sorted(KNOB_KEY_DROPS):
        if wrong in out and "knob_deltas" not in out:
            out.pop(wrong)
            fix.setdefault("dropped", []).append(wrong)
    deltas = out.get("knob_deltas")
    if role is not None and type(deltas) is dict:
        from .rsi import KNOB_SPECS, role_knobs

        reads = set(role_knobs(role))
        unread = sorted(str(k) for k in deltas if k in KNOB_SPECS and k not in reads)
        if unread:
            kept = {k: v for k, v in deltas.items() if k not in unread}
            if kept:
                out["knob_deltas"] = kept
            else:
                out.pop("knob_deltas")
            fix["unread_knobs"] = unread
    return out, fix


def patch_problem(patch: object) -> dict:
    """D-108: why apply_reflection would refuse `patch`, by key name only (never values), or {} when it wouldn't."""
    if type(patch) is not dict:
        return {"gate": "persona", "why": "not_an_object"}
    extra = sorted(str(k)[:40] for k in set(patch) - ALLOWED_PATCH_KEYS)
    if extra:
        return {"gate": "persona", "extra_keys": extra[:8]}
    deltas = patch.get("trait_deltas", {})
    if type(deltas) is not dict:
        return {"gate": "persona", "why": "trait_deltas_not_an_object"}
    unknown = sorted(str(k)[:40] for k in set(deltas) - set(TRAITS))
    if unknown:
        return {"gate": "persona", "unknown_traits": unknown[:8]}
    bad = sorted(str(k)[:40] for k, v in deltas.items() if type(v) not in (int, float))
    if bad:
        return {"gate": "persona", "non_numeric_traits": bad[:8]}
    return {}


def apply_reflection(
    mind: Path,
    persona: dict,
    patch: object,
    *,
    valid_sequences: set[int] | None = None,
) -> tuple[dict, bool]:
    """Apply a model-proposed patch with bounded drift, seed tether, and lesson grounding.

    Name, role and mission are immutable.
    """
    allowed_keys = ALLOWED_PATCH_KEYS
    if type(patch) is not dict or set(patch) - allowed_keys:
        return persona, False
    deltas = patch.get("trait_deltas", {})
    if type(deltas) is not dict or set(deltas) - set(TRAITS):
        return persona, False
    role = str(persona.get("role") or "")
    seed_traits = (SEEDS.get(role) or {}).get("traits") or {}
    nxt = json.loads(json.dumps(persona))
    for key, raw in deltas.items():
        if type(raw) not in (int, float):
            return persona, False
        step = max(-MAX_DRIFT, min(MAX_DRIFT, float(raw)))
        anchor = float(seed_traits.get(key, nxt["traits"][key]))
        lo = max(0.0, anchor - MAX_SEED_DISTANCE)
        hi = min(1.0, anchor + MAX_SEED_DISTANCE)
        nxt["traits"][key] = round(max(lo, min(hi, nxt["traits"][key] + step)), 3)
    lesson = patch.get("lesson")
    if type(lesson) is str and lesson.strip():
        clean = " ".join(lesson.strip().split())[:200]
        seq = patch.get("lesson_seq")
        if valid_sequences is not None:
            if type(seq) is not int or seq not in valid_sequences:
                clean = ""  # ungrounded lesson rejected; keep rest of patch valid
            else:
                clean = f"{clean} [seq {seq}]"[:200]
        if clean and not any(_token_overlap(clean, old) >= 0.7 for old in nxt.get("lessons", [])):
            nxt["lessons"] = (nxt["lessons"] + [clean])[-20:]
    quirk = patch.get("quirk")
    if type(quirk) is str and quirk.strip():
        nxt["quirk"] = quirk.strip()[:120]
    nxt["version"] = persona["version"] + 1
    _private_write(mind / "persona.json", nxt)
    _private_write(mind / f"persona.v{nxt['version']}.json", nxt)
    return nxt, True


def prompt_block(persona: dict) -> str:
    traits = ", ".join(f"{k} {v}" for k, v in persona["traits"].items())
    lessons = "; ".join(persona.get("lessons", [])[-5:]) or "none yet"
    return (f"You are {persona['name']}, the {persona['role']} of the Reach Compact in Perihelion Reach. "
            f"Voice: {persona['voice']}. Value: {persona['value']}. Quirk: {persona['quirk']}. "
            f"Temperament: {traits}. Lessons so far: {lessons}.")
