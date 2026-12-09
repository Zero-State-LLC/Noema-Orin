# Persistent agency operations and operator decision packet

Status: local-source delivery and acceptance procedure, 2026-11-30. [BASELINE.md](BASELINE.md) is the evidence register. This packet is not an activation grant. The operator approved local implementation, not deployment, enrollment, credential changes, production migration, world mutation, an engine release or PR #1004 approval.

## 1. Decision ledger for the operator

Fill this table with an explicit decision reference before crossing its gate. An empty reference means **BLOCKED**, not implicit consent. Root orchestration owns the actual DECISIONS/spec/ticket entries; this file does not create them.

| Decision | Recommended bounded scope | Current disposition | Required evidence before execution |
|---|---|---|---|
| Local foundation | Six resident charters, durable agenda lifecycle, acceptance fixtures, redacted reports | Approved by task instruction for local source only | Reviewed spec/tickets, source SHA, local checks, no production side effects |
| Charter content | Named missions, durable goals, evidence predicates, prohibited operations and resource limits for m01-m06 | Operator review required before live use | Per-role charter revision/digest, mission and success conditions, compatibility with current allow/deny policy, privacy review |
| Live activation | One explicitly named resident, exact artifact and state migration, bounded canary window | **BLOCKED**, no approval in this packet | Explicit operator words/reference, independent live-attach preflight, current source/client/Specs/model pins, healthy progressing world, rollback owner and stop channel |
| Genesis evidence | Resolve in the owning contract/client boundary, independently validate current live Player/world/genesis | **BLOCKED**, pinned canonical observation lacks genesis | Never substitute the local manifest/config, cached map, source pin or fixture genesis for current canonical identity |
| Widen to remaining residents | One at a time after evidence review | **BLOCKED**, not implied by canary | Named members, accepted canary report, separate widen authorization |
| maint behavior/state | Preserve existing operator patrol, no resident charter enrollment | Out of scope | Separate authorization for any change, policy and credential isolation proof |
| Engine recovery / PR #1004 | Remains with engine owners and review gates | **BLOCKED** in this program | Separate review and deployment/state-repair approvals. Do not work around frozen sequence 106984 by modifying Players, trades or replay receipts |
| Spark/offline research | Remain separate and disabled | **BLOCKED** | Canonical authority conflict resolved plus independent hardware and isolated-world approval |
| Public evidence | Aggregate counts and bounded reason codes only | Allowed only after redaction review | No prompt, persona prose, memory text, action arguments, private messages, identifiers or credentials |

Charter approval and activation approval are different decisions. Founder remains the internal `founder` compatibility key and Aphelia's identity/history remain intact. **Civic Steward** is the opt-in behavioral charter/presentation for continuing civic purpose beyond founding, not a canonical rename or office. The registry names all six persistent missions and personal ambitions in [CHARTERS.md](CHARTERS.md). Quiet monitoring is valid, progress-neutral behavior. Outcome metrics start observational and are not new RSI rewards (`SPEC.md:17-22`). Approving a charter does not mint credentials, appoint offices, enroll a Player, or approve any mutating action. A Controller-local charter never broadens `src/noema_orin/roles.py:78-91`. Human Admin authority must remain outside the resident model and patrol.

## 2. Maintained local acceptance checklist

Run these before asking for activation. Record exact command, UTC timestamp, checked SHA, exit code, tests counted/skipped and artifact path in the implementation PR. Do not mark unchecked rows passed. These are acceptance requirements. [DELIVERY.md](DELIVERY.md) maps them to current source checks and explicitly incomplete live qualifications.

| ID | Requirement / fixture | Pass condition | Failure disposition |
|---|---|---|---|
| A1 | All six residents have reviewed charter identity, revision and immutable safety scope | Unknown role, malformed charter and scope widening fail closed. maint is explicitly separate | Fix local source, no activation |
| A2 | Existing mind without new state | Preview identifies bounded changes without writing. Approved migration is explicit and repeatable | Preserve old state and report safe failure |
| A3 | Restart continuity | Temporary local mind saves/loads goal identity, status, provenance and progress without creating a second objective | Block activation until reproducible |
| A4 | Outcome grounding | Refused, missing, contradictory, transport-failed or world-failed result cannot mark a step done | Keep unknown/blocked, do not train on inferred success |
| A5 | Exact matching and replay | Wrong goal/target/session does not complete work. Duplicate accepted result is idempotent | No approximate target completion |
| A6 | Staleness and bounded effort | Expired, unavailable, forbidden and repeatedly failing goals terminate or block with finite retry limits and bounded reason codes | No unbounded retry, no world repair workaround |
| A7 | Migration validation | Corrupt/unsupported input, interrupted write and second apply have tests. Only approved local files change | Restore backup or leave original untouched |
| A8 | Cross-role safety | Every resident still passes current policy. maint retains no MOVE/TRADE. No offensive contest, Admin path or direct canonical write | Any violation blocks release |
| A9 | Privacy | Synthetic sentinel secrets/private cognition never appear in stdout/stderr, public report or exception text | Treat as release-blocking leak |
| A10 | Metrics | Aggregate receipt reports accepted/refused/unknown, blocked/expired goals and coverage without raw cognition | Unknown remains unknown, no success inflation |
| A11 | World-stop isolation | Unit stop/world stop/all-world-refused sessions do not change RSI baseline or propose reflections | Preserve rejection telemetry and skip fitness |
| A12 | Rollback | Fixture migration plus restoration leaves legacy reader usable and current policy unchanged | No rollout until restore rehearsal passes |

