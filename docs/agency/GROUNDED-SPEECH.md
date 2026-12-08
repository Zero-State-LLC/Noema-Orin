# Grounded speech (T-8, #401; v1 SPEC R7)

With `NOEMA_GROUNDED_SPEECH=1` (default off), a resident may redraft text that a playbook was already going to send.
The model writes `{sentences: [{text, cites}]}` from the eligible facts. A validator keeps only sentences it can tie
to those facts. If none survive, the playbook's own text goes out unchanged. With the flag off, nothing changes.

## Where it applies

Only to text a playbook already sends:

| Verb | Text | Playbook today |
|---|---|---|
| `ORG_OFFICE_ACT` | `notice` | the grounded notice (`grounded_notice`) |
| `MESSAGE` | `text` | the founder's welcome (S11) |
| `BOARD` | `text` | none today; covered if one is added |

The model never chooses a social verb, so D-085 still holds. It never adds a verb, argument or world field. D-093's
one notice per room per cycle and the social cooldowns are unchanged, because the playbook has already chosen to speak
before any drafting starts. The trade digest notice (`TRADE_NOTICE`) keeps its template: its facts are stall listings,
not memory facts with IDs.

## The draft

- **What the model sees.**
  - The playbook's intent.
  - Its template text.
  - Up to 12 eligible facts with their IDs. Eligible means fresh `consequence` and `room` facts from the resident's
    memory, minus the echoes `grounded_notice` already refuses (D-059).
- **Decoding.** Local llama-server calls are constrained to a schema: at most three sentences, each citing one to
  three eligible IDs. A cloud answer is not constrained; the validator checks it the same way.
- **Scheduling.** The call runs in the scheduler's `speech` class (6 s, 200 tokens; T-2) when the scheduler is on. A
  deadline miss, error or empty answer keeps the template. The turn's own model flags are put back afterwards, so
  health counts and decision stats still describe the turn.

## The validator

A sentence is dropped when it:

- cites nothing (`uncited`);
- cites an ID that is not one of the eligible facts, for example a fact gone stale (`stale_or_ineligible`);
- names a Player (an ID, handle or name of a Player present, or any `player.*` ID) who is not named in a fact it cites
  (`unnamed_player`). The speaker may name itself;
- would take the text past the limit (`too_long`). The limit is 280 characters, the notice's existing limit, applied to
  every text verb;
- is malformed (`malformed`).

The survivors are joined in order. A draft that only repeats the template counts as no draft.

## Dedup and records

A drafted notice or board post records the key of its template as well as its own (`outcome_memory._markers`). So the
fact behind it is not announced again, and a pending one-shot still blocks a repeat. Only hashed keys are stored, as
before.

Every draft is logged to `mind/speech_drafts.jsonl` (mode 0600, private). Each row holds the verb, whether the draft or
the template was used, sentence and survival counts, drop reasons by rule, and the draft itself.

`grounded_speech.citation_survival(mind)` gives the share of drafted sentences that survived (TELEMETRY), or
NOT_COMPUTABLE with no drafts. T-6's `--mode offline-replay` sums it over the fleet as `speech_citation_survival`.

## Turning it on (owner gate)

Enabling it on residents is a live change and needs the owner. Add `NOEMA_GROUNDED_SPEECH=1` to a resident's
environment and restart it. To roll back, remove it and restart.
