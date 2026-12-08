# Stripped training export (T-11, #404, R12)

`noema_orin.training_export.export_accepted(mind, out)` writes one Controller's accepted-outcome transitions to a new gzip JSONL file. It strips other Players' text and identities. This follows D-079: training on this fleet's own rows is authorized, but whether rows that hold other Players' content may be used is Noema-Specs' call (O-2). Until Noema-Specs rules, the export keeps only the allowlist below.

## What a row holds

Each line is one accepted turn:
- `session`: renumbered `s000001`, `s000002`, and so on;
- `turn`, `ts`, `cycle` and `source`;
- `key`: the consequence model's context key, computed on the raw row and then cleaned;
- the stripped observation, the stripped action, and the stripped next observation (or `null` at a session's end or across a gap);
- `outcome: {"ok": true}`.

| Kept | From |
|---|---|
| `cycle`, `sequence`, `in_world` | the observation |
| `self` | always the literal `SELF` |
| `resources` | the five budgets, numbers only |
| `location.room_id`; `exits[]` (`direction`, `to_room_id`); `entities[]` (`entity_id`, `entity_type`, `condition`, `harvestable`, `repairable`, `scar`, `stock_resource`, `stock_amount`) | the room |
| `material_lots[]` (`material`, `grade`, `amount`, `origin_room_id`) | own cargo |
| `affordances[]` (`action`, `verb`, `operation`, `kind`, `available`, numeric `requires`, `target_id`, `target_kind`) | the menu |
| action `action`, `target_id`, `argument_keys`; argument values for `kind`, `operation`, `resource`, `extent`, `direction`, `material`, `grade`, `amount`, `quantity`; id-like arguments as categories | the proposal |

Nothing else is written. That covers:
- every message, line, label, name, description, reason, notice and the play text;
- every other-Player list (`players_here`, `organizations`, contests, trades, contracts, shop listings);
- any field added to observations later.

## Identities

- **Gathered first.** Player identities are gathered from the whole log before anything is written:
  - every string under a key that names a player, agent, handle, holder, creator, member, seller, buyer, owner, author, speaker, sender, recipient, successor or similar;
  - the target of any affordance that names one, or whose target kind is `AGENT`.
- **Gathered again per row.** Each row's identities are added again as it is written.
- **When a raw identifier survives.** Only when the same observation shows it to be a world object: a room, an exit target, an entity, a movement target or a material's origin room. It also must neither equal nor contain any gathered identity; containment is case-insensitive, for identities of four or more characters.
- **Otherwise it becomes a category.** `SELF` for this Player, `PLAYER` for a known other Player, or `OTHER`, for example an office or organization id.
- **Short codes** (verbs, types, directions, materials) are kept only if they name nobody.

## What it does not do

- It runs only when someone runs it. T-11 did not run it on live data.
- It writes one file, mode `0600`. It refuses to overwrite a file, or to write inside `mind/`.
- Moving the file off the device is a separate decision. So are training on it and running a model trained on it; both are owner gates (#404).
- Turns that were refused, have an unknown outcome or failed at the world level are counted and left out.
- It is not a consent ruling. If Noema-Specs rules that other Players' content may be used, the allowlist can widen through a new decision. If it rules that even stripped rows may not be used, this export must not be used either.

## Proof

`tests/test_t11_training_export.py` builds rows whose every third-party field holds a string containing `canary`: handles, ids, practice lines, organization charters, office holders, channel and board lines, play text, traces, contest and trade records, affordance labels and reasons, a SUPPLY target and its `player_id`, an office-act notice, and unknown future fields. The test fails if any of it survives, in any letter case. The same file checks:
- an identity seen only in an earlier row is still stripped from an entity id that embeds it;
- only accepted turns are written;
- the model key equals the key computed on the raw row;
- output is deterministic and private, and input is untouched.

Two deliberate leaks were each caught by these tests: copying the play text into the output, and skipping the containment check.

```bash
PYTHONPATH=src python3 scripts/export-training-transitions.py --mind ~/noema-players/m01/mind --out /path/outside/mind/m01.jsonl.gz
```

The command prints counts only.