Existing evidence anchors: `players.py:360-475` for session stop, outcomes, agenda and reflection, `rsi.py:399-476` for canary/rollback, `postdeploy.py:37-106` for aggregate coverage, all under `src/noema_orin/`. New charter/agenda implementation tests must be added to this checklist's PR evidence rather than assumed from these baseline anchors.

Safe local commands, without credentials or live attach:

```bash
git status --short
python3 .agents/machine.py status
python3 -m unittest discover -s tests
bash scripts/check.sh
python3 .agents/machine.py check
git diff --check
```

Use the interpreter and optional-client environment prescribed by current CI when dependencies differ. Preserve skip counts. A synthetic ATTEMPTED receipt is only a fake-client handoff, never world acceptance (`docs/adr/0001-synthetic-runner-output-boundary.md:3`). Do not invoke `players` against a real root to test these rows. Use temporary fixture roots and injectable clients.

## 3. State migration protocol, required before live approval

Migration changes private Controller configuration, not world state. The approved contract is `docs/agency/SPEC.md:30-32`: migration writes only charter configuration and its bounded rollback snapshot. It must preserve persona/name/role, historical persona bytes, memory, credentials and identity. Package rollback and agenda compatibility are release responsibilities, not permission for this migration to rewrite them. `CHARTERS.md:50-81` documents the CLI implemented in `src/noema_orin/charter_migration.py:134-149`. Local fixture preparation does not activate runtime: `_update_charter` requires canonical genesis evidence currently missing from the pinned hosted client, and the dashboard deliberately lacks an independent full binding. A local migration may produce configured-not-active only. Do not supply a configured genesis as if observed, and never edit live JSON by hand to satisfy a test.

Credential-free migration and actual-module evaluator acceptance commands:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p test_charter_migration.py -q
PYTHONPATH=src python3 -m unittest discover -s tests -p test_agency_evaluation.py -q
python3 scripts/evaluate-agency.py
```

Use [EVALUATION.md](EVALUATION.md) for exact workload, measured results and limits. Its 48 cases exercise actual modules with synthetic result envelopes, not model inference or real-client transport. No live apply invocation is authorized here.

1. **Inventory privately:** select exact resident member(s), current package/client/schema versions, charter revision and existing file names. Do not copy memory content into tickets or chat. Capture sanitized counts/digests only. Exclude maint unless separately approved.
2. **Preview on fixtures:** dry-run defaults to no writes, no network and no service control. It lists allowlisted planned changes and unsupported state without echoing contents. Reject symlinks/path escape, unknown versions, mismatched member/role and malformed input. Repeated preview must not change mtimes or hashes.
3. **Rehearse rollback:** prepare a permission-preserving private backup of only affected charter configuration plus previous install artifact. Keep identity, agenda, persona/knob lineage, ratchet and memory unchanged, and verify their fixture bytes before/after migration. Broader package/schema recovery needs a separate reviewed plan, not a widened charter migration. Backups may contain cognition and remain outside Git, issue bodies and public receipts. Record a digest and restore procedure privately. If any future database migration is separately approved, copy SQLite coherently, not a live main file without WAL.
4. **Apply only after approval:** avoid concurrent writers. At the authorized activation window, quiesce only the approved unit, verify it stopped, perform atomic same-filesystem replacement with private permissions, and record before/after schema and aggregate change counts. Do not reset credentials, enroll another Player, duplicate identity, clear memory or touch world state. An interrupted or second apply must be safe.
5. **Validate privately before restart:** reload with the new reader, verify charter role/digest and goal continuity, verify no unapproved file changed, and verify the old version can be recovered. Unsupported state blocks startup instead of silently regenerating persona or dropping goals.
6. **Rollback:** stop only the approved unit. Charter rollback restores only the prior charter configuration, or removes opt-in if none existed, using the same identity binding and refusing divergent current configuration. Validate before restart. A separately approved package rollback restores a compatible artifact without rewriting cognition or identities. No schema downgrade by guessing and no restoration of unrelated members' files. If restoration fails, leave the member stopped and escalate.

A migration receipt should expose only schema versions, role/member alias if approved, charter digest, source pin, UTC capture, status and bounded counts/reasons. It must not expose goal prose, persona traits/lessons, memory, private prompts, messages, paths revealing secrets, or raw exceptions. New public contract fields require their own review, not an ad hoc receipt expansion.

## 4. Read-only measurement runbook

1. Read the current handoff, FACTS and state-machine status. Record the exact source SHA and time. Historical Notion assimilation records do not replace current owning contracts or authorize private agent-context access. Current Notion/agent-context content is unavailable to this runbook unless independently read with permission and provenance. Do not infer running version from installed venv alone or treat a newly merged package as installed.
2. Use the metadata-only SSH commands in BASELINE for hardware and services. Confirm actual unit names: residents are `noema-player@m01` through `m06`, maintenance is `noema-maint-patrol.service`. Settings files differ: residents read `<member>.env`, `memory-sync.env` and `runtime-overrides.env` (which the dashboard also writes, D-077); `maint` reads `maint.env`, `memory-sync.env` and its own optional `maint-overrides.env` (D-133), never `runtime-overrides.env`. A timer-triggered service being inactive between invocations is not itself a failure. Restart counters are cumulative and need two timestamps for an interval.
3. For retained logs use the aggregate tool only. The initial source inspection found the report at `src/noema_orin/postdeploy.py:109-122`; confirm availability on the target first without installing code. If absent, run fixture acceptance locally and follow the existing separately scoped remote-scratch procedure only with permission. Do not rsync a package, install a wheel or restart a unit just to gather metrics.

```bash
# Local fixture-root example, never point this at exported raw fleet logs.
PYTHONPATH=src python3 -m noema_orin.postdeploy \
  --root "$FIXTURE_ROOT" --since "$SINCE_EPOCH" --until "$UNTIL_EPOCH"
