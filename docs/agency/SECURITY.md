# Persistent agency security boundary

This packet describes local preparation and testable failure boundaries. It is
not a production activation approval, a world-health assessment, or proof that
an interrupted live command was not accepted. Hosted Gateway, Durable Objects
and Postgres retain canonical authority. A Controller acts for an Agent Player.

## Assets and authority

- Preserve existing Player identity, persona name and immutable internal role,
  historical persona versions, accumulated memory, and the existing role allowlist.
- Store charter configuration outside persona reflection in explicitly opted-in,
  versioned `charter.json`. Pending proposal metadata belongs in the separate
  private outcome journal. `founder` remains the internal role even when its
  presentation is Civic Steward. Maintenance remains separate and unchanged.
- Require an operator-supplied identity-binding manifest matching role, Player,
  world and genesis before local migration. Matching values establish local
  consistency, not independent authentication of the manifest's provenance.
- Runtime activation requires current canonical identity evidence as well as a
  matching configuration. Configuration must not substitute for missing genesis
  evidence. A dashboard's cached identity is not independent live authorization.
- Charters do not grant verbs, offices, administrative privileges, credentials,
  world-write authority, deployment permission, or an offline execution profile.

## Input and persistence boundaries

Charter configuration has a strict key set and supported integer versions.
Boolean `true` is not a version number and integer `1` is not an opt-in boolean.
Unknown fields, malformed JSON, duplicate keys, oversize documents, unsupported
versions and mismatched identity fail closed. Regular-file reads are bounded and
reject final-component symlinks. The local operator still owns the directory and
must protect its parent path and permissions from hostile concurrent writers.
This is not a sandbox against a malicious process with the same user privileges.

Migration is dry-run by default. Apply backs up only the supported prior charter
configuration, flushes a same-directory temporary file, then atomically replaces
the target. A guarded rollback restores only that configuration or removes its
opt-in. It never restores persona or memory from an older snapshot. Existing
persona versions remain byte-for-byte untouched. An advisory directory lock
serializes cooperating migrations, not arbitrary external writers. No live
world, environment file, credential store or service manager is involved.

The outcome journal is a write-ahead boundary, not canonical evidence by itself.
A selected proposal must not be submitted if its required journal write fails.
Such a failure is not an accepted action, not a rejected world outcome, and not
permission to mark a goal complete. Disk failure before atomic replacement must
retain the prior complete durable JSON. The process may have transient in-memory
state, so recovery must restart/reconcile under the journal owner's rules rather
than infer settlement or automatically resend an ambiguous action. Accepted
receipts and useful outcomes remain distinct measurements.

## Human stop

The existing unit stop signal sets `players.StopFlag`. `PacedAdapter` checks that
flag before invoking the inner decision adapter and uses its interruptible wait
between turns. A session reset does not clear the human stop. This is a local
turn-boundary stop, not cancellation or rollback of an already submitted command,
and not a guarantee to interrupt an in-flight network/model call immediately.
The tests install a scoped SIGTERM handler on their own process, raise an actual
SIGTERM, verify suppression before and after a first decision, and restore the
previous handler. They never signal any service or other process.

## Private data and evidence discipline

Do not place tokens, private prompts, browser sessions, administrator credentials
or raw persona/memory text into configuration, fixtures derived from real users,
telemetry, issue bodies, CLI output or model context. Migration output contains
bounded status metadata only, including parse/refusal errors. Test fixtures use
synthetic identifiers and text. Journal/dashboard summaries are telemetry and
must not be presented as canonical world evidence or useful-outcome proof.

Keep OBSERVED, INFERRED, SPECULATIVE and NOT_COMPUTABLE distinct. Missing receipts,
transport drops, identity mismatch and conflicting records remain unresolved or
unknown. Do not complete goals, publish historical facts, or promote speculative
relationship claims merely because a proposal was selected. A failed send also
must not become a durable rejection or a processed receipt: transport, protocol,
HTTP 5xx and store/settlement ambiguity preserve pending one-shot suppression
through session rollover/restart. `test_ambiguous_outcomes.py` exercises actual
SDK-shaped no-answer results, delayed terminal receipts and definitive rejection
release. Generic SDK ACTION_REJECTED classification alone cannot override
explicit transport/store ambiguity.

Receipt-bound goals use a separate bounded `receipt_steps` field in the existing
private `agenda.json`, never additional runnable agenda slots or wire payloads.
The limit matches one journal session's 64 entries. The final adapter only retains
a goal after its proposal was successfully journaled. Refresh may expire the
original goal but cannot erase its receipt reconciliation identity. Retention
preserves the original TTL and binding, including invalidation on world changes.
Unknown, restarted, unsettled, refused and cross-scope evidence cannot complete
it. Newer retained history may evict older sessions within the explicit bound;
it does not recover or authorize replay of those old commands.

## Executable local acceptance

`tests/test_agency_failures.py` owns these checks:

| Check | Real boundary exercised | Required result |
| --- | --- | --- |
| Human stop before first turn | SIGTERM, StopFlag, PacedAdapter | Inner decision never called |
| Human stop after first turn and session reset | SIGTERM, StopFlag, PacedAdapter | No further inner decision |
| Malformed config | Charter loader and migration | Inactive, unchanged file, no backup created |
| Identity and historical preservation | Local apply and rollback | Persona/history/identity/memory fixture bytes unchanged, role allowlist unchanged |
| Every binding mismatch | Migration manifest validation | Refused before creating charter |
| Journal disk replacement failure | Actual OrinAdapter and OutcomeJournal | Exception before submission, no accepted count or published fact, prior durable JSON intact |
| Config becomes malformed after activation | Actual adapter activation refresh | Previously active charter cleared |

Run `PYTHONPATH=src python3 -m unittest discover -s tests -p
'test_agency_failures.py' -v`. The two adapter/journal integration checks require
the pinned official client test environment and explicitly skip when it is absent.
A skipped integration check is not proof of that boundary. The signal, config,
identity and preservation checks run without the optional client. See
`CHARTERS.md` for separate atomic migration interruption and CLI privacy tests.

Verification on 2026-11-30 at 12:02:56Z: all seven tests passed with no skips
using the existing `~/.jcode/scratch/nc-check/.venv/bin/python` environment,
whose installed official client reports version `0.2.0`. No dependency install,
network command, live action or source change was needed. The system Python
run also passed its five available checks and explicitly skipped the two
client-dependent checks. This is local representative failure injection, not
proof of a production rollout or live cancellation.

## Gates retained

No new deployment, role change, live charter activation, token use, administrative
operation, automatic failover, destructive recovery or production migration is
authorized by this packet. Offline Spark remains blocked by its independent
canonical-authority and hardware-evidence gates. Before any live rollout, require
separate operator authorization, independent identity/discovery/seal checks,
scoped credentials and production pin, a human stop, and a reversible canary plan.
Local tests do not discharge those gates.