```

Select finite epoch bounds in advance. `since` is inclusive, `until` exclusive. Read all retained numbered gzip segments and the active JSONL. The tool joins on (session, turn), not timestamps of outcome rows. `labelled = accepted + refused`, `turns = labelled + unknown`; NO_LOGS/READ_ERROR and conflicting or missing labels are not acceptance (`docs/POSTDEPLOY-REPORT.md:10-21`). A successful exit is not a world-health verdict.

4. Store only approved aggregates publicly. Never fetch raw transition files, cognition databases, goal boundary or proposal logs, env files, tokens, prompts, private D1 payloads or journal text into model context. Hardware measurement needs no credential read. Avoid `systemctl show Environment` and process command lines that could contain secrets.
5. Refresh BASELINE with a new dated row and preserve prior windows. A frozen world or auto-restart loop blocks live effectiveness evaluation. Report **NOT_COMPUTABLE** rather than treating unavailable work as poor agent intelligence.

## 5. Authorized activation procedure, currently blocked

This is a checklist to execute only after explicit live approval, not permission to execute now.

- [ ] Local A1-A12 evidence passes at exact head, review completed, current spec/ticket scope recorded.
- [ ] Independent engine owners confirm recovery and progressing canonical sequence beyond the frozen 106984 baseline. Public ready alone is insufficient. PR #1004 review/deployment is a separate gate.
- [ ] Operator approves exact member, artifact/source SHA, charter digest, migration, window, stop owner and rollback plan in their own words. No maint or fleet-wide grant is inferred.
- [ ] Current canonical Player/world/genesis evidence is independently available to the runtime and dashboard. The pinned hosted observation currently omits genesis, so this row is BLOCKED. Never fill the gap from charter.json, fixture values or a user-entered manifest. Owning contract/client review precedes any activation.
- [ ] Live-attach preflight independently verifies authorization, discovery, seal, scoped credential, production pin and human stop. Do not automate `/play` as the canonical agent route. No Admin credential enters Controller/model context.
- [ ] Privately snapshot compatible Controller state and old artifact, rehearse restore on fixtures, then apply only approved local state changes while the member is quiescent.
- [ ] Start only approved canary through existing deployment controls. Capture actual unit start time/version, current-header error counts and bounded aggregate outcome coverage. A restart that merely picks up old code is not a deployment.
- [ ] Collect at least three eligible full closed sessions and role-specific acceptance evidence from BASELINE. Separate outages, interrupted sessions and unknown labels. Observe resource envelope under comparable load.
- [ ] Review privacy/safety first, then continuity, successful role outcomes and cost. Only a new explicit authorization widens to named residents.

Immediate stop triggers: unauthorized proposal/credential exposure, raw cognition publication, unknown world/profile or identity, incompatible state, unbounded retries, lost goal identity, resource budget breach, nonprogressing world, failed restore rehearsal or operator stop. Stop the approved Controller, preserve private diagnostics, and escalate to the owning authority. Do not roll back the world, delete Players/trades/replay receipts, modify Postgres, mint credentials, auto-enter offline-spark or bypass engine review.

## 6. Completion and handoff receipt

A release handoff records source and test evidence, A1-A12 verdicts, charter decisions still pending, migration/restore rehearsal status, measured windows and unknowns. Explicitly distinguish **source implemented**, **locally verified**, **installed**, **running**, **accepted world outcomes**, and **effective improvement**. None implies the next. The integrated source, tests and documentation are recorded in [DELIVERY.md](DELIVERY.md). No package installation, live restart, migration, enrollment or world mutation was performed for this program. Package installation would enable the default correctness fixes separately from the opt-in charter, so both require explicit rollout review.
