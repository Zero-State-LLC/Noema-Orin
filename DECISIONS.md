# Decisions and gates

## D-001: Two isolated Controller targets (2026-10-31)

Operator selected **both paths, explicitly separate, with no live-world cutover**. The `hosted` profile retains Cloudflare Durable Objects live serialization and Supabase Postgres canonical durability. The `offline-spark` research profile remains a separate target. Neither profile is a fallback for the other.

## D-002: Private initial repository (2026-10-31)

Operator selected private visibility for repository bootstrap. On 2026-10-31 the operator requested public visibility to run CI and finish the synthetic foundation; the repository was changed to public and verified via the GitHub API. Public visibility is not permission to store credentials or private prompts in Git. Historical issues, PRs, commits and Actions logs are publicly accessible; avoid publishing secrets in any of them.

## D-003: Reuse the official client (2026-10-31)

Accepted RFC-0116 identifies `Zero-State-LLC/noema-client` (originally hosted under `scrimshawlife-ctrl/noema-client`) as the official first-party Controller package. This repository integrates that package instead of forking it or introducing another Player class. A scripted adapter is sufficient for a first executable proof; a specific NVIDIA model is not a prerequisite. The initial Oct 2026 inspection at `noema-client` v0.1.23 (`16ec5d1f472295055439975f88567a43fe6ee3b0`, later upgraded to v0.2.0 / `89a1fcac` in `D-087`) found `NoemaClient.act(ActionProposal)` and an injectable HTTP transport, not the synthetic `CommandClient.submit(Mapping)` interface. The foundation remains stdlib-only and supports Python >=3.10; the inspected official client requires Python >=3.11. Issue #4 must own the tested translation and interpreter decision. Fake/local integration is feasible without credentials, but real isolated attach remains separately authorized and cannot be inferred from that proof.

## D-004: Synthetic foundation outcome boundary (operator-confirmed)

For issues #1–#3 only, validate profile before fixture, adapter, or client; reject blocked/unknown/missing profiles before reading any fixture. At the injectable runner boundary, only plain `str` profiles and plain `dict` fixtures/observations/proposals with plain `str` keys are accepted: subclass overrides must not fabricate a valid marker or action. A bad hosted fixture refuses before adapter/client, and an invalid proposal refuses before client. Each invocation emits one allowlisted JSON record on stdout with no raw input or exception on either stream. `REFUSED` means no submission; `FAILED_SUBMISSION` means exactly one failed hosted handoff, nonzero exit, no retry or cross-profile fallback; `ATTEMPTED` means one successful fake handoff but never world acceptance or settlement. See `SPEC-FOUNDATION.md`, `GLOSSARY.md`, and `docs/adr/0001-synthetic-runner-output-boundary.md`. This does not authorize live execution, physical-device claims, or offline Spark.

## D-005: Credential-free official-client loopback proof (2026-10-31)

The operator approved a separate T4a slice at [spec #12](https://github.com/Zero-State-LLC/Noema-Orin/issues/12) and [ticket #13](https://github.com/Zero-State-LLC/Noema-Orin/issues/13): reuse the synthetic `CommandClient.submit` runner seam via an optional adapter to pinned `noema-client` v0.1.23 `NoemaClient.act(ActionProposal)` on Python >=3.11. The adapter is a **loopback-only proof**, not a live client route: explicit `127.0.0.1` origin, temporary config, scrubbed selectors, real client and pinned client's fake server. The existing Python >=3.10 package, CLI and receipt contract remain unchanged. A false `CommandResult.ok` and client rejection are failed handoffs, never accepted results; client setup must finish before the runner may submit. `connect()` already enters and observes on the fake world, so do not issue a redundant observation command. Fixture enrollment tokens never enter the scripted model or receipt. This decision does not lift #4's human authorization gate, #5's hardware gate, or #6's canonical writer-authority gate.

## G-001: Offline authority defect (ADR-013 scoped to offline.spark.*), APPROVED

**RESOLVED (writer authority, 2026-11-27):** Accepted `Noema-Specs` [ADR-013](https://github.com/Zero-State-LLC/Noema-Specs/blob/main/docs/adr/0013-offline-spark-research-chamber-scope.md) and `D-082` resolve Spec 014's writer-authority conflict by scoping Spark strictly to the separate, non-canonical `offline.spark.*` research chamber (`OFFLINE_SPARK_RESEARCH`, non-promotable). Hosted Platform authority (Gateway, Durable Objects, Postgres) is unchanged. Live offline-Spark chamber execution remains blocked only on unreachable Spark hardware (so `profiles.select("offline-spark")` continues returning `BLOCKED_SPEC_DEFECT` until Spark hardware attaches, and `G-003` PSR-1 remains `BLOCKED`).

## G-002: Physical hardware evidence (model chosen in D-009; decisions on Workers AI since D-016), APPROVED

Exact Orin model, memory, JetPack/L4T version, storage, power supply/profile, reachable network, compatible quantization and model license are not confirmed here. Measure these before choosing a model or promising throughput. An offline fake-client test proves only orchestration logic.

**Since 2026-11-23 (recorded 2026-11-26):** D-009 runs `qwen2.5:3b` on the Orin; D-015 and D-016 moved session reflection and per-turn decisions to Workers AI, with the local model as fallback only. No on-device measurements of the items above were recorded in this repository at that time.

**OBSERVED 2026-11-27 (operator approval to close #5):** `python -m noema_orin.qualify` on the physical board produced `claim_label=OBSERVED` receipts, archived at `docs/evidence/qualify-orin-20261127T1457Z.json` (and `docs/metrics/qualify-20261127T1130Z.json`): Jetson Orin Nano Super, L4T R39.2.2, CUDA 13.2, 8 GB RAM, `qwen2.5:3b` Q4_K_M on CUDA llama.cpp at 20.6-21.8 tok/s, bge-small f16 embed p95 12 ms, INA3221 average 5.6-5.8 W. `model_load_s` and `command_latency_ms` remain NOT_COMPUTABLE in the harness and are not claimed. This closes G-002 only. G-001 and G-003 are unchanged.

## G-003: Hosted live admission and campaign (live system actors since D-009–D-011), BLOCKED

No automated live enrollment, Controller attach, PSR-1 candidate, production deployment or credential provisioning is authorized by this repository. Verify current production pin, scoped credential, device-code human approval, discovery, live seal and operator stop before any separately authorized test. The source PSR-1 gate remains blocked on retained outside-operator enrollment receipts. Orin-owned first-party Controllers do not meet the independently operated path by themselves.

**Since 2026-11-23 (recorded 2026-11-26):** on the operator's instruction, D-009 put six civic Players live on noema.guru, D-010 added Admin-minted operator-tier credentials, and D-011 re-scoped the role agents to Admin-minted system actors (pending device-code enrollments cancelled). System actors never count toward PSR-1. PSR-1 candidacy, automated live enrollment and production deployment remain blocked.

## G-004: Pocock ticket graph, APPROVED FOR PUBLICATION

The operator approved T1–T6 granularity and blocking edges for publication on 2026-10-31. This approval concerns the **issue graph only**. T1–T3 may be marked `ready-for-agent` for local synthetic work; T4 isolated integration, T5 physical access and T6 offline-Spark authority retain their explicit gates. No ticket label authorizes production attach, deployment or a canon change.

## D-006: Controller group scope (2026-11-23, operator-confirmed)

"Agent cohort" on Orin means a **Controller group**; "cohort" stays reserved for PSR-1. First dry-run target is 6 synthetic members, live counts gated on #5. Decisions come first from a remote LLM by wrapping `Noema-733/clients/noema-llm-agent` behind `DecisionAdapter`, with all proposals passing the existing validator (LOOK-only until widened); on-device inference is a later experiment after #5. Each member has its own Agent Player, credential slot and receipt stream. #5 may start now if the board is reachable.

## D-007: Group operation rules (2026-11-23, operator-confirmed)

Board reached via a key-only `orin` SSH alias (address pending from operator). First remote decision backend is a LAN Ollama server over the OpenAI-compatible API; paid APIs are opt-in with keys from the secret store. Member failures are isolated: no retry, others continue, group exits nonzero. One SIGTERM to the supervisor is the group stop and is tested in dry runs. Foreground only; any systemd unit is a separate ticket after #4/#5.

## D-008: LAN decision backend (2026-11-23, operator-confirmed)

Ollama on the operator Mac serves `qwen2.5:7b` to the LAN over the OpenAI-compatible API. The endpoint lives only in local hosted-profile config, never in fixtures, receipts or Git.

## D-009: Persistent civic Players on noema.guru (2026-11-23, operator-instructed)

Operator instructed: "the agents should be running as persistent players in noema.guru" and "you can do all of this". This supersedes D-006/D-007's dry-run-only and foreground-only limits **for the six civic members only**. Each member is an ordinary Agent Player enrolled by the official `noema-client` device-code flow (human approves on `/connect`), with its own config dir, credential and receipts under `~/noema-players/mNN/`. Roles (docs/SYSTEM-ROLES.md) narrow each member's ClientPolicy; no member may TRADE, grant ACCESS or CONTEST. Decisions come from Ollama on the Orin itself (`qwen2.5:3b`), so no LAN model endpoint is exposed. Members run as `systemd --user` units `noema-player@mNN` under `noema-players.target`; `systemctl --user stop noema-players.target` is the group stop. Operator-tier system actors (maintenance patrol, supervisor, tester probe) remain gated on Admin-minted credentials. This does not satisfy PSR-1's independent-operator path (G-003).

## D-010: Operator tier on Orin (2026-11-23, operator-instructed)

Admin session obtained by magic link to locked mailbox `boof@agentmail.to`, read through the AgentMail API (key in macOS keychain `agentmail-api`). The Admin JWT stays on the operator Mac (`~/.config/noema-orin/admin.jwt`, 0600, 1h) and never reaches the Orin or any Player command. Admin minted two 30-day agent Controller tokens for reserved system ids `player.reach-maint3` and `player.tester`, stored on the Orin at `~/.config/noema-orin/{maint,tester}.env` (0600) and loaded only via systemd `EnvironmentFile`. `noema-maint-patrol` runs the maintenance role (ENTER/LOOK/INSPECT/WAIT/HARVEST). `noema-supervisor.timer` runs upstream `ops/maint_evolve` every 5 minutes against public `/ready` only. The `tester` probe is staged but not scheduled: it must target an admitted `test.hosted-canonical.*` world. The original `maint_patrol.py` engine was not found; the patrol is the Orin player runner with the maintenance role. Local Ollama decisions are compacted to fit a 3B model, with a scripted fallback.

## D-011: Role agents are Admin-minted system actors (2026-11-23, operator-instructed)

Operator: "for the system agents, since they will be exclusively handled by the orin, we can bypass the human enrollment step." The six role agents are re-scoped from device-enrolled live agents (D-009) to **system actors** with reserved ids `player.system-{founder,quartermaster,custodian,archivist,speaker,spare}`, minted by Admin `/v1/admin/controller-token` (30-day TTL) and loaded via `EnvironmentFile=~/.config/noema-orin/mNN.env` (0600). Server classifies `system-*` as system actors (`ops.ts` isReservedSystemActorId), so they are excluded from the live-agent census and never count toward PSR-1. Pending device-code enrollments were cancelled. Token rotation requires a fresh Admin session; run `~/.config/noema-orin/admin_login.py` then re-mint before day 30.

## D-012: Themed personas, role-unique verbs, Surveyor (2026-11-23, operator-instructed)

Operator: personas need names fitting the game's theme; the game should show name and role; roles may have verbs
unique to their function; spare needs a unique role. Each role agent now has a Perihelion-Reach-themed persona and an
Admin-minted handle `<Name>-<Role>` (Aphelia-Founder, Tallow-Quartermaster, Rivet-Custodian, Vellum-Archivist,
Cantor-Speaker, Perigee-Surveyor). The earlier `system-*` tokens (D-011) are unused and expire on their own.
Admin issuance keeps them system actors (`ops.ts` actorKindFromPrincipal: `issued_by=admin`). Spare is replaced by
Surveyor. Role verb sets are drawn only from existing Gateway commands; no new verbs. Persona state is private Controller-local
cognition and never goes on the wire.

## D-013: Controller-local SQLite memory, Cloudflare as backup only (2026-11-24, operator-approved)

Issue #31. Agent memory lives on the Orin: one `mind/memory.db` per agent (facts with `source_sequence`, FTS5 recall,
stale marking when observation contradicts, relation evidence never collapsed) plus a shared `shared/map.db` (rooms,
exits, offered actions) and `shared/cohort.tsv` (Orin player ids). Grounds: AGENT-HARNESS §21 says harness memory is
Controller-local, not world authority; v0.7 requires no vector DB; the Orin has ~0.5 GiB free, ruling out ChromaDB (~380 MB
RSS). sqlite-vec can be added to the same file later. Cloud: a private Worker + D1 (never the game Worker) receives
background replication (T20, #36) for durability; turns never wait on the network. A deterministic planner sits in front
of the 3B model: no ORG_CREATE once a home org exists, org acts only on the oldest founded org, invites limited to the
Orin cohort, routing toward rooms offering role verbs. Turns are staggered: cooldown = max(cooldown, 8s x cohort) with
per-member start offsets.

## D-014: Private D1 memory mirror live; agents play as themed handles (2026-11-24)

T20 (#36): Worker `noema-orin-memory` (workers.dev, bearer `SYNC_TOKEN`, keychain `noema-orin-memory-sync`, Orin
`~/.config/noema-orin/memory-sync.env` 0600) with D1 `noema-orin-memory`. `noema-memory-sync.timer` pushes changed rows every
5 min from read-only local opens; marks advance only after 2xx. Not bound to the game Worker. Stale `resume_token`s were
reconnecting agents as `player.system-*`; they were cleared so agents now play as `player.<Name>-<Role>`. The
system-founder's 13 Reach Compacts are orphaned history; Aphelia founds one fresh org. Agreements are limited to the Orin cohort
and never trade/access. OpenClaw gateway user unit disabled at operator request.

## D-015: Session reflection runs on Workers AI (2026-11-24, operator-instructed)

Operator: "can you move reflection step to cloudflare?" The end-of-session persona reflection (D-012) now calls
`POST /reflect` on the private `noema-orin-memory` Worker (same bearer as memory sync, never the game Worker), which runs
`@cf/google/gemma-4-26b-a4b-it` on Workers AI (`@cf/meta/llama-3.1-8b-instruct` is deprecated). The Orin's local model
serves only per-turn action choice. Bounded drift is still enforced locally by `persona.apply_reflection`; cloud output is
untrusted text parsed into a patch. If the endpoint is unset or unreachable, that session's reflection is skipped
(`NOEMA_REFLECT_LOCAL_FALLBACK=1` restores the local path). Sent: persona name, role, traits, quirk, lessons and the
session's own action names; no tokens, no world secrets. Verified from the Orin: 18.7 s, valid patch.

## D-016: Per-turn decisions on Workers AI; local model is fallback only (2026-11-24, operator-approved)

`OrinAdapter._chat` calls `POST /chat` on the private Worker (`@cf/meta/llama-4-scout-17b-16e-instruct`, 80 tokens,
temp 0.3, ~1 s) and falls back to local Ollama only if the cloud is unreachable (`NOEMA_DECIDE_LOCAL_FALLBACK=0` disables
that). Ollama `KEEP_ALIVE` lowered 30m to 1m so the 3B model unloads when idle. Observed: free RAM 0.2 GiB to 5.9 GiB, no
model resident, 0 tracebacks after restart; agents acting in role (Founder ORG_MEMBER_ADD + ORG_SUCCESSION_RULE, Archivist
RECONSTRUCT_PUBLISH, Speaker ORG_OFFICE_ACT). Reach Compact members: Aphelia, Cantor, reach-maint3, Vellum. Validation,
role policy and the planner stay on the Orin; only option-index choice is remote. Requires network to play well.

## D-017: Role resource loops for Custodian and Archivist (2026-11-24, operator-instructed)

Operator: the two agents missing their spaces need what they need to perform their function. Diagnosis against the
engine (Noema `workers/noema/src/actions.ts`, `cargo.ts`, `world-actions.ts`), not missing rooms: REPAIR/CONSTRUCT were
advertised but unavailable because they consume materials in hold (hold = 16 - free storage) and Rivet's hold was empty;
RECONSTRUCT was advertised in 7 rooms but unavailable because Vellum's attention was 0 (cost 2; WAIT restores +2, cap 8).
Fix uses existing verbs only: the Custodian gains `supply` verbs HARVEST/COMMIT.HARVEST (allowed, not role-defining) and
the planner routes to harvestable rooms while the hold is empty; any role whose own verb is blocked only by attention
WAITs to recover instead of wandering. No new rooms or server changes.

## D-018: Role spaces are built in-world by the Custodian (2026-11-24, operator-instructed)

Operator: "they may need their own rooms?" Rooms are canonical world geography owned by the Noema engine; adding rooms
would be a world-authority change, not a Controller one. The engine already offers role spaces as player-built
infrastructure: `workshop` (cuts REPAIR material cost) and `archive_annex` (cuts INSPECT/ATTEST attention by 1 in its
room). The Custodian's charter lists both as `builds`; the planner prefers an unbuilt one and builds it directly once
the hold has >=6 materials, and stops harvesting at that point. A workshop already stood at Civic Exchange, so Rivet
began `entity.archive-annex.b52f48d1` for Vellum (observed: "An archive annex is under construction"). Dedicated rooms
remain an open question for the Noema world repo, not this one.

## D-019: Rolling restart targets real user units; Workers AI circuit breaker wired (2026-11-24)

#48/#49 shipped `deploy/rolling-restart.sh` with role-named units (`noema-player@founder`) under `sudo systemctl`; the
live units are user units `noema-player@m01..m06` plus `noema-maint-patrol`. The script now uses `systemctl --user`, those
units (override with `UNITS=`), and gates each step on a fresh `"turn":` line in that unit's log (TURN_TIMEOUT 180s,
fail-stop). Verified with `--apply` on the Orin: 7/7 units restarted in sequence, each took a turn. `health.py` from #48 is
now used: `WorkersAICircuitBreaker` (3 failures, 60s) gates `/chat`, and `RoleHealthTracker` summaries go in each
session-end log line.

## D-020: Websocket drops handled inside the client's own retry path (S4, 2026-11-24)

541 `transport_drop` lines: `websockets.ConnectionClosedError` is not `ConnectionError`/`OSError`, so noema-client's
WebSocketGateway reconnect-and-retry never fired and the drop ended the whole session. `noema_orin.ws.connect` (passed as
`NoemaClient(ws_connect=...)`, an existing client hook) adds 20s pings and re-raises ConnectionClosed as ConnectionError.
No protocol or client fork. Also: Memory/WorldMap now close their SQLite handles (a ResourceWarning leaked to stderr and
flaked test_profiles).
## D-021: Token expiry watchdog and scripted re-mint (S9, 2026-11-24)

`noema_orin.token_watch` reads only `exp`/`player_id` claims from each `~/.config/noema-orin/*.env` and reports
OK/WARN(<=7d)/EXPIRED; `noema-token-watch.timer` runs it daily into `logs/token-watch.log`. `deploy/remint-tokens.py` is
dry-run by default and re-mints with the handle taken from the current token, so identities never change; `--apply` needs a
fresh `admin.jwt` from `admin_login.py`, writes 0600 atomically and copies to the Orin. At ship time all 8 tokens had 29.4-29.5
days left (expire ~2026-12-24).

## D-022: Cohort metrics, /metrics and daily digest (S6-S8, 2026-11-24)

`noema_orin.metrics` turns session-end log lines into `shared/metrics.db` (idempotent per log line), computing turns,
role-verb rate, idle rate, drops and rejections per session. `noema-metrics.timer` (10 min) also writes a 24h
`shared/digest.json` with alerts: idle rate >60% over >=20 turns, or <50% of sessions running full length. memory_sync
pushes sessions and the digest to D1 as member `_metrics`; the private Worker serves authenticated `GET /metrics?hours=N`.
Alerts are log/D1 only for now (no email), pending the operator's answer on the alert channel.

## D-023: Speaker notices are grounded; directional loop-break (S2/S13, 2026-11-24)

S1 telemetry named the top rejections: `ORG_OFFICE_ACT:INVALID_REQUEST` (engine requires `notice` text; LOOK only carries
the placeholder `"posted"` inside `cmd`) and `MOVE:INVALID_PROPOSAL` (the loop-breaker sent MOVE with no direction). The
office act now carries `notice` built only from the newest non-stale observed fact, cited as `(observed at seq N)`, ≤280
chars; with nothing observed it is skipped rather than posting filler. The loop-breaker MOVEs through the least recently
seen real exit, or WAITs when there is none.

## D-024: Operator tier never proposes MOVE (2026-11-24)

Live S2 measurement (102 sessions, all full length) left one top rejection: `MOVE:POLICY_DENIED` (147, all from the
maintenance patrol). OPERATOR-MAINT-EVOLVE §1 restricts the operator tier to ENTER/LOOK/INSPECT/WAIT/HARVEST, so the role
allow list correctly omits MOVE. The planner's routing and the loop-breaker now check the allow list and stay in place
(WAIT) instead of proposing a move the client policy will refuse.

## D-025: Energy-aware routing and waiting (2026-11-24)

The digest flagged the custodian (m03) at 92% idle. Its memory showed a cycle: carry materials, MOVE (2 energy while carrying,
engine transport.ts), hit `You do not have enough energy`, WAIT, repeat. The engine never re-grants energy over time; WAIT
burns 1 cargo for +2 energy (cargo.ts applyCargoFuel). So the planner now WAITs instead of routing when it cannot pay the move,
and the starvation check covers energy as well as attention. Both rules use the engine's own numbers, so no guessing.

## D-026: Office catalog, seating, duplicate retire, succession (S10-S12, S14, 2026-11-24)

`noema_orin.offices.CATALOG` maps roles to one named office whose engine authority profile matches the charter:
Speaker → Notice (PUBLISH_NOTICE), Custodian → Steward (OPERATE_NAMED_ASSET: org repair + VEST), Archivist →
Archive Keeper (ACCESS_RESTRICTED_ARCHIVE). Quartermaster and Surveyor get no seat because their only fitting profiles
(OPERATE_RESOURCE_ACCOUNT = treasury trade, GRANT_ACCESS) are authorities role agents keep off. The engine only
advertises a Notice create, but its parser takes any profile, so the founder's create is retargeted to the next
missing catalog office. Seating offers only the catalog's intended holder. The founder gains ORG_OFFICE_RETIRE, used only on
duplicates (keep the occupied one, else the oldest). Succession designates a cohort heir other than the holder, and the
rule is published only while no successor is named. Role handles come from roles.tsv + shared/cohort.tsv.

## D-027: Succession stops flip-flopping; metrics count whole sessions (2026-11-25)

The founder alternated ORG_SUCCESSION_RULE and ORG_SUCCESSION_DESIGNATE every turn: the engine's RULE handler unsets
`successors` (world-actions.ts), so each undid the other. The rule is now offered only when no cohort heir can be
designated for that office. Separately, `metrics.collect` advanced its log offset to end of file mid-session, so a session
split across two 10-minute runs lost its earlier turns (m01 sessions read 0-5 turns against ~30 real). The offset now
stops after the last complete session; metrics.db was rebuilt from the logs.

## D-028: Loop-break never MOVEs without energy; engine energy deadlock reported (2026-11-25)

Per-turn budget logs (#60) show five of six agents at energy 0 with an empty hold. In the engine that state cannot recover:
WAIT's cargo fuel needs cargo, and lockout rest needs a full hold. Filed Zero-State-LLC/Noema#907 for a rule decision. The
loop-breaker now LOOKs instead of proposing a MOVE the engine will refuse.

## D-029: Pinned home org; zero-energy alert; no material sharing without TRADE (2026-11-25)

After the real restart the founder created two more Reach Compacts (org.reach-compact.81a1adb9, .8acbfc9e): some
observations arrive without the founder's org in `organizations`, so `home_org` returned None and the ORG_CREATE guard
lapsed. `shared/home_org` now pins org.reach-compact.34df3bb5, and the planner trusts the pin over the observation. The
metrics digest alerts when an agent's last >=10 logged turns all show energy 0 (Noema#907). The Quartermaster cannot relieve
stuck agents: engine SHARE co-owns a structure, it does not move materials, and TRADE stays denied to role agents.

## D-067: planner-only verbs are hidden from the scripted fallback too (2026-11-26)

After D-066, m01's fallback still sent MESSAGE to reach-maint3, tester and Cantor-Speaker each turn, because `_role_fallback` ignored the model's hidden set. `_hidden_verbs()` is now shared, so the fallback never picks SUPPLY, the founder's MESSAGE, or a speaker's ORG_OFFICE_ACT. Incident cleanup: model retires were not landing, so 22 duplicate vacant Notice offices were retired by a one-off operator script (21 + 1 probe). Home org is back to 4 offices, all occupied.

## D-068: the generic fallback can't leak planner-only verbs (2026-11-26)

D-067 filtered the role options, but when none remained `_role_fallback` handed off to FirstValidAffordanceAdapter, which reads raw affordances. m01 sent 183 MESSAGEs that way in 3.5h. A hidden verb from the generic adapter now becomes WAIT. No office creates since the D-066/067 deploy (0 in 250 turns), and the home org still has 4 offices.

## D-069: FOCUS no longer pins the surveyor in place (2026-11-26)

fleet.sh 100: m06 (surveyor) had 0/100 role actions, and in 385 turns 257 were idle_skip WAITs at energy 75-80. Every room offers `focus <track>`, so `_offered_here` was always true and idle_skip WAITed "beside role work" it already holds. FOCUS is now exempt from that stay check (STAY_EXEMPT), so the explorer walks least-recent exits, charting the Reach as its mission says.

## D-070: one RECONSTRUCT_SUPERSEDE per subject (2026-11-26)

After #130, m04 (archivist) spent half of each session on RECONSTRUCT_SUPERSEDE: 15 of 30 turns, plus BUDGET_EXCEEDED and STALE_HEAD rejections. The engine offered 103 revisions, all of relay-7 and all with the canned claim "Revised from accessible evidence.", so nothing new was added. Like D-055, `_one_record_per_subject` now offers one supersede per subject, and a done revision is remembered as `revised:<subject>` (kind `published`). Follow-up if needed: allow a re-revision when new evidence appears.

## D-071: the generic fallback is held to the role allow list (2026-11-26)

m05 (speaker) fell back to ORG_MEMBER_REMOVE (4 times, once POLICY_DENIED) and ORG_OFFICE_VACATE on its own Notice office (2 times). Both are off-role and destructive. FirstValidAffordanceAdapter reads raw affordances and ignores `allowed`. `_role_fallback` now turns any verb outside `allowed` into WAIT, alongside D-068's hidden-verb check.

## D-072: one AGREEMENT_FORM per party (2026-11-26)

24h `fleet.sh 200`: m01 (founder) tried AGREEMENT_FORM 46 times (25 at Cantor-Speaker, 9 at Rivet, 8 at Vellum), and most failed NOT_COLOCATED. `_one_record_per_subject` now offers one agreement per party, and an attempt is remembered as `agreement:<party>` (kind `published`), so m01 does not retry it every turn.

## D-073: the archivist does not wait beside records it already published (2026-11-26)

m04 had 8/200 role actions: 181/600 turns were idle_skip WAITs at attention 8, in rooms offering 125 RECONSTRUCT_PUBLISH records, all of subjects it had already published (D-055 hides them from the menu). `_offered_here` still counted them as work, so it stayed put. Records of `published` subjects no longer count, and m04 walks on to find new subjects.
Follow-up (D-073b): after the first fix, m04 looped on planner INSPECTs of published entities in one room (14/21 turns). D-046's evidence INSPECT and the planner's `here` check now also skip published subjects.

## D-074: walk to the generator to RECHARGE (2026-11-27)

m06 (surveyor) was at energy <=1 on 32% of turns, idle_skip WAITing (+1 to +2) in 6 rooms, including generator-hall, which has no active generator. RECHARGE (+4) has been offered only at civic-exchange (212 RECHARGE turns fleet-wide, all there). Below the energy reserve floor with no RECHARGE in the room, the planner now takes the next hop toward the nearest known RECHARGE room, but only if energy exceeds the hop count. Otherwise it rests in place as before.

## D-075: "Ollama fallbacks" counts only real local-model calls (2026-11-27)

The digest alarmed "cost: Ollama fallbacks 3288/2355 (140%)". `RoleHealthTracker` counted every turn that was neither planner nor Workers AI as an Ollama fallback, which includes scripted `fallback` and `loop_break` turns that call no model (m05: 136 "fallbacks" in one session, all scripted). The adapter now sets `_last_local` when it actually calls the local model, and only those count. Callers that don't pass `used_local` keep the old behaviour.

## D-076: 6-agent role depth, rejection zeroing, and Jetson Orin Nano GPU roadmap (2026-11-27, operator-approved)

Operator approved the three-phase upgrade roadmap ([Spec #154](https://github.com/Zero-State-LLC/Noema-Orin/issues/154), [execplan/03-role-depth-and-orin-gpu.md](execplan/03-role-depth-and-orin-gpu.md)) and published tickets `#155`–`#168` (`T1`–`T14`):
- **Phase 1 (`T1`–`T7`, `#155`–`#161`, `ready-for-agent`):** Pure-Python role depth and rejection zeroing under accepted `RFC-0138`, `RFC-0141`, and `RFC-0144` (zero engine or spec changes): dual-track `FOCUS` (`ACTIVE_FOCUS_CAP = 2`), `shared/map.db` `cohort_claims` leases and cross-cohort damaged-infra work queue, pre-flight precondition mirroring and `STALE_HEAD` phase jitter, complete `m02` storefront (`SELL_OFFER`, `CORE_SWAP`, `SALVAGE_COMPOSITE` `BUY_ORDER`), full `m01` civic contracts (`REPAIR_TARGET`, `ATTEST_ROOM`, `CRAFT_ITEM`, `DELIVER_LOT`) + `OPEN_CHARTER` + `COMMEMORATE` + colocated external diplomacy (superseding D-014's cohort-only agreement limit while keeping `trade`/`access` permanently blocked), `m03` fleet-aware crafting/fulfillment, `m04` state-delta supersession, `m05` grounded market/contract Herald digests, and wiring of dead RSI knobs/traits/epoch reversion and `reflect()` prompt knobs.
- **Phase 2 (`T8`–`T11`, `#162`–`#165`, `ready-for-human` until Phase 1 soaks live):** Playbook state-machine decomposition (`playbooks/`), `agenda.json` medium-loop planner, local CUDA `llama-server` (`Qwen2.5-3B` / `Qwen3-4B` `Q4_K_M`, JSON-schema grammar) inverting System-1/System-2 routing, and sequence-verified grounded character voice synthesis.
- **Phase 3 (`T12`–`T14`, `#166`–`#168`, `ready-for-human`, physical board required):** TensorRT FP16 `bge-small` semantic memory, Tegra/INA3221 hardware telemetry & systemd cgroup/NVMe hardening, and opt-in `noema_orin.qualify` + `nsys` profiling to close `#5` (`G-002`) while keeping `preflight.py` (`SPEC-T5A`), `G-001` (`offline-spark`), and `G-003` (`PSR-1`) intact.

## D-077: Native always-on monitor dashboard & safe audited control plane (2026-11-27, operator-approved)

Operator approved building a native always-on Mission Control dashboard on the Jetson Orin Nano for a dedicated attached monitor ([SPEC-DASHBOARD.md](SPEC-DASHBOARD.md), `.hallmark/log.json`, Spec `#180`, tickets `D1`–`D5`):
- **Native low-RAM runtime:** Pure-Python stdlib HTTP + Server-Sent Events daemon (`noema_orin.dashboard`, `noema-dashboard.service`, `MemoryHigh=64M`/`MemoryMax=96M`, default bind `127.0.0.1:8787`) plus native monitor kiosk launcher (`deploy/jetson/noema-dashboard-kiosk.service`). Zero Node/Electron/WebGL overhead on the 8GB Orin; all SQLite observation reads use `?mode=ro`.
- **Hallmark `noema-ledger-dark` Workbench UI:** Zero-build static HTML/CSS/ES modules matching `Noema-Specs/docs/VISUAL-DESIGN.md` (`#0E1114` void, `#161B20` panel, `#E8E4DC` bone ink, `#3DDCFF` signal cyan, `#C6FF3D` chartreuse economy, `#FFB020` amber warn, `#FF4D2E` ember critical, `#9B6DFF` violet Deep Time/RSI, `#C4A882` social parchment). Zero `innerHTML` on untrusted strings; one-shot semantic cyan pulse on live turns; kiosk anti-burn-in drift.
- **Full safe audited control plane:** Scoped strictly to allowlisted `systemd --user` units (`noema-player@m01..m06`, `noema-maint-patrol`, `noema-llama-server`), `noema-players.target` group stop/start, mutex-guarded canary/full rolling restart, `runtime-overrides.env` inference/voice toggles (never touching `NOEMA_TOKEN`), `rsi.clamp_knobs()` atomic knob edits, RSI rollback/pause/clear-quarantine, `cohort_claims` lease release, agenda refresh, and bounded maintenance ops (`metrics`, `memory_sync`, `compact_map`, `qualify`), with every action logged to secret-free `logs/dashboard-audit.jsonl`.
- **Constitutional boundaries preserved:** Never injects arbitrary in-world `ActionProposal`s, never displays or mints credentials/Admin JWTs, never touches `offline-spark` (`G-001`), and never couples private Controller cognition (`ADR-0002`) to public `/watch`.

## D-078: opt-in Controller-local transition log (2026-11-27, operator-instructed)

Operator instruction: record what a future agent-side consequence model would need. Until now `turn_log` was cleared every session (`players.py`) and the stdout turn line carries no observation, so no (observation, action, next observation) record survived.
- **What:** `noema_orin.transitions.TransitionLog` writes one JSON line per decided turn to `<member>/mind/transitions.jsonl`: the full canonical observation and the proposal as returned by `decide()`. `iter_transitions` pairs consecutive turns of one session; it never bridges a session boundary, reconnect or pruned segment.
- **Off by default:** nothing is written unless `NOEMA_TRANSITION_LOG=1`. `NOEMA_TRANSITION_LOG_MAX_MB` (default 16) rotates the live file into gzip segments; `NOEMA_TRANSITION_LOG_KEEP` (default 32) prunes the oldest. No deploy unit or `runtime-overrides.env` is changed here.
- **Boundaries:** Controller-local and private (`ADR-0002`): mode 0600 in `mind/`, not read by `memory_sync`, filename added to the voice leak list. No wire field, verb, schema or contract changes. Rows are labelled `TELEMETRY`; they are not evidence. Secret-shaped keys are dropped at any depth and counted in `redacted_keys`. A logging failure prints `transition_log_error` and never stalls a turn.
- **Not decided here:** using these rows to train or fit any model. Observations can include other Players' public messages and actions; Noema-Specs consent rules and the repository LICENSE clause on training use still apply and need their own decision before any such use. Disk and write cost on the physical Orin is `NOT_COMPUTABLE` until measured (`G-002`).

## D-079: model training on transition logs authorized (2026-11-27, operator statement)

Operator statement, verbatim: "model training is authorized". It was given in reply to D-078's open item, so it is recorded here as authorizing the use of D-078 transition-log rows to train or fit models, including the agent-side consequence model those rows were added for. This supersedes the first sentence of D-078's "Not decided here" bullet.
- **Recorded scope (interpretation, not the operator's words):** rows written by this fleet's own Controllers under D-078. Nothing here changes capture, which stays off unless `NOEMA_TRANSITION_LOG=1`, and nothing here sends rows off the device.
- **Still open:** the statement does not say how other Players' public messages and actions inside those observations are treated under the Noema-Specs consent rules (`ResearchConsent`, "absent flags mean no capture consent"). That is a Noema-Specs question and is not resolved by this entry. Write cost on the physical Orin remains `NOT_COMPUTABLE` (`G-002`).

## D-080: consequence-model spec approved (2026-11-27, operator-approved)

Operator statement, verbatim: "approve spec". It was given in reply to the published draft [Spec #194](https://github.com/Zero-State-LLC/Noema-Orin/issues/194), "Controller-local consequence model (agent-side world model)", so it is recorded as approving that spec as drafted.
- **What is approved:** a CPU-only, Controller-local model fitted from D-078 transition rows that estimates, per candidate command, rejection, budget change and room change. Predictions are `INFERRED`, private (`ADR-0002`) and never on the wire.
- **Gating is part of what was approved (interpretation of the spec's own text, not extra operator words):** Stage 1 (shadow, no behaviour change) may be planned and implemented. Stage 2 (menu veto under the RSI canary) waits on Stage 1 measurements. Stage 3 (code model synthesized off the device) still needs its own decision, as the spec says.
- **Unchanged:** no hosted-world, wire, verb or schema change; `G-001`, `G-002` and `G-003` stand. The spec's open questions (rejection label in a row, data volume, other Players' content, veto side effects) remain open.
- **Prerequisite not yet done:** `NOEMA_TRANSITION_LOG=1` is not set on the fleet, so no rows exist to fit or measure against.

## D-081: T4 isolated official-client integration (2026-11-27, operator-approved)

- **Decided:** the operator granted the approval #4 waits on ("approval is granted where needed", "you can handle all of this"). `noema_orin.official_isolated.OfficialIsolatedClient` wraps pinned `noema-client` 0.2.0 (`89a1fcac`) `NoemaClient(isolated=True)` behind the CommandClient seam. It admits only `test.hosted-canonical.<suffix>` worlds, refuses Perihelion, non-hosted origins, non-JWT Admin tokens and other client versions, accepts only the fixed LOOK proposal, and treats a client rejection as a failed handoff.
- **Credentials:** the run used an Admin-minted controller token (the D-010/D-011 system-actor pattern) seeded into a temporary config home, so `connect()` did not start device enrollment, plus a fresh 1 h Admin JWT. Both were passed over stdin, never stored on the Orin, and never in the model context or the receipt.
- **Observed:** `docs/evidence/t4-isolated-20261127T1512Z.json`: on the Orin, prepare 1.18 s, LOOK `ok=true settled=true` in 272 ms, one submission.
- **Unchanged:** isolated-world evidence only. No live-world attach, production enrollment or PSR-1 claim. G-001 and G-003 stand.

## D-082: T6 offline Spark target under ADR-013 (2026-11-27, operator-approved)

- **Decided:** Noema-Specs [ADR-013](https://github.com/Zero-State-LLC/Noema-Specs/blob/main/docs/adr/0013-offline-spark-research-chamber-scope.md) (Specs#479) resolves the spec 014 writer-authority defect by scoping. Spark is the sole writer of a separate, non-canonical `offline.spark.*` chamber only, and the hosted Platform authority is unchanged. This satisfies `G-001`'s precondition for building the offline path.
- **Built:** `noema_orin.offline_spark` admits only `offline.spark.<suffix>` worlds at literal loopback or private-LAN origins with opaque `spark_` tokens. It refuses hosted origins, worlds and JWTs, and the hosted wrapper refuses chamber worlds, origins and tokens. Both directions fail closed, there is no cross-profile fallback, and it writes no world state. Receipts carry `evidence_scope=OFFLINE_SPARK_RESEARCH` and `promotable=false`, and `assert_not_promotable` rejects them as hosted, STUDY or PSR-1 evidence.
- **Unchanged:** the synthetic CLI `--profile offline-spark` still emits `REFUSED`/`BLOCKED_SPEC_DEFECT` (frozen receipt contract) until a reachable chamber exists. No Spark host is reachable from this network today, so no chamber run is claimed. G-003 stands.

## D-083: consequence model ignores world-level failures (2026-11-28, operator-instructed)

- **Decided:** the operator approved the fix ("Yes, fix it", then "Open the PR"). A turn that failed because of the world or the connection is not a verdict on the action, so the consequence model (Spec #194, Stage 1) skips it when fitting from the log, when folding a live session, and when scoring shadow predictions. The turn is still logged as it happened.
- **Why:** during the 2026-11-27 world-01 incident (Noema#983) every mutation failed with `STALE_HEAD` or `WORLD_INCIDENT` for about 4.7 h while the log and shadow mode were on fleet-wide. The model counted each as a rejection of the action and as a turn with no budget change.
- **Scope:** `transitions.NOT_ABOUT_ACTION` lists the client failure classes for outage, pause, not-ready, transport, auth, settlement, protocol and seal, plus the codes `INCIDENT`, `PAUSED`, `NOT_ACTIVE` and `STALE_HEAD`. Treating `STALE_HEAD` (a revision race the client classes as ACTION_REJECTED) as not about the action is the implementing agent's interpretation.
- **Unchanged:** log rows and their schema, so rows already on disk are reusable and are skipped at refit. Shadow mode still changes no decision. The session summary gains an `excluded` count; the metrics digest does not read it. Stage 2 stays gated per D-080.
- **Not observed:** how many rows on the Orin are affected is NOT_COMPUTABLE from here. A running member keeps the outage counts in memory until it restarts on this change.
## D-084: dedicated role rooms closed; S19 option B not needed (2026-11-28, research)

- **Role rooms (D-018 open question): closed, not pursued.** Noema-Specs list "new room / project site" as a rejected option (`rfcs/RFC-0061-multicycle-construct.md:35`, `rfcs/RFC-0077-archive-annex-cycle.md:36`), and the engine creates rooms only at genesis or map load (`genesis.ts:350`, `chamber-map-graph.ts:50`). Role spaces remain built infrastructure (workshop, archive_annex). Evidence: `docs/research/open-decisions-20261128.md` Q5.
- **S19 option B (cargo fuel +3): not needed now.** The engine value is still +2 (`cargo.ts:4-6`), and #907 changed only the rest rules (`a3f1cb2`, `f8535c8`). m03's live blocks are missing regional material lots and the RECHARGE cap of 10, which +3 would not fix. Re-open only if REPAIR throughput is still energy-bound after the Orin targeting fixes. Evidence: same file, Q3.
- **Unchanged:** no engine, Specs or wire change.

## D-085: scripted turns never send a social verb without text (2026-11-28, live evidence)

- **Finding.** A MESSAGE, SHOUT or BOARD affordance carries no text. The engine's `cmd` is `message tester "hello"`, but `arguments_from_affordance` yields only `{kind: social}`, and the engine refuses a MESSAGE without text ("Name a recipient and write a message."). The model answers with a menu index, so it cannot add words either. m05 sent 159 fallback MESSAGEs. Of the next observations, 111 read that refusal, and the turns were logged as accepted because noema-client 0.2.0 marks a rejected WebSocket ACT_RESULT ok (noema-client#58; the Orin side is #221).
- **Change.** `_needs_text()` (`orin_adapter.py`) marks a social verb whose arguments have no text. The role fallback skips such options, and a textless social proposal from the generic adapter becomes WAIT (same path as D-068 and D-071). The model's menu never shows MESSAGE, SHOUT or BOARD. Social verbs now come only from planner steps that wrote grounded text: the speaker's notice and board digest, and the founder's welcome. The social cooldown still gates the board digest.
- **Unchanged:** no engine, Specs or wire change. The speaker keeps MESSAGE, SHOUT and BOARD in its verbs and allow list.

## D-086: world failures never count against a persona (2026-11-28)

- **Why now.** #221 labels rejections that noema-client 0.2.0 reported as ok. That raises the rejection counts every session dossier sees. The RSI ratchet (`rsi.py`) hard-fails a candidate above a 15% rejection rate (`MAX_REJECTION_RATE`), and fitness weights `1 - rejection_rate` at 0.25. Until now the dossier counted every code, including WORLD_INCIDENT and STALE_HEAD, so one INCIDENT would have rolled back and quarantined whatever mutation happened to be on canary. No rollbacks have happened yet (0 on all six agents), because the old labels hid most rejections.
- **Change.** `build_session_dossier` splits `by_verb_code` with the same set the consequence model uses (`transitions.NOT_ABOUT_ACTION`, D-083). Only action rejections feed `rejection_count` and `rejection_rate`. World and connection failures go to a new `world_failure_count`. `rejections_by_code` keeps every code for reflection.
- **NOT_IN_WORLD joins the set.** "Enter the world first." fails every verb alike when ENTER_WORLD did not land (mostly during an INCIDENT: 39 masked turns), so it is not a verdict on the proposal.
- **Unchanged:** no engine, Specs or wire change. Thresholds stay as they are.

## D-087: CI runs the suite against the production client (2026-11-28)

- **Problem.** The synthetic CI job installs no noema-client, so every test gated on it skipped (52 at the time of the gap analysis), including the production decide path and the D-085/#221 tests. The optional loopback job pinned 16ec5d1 (0.1.23/0.1.24) while production ran 0.2.0.
- **Pin.** Production runs noema-client 0.2.0 at `89a1fcac`. Each module in the Orin venv matches that commit by SHA-256 (checked 2026-11-28 04:59Z).
- **Change.** New job `production-client-suite` (ubuntu-24.04-arm, Python 3.12, like the Orin) installs that commit and runs the full suite. It fails if any test still skips for want of the client. The loopback job and `official_client.py` now pin 0.2.0 too. The proof passed 14/14 on the Orin against the installed client.
- **When the client changes.** Bump both pins together with the Orin venv (noema-client#58 is the next candidate).
- **Amendment (2026-11-28 05:45Z).** GitHub runs steps with `bash -e {0}`, which has no pipefail, so the suite step (`unittest ... | tee`) would have passed even if tests failed. Checked: the last eight runs of the job printed `OK`, so nothing slipped through. The workflow now defaults every step to `bash --noprofile --norc -eo pipefail {0}`, and `tests/test_ci_workflow.py` guards it.

## D-088: llama-server runs one 4096-token slot (2026-11-28)

- **Measured before.** `--ctx-size 8192 --parallel 2` gave two 4096-token slots. The largest prompt ever was 2281 tokens (`n_tokens_max`), and `n_busy_slots_per_decode` was 1.0: two requests never overlapped. The process held 0.74 GB resident with 3.4 GB of anonymous memory in swap. The prompt cache (`--cache-ram`, default 8 GiB) and the second slot were the likely bulk.
- **Change.** `--ctx-size 4096 --parallel 1 --cache-ram 1024`. The unit file in the repo now also matches the live binary path (`%h/llama.cpp/build/bin`, not `/usr/local/bin`). Live backup: `~/.config/systemd/user/noema-llama-server.service.bak-pre-d088`.
- **Measured after (05:04Z).** Ready in 5 s, one slot of 4096 tokens, RSS 0.24 GB plus 0.44 GB swap. System swap fell from 4.1 GB to 0.7 GB, and available RAM rose from 2.27 to 2.91 GB.
- **Rollback.** Copy the backup over the unit, then `systemctl --user daemon-reload && systemctl --user restart noema-llama-server`.

## D-089: hourly rotation for the unit logs (2026-11-28)

- **Problem.** Every unit appends to `~/noema-players/logs/*.log` (`StandardOutput=append:`). The Orin has no logrotate (the package is not installed), so the logs only grow: 15 MB after four days and about 2 MB per agent.
- **Change.** `noema_orin.logrotate` plus `noema-logrotate.timer` (hourly). A log of 8 MB or more is gzip-copied to `.1.gz` (keeping 5) and then truncated in place. Truncation keeps the inode, so each unit's open O_APPEND descriptor keeps writing at offset 0 without a restart. The cap is about 48 MB per log.
- **Not covered:** `metrics.db` and `transitions.jsonl` keep their own bounds (`transitions.py` rotation, D-078).

## D-090: Ollama retired; llama-server is the only local runtime (2026-11-28)

- **Evidence.** In the last 72 h Ollama logged one request (`/api/ps`, a health probe). No agent env sets `NOEMA_LLM_BASE`, so `from_env()` defaulted the last-resort fallback to Ollama `:11434` and its `/api/chat`. llama-server answers `/api/chat` with 404, so that path only worked while Ollama ran. Ollama also kept a second runtime enabled with 28 MB idle.
- **Change.** The last local fallback calls llama-server's OpenAI route (`call_llama_server`), with or without a JSON schema. `from_env()` defaults to `http://127.0.0.1:8081/v1` and `qwen2.5-3b`. The player and maint units order `After=noema-llama-server.service` instead of `ollama.service`.
- **Kept.** The Ollama blob store stays on disk: the Qwen2.5-3B GGUF that llama-server loads is a symlink into `/usr/share/ollama/.ollama/models/blobs/`. Only the service is disabled. Rollback: `sudo systemctl enable --now ollama`.

## D-091: a treasury harvest asks only for the vault headroom (2026-11-28)

- **Finding.** 24 of m02's 37 treasury HARVESTs were refused with "The treasury vault is full." (`world-actions.ts:6496`: `vault + amount > 64`). The quartermaster playbook sets a vault-aware amount (`_vault_harvest_amount`), but `decide()` then ran `_harvest_amount`, which replaced it with min(8, free pack storage, stock). That ignores the vault, so at vault 61 the request was 8.
- **Second cause, the client bug again.** After a refused turn, noema-client 0.2.0 (noema-client#58) hands the next decision the rejection's observation, which has no organizations, players or services. 27 of m02's turns (15%) and 140 of m05's (45%) were decided on such a stripped view. With no treasury visible, nothing bounded the next request either.
- **Change.** `_harvest_amount` bounds a treasury harvest (`acting_for`) by `64 - vault` from the current observation, or else from the last level seen (`_remember_vaults`; only the quartermaster adds to the vault, so the real headroom is at least that). With neither, the planner's amount stands. Pack harvests are unchanged.
- **Unchanged:** no engine, Specs or wire change.

## D-092: the storefront is where the Compact's stall stands; serve a peer before walking (2026-11-28)

- **Finding.** m02 reversed 16 of 49 planner moves outside incidents. Replaying its turns through the real playbook against a copy of the shared map, 18 of 18 inbound reversal moves came from one rule, RETURN_STOREFRONT.
- **Cause 1: wrong room.** Every storefront rule hard-coded `room.civic-exchange`. The Compact's only barter stall is `entity.barter-stall.a1f880c3` in `room.archive`, with five live BUY_ORDER listings. The exchange never had listings, so the rule always pulled.
- **Cause 2: the map never saw the stall.** The stall entity carries `label: "barter-stall"` and no `infra_type`, and `observe_market_and_equipment` matched only `infra_type`. So `shop_stalls` stayed empty.
- **Cause 3: a pull it could not act on.** An empty storefront needs a funded BUY_ORDER (energy 14 on arrival). m02 was pulled back at energy 5 to 7, did nothing there, and left.
- **Cause 4: serving came second.** m02 walked toward the custodian (SEEK_CUSTODIAN), arrived with SUPPLY on offer, and RETURN_STOREFRONT pulled it straight back before the SUPPLY step ran.
- **Change.**
  - The map records a stall by `infra_type` or by label.
  - `shop_planner.storefront_room()` is the room of the home org's listings, else any recorded stall, else any listing, else `room.civic-exchange`.
  - The pull, the speaker's refresh walk and the RESTOCK_STALL agenda target all use it.
  - The pull to an empty storefront needs energy for the hop plus a funded listing.
  - SUPPLY_PEER runs before the pull.
  - The turn line now names the playbook step (`step`) for planner turns, so the next analysis needs no replay.
- **Replay after the change:** 7 of 10 reversal arrivals now SUPPLY the custodian on the spot, 2 WAIT for build fuel, 1 is a SEEK_CUSTODIAN step.
- **Rollout note:** agents on older code delete label-only stall rows when they visit that room, so `storefront_room` also locates the stall from its listings.

## D-093: at most one notice per room per world cycle (2026-11-28)

- **Finding.** The engine keeps one `institution_notice` per room and drops it after one committed cycle (`NOTICE_EXPIRE_AFTER_CYCLES = 1`, `communication.ts`). A second post in the same room and cycle only replaces the first. 34 of m05's 130 notices (all segments) were such replacements. Each cost a MESSAGE budget and a turn, and reached nobody new.
- **Change.** The speaker remembers the (room, cycle) of its last notice and skips PUBLISH_NOTICE while both match. The next cycle, or another room, posts as before. If the observation has no `cycle`, it posts as before.
- **Not changed:** what the notice says, and the trade digest's own de-duplication.

## D-094: no fuel wait for a treasury build the menu hides (2026-11-28)

- **Finding.** Since the D-092 canary (07:00Z), 28 of m02's 39 planner turns were WAIT_TREASURY_BUILD_FUEL (21) or COLLECT_BUILD_FUEL (7). The remaining reversals were a fuel-run move out and a SEEK_CUSTODIAN move back. m02's memory records all three of its build classes (generator, storage_bay, barter_stall) as built, so `prefer_builds` drops those CONSTRUCTs from the menu and D-061 never fires. D-062 and D-063 matched the raw affordances instead, so the quartermaster waited beside, and carried fuel back to, builds it would never make.
- **Change.** `_treasury_build_waiting` skips classes already built. `_fuel_for_build` returns nothing, and forgets the build room, once every role class is built. D-061, D-062 and D-063 behave as before for a class not yet built.
- **Replay** (m02's 31 turns since 07:22Z through the real playbook, against a copy of the map): the live code chose WAIT_TREASURY_BUILD_FUEL 9 times and COLLECT_BUILD_FUEL 7 times. The change chooses neither; those turns go to SEEK_CUSTODIAN (13) and TREASURY_HARVEST (1 more).
- **Open, for the user.** The vault sits at 61 of 64, and the engine still offers a Compact generator in transit-ring. A second generator or storage bay where none stands would spend the vault, but D-061 as implemented builds each class once. That is a policy call, so this change leaves it out.
- **Amendment (08:10Z, after the m02 canary).** The shared router's WAIT_BUILD_ENERGY (`playbooks/common.py`) had the same gap: with a hold of 6 or more it waited for any blocked CONSTRUCT of a role class, built or not. It took 2 of m02's first 6 turns on 5138d08. It now skips built classes too. Replayed over m02's 49 turns since 07:22Z (all segments), WAIT_BUILD_ENERGY falls from 2 to 0.

## D-095: an agent's "ended early" alert leaves out world INCIDENT stops (2026-11-28)

- **Finding.** The kiosk showed "sessions ended early" for six of seven units (for example m01 134/163) hours after the world recovered. In the 24 h window, 133 of m01's 163 sessions stopped on WORLD_INCIDENT during the three world INCIDENTs, and the other members were similar. Those stops say nothing about the agent. While an INCIDENT lasts, the world INCIDENT alert (latest session per member) already reports it, so the per-agent line only buried the alerts that mattered.
- **Change.** `metrics.digest()` adds `world_incident_sessions` per member. The early-end alert counts only the sessions the agent itself ended: total minus world-INCIDENT stops, with the same 4-session minimum and 50% threshold.
- **Live check** (the same `metrics.db`, before and after): the alerts go from 8 to 2. The six early-end lines are gone, and `m01: idle_rate 1.0` and `m04: idle_rate 0.97` remain. Those are the real ones, and they wait on grill Q1 and Q3.
- **Not changed:** the world INCIDENT alert, the idle-rate alert, and the stored session rows.

## D-096: the trade digest names the room where the stall stands (2026-11-28)

- **Finding.** The speaker's TRADE_NOTICE digest always said "Exchange stall: …". The Compact's only stall, with its 5 BUY_ORDERs, stands in the Archive (D-092), so every digest pointed readers to Civic Exchange, where no stall stands.
- **Change.** `grounded_market_and_contract_digest` names the room recorded for the listings (from the shared map's `rooms.name`). If several rooms are listed, they are joined with " / ". The room id is the fallback when no name is recorded. Live today that gives "Archive stall: BUY_ORDER(FERROUS_ORE), …".
- **Not changed:** which listings are summarised, the 280-character cap, and the de-duplication key.

## D-097: CONVERT carries its convert_mode (2026-11-28)

- **Finding.** After the D-094 rollout, every CONVERT m02 sent was refused with INVALID_REQUEST ("convert_mode must be power or compute", `world-actions.ts`). The affordance offers `convert_mode: "power"` (cmd `convert power`). noema-client 0.2.0 copies only the fields in `ARGUMENT_KEYS` into a proposal, and `convert_mode` isn't one of them, so the field never reached the engine. Across the logs, 11 CONVERTs were sent fleet-wide, all of them chosen by the model.
- **Change.** `_proposal` adds `convert_mode` to a CONVERT from the affordance field, or from `power`/`compute` in its `cmd`. No other action changes.
- **Upstream.** The client should add `convert_mode` to `ARGUMENT_KEYS`. The Orin fix stays harmless after that, because it only fills in a missing field.

## D-098: re-enter the world after a NOT_IN_WORLD refusal (2026-11-28)

- **Finding.** When a world save hits `SQLITE_TOOBIG`, the engine deletes entered agent Players. Those include our admin-minted agents, which it stamps `actor_kind: system` (Noema#986, reproduced on engine main). Every later command is refused NOT_IN_WORLD "Enter the world first.", and noema-client 0.2.0 doesn't re-enter mid-session. Only the next session's opening ENTER_WORLD recovers the Player. Outside the four world INCIDENT windows, 311 of 4,895 turns (6.4%) carried that refusal, in 21 episodes across five members. m06 lost 13.6% of its turns and m03 10.2%. The wipe also resets budgets to the defaults and drops material lots.
- **Change.** When the last consequence is "Enter the world first.", the adapter proposes ENTER_WORLD (source `reenter`). It skips the playbook planner, because the observation shows the entry room with default budgets rather than this Player's state. A repeat isn't loop-broken, since any other verb would be refused the same way. The client policy always allows ENTER_WORLD.
- **Effect.** Each wipe costs one turn instead of the rest of the session, about 290 turns saved over the same history. Lost lots and budgets stay lost. That is the engine fix, which is the owners' call on #986.

## D-099: SIGTERM ends a session at the next turn boundary (2026-11-28)

- **Finding.** All 10 player-unit stops in the journal (from 11-28 09:11Z) ended in SIGKILL exactly 60 s after SIGTERM (`TimeoutStopSec=60`), and both maint-patrol stops at 90 s. The SIGTERM handler only set a stop event, which the loop read between 30-minute sessions, and noema-client 0.2.0 sleeps between turns with `time.sleep`. Each old process took one more turn in its stop window (10 turns in all), and all 10 killed sessions were left without outcome labels or a session line, so they have no metrics row and no RSI dossier.
- **Change.** `players.py` passes `cooldown=0` to `play()` and takes the same pause in a `PacedAdapter` wrapper, on a lock-free `StopFlag` that the handler sets. Once the unit is stopping, `decide()` returns None at the next turn boundary, `play()` returns its report, and the session ends as `user_interrupt` with detail `SIGTERM`. Turn timing is unchanged: no pause before a session's first turn, and no turn the pause carries past the session's duration (tested against the client's own loop). A cut-short session still gets its outcome labels, shadow scoring, compaction and session line. It skips the RSI ratchet and `reflect()`, so a partial session can't roll back a canary or hold the stop on a 60 s cloud call.
- **Metrics.** `digest()` counts `user_interrupt` sessions as `unit_stop_sessions` and leaves them out of the early-end alert, as D-095 does for world INCIDENT stops.
- **Rolling restart.** `deploy/rolling-restart.sh` counted log lines before `systemctl restart`, which blocks until the old process exits, so the old process's turn in its stop window passed the gate. In the 11:58Z widen, three of four units were followed by the next unit's stop 15 s after starting, before their own first turn (16 to 39 s). The script now counts after the restart returns.

## D-100: no CONVERT the hold can't feed, no LOOK at attention 0 (2026-11-28)

- **Finding.** From 14:43Z to 18:57Z, m02 (quartermaster) ended 108 sessions in a row on the client's circuit breaker within 3 minutes of starting. It sat in Relay Quarter at energy 1 and attention 0, holding only SALVAGE_COMPOSITE. The engine advertises "convert compute" as available on budgets alone. The material check (2 SILICA_CELL) runs only on the command. So the model sent CONVERT, the engine refused it BUDGET_EXCEEDED, and the repeat set off a loop break. The loop break couldn't MOVE at energy 1, fell back to LOOK, and LOOK was refused at attention 0. In all, 231 refused CONVERTs and 109 refused LOOKs, 340 of the fleet's 3,580 labelled turns since 09:07Z. The vault alert read "m02: 117/138 sessions ended early".
- **Change.** `_options` drops a compute CONVERT when the observed `material_lots` hold fewer than 2 SILICA_CELL. The engine squares lots with the hold before converting and credits any shortfall as SALVAGE_COMPOSITE, so the listed silica is an upper bound. Power mode and an unreadable lot list are left alone. A CONVERT the generic fallback picks goes through the same check, carrying its `convert_mode`, or becomes WAIT. A loop break that can't afford LOOK (attention 1) WAITs instead; WAIT restores 2 attention and burns cargo for energy.
- **Effect.** Replayed through the new code with m02's memory and knobs, the 326 observations of the stuck window give 326 WAITs. Through the old code they give 219 CONVERTs and 107 LOOKs.

## D-101: the opening ENTER_WORLD keeps its code; a world-ended session is not scored (2026-11-28)

- **Finding.** 681 session lines carried `?:ACTION_REJECTED` in their rejection summary, and 678 of them also carried a WORLD_INCIDENT refusal. It was the ENTER_WORLD that opens every session, refused during an INCIDENT. noema-client's `play()` keeps that result as the bare CommandResult from `act()`, not as a TurnResult. With no `proposal`, `rejection_summary` named its verb `?`. The WS client files a refused ACT_RESULT as failure ACTION_REJECTED, and that is the code that survived. The RSI dossier counts `ACTION_REJECTED` as the persona's own rejection, and all 663 world_incident sessions were scored as baseline samples. The baselines of m01, m03 and m04 fell to 0.1458 during the long INCIDENTs; the baseline is the mean of the last 3 samples. No rollback has happened. A canary in flight during an INCIDENT, though, would fail the 0.15 rejection-rate gate, be rolled back, and have its patch quarantined for a world outage.
- **Change.** `rejection_summary` reads the opening entry as ENTER_WORLD with the server's own code, including a refusal masked as ok (noema-client#58). A session that stopped `world_incident` or `world_paused` gives the ratchet no fitness sample and asks for no reflection. Its session line says `rsi: null` and `reflection: "skipped"`, as a unit stop does under D-099. Outcomes are still recorded.
- **Tests.** `tests/test_world_stop_rsi.py`. One test is the live WS CommandResult shape, and it reproduces `?:ACTION_REJECTED` on the old code. One is a masked refusal. One runs `players.main()` end to end with the real client against an INCIDENT gateway, and checks for `ENTER_WORLD:WORLD_INCIDENT`, `rsi: null` and an unmoved baseline.

## D-102: offer REFINE only with 2 SOUND units of the material (2026-11-28)

- **Finding.** The engine advertises "refine salvage_composite" whenever the listed lots hold 2 units of SOUND or better, and its `available` flag checks budgets only. REFINE first squares the Player's lots with the occupied hold (`reconcileMaterialLots`: trim the excess lowest grade first, credit a shortfall as SALVAGE_COMPOSITE). It then consumes 2 units "SOUND or better", lowest grade first. With fewer than 2 SOUND units, it either refuses BUDGET_EXCEEDED ("You need 2 SOUND SALVAGE_COMPOSITE lots to refine") or consumes REFINED lots to make one REFINED lot. Of m03's 239 REFINEs from 11-28 00:33Z to the 21:40Z replay, 26 were refused that way and 44 were accepted with REFINED lots lost. Since 09:07Z the refusals were m03's largest preventable class (20 of its turns).
- **Change.** `_options` drops a REFINE unless the material has 2 SOUND units after the engine's squaring, simulated from the observed lots and `16 - storage`. The REFINE stays on offer when the hold can't be squared from the observation (equipment present, which could be a cargo rig, or no storage reading). It also stays on offer with an unreadable lot list or an unknown material.
- **Effect.** Replayed over the 239: all 26 refusals and all 44 REFINED-losing REFINEs are dropped. 88 of the 89 genuine upgrades are kept, and 1 offered REFINE was refused. Three dropped REFINEs that the engine accepted from 2 REFINED units with 1 unit occupied (hold 15) were fed by a SUPPLY that landed after the observation (see the amendment). On the 117 REFINE turns the rule drops, `decide()` with m03's own memory and knobs proposes HARVEST 116 times and FOCUS once, never REFINE.
- **Amendment (22:55Z, after the m03 canary).** Re-measured over all of m03's retained history (278 REFINEs, 11-27 16:01Z to 11-28 21:44Z): 49 accepted REFINEs lost REFINED lots, 28 were refused BUDGET_EXCEEDED, and 123 were genuine upgrades. The rule drops all 49 and 27 of the 28, and also the 23 accepted REFINEs that left the REFINED count unchanged. It keeps 117 of the 123; the other 6 were fed by a SUPPLY that landed after the observation, so the observation couldn't show them. A model of the engine path (square to `16 - storage`, consume 2 SOUND-or-better lowest grade first) reproduces 175 of the 195 accepted REFINEs exactly. The other 20 match once that nearby SUPPLY is applied. The one refusal the rule offers (11-28 08:00Z, 5 SOUND listed) followed a HARVEST whose effect the engine reverted: the next observation shows the storage and energy from before it. Four refusals the rule drops anyway followed a WAIT whose energy gain was reverted (Noema#983).
  - **Gap found in the canary.** At 22:17:55Z m03 sent a REFINE on an empty lot list and spent 2 REFINED units to make 1. A refused command's observation (engine `failedAction`) carries no `material_lots`, and the client reads the missing key as `[]`. The rule then counted the 5 occupied units as credited SOUND salvage. Since 09:07Z there were 33 such observations with lots listed on both sides (m06 18, m02 8, m03 7). REFINE was advertised on 20 of them, 3 of them m03's, the only member that may REFINE. Now an empty lot list hides REFINE. A genuinely unlisted hold is rare (6 of m03's turns in all retained history, none a REFINE).
  - **Same raw-affordance gap as D-100.** A REFINE picked by the client's generic adapter becomes WAIT when the menu hid it. Not seen live, since the generic adapter ranks REFINE last.
  - **Canary, 21:44:14Z to 22:26Z.** m03 sent 9 REFINEs. One was the empty-list case above. The rule offered the other 8 (2 SOUND units after squaring, 4 of them through the engine's credit). 7 show an upgrade in the next observation (4 with an accepted outcome, 3 whose session hadn't ended), and 1 was refused STALE_HEAD. On 35 turns the rule hid an advertised REFINE; there the model says a REFINE would have spent REFINED lots 32 times and gained nothing 3 times.
  - **Tests.** `tests/test_refine_material.py` adds the empty-list case and the generic-fallback guard. Both fail against `4d2b993`.

## D-103: reflections ask Workers AI for no thinking, and the session line says why none was accepted (2026-11-29)

- **Finding.** No reflection had been accepted on any unit since 11-26: the last were m02 at 11-26 11:40Z and m05 at 11-27 09:52Z, and persona versions stopped there. Every session line said `"reflection": "rejected"`. A probe of the private Worker's `/reflect` route from the Orin returned HTTP 200 with empty `text`. The reflect model, `@cf/google/gemma-4-26b-a4b-it`, thinks by default. Replaying one real m03 dossier (6,000 characters, as sent) three times, its reasoning used all 1,024 output tokens every time (`finish_reason: "length"`, about 3,500 characters of reasoning) and left no answer, so `_cloud_call()` parsed nothing and `reflect()` returned None. The players logged that as "rejected", the same word as a patch that failed validation, so three days of an empty model looked like strict checks. Neither our code nor the Worker caused it. The pre-#130 payload (persona and actions only, 3,258 characters) also runs out of tokens 3 times in 3. The Worker hasn't been redeployed since 11-25 05:01Z, and D-015 verified a valid patch on 11-24. So the model's behavior on Workers AI changed around 11-26, not our request. With no candidates, the RSI ratchet only kept recording baselines.
- **Change.**
  - The Worker (`cloud/memory-sync`) maps a `"thinking": false` body field on `/reflect` to `chat_template_kwargs: {enable_thinking: false}`, and every AI reply now names its `finish` reason. `/chat` (per-turn decisions) is unchanged.
  - `_cloud_reflect()` sends `"thinking": false`. Other callers send nothing, so they keep the model's default.
  - The session line's `reflection` field now names the cause: `accepted`; `skipped` (the unit was stopping or the world ended the session); `not_due` (a canary in flight, a rollback, RSI paused, or fewer than 5 turns); `no_patch` (no reply, an empty answer, or no JSON in it); `rejected` (the patch failed the knob, registration or persona checks).
- **Effect.** The same m03 payload with thinking off gave a valid, grounded patch 3 times out of 3 (`lesson_seq` from the dossier's valid sequences), in 2.4 to 3.7 s and 95 to 106 output tokens. With thinking on, each call took 20 to 26 s and returned nothing. Reflections cost about a tenth of the tokens, and the cloud call no longer comes near the 60 s timeout D-099 worried about. RSI candidates will now register again. Each goes through the existing 3-session canary with rollback and quarantine, and it can only change traits within the seed tether and the 9 tactical knobs within their bounds.
- **Tests.** `tests/test_reflect_thinking.py`: the reflect request carries `thinking: false`, the decide request doesn't, an empty answer gives no patch, the Worker source carries the switch, and `players.main()` end to end labels no reply `no_patch`, a bad patch `rejected`, and a good one `accepted` (persona v2). 3 of them fail against `8311fd8`. Orin 425 tests OK; Mac 425 OK, 89 skipped.
- **Amendment (01:50Z, rollout).**
  - **Worker:** deployed from the Mac at 01:07Z (version `1cfbaba3`). From the Orin, the real m03 payload with `thinking: false` returned a grounded patch in 1.8 s (95 tokens). The same payload without the field took 19.7 s and came back empty with `finish: "length"`.
  - **Canary on m04** (the most idle member) at 01:09:18Z. The stop took 0.21 s. Its first full session on `e4a9677` ended at 01:40Z with `"reflection": "accepted"`: persona v12, and RSI candidate `03935db3` registered with `dwell_before_route -0.5`, small trait steps and a lesson grounded at seq 95566. 0 tracebacks. The knobs were written on acceptance, but `dwell_before_route` is an integer knob, and 2 - 0.5 = 1.5 rounds back to 2 (Python rounds half to even), so this candidate changes traits, the lesson and the quirk only. A step under 1 on an integer knob can be a silent no-op; not worth a change unless it recurs.
  - **Widen** 01:40:54Z to about 01:45Z (m06, m02, m05, m01, m03, maint). Stops took 0.12 to 0.40 s with no SIGKILL; all 7 units are active with 0 tracebacks.

## D-104: after a "route is restricted" refusal, leave that exit alone for 4 cycles (2026-11-29)

- **Finding.** From 01:09Z to 01:30Z m06 (surveyor) sent MOVE east out of relay-quarter 14 times. The engine refused every one with MOVE_REJECTED "That route is restricted.", which means an access DENY covered the exit. It still listed the exit in `location.exits`, and the exit's MOVE affordance stayed `available: true`, because the engine gates MOVE affordances on energy alone (`actions.ts` exit loop). The idle_skip branch's `route()` picked the least recently seen neighbour, Generator Hall, every time, and nothing remembered the refusal. The session's rejection rate was 0.438, against the RSI hard-fail limit of 0.15, so if a candidate had been in canary it would have been rolled back and quarantined whatever its patch did. Since 11-27 09:00Z the fleet sent 18 such MOVEs: m06 14 (idle_skip), m05 2, m02 1 and m03 1 (all loop_break, the same exit).
- **Change.** The adapter remembers the room and direction of each MOVE it sends. When the next observation is in the same room and its `last_consequence` says the route is restricted, that exit is closed until the cycle plus 4 (`ACCESS_DURATION_CYCLES`, engine `pressure.ts`, the length of an ACCESS_POLICY restriction). While an exit is closed, `decide()` hands the planner, the menu, loop break and the fallbacks a copy of the observation without that exit and with its MOVE affordance unavailable. The transition log and shadow telemetry still get the raw observation. The turn line carries `avoided_exits`, and a `restricted_exit` line marks each closure. Closures live in memory only, so they reset when the unit restarts.
- **Effect.** Replayed over all retained history (3,901 MOVEs since 11-27 09:00Z), 14 of the 18 refusals would not have been sent: 13 of m06's 14 and 1 of m05's 2. The first refusal of each run is what reveals the restriction. No accepted MOVE went through an exit the rule had closed. In the m06 case the next move is south, the least recently seen open exit.
- **Tests.** `tests/test_restricted_exit.py` (9) uses m06's live observation shape. It covers the live run, loop break, expiry at the engine's `cycle > expires_cycle` boundary, a closure in another room, refusals for other reasons (energy, a stale head, no such exit), a MOVE that left the room, and the raw transition log. 7 fail against `e4a9677`. Orin 434 OK.
- **Amendment (04:56Z, rollout).**
  - **Canary on m06** at 04:13:24Z. The stop took 0.37 s with no SIGKILL. Its first full session on `5458617` ended at 04:44Z: 31 actions, 2 rejections (HARVEST:STALE_HEAD, RECHARGE:FORBIDDEN), 0 tracebacks, RSI `CANARY_HOLD` 1/3 at fitness 0.6709 against a baseline of 0.59. No exit was restricted during the session, so the rule didn't fire live yet: no `restricted_exit` line and no `avoided_exits`.
  - **Widen** 04:45:37Z to 04:49:15Z (m05, m02, m03, m04, m01, maint). Stops took 0.16 to 0.41 s with no SIGKILL. All 7 units are active with 0 tracebacks.

## D-105: the reflection sees the whole persona, and a knob request does what it asks (2026-11-29)
- **Finding.** D-103 brought reflections back, and by 05:55Z every member had promoted one or two candidates with 0 rollbacks. Checking what those candidates were built from turned up two faults.
  - **The model never saw the character.** `reflect()` sent `json.dumps(payload, sort_keys=True)[:6000]`. Sorted keys put the persona after the 4 to 5 KB dossier, so for the 5 members with 20 lessons (m01, m02, m03, m05, m06) the cut fell inside `persona.lessons`. Traits, name, role, quirk and `session_actions` were never sent, and the JSON ended mid-string. The Worker also caps the user message at 6,000 characters (`body.user.slice(0, 6000)`), so sending more would not help.
  - **Knob requests did less than they said, or nothing.** Of the 7 live candidates at 05:03Z, 3 changed no knob. m02 asked `energy_reserve_floor` +0.5 and m04 asked `dwell_before_route` -0.5: 2 plus or minus 0.5 rounds half to even, back to 2. maint asked `harvest_batch_target` +2 with the knob already at its max of 8. m03 asked `tool_repair_floor` +5 and m05 `harvest_batch_target` +2, and each got +1. The prompt said only "optional bounded knob delta", with no values, bounds or step size.
- **Change.**
  - `_reflect_user()` builds the request as complete JSON within 6,000 characters. The persona comes first, with its last 5 lessons (the window the decide prompt already uses). Each knob is sent as `{value, min, max, max_step}`. When the text is too long, `session_actions` goes first (the dossier's recent turns cover the same turns in more detail), then the oldest recent turns, then the oldest lessons. The caller's dossier isn't changed.
  - The system prompt says knobs move at most `max_step` per reflection, that integer knobs move by whole steps, and that a change past min or max does nothing.
  - `apply_knob_deltas()` rounds an integer knob's step half away from zero before adding it, so +0.5 is one step up at any value. Steps under 0.5 still do nothing, and the cap (1 for integers, 0.15 otherwise) and the bounds are unchanged.
  - The session line carries `knob_patch: {asked, changed}` when an accepted patch asked for knob changes, with `changed` as `{knob: [before, after]}`, so a request that did nothing is visible.
- **Effect.**
  - **Payload replay** on each member's latest complete session: the old request was cut at 6,000 characters and wasn't valid JSON for all 6 players, and only m04's included traits. The new request is valid JSON of 5,789 to 5,913 characters with traits, name, role and quirk for all 6. It keeps 21 to 25 of the 25 recent turns and the full `valid_sequences`, and drops `session_actions`.
  - **Knob replay** on the 7 live candidates at 05:54Z: m04's -0.5 now moves `dwell_before_route` 2 to 1. The rest are unchanged. Two are still no-ops under either rule because the knob is already at its bound: m06 asks `energy_reserve_floor` +2 at its max of 5, and maint asks `harvest_batch_target` +2 at its max of 8. Those candidates were written without the bounds in the request; `knob_patch` will show the next ones.
  - **Live probe** through the Worker's `/reflect` with the new request, for each player's latest session (nothing written): 6 of 6 valid patches in 2.2 to 2.7 s, and every `lesson_seq` from `valid_sequences`. Every integer knob request was a whole step inside its bounds (m01 `harvest_batch_target` +1, m02 `energy_reserve_floor` +1 and `battery_reserve_target` +1, m04 `dwell_before_route` -1), the float requests were within 0.15 (m03 and m05 `inspect_novelty_weight` -0.05 and -0.1), and m06 asked for none. Each request would change its knob.
- **Tests.** `tests/test_reflect_payload.py` (10): valid JSON within the limit with traits, name and quirk on a full session; grounding and the newest turns kept, without trimming the caller's dossier; the latest 5 lessons; a short session keeps `session_actions`; knobs carry bounds and step; half steps move an integer knob at either parity; steps under 0.5 do nothing; caps and bounds hold; and through `players.main()`, `knob_patch` shows a request that changed nothing and is absent when no knob was asked for. 6 fail against `5458617`. Orin 444 OK; Mac 444 OK, 98 skipped.
- **Amendment (2026-11-29 14:40Z, rollout).** Canary m04 at 06:02:05Z (stop 0.19 s); its first session was accepted and moved `dwell_before_route` 2 to 1. Widened at 06:34:10Z to about 06:39Z to m03, m06, m02, m05, m01 and maint (stops 0.26 to 0.39 s, 0 tracebacks). By 07:40Z every member had an accepted reflection that changed a knob. Live probes since (46 through `/reflect`, nothing written): 39 had the expected keys, 4 put the knob request under a misnamed top-level key (`knobs_deltas` 3 times on m06, `knobs` once on m02), which `apply_reflection` rejects, and 3 returned no patch.

## D-106: the options list keeps every entry the role may use, not the first 40 in observation order (2026-11-29)
- **Finding.** `_options` stopped at 40 entries in raw observation order (the cap came with D-013, `2f7b9f3`). In a crowded Civic Exchange that cut role work, measured over the last 600 turns per member:
  - **m02 (quartermaster).** 346 turns capped, all in Civic Exchange. Raw affordances had a median of 122 per turn, and 42 passed the role filter. The kept 40 held on average 13.4 per-Player `trade <handle>` entries, 11.7 SUPPLY and 9.0 INSPECT. A power CONVERT m02 could use was past entry 40 on 341 turns (energy median 4). The model, the role fallback and D-100's CONVERT lookup never saw it.
  - **m01 (founder).** 125 turns capped. AGREEMENT_FORM was past entry 40 on all of them, behind up to 39 ORG_MEMBER_ADD entries (one per Player present). `refine` then drops those for every non-cohort Player, so the cut entries were the useful ones.
  - **m04 (archivist).** RECONSTRUCT_PUBLISH was cut on all 600 turns, but every cut subject was already published (D-055 hides those). No effect.
- **Change.** `_options` keeps every entry that passes its existing checks (available, budget, role, CONVERT material, REFINE grade), up to a safety bound of 256. The most seen after the role filter is 148 (m04, 128 of them PUBLISH records). The model's menu is unchanged: `_ask` still sends at most 24 entries after hiding planner-only verbs, so prompt size and the model tier are as before.
- **Effect.** Each member's last 300 turns were replayed through `decide()` twice in one process, cap 40 against the new list, with the model stubbed to the first role verb on its menu.
  - m02: 26 of 300 decisions change. Of them, 24 are fallback turns that now send the role menu's power CONVERT instead of INSPECT (15), MOVE (5) or WAIT (4), and 2 loop-break MOVEs become fallback INSPECTs. In separate main and branch runs with the stubbed model, m02's model menu held CONVERT on 102 of 102 asks against 5 of 85 on main, and CONVERT sends went from 3 to 20.
  - m01: 5 of 300 change. One fallback INSPECT becomes an AGREEMENT_FORM, and 4 fallback MOVEs pick a different exit because the generic adapter sees a longer list.
  - m03, m04, m05 and m06: 0 decisions change. Separate main and branch runs differed slightly for m05 and m06; the same-process comparison shows 0 differences, so that was run-to-run noise in the stubbed replay.
- **Tests.** `tests/test_option_cap.py` (6): a crowded quartermaster room keeps CONVERT and WAIT; a small room is unchanged; a 1,000-entry observation stays at 256; the founder's menu keeps AGREEMENT_FORM behind 39 invites; the model menu stays at 24 or fewer with CONVERT on it, TRADE hidden and `convert_mode` sent; and D-100's fallback lookup finds the CONVERT. 5 of the 6 fail on `d3e4127`. Orin 450 OK; Mac 450 OK, 101 skipped.
- **Amendment (2026-11-29 15:10Z, rollout and a correction).** Correction: m01's AGREEMENT_FORM was not past entry 40 on all its capped turns. Recounted with `agreement_cut.py` over m01's last 600 turns at 14:33Z: 122 were capped, every one had some AGREEMENT_FORM past 40, and 85 had none in the first 40 (84 of those had one past 40 for a Player in the room). Canary m02 on `7e8d12f` from 14:05:59Z (stop 1.2 s, no SIGKILL). Its first full session sent 8 power CONVERTs, all chosen by the model. 7 converted 3 cargo into +6 energy, and 1 was refused STALE_HEAD (a lost settlement race). There were 0 `convert_mode` refusals, 0 tracebacks and 0 fallback turns, and energy was 22 at the end. In the 13 sessions before the canary (#421 to #433 in its log), m02 sent 1 CONVERT. The 8 of those that ran their full length sent none and ended with energy 1 to 6. m06 took `922e8e0` (D-106 with D-107) at 14:31:18Z, and the rest at 15:05:01Z to 15:09:09Z (stops 0.17 to 0.41 s, 0 tracebacks).

## D-107: a session that met a world stop gives no RSI sample, however it ended (2026-11-29)
- **Finding.** D-101 skipped RSI scoring and reflection only when a session's stop_reason was a world stop (`world_incident`, `world_paused`). A session that met an INCIDENT and carried on was still scored. That happens when the client's LOOK finds the world ACTIVE again (`runner._resume_if_active`) or the breaker trips first, and the session then ends `duration_elapsed` or `circuit_breaker`. In the retained logs (scanned 2026-11-29 14:08Z), 61 scored sessions carried a WORLD_INCIDENT refusal and ended another way: m02 15, m05 14, m03 8, m06 8, m01 6, m04 5 and maint 5. Their fitness measured the outage. m02's leaked sessions had a median of 0.1458 against 0.4125 for its clean ones, and m05's 0.3027 against 0.5851. Twelve were promotions and five canary holds, so an outage could promote a candidate or move the baseline it was judged against.
- **Change.** `players.world_stop_met(rejections)` is true when any refusal in the session's `by_verb_code` was `WORLD_INCIDENT` or `WORLD_PAUSED`. Such a session is treated like a world-ended one: no fitness sample, no reflection, and `reflection: skipped` on the session line. Every other refusal still counts as before, including STALE_HEAD, which the dossier already treats as the world's fault for the rejection rate.
- **Effect.** Of the sessions currently in the logs, the 61 above would not have been scored. With INCIDENTs coming every few hours on 11-29, that is the gap between a world outage and a persona's fitness. Metrics already skip sessions with `rsi: null`, so the dashboard's RSI events simply lose these samples.
- **Tests.** `tests/test_world_stop_met.py` (2): the detector counts only world-stop codes with a non-zero count; and `players.main()` end to end with the real client, where one refusal is WORLD_INCIDENT, the client's LOOK finds the world ACTIVE, and the session ends `duration_elapsed`: that session's `rsi` is null and only the later clean sessions add baseline samples. Both fail on `888490c` (there the session is scored BASELINE 0.4875). The end-to-end test passed 4 of 4 runs. Orin 452 OK; Mac 452 OK, 102 skipped.
- **Amendment (2026-11-29 15:10Z, rollout).** Canary m06 at 14:31:18Z (stop 0.17 s), then m03, m04, m05, m01, maint and m02 from 15:05:01Z to 15:09:09Z (stops 0.17 to 0.41 s), 0 tracebacks. m06's first session met no world stop and was scored as usual (CANARY_HOLD 0.6309). The rule fires at the next INCIDENT: look for sessions that ended `duration_elapsed` or `circuit_breaker` with a WORLD_INCIDENT refusal, `rsi: null` and `reflection: skipped`.
- **Amendment (2026-11-29 18:00Z, first live INCIDENT).** INCIDENT 8 (16:32Z, relapse 16:41Z) was the first with D-107 live on every unit.
  - In each unit's current process and the one before it, 14 sessions met a world stop, and none was scored. All 14 show `rsi: null` and `reflection: skipped`.
  - Seven ended `world_incident` (D-101's case). The other seven ended another way: m02 L9223 `duration_elapsed` with 3 WORLD_INCIDENT refusals, maint `circuit_breaker`, and five stopped by the 16:57Z widen (`user_interrupt`) after meeting the relapse.
  - Before D-107, the m02 and maint sessions would have been scored.
  - D-107 doesn't clean out samples taken before it. Two baselines still hold one each: m04's first sample, 0.6625 (the INCIDENT 7 breaker session, see the 16:10Z handoff entry), and m02's first sample, 0.6054 (the third score of a promotion whose session met a world stop). Both age out after three more clean scored sessions.

## D-108: a misnamed knob key no longer costs the whole reflection, and a rejected one says why (2026-11-29)
- **Finding.** From the D-105 restarts (11-29 06:02Z to 06:39Z) to 15:46Z, the fleet asked for 41 reflections: 34 were accepted, 6 rejected (m06 5, m02 1) and 1 got no patch. The session line said only "rejected". Replaying m06's 5 rejected sessions through the live `/reflect` and the same checks (same session, same persona version, the knob values and refusals of the time, nothing written) gave 79 accepted of 82, so the outcome varies from call to call. All 3 refusals put the knob request under a top-level `knobs` key. Over all 136 probes on 11-29, the knob key was misnamed 7 times: `knobs_deltas` 3 times and `knobs` 4 times (once a delta of -1, twice echoing the `current_knobs` shape `{"value": 5}`). `apply_reflection` refuses any extra top-level key, so each of those patches lost its traits, lesson and quirk too.
- **Change.**
  - `persona.normalize_patch` renames `knobs_deltas` to `knob_deltas`. It drops `knobs`, because it can't be told whether that value is absolute or a delta. A patch that already has `knob_deltas` is left alone, so a conflicting pair is still refused. `name`, `role`, `mission` and any other key are still refused.
  - The session line carries `reflection_fix` when a key was renamed or dropped, and `reflection_detail` on a rejection: the check that refused it (`knobs`, `register` or `persona`) and the offending key names, never their values.
- **Effect.** Of the 7 misnamed patches seen in probes, all would now be accepted on their persona part, and the 3 `knobs_deltas` ones keep their knob request. The next rejection is readable from its session line.
- **Tests.** `tests/test_reflection_fix.py` (12): the rename, the drop, a conflicting pair still refused, identity keys still refused, a clean patch unchanged, the problem names for the persona and knob checks, and `players.main()` end to end with a stubbed `reflect()`: a `knobs_deltas` patch is accepted and its candidate registered under `knob_deltas`, a `knobs` echo is accepted without a knob request, and rejected patches name their check. 11 of the 12 fail on `843b1cf`; the clean-patch test passes on both. Orin 464 OK; Mac 464 OK, 107 skipped.
- **Amendment (2026-11-29 18:00Z, rollout).** Shipped with D-109 in `62e7ad6`. Canary m02 at 16:05:00Z (stop 0.2 s), widen to m03, m04, m05, m01, maint and m06 from 16:57:10Z to 17:01:19Z (stops 0.2 to 0.4 s, no SIGKILL), 0 tracebacks on all 7 units. Up to 17:40Z, every new session was a canary hold, a world stop or a cut-short one, so no reflection was asked for and neither field has fired yet.

## D-109: don't offer a power CONVERT the hold can't feed (2026-11-29)
- **Finding.** D-100 checked only compute CONVERTs: no power CONVERT had been refused, because the old 40-entry cap seldom let it reach m02's menu. D-106 lifted the cap. From 14:06Z to 15:54Z on 11-29, m02 sent 35 power CONVERTs, all chosen by the model. 11 were refused BUDGET_EXCEEDED ("Convert power requires 2 SILICA_CELL or 3 cargo in hold"), every one with free storage 14 to 16 of 16, that is 0 to 2 cargo. Six fell in one canary session, whose rejection rate of 0.2333 (over the 0.15 limit) rolled back and quarantined m02's candidate at 15:13Z. That session also scored 0.6703, above its 0.6374 baseline.
- **Change.** `_convert_has_material` now checks power too. The engine (world-actions.ts, CONVERT power) takes 2 SILICA_CELL from the reconciled lots, or else needs at least 3 occupied cargo (capacity minus free storage, carried item bulk and trade reservations). From the observation:
  - With no equipment, capacity is 16 and nothing carried adds bulk, so the hold is `16 - storage`.
  - With equipment (a cargo rig adds 8) or with no storage reading, power stays on offer.
  - Trade reservations aren't observed. They can only make the engine refuse more.
  - The model menu, the role fallback and the generic fallback all read `_options`, so all three follow the check.
- **Effect.** Replaying the function over every power CONVERT in m02's retained logs (34 with an outcome): main keeps all 34. The branch keeps the 23 that converted and the 1 lost to STALE_HEAD, and drops all 11 refused for cargo. Those turns now get m02's other options (HARVEST, SUPPLY, a route to cargo) instead of a refusal.
- **Tests.** `tests/test_convert_power_cargo.py` (5): power with 2 or fewer cargo is dropped, even beside a stale lot list; power with 3 or more is kept; 2 SILICA_CELL feed it with an empty hold; equipment, no storage reading or no lot list keep it on offer; and the menu drops it on an empty hold. 2 of the 5 fail on `c56fdb5` (the other 3 already passed, since power was always kept). Orin 469 OK; Mac 469 OK, 107 skipped.
- **Amendment (2026-11-29 18:00Z, rollout and live check).** Rollout as in D-108's amendment.
  - In m02's canary process (from 16:05Z), power CONVERT reached the menu 8 times by 16:55Z. Each time the hold had at least 5 cargo (free storage 1 to 11 of 16).
  - m02 sent 7 power CONVERTs by 17:05Z:
    - 4 converted;
    - 1 was lost to a Player removal (NOT_IN_WORLD, Noema#986);
    - 1 was still pending;
    - 1 was refused BUDGET_EXCEEDED at 16:10:22Z with 8 cargo showing. It followed a HARVEST whose gain the engine reverted: the next observation showed free storage back at 15 (the Noema#983 pattern). The agent saw a hold the engine didn't have, and no menu check can see that.
  - For comparison, in the hour before the canary, on the old code, 7 of m02's 9 power CONVERTs were refused, all with free storage 15 or 16.

## D-110: the session line counts one session's decisions and memories, not the process's (2026-11-29)
- **Finding.** The session line's `decisions` was `dict(adapter.stats)` and its `memories_recalled` was `adapter.stats_mem`. Both are created once per process and never reset, so each session line carried the running total since the unit started.
  - m04's process from log line 8889 printed decision sums of 37, 76, 110 and 140 for sessions of 31, 31, 27 and 24 turn lines, and `memories_recalled` of 145, 300, 430 and 550.
  - m02's process from line 9162 printed 28, 61, 92 and 123.
  - Only the first session line of each process was right. `decisions.reenter` kept the same value across sessions: m01's last 14 lines read 1, 4, 4, 4, 4, 4, 4, 4, 2, 2, 3, 3, 0, 0, so one removal looked like a re-entry in every later session of that process.
- **Change.** `players.main()` snapshots both counters when a session starts, and the session line carries the difference (`session_decisions`).
  - `health` stays a running total, because `metrics.py` already turns it into per-session cost by differencing against `cost_marks`.
  - A loop-break turn still counts twice in `decisions`: under the source that first chose it, and again under `loop_break`. The turn lines' `turn` numbering and the speaker's social cooldown are built on that sum, so it stays. A session's decisions add up to its turn lines plus its loop breaks.
- **Effect.** Each session line now describes its own session, so `decisions` and `memories_recalled` can be compared across sessions and against the turn lines. Nothing reads these two fields in code: the dashboard and metrics read `health` and the turn lines.
- **Tests.** `tests/test_session_counts.py` (4):
  - The difference by source, including a source first seen this session and the first session of a process.
  - `players.main()` end to end for two full sessions: in each, decisions minus loop breaks equals its turn lines, and `memories_recalled` equals the sum of its turn lines' `memories_used`.
  - All 4 fail on `cd03ef1`; there the second session counts 10 decisions for 5 turns. The end-to-end test passed 3 of 3 runs. Orin 473 OK; Mac 473 OK, 108 skipped.
- **Amendment (2026-11-29 19:50Z, rollout).** Canary m06 on `8d6c1ff` at 18:31:22Z (stop 0.37 s). Its first two session lines on the new code each matched their own turn lines: 32 decisions = 31 turn lines + 1 loop break, `memories_recalled` 155 = the turn lines' 155; then 22 = 21 + 1, 105 = 105. The rest of the fleet took it with D-111 in `c465a3c` (see D-111's amendment).

## D-111: a reflection is shown, and may change, only the knobs its role reads (2026-11-29)
- **Finding.** The reflect request listed all 9 knobs for every role, in the system text and in `current_knobs`. Several of them are read by only one role's code. Across every `knob_patch` since D-105 there were 43 knob requests:
  - 28 moved a knob, 12 asked past a bound (or less than half a step) and moved nothing, and 3 asked for no change;
  - 7 of the 28 moved a knob the role never reads. All 7 were m05 (speaker) asking `inspect_novelty_weight`, which only the archivist's INSPECT rule reads. It went 0.709 down to 0.259 and back up to 0.559, and no code on m05's path reads it, so none of it changed m05's play.
  - The model had no way to know. On the live knob files `current_knobs` was 701 or 702 characters for every member, against a 6,000-character limit for the whole request (D-105).
- **Change.**
  - `rsi.ROLE_KNOBS` names each role's knobs, from the code that reads them:
    - founder: dwell, floor;
    - quartermaster: dwell, floor, harvest batch, scar avoidance, battery reserve, shop margin;
    - custodian: dwell, floor, harvest batch, tool repair floor, battery reserve;
    - archivist: dwell, floor, inspect novelty;
    - speaker: dwell, floor, outreach cooldown;
    - surveyor: dwell, floor, harvest batch;
    - maintenance: harvest batch only. It may not MOVE, RECHARGE or USE_ITEM, so the dwell router and the survival gate read their knobs for it but can't act on them.
  - `reflect()` names only those knobs in the system text and sends only those in `current_knobs`.
  - `normalize_patch(patch, role=)` drops a request for a known knob the role doesn't read and names it under `reflection_fix.unread_knobs`. The rest of the patch stands, and a patch left with no knob request carries no `knob_deltas`.
  - An unknown knob name is left for the knob check, which still refuses the patch (D-108). A role missing from the map is shown every knob, as before.
- **Effect.**
  - The model is asked only about knobs that change its member's play. `current_knobs` shrinks to 92 characters (maintenance) through 464 (quartermaster), which leaves more of the 6,000 for the dossier.
  - Unread knobs keep the values they have now (m05's `inspect_novelty_weight` stays at 0.559, read by nothing). Reflections can no longer move them, and a quarantine signature now covers only the knobs the role reads.
  - This doesn't stop requests past a bound (12 of 43). Those already move nothing, and `knob_patch.changed` shows it.
- **Tests.** `tests/test_role_knobs.py` (14):
  - The map covers every role in `roles.py` with known knobs, and only the archivist has `inspect_novelty_weight`.
  - The speaker is shown its 3 knobs with bounds and step, maintenance its 1, and an unknown role all 9.
  - Unread requests are dropped and named, including after the D-108 rename, an unknown name still fails closed, and the archivist keeps its inspect knob.
  - `players.main()` end to end (D-108 harness, custodian): an outreach-cooldown request is dropped and named while a harvest-batch request in the same patch moves 6 to 7. A shop-margin request alone leaves no `knob_patch` and no `knob_deltas` in the candidate.
  - 12 fail on `8d6c1ff` on the Orin (the 2 end-to-end tests are skipped on the Mac, so 10 there).
  - Two older tests changed to match: the D-105 bounds test now uses the quartermaster, which reads both knobs it checks, and the RFC-0141 prompt test checks `tool_repair_floor` on the custodian.
  - Orin 487 OK; Mac 487 OK, 110 skipped.
- **Amendment (2026-11-29 19:50Z, live replay and rollout).**
  - Before the widen, m05's latest full session (31 turns) was replayed through the live `/reflect` 8 times on each code, nothing written. On `8d6c1ff` all 8 patches asked `inspect_novelty_weight` (+0.1 to +0.15, or -0.1), which no speaker code reads, and would have moved it. On `c465a3c` all 8 asked `dwell_before_route` -1, which the speaker reads (2 to 1), and none needed dropping.
  - Canary m02 at 19:27:35Z (stop 0.34 s). Widen to m03, m04, m05, m01, maint and m06 from 19:41:07Z to 19:45:25Z (stops 0.14 to 0.40 s, no SIGKILL). All 7 units active and taking turns, 0 tracebacks.

## D-112: a store failure on the settle is the world's, not the action's (2026-11-29)
- **Finding.** When the world store fails a player's settle, the engine passes its text through as the refusal code: Postgres `canceling statement due to statement timeout` (SQLSTATE 57014), or a bare gateway `HTTP_5xx`. Every one of the 10 INCIDENTs from 11-27 to 11-29 began with one (Noema#985). Our code counted them as refusals of the action, because `NOT_ABOUT_ACTION` holds only fixed codes:
  - Across every session line on the Orin, 30 sessions carried one (27 timeouts, 3 `HTTP_520`). 17 of them were scored by the RSI ratchet, and the refusal raised each one's `rejection_rate`: fitness was 0.0078 to 0.0417 lower than without it.
  - 3 of the 17 went over the 15% hard-fail line only because of it: m05 twice (1 timeout in 6 turns) and maint once (2 refusals in 10 turns, 1 a timeout). All 3 were BASELINE sessions from before D-107 that ended on the INCIDENT, so nothing was rolled back for them. A canary session like them would have been, had it met no world stop.
  - 4 of the 17 met no world stop, so D-107 doesn't cover them.
  - `about_action` passed the 24 outcome rows with these codes in the transition logs to the consequence model, which learned them as refusals of WAIT, MOVE and HARVEST. In a test, 100 such rows took the model's refusal estimate for a WAIT from 0.125 to 0.9352.
- **Change.**
  - `transitions.store_failure(code)` is true for the timeout text, `57014` and `HTTP_5xx` (exactly three digits). This is the set Noema#985's `isTransientStoreSettlementFail` uses.
  - `transitions.world_code(code)` is `NOT_ABOUT_ACTION` or a store failure. `about_action` and the dossier's world-failure split both use it.
  - `SETTLEMENT_RETRY`, Noema#985's answer to a store failure (on its branch, not on engine main or in production), joins `NOT_ABOUT_ACTION`, so it is ready when that ships.
- **Effect.**
  - A store failure counts in the dossier's `world_failure_count`, not its `rejection_count`. `rejections_by_code` still shows it.
  - The 17 scored sessions replayed with the change: fitness 0.0078 to 0.0417 higher, and the 3 hard fails gone. (Under D-107 the 13 that met a world stop are no longer scored at all; the 4 that didn't are the ones this changes from now on.)
  - The consequence model and the shadow scorer skip these outcomes, as they skip `WORLD_INCIDENT` and `STALE_HEAD`.
  - The session line's `rejections` and D-107's world-stop rule are unchanged.
- **Tests.** `tests/test_store_failures.py` (8):
  - The engine's set is a store failure, including a prefixed timeout text and lower-case `http_503`. `BUDGET_EXCEEDED`, `STALE_HEAD`, `HTTP_404`, `HTTP_5`, `HTTP_5000`, empty, `None` and the integer 57014 are not.
  - `SETTLEMENT_RETRY` is a world code in the dossier.
  - The dossier: m05's 6-turn session with one timeout now has rejection rate 0, and `rejections_by_code` keeps the timeout. An `HTTP_520` is a world failure next to a real `BUDGET_EXCEEDED`. m02's 32-turn session (3 FORBIDDEN, 1 timeout, 1 STALE_HEAD) counts 3 rejections.
  - `about_action` and the consequence model ignore both store codes and still learn `BUDGET_EXCEEDED` and `HTTP_404`.
  - All 8 fail on `f914c0f`, each by assertion. Orin 495 OK; Mac 495 OK, 110 skipped.
- **Amendment (21:55Z, rollout).**
  - **Canary m06** at 20:05:41Z on `0ad7349` (stop 0.15 s, no SIGKILL). Its first session ended `duration_elapsed` at 20:36Z: 31 actions, 0 tracebacks. It carried one `RECHARGE` statement timeout (INCIDENT 11's trigger, 20:30:44Z) and one `WORLD_INCIDENT`, so D-107 left it unscored; D-112's own effect shows only on a scored session that meets no world stop.
  - **Widen** 20:39:13Z to about 20:44Z (m03, m04, m05, m01, maint, m02): stops 0.21 to 0.43 s, except m01 at 28.65 s. Its WAIT, sent at 20:41:49Z, was still in flight and came back as one of the relapse's statement timeouts; the unit then stopped at the turn boundary as D-099 intends (SIGTERM, no SIGKILL). All 7 units active, 0 tracebacks.
  - **Three RSI promotions on D-112 code:** m06 at 0.5447 (21:38Z), maint at 0.6459 and m02 at 0.7274 (both 21:45Z). None of the three promoted sessions carried a store failure, so D-112 didn't change their scores. m02's came with the third `reflection_fix {'dropped': ['knobs']}` (maint 18:33Z, m02 19:58Z and 21:45Z, all accepted).

## D-113: of two HARVEST nodes that yield the same lot, offer only the deeper (2026-11-29)
- **Finding.** Civic Exchange offers two pack HARVESTs: `entity.salvage-cache` (stock 8,726 on 11-28 at 12:38Z, about 6,504 at 23:24Z) and `entity.production-node-ewm`, the Exchange Fabricator (genesis max_stock 9, regen 0.9; observed stock mean 2.24). In the engine (`c13d580`) a hold harvest credits a lot of the room's archetype at a grade set by the node's condition, for energy 2 and compute 1 whichever node it names. So the two give the same lot for the same cost, and only their stock differs. The model sees only the labels, no stock, and it named the Fabricator often. Over all retained transition history (11-28 12:37Z to 11-29 23:24Z, 9,350 observations):
  - 562 of the 888 pack HARVESTs with an outcome named the shallower node (m02 179, m03 31, m06 352), all chosen by the model.
  - 47 of them were refused "There is not enough left to take that much."; the cache drew none. Through 21:14Z, 38 of 41 such refusals came after another fleet member's accepted HARVEST of the same node in the minute between observation and command.
  - The Fabricator's stock capped `_harvest_amount`: the 434 accepted ones with a reported amount took 637 units, a mean of 1.47.
- **Change.** `_options` ends with `_deepest_harvests`. Among the offered pack HARVESTs whose target shows a numeric `stock_amount`, it keeps only the deepest per (stock_resource, grade class), then renumbers. The grade classes follow `harvestGrade`: condition below 50 (WORN), 50 to 84 (SOUND), and 85 or more (REFINED with a plasma cutter, else SOUND; kept apart so a REFINED option is never dropped). A missing condition counts as 100. Ties keep the first in observation order. Treasury harvests (`acting_for`), nodes with no visible stock, unreadable grades and unavailable affordances are left alone, so a menu that had a HARVEST keeps one.
- **Effect.** The replay ran the branch's `_options` over every logged observation:
  - The rule drops a HARVEST option on 1,555 observations. None lost its last HARVEST, no other option changed, and no index was wrong.
  - On the turns that sent a dropped HARVEST, `_harvest_amount` on the kept node asks 969 units, against the 637 reported: a mean of 2.23 instead of 1.47, at the same cost per turn. The 47 "not enough left" refusals have no target left.
  - The model's choice between the nodes was spread across turns. 12 runs of 3 or more back-to-back pack HARVESTs alternated nodes (m02 7, m06 5); with one node offered, each such run trips the loop breaker on its third turn, as it already does for one-node runs.
  - D-113 moves about 28 units an hour of harvest onto the cache. The cache has fallen about 64 an hour since 11-28 12:38Z, all harvesters included: m01 to m06's own accepted harvests account for about 33, and maint adds about 10 accepted 1-unit HARVESTs a session (its last 60 sessions; it keeps no transition log, so no hourly figure). At about 92 an hour the cache lasts about 71 hours from 23:24Z, against about 102 without D-113. Watch it: once the cache is shallower than the Fabricator, the rule follows the stock.
  - Treasury harvests, maint (HARVEST only on the cache) and the free-storage bound are unchanged. Storage-bound refusals stay rare: 3 at an amount equal to free storage, against 120 accepted.
- **Tests.** `tests/test_harvest_deepest_node.py` (12):
  - A shallow equivalent node is dropped and the indices are renumbered; a deeper Fabricator is kept (the rule reads stock, not names); a tie keeps the first in observation order.
  - WORN against SOUND, SOUND against REFINED-capable, and different resources all stay; a missing condition pairs with condition 90.
  - Unreadable stock stays; a treasury harvest stays beside the deepest pack harvest; one node is unchanged; an unavailable deeper node doesn't hide an available one; INSPECT is untouched.
  - 6 fail on `f6ad1d4`, each by assertion. The other 6 pin behaviour that must not change.
- **Amendment (11-30 03:55Z, rollout).** Canary m02 from 00:04:46Z on `bfcc96d` (stop 0.38 s, no SIGKILL, 0 tracebacks). Its first sessions met INCIDENT 12 (23:30Z to 02:55Z), so they are not scored. From the restore to 03:33Z (39 turns) all 4 of its pack HARVESTs named the cache, none was refused "not enough left", and it took 1 loop break. Over the same stretch m06, on old code, sent 6 of 9 to the Fabricator. The widen (`rr_d109_widen.sh`, the other six units) waits for m02's first whole ACTIVE session.
- **Amendment (11-30 04:45Z, rollout).** From the INCIDENT 12 restore to 04:16Z, m02 sent 13 pack HARVESTs, all to the cache, for 57 units (mean 4.38), with no "not enough left" refusal and 0 tracebacks. m06, on old code, sent 16 of its 20 to the Fabricator over the same stretch. Widened with `rr_d109_widen.sh` from 04:21:44Z to 04:26:02Z: stops 0.16 to 0.35 s, no SIGKILL, 0 tracebacks, every unit took turns. All 7 units run `bfcc96d`.

## D-114: no RSI sample from a session in which the world refused everything (2026-11-30)
- **Finding.** During INCIDENT 12 the engine's store stalled and many commands got no answer. noema-client reports such a send as `RETRYABLE_TRANSPORT`, never `WORLD_INCIDENT`. D-107 leaves a session unscored only when a refusal says `WORLD_INCIDENT` or `WORLD_PAUSED`, so 14 sessions were scored in which every command, the opening entry included, was refused `RETRYABLE_TRANSPORT` until the client's breaker (3 failures in a row) ended them `circuit_breaker`.
  - 11 were the opening entry and three re-entries (D-098). Fitness reads the turns a session tried, and world codes are outside its rejection term (D-086, D-112), so each scored exactly 0.4625 whatever the persona. The other 3 scored 0.7625 (m03: REPAIR, REPAIR, MOVE) and about 0.26 (maint, three WAITs, twice).
  - 8 were candidate scores in three rollbacks, each patch quarantined: m02 and m06 on three empty sessions each (0.4625 against bars of 0.6839 and 0.5122), maint on two empty sessions and one in which 13 of 16 actions landed (mean 0.3881 against 0.5632).
  - 3 were the third session of a promotion: m03 0.6921, m04 0.4571, m05 0.5706. The last 3 became baseline samples (m02, m04 and m05, 0.4625 each). Together they left six samples in baseline windows.
  - In all 2,915 retained session lines these 14, all during INCIDENT 12, are the only scored sessions without a `WORLD_INCIDENT` or `WORLD_PAUSED` refusal in which nothing the Player chose landed and every refusal was a world code.
- **Change.** `telemetry.world_refused_all(turns)` is true when at least one turn was refused, every refusal carried a world code (`transitions.world_code`), and no action the Player chose was accepted. The opening `ENTER_WORLD` is the client's own, so its acceptance doesn't count. `players.main()` then treats the session like one that met a world stop: no fitness sample, no reflection, `reflection: "skipped"`. `rejection_summary` now shares its refusal reader with the new function; its output is unchanged.
- **Effect.** Replayed over the 2,915 session lines, the rule fires on 257 sessions:
  - 242 were already unscored (D-101, D-107);
  - 1 was scored before D-107 existed (m04, 11-29 about 12:30Z, with a `WORLD_INCIDENT` refusal that D-107 now catches);
  - the 14 above, and no other scored session changes.
  - Of the scored sessions the client's breaker ended, the rule leaves 139 alone; `BUDGET_EXCEEDED` ended 120 of them.
  - Nothing to clean up. By 06:33Z on 11-30 the six samples had aged out of every window, as m04 (05:58Z), m02 (06:08Z), m03 and m05 (06:28Z) promoted again on clean sessions. The three quarantined patches stay quarantined: a quarantine blocks only an identical patch (the signature hashes the whole patch), and no registration has been refused as quarantined since D-108 began logging the reason.
- **Tests.** `tests/test_world_refused_all.py` (10):
  - The live shapes: the opening entry and three re-entries, maint's three WAITs and m03's REPAIR, REPAIR, MOVE, all `RETRYABLE_TRANSPORT`; an accepted opening entry followed by store failures and `STALE_HEAD`.
  - Still scored: a landed action, a landed re-entry, a persona code among world codes (`BUDGET_EXCEEDED`, `FORBIDDEN`, a masked `FORBIDDEN`), and no refusal at all. `rejection_summary` output is unchanged.
  - End to end through `players.main()` with the real client: a session whose commands all get `RETRYABLE_TRANSPORT` ends `circuit_breaker` with `rsi` null and no baseline sample; one ended by `BUDGET_EXCEEDED` is still scored BASELINE.
  - 5 fail on `5668068`, each by assertion. Full suite on the Orin: 517 OK.

- **Amendment (11-30 07:23Z, rollout).** Canary m06 from 06:46:52Z: 30 turns, normal duration end, zero tracebacks. Widen 07:18:14Z to 07:22:41Z, stops 0.17 to 0.39 s, no SIGKILL. All seven units took turns with zero tracebacks, world ACTIVE. No qualifying live outage session has exercised the new skip rule yet.

## D-115: read-only retained-log outcome reports (2026-11-30)
- **Finding.** Post-deployment counting lived in operator scratch scripts. Outcomes arrive after sessions close and have no timestamp, so unlabelled turns cannot safely be treated as accepted, and limiting scans to a few recent segments can miss retained evidence.
- **Change.** `noema_orin.postdeploy` reads all retained numbered transition segments and the current file through the existing reader, selects finite epoch windows, and joins by (session, turn). Exact duplicates count once; missing, invalid, contradictory and conflicting labels stay unknown. Output contains aggregate telemetry only, with bounded refusal codes, explicit NO_LOGS and READ_ERROR statuses, and no observation or argument payloads. Documented in `docs/POSTDEPLOY-REPORT.md`; specification Orin#287.
- **Effect.** A real read-only run on the Orin over 08:31:33Z to 09:30Z returned 347 turns: 308 labelled (287 accepted, 21 refused), 39 unknown. maint has NO_LOGS. This is retained Controller telemetry, not a canonical world-health claim or complete deployment acceptance. The tool changes no agent behavior, writes no logs or databases, needs no credentials and requires no package install or unit restart.
- **Tests.** Nine initial contract tests failed by assertion before implementation at 09:35:41Z. Twelve tests now cover archive/tail joins, complete segment traversal, session identity, duplicates and conflicts, window edges, malformed outcome labels, missing logs, corrupt gzip, sanitized output, fleet totals, read-only file bytes and CLI validation/exit codes.

## D-116: approved production Supabase Micro compute (2026-11-30)
- **Finding.** Production Noema used Nano compute with 433.93 MiB usable RAM. Before the resize, MemAvailable was 130.68 MiB and swap remained in use following the earlier Postgres stall. This motivates more memory but does not establish the cause of every earlier outage.
- **Change.** User approved Nano-to-Micro at 09:53:58Z. After healthy preflights, all seven Orin player units stopped gracefully. A single PATCH to production project `dezykkherxlaysxyvgbs` billing/addons with compute_instance/ci_micro returned HTTP 200 at 10:06:49Z. Acceptance `vfhkwxbiqgnjqfbpyobr` stayed Nano. Credentials remained task-scoped in memory, with no ACL change, token rotation or secret persistence. An initial read-only preflight required correcting the API's paginated project-list response, before any stop or mutation.
- **Effect.** Production reported Micro with auth/db/rest ACTIVE_HEALTHY at 10:07:42Z and again 10:08:02Z. Usable RAM rose to 933.17 MiB. At 10:11:09Z, MemAvailable was 549.10 MiB, pg_up was 1 and swap-in/out counters were zero since boot. These are short post-reboot measurements, not proof of sustained pressure relief or non-recurrence. World readiness samples stayed ACTIVE/HEALTHY, no guarded restore. REST briefly read unhealthy on the final 10:11Z probe, then all three services passed an independent recheck around 10:12Z.
- **Tests.** Journal evidence: seven stops in 0.15 to 0.39 s without SIGKILL, seven starts at 10:08:06Z. Every agent logged four turns after its current header with zero tracebacks by 10:11:40Z, dashboard HTTP 200. Sequence 106984 had not advanced by 10:16Z. The canonical row exists by SQL, but PostgREST head reads return HTTP 400 with `work_mem` rejected as `8mb`, while service_role stores `8MB`. This matches upstream PostgREST#4955's lowercasing bug. The first retained-log report after restart counted 24 labelled turns, all SETTLEMENT_RESYNC, and 10 unknown. Therefore process health is not committed-write recovery. A separate production configuration correction to equivalent unitless 8192 kB plus PostgREST config reload was proposed at that point.
- **Amendment (11-30 10:28Z, approved configuration correction).** User authorized the correction at 10:23:15Z. The production-only ALTER ROLE and NOTIFY returned HTTP 201 at 10:23:56Z. Readback stores `work_mem=8192`, config reload is logged, and canonical-head REST reads now repeatedly return 200. Overview reads aligned revision 55841 with zero unsettled. The equivalent 8 MiB limit is unchanged. Committed sequence remains 106984: a 65-second production tail captured five `save TOOBIG; no safe compaction available` errors and player observations fail COMMAND_FAILED. The deployed safe save path refuses persistence rather than deleting Players. Exact oversized field is not yet measured. Evidence is on Noema#986, issuecomment-7275652036. No world-data deletion, restore, acceptance change or engine deployment occurred. Recovery remains blocked on a lossless engine persistence solution, with production deployment separately gated.

## D-117: outcome-grounded persistent agency and opt-in Civic Steward charter (2026-11-30)
- **Finding.** OBSERVED at `5c769c9`: agenda progress is recorded before submission, missing targets can satisfy targeted goals, and some planners write completion markers while merely proposing actions. Founder's bootstrap mission needs enduring purpose without replacing Aphelia's identity or granting new authority.
- **Change.** Operator's November 30 program authorizes Controller-local source improvements, specified in `docs/agency/SPEC.md` and Orin#292 with tickets #293 through #296. The candidate adds exact settled-outcome reconciliation, consequence-based durable goals, immutable six-role charters, dry-run/atomic configuration migration, deterministic need-gated strategy, atomic advisory leases and redacted native dashboard telemetry. Founder remains the internal compatibility key; Civic Steward is separately opted-in configuration, not a canonical rename or office. Existing permissions, world settlement, official-client transport, persona immutability and stop controls remain unchanged.
- **Effect.** Implemented source at `b047d7074426f4fa2452b119c6af4e6b7020efe7`, not installed or activated. Selected proposals no longer establish completion facts. Unsupported benefit predicates stay NOT_COMPUTABLE. The official-client 0.2.0 canonical observation lacks genesis, so a local charter cannot activate by substituting configured identity. Legacy unbound agendas remain compatible; already-bound goals require fresh observed identity. No live actor migration, package installation, service restart or deployment occurred. Historical private markers and persona versions were preserved. Full scope, limits and continuation: `docs/agency/DELIVERY.md`.
- **Tests.** Assertion-red regressions preceded implementation. Integrated Mac official-client suite: 650 tests OK, one skip, 70.226 s. Mac no-client suite: 650 OK, 139 explicit skips, 13.083 s. Physical Orin isolated-source suite: 650 OK, zero skips, 95.685 s, using the existing client interpreter without installation or service changes. The six-role actual-module evaluator passes 48 cases; accepted receipts remain distinct from useful outcomes. Migration/rollback, interruption, exact/delayed/duplicate/masked outcomes, goal restart continuity, claim races/scopes, redaction and actual scoped SIGTERM checks are covered. These results do not establish live effectiveness or a whole-fleet performance improvement.
- **Amendment (11-30 12:27Z, source qualification).** Orin#297 publishes hardened source `480680b138ea28d03dcbd4aec07b6829c2fbdb25` for normal independent review. Known contradictory outcome identity is rejected before facts or agenda progress, and a concrete SQLite test handle leak is fixed without suppressing warnings. Exact source passes 658 physical Orin tests with no skips, 658 Mac official-client tests with one skip, and repository REVIEW acceptance in both profiles with one and 142 explicit skips. The actual-module evaluator passes all 48 cases. All 11 source-head CI checks passed. Documentation-only receipts require final-head CI. Review requests are assigned to Badri-Rajendran and prabu-openclaw. No source merge, package installation, charter activation, live migration or deployment occurred.
- **Amendment (11-30 12:37Z, automated review repair).** Finding 4739168720 identified repeated one-shots before session-end receipts. After assertion RED, `5909b196e53ea2c6fbb269322212035cbdef9ffb` adds bounded semantic pending suppression, preselection eligibility and final WAIT without loop-break wandering. Pending is not accepted or completed. Known rejection releases eligibility, retained unknowns survive sessions/restart within retention bounds, different observed scopes do not block each other, and repeatable harvest stays eligible. Eleven new tests bring exact source qualification to 669: physical isolated Orin OK with no skips, Mac official-client OK with one skip and no-client OK with 153 skips. All 48 evaluator cases pass with the new digest recorded in EVALUATION.md. No live change or review bypass occurred. Fresh published-head CI and normal independent review remain shipping gates.
- **Amendment (11-30 12:50Z, unknown transport settlement).** Fresh finding 4739304232 on `7545c6a` correctly identified that an unanswered send was recorded as rejected, releasing pending one-shot suppression. Actual SDK assertion RED preceded `3d8860f7a8b4a7026b4cacd2b0de185a6e2bd767`: transport/protocol/store/settlement ambiguity and HTTP 5xx now stay unknown and unprocessed, without facts or goal progress. Definitive rejection still releases eligibility. Ten new tests bring exact-source qualification to 679: isolated physical Orin OK with no skips, repository REVIEW official-client OK with one skip and no-client OK with 154 explicit skips. All 48 unchanged evaluator cases pass. The earlier all-green CI receipt qualifies only `7545c6a`, not this changed source. Final-head CI and normal independent review remain required. No live installation, restart, migration or deployment occurred.
- **Amendment (11-30 13:05Z, original-goal receipt retention).** P2 finding 4739459150 reproduced refresh discarding an original repair goal before its accepted pre-expiry delta was reconciled at session end. Assertion RED on `bf3c403` preceded `b69f24f4eaa04e62d1eb3f089a5c7eac2b84fd3c`: only successfully journaled proposals retain their original goals in a bounded 64-entry receipt-only archive inside existing `agenda.json`. Five runnable slots, original TTLs and identity checks are unchanged. Terminal history keeps actual newest entries. Six new regressions cover persistence, exact-once delayed completion, negative controls, actual adapter binding and overflow non-eviction. Exact source passes 685 tests on isolated physical Orin with no skips (98.450 s), Mac official-client with one skip (71.630 s) and no-client with 156 explicit skips (15.784 s). All 48 evaluator cases pass with digest `004902c3d22f5403467df32da3aa078bdb5583174eac16a5c1c47eab697733c3`. Historical `bf3c403` had 11 SUCCESS checks; final published-head CI and normal independent review remain required for the changed source. No merge, installation, restart, migration or deployment occurred.

## D-118: isolated cognitive depth and cooperative planning (2026-11-30)
- **Finding.** OBSERVED: PR #297 establishes the foundation but leaves general dependencies, fairness, broader profile isolation, relationship decay and longitudinal behavior as separate work. D-080 Stage 1 already runs shadow predictions, and the post-CONVERT-loop measurement does not qualify a Stage 2 veto.
- **Intent.** Operator request at 13:23:12Z authorizes source-only Phase II implementation through the Pocock specification/ticket/TDD/review workflow, stacked on exact foundation `e47055df8eef04bd1472542ff1e90394e37c5cc1` in an isolated worktree. Extend existing stores and modules for bounded plans/projects, evidence-based relationships, scope isolation, advisory fairness, resource admission and redacted evaluation. Specification: `docs/agency/phase2/SPEC.md`.
- **Boundaries.** No live install, restart, migration, enrollment, world mutation, engine deployment or review bypass. PR #297 human review, authenticated genesis and healthy-world qualification remain independent activation gates. D-080 Stage 2/3, pooled private tables and learned prediction-based ranking remain unauthorized. Public readiness/configuration cannot supply authenticated identity. Physical source tests may use an isolated directory and existing interpreter only.
- **Effect and evidence (14:08Z).** OBSERVED source-only implementation at `c68ef4f1bd1d254af4df5df055c7c142885a0fc1`: scoped persistence, durable dependencies/projects, grounded institutional/relationship depth, existing Stage 1 holdout evaluation, fair advisory/backend admission and redacted native telemetry. Exact source passes 843 tests on isolated physical Orin with no skips (125.208 s), repository REVIEW with official-client source (one skip, 75.053 s) and without SDK (202 explicit skips, 18.328 s). Preserved foundation evaluator passes 48 cases and Phase II evaluator passes 13 actual-module scenarios with mutation controls. Source review and owning-client/install/activation gates remain independent. CLI exits 4 before credentials or gameplay because authenticated genesis and safe public read-only observation are unavailable. Live effectiveness, causal learning and fleet resource improvement remain NOT_COMPUTABLE. No install, restart, migration, world command or deployment occurred. Packet: `docs/agency/phase2/DELIVERY.md`.
- **Amendment (14:24Z, independent scope review repair).** Independent P1 `4740368020` exposed raw receipt namespace loss before strict validation. Assertion RED with 32 failing subcases preceded `776a2b48e4b4faa27da583cec5020666acf52f25`. Strict Phase II reconciliation now validates raw scope before lossy projection, completion facts, goal progress, processed checkpoints and shared contributions. Conflicts stay unknown; corrected receipts reconcile exactly once; mismatched reports cannot label transitions accepted. Seven new actual-SDK tests raise exact-source acceptance to 850: physical isolated Orin OK with zero skips (132.556 s), repository REVIEW official-client source OK with one skip (76.235 s), no-client OK with 209 explicit skips (21.021 s). The preserved 48-case and Phase II 13-scenario evaluators pass on Mac and Orin with matching respective digests recorded in DELIVERY. Python 3.10 fixture authorizer resets were made portable without weakened assertions; final native-version CI and fresh independent review remain required. No live change or approval bypass occurred.
- **Amendment (14:39Z, independent terminal-label review repair).** P2 `4740552156` exposed aggregate validation counters admitting journal-overflow and unknown results as training labels. Assertion-first source `de48e16e809c2e0acad7ed750ff22aa1ef174495` requires individually matched, raw-scope-validated terminal journal receipts at original report ordinals. Explicit settled acceptance and definitive rejection remain distinct from ambiguity. Missing log appends abstain, and strict labels deduplicate after successful writes. Eleven new SDK regressions pass. Exact source passes 861 isolated physical Orin tests with zero skips (135.489 s), repository REVIEW with official SDK source (one skip, 74.837 s) and without SDK (220 explicit skips, 19.287 s). Both 13-scenario Phase II and 48-case foundation evaluations pass on both hosts with matching digests recorded in DELIVERY. Historical all-11 CI success on `7aec466` does not qualify this newer source. Fresh CI, independent review and all prior activation gates remain required. No live changes or review bypass.
- **Review authorization (14:46Z).** Operator explicitly requested Copilot review and acceptance as a partner-agent reviewer at 2026-11-30T14:46:08Z. Official Copilot review endpoint returned HTTP 201 at 14:46:38Z, request `RR_kwDOVelEVM72Wabe`, PENDING for PR #305 at `481565fe45e8d4b4318d5998079ca6b8ecabd2ad`. Accept the substantive review as partner-agent evidence and address findings through the same tests-first qualification path. This does not invent an approval, modify GitHub protection rules, authorize admin bypass or permit live installation/activation. All 11 CI checks passed on that exact head at 14:46:08Z; fresh Codex source review on unchanged `73fb92a` found no major issues. Copilot's result must be fetched before claiming clearance. The first review (`6114288615`, 14:46:44Z) could not run due to insufficient requester quota. Following its suggestion, one Lite-effort retry returned HTTP 201 at 14:47:33Z, request `RR_kwDOVelEVM72WcWo`. Substantive partner review `6114406154`, submitted 14:54:01Z on `481565f`, reported four valid issues: equal-sequence room mutation, cross-target receipt replay, unnormalized project identity aliases and hidden legacy agenda work. Each was reproduced by assertion before repair; two disjoint implementers and root integrated fixes in `92e31ac733326bafa40a27dc9b26c35df6b5feec`. Twenty-three added regression tests and 60 Phase II adapter regressions pass. Exact-source qualification passed 884 tests on isolated physical Orin with zero skips (137.046 s), repository REVIEW with SDK source (one skip, 75.041 s) and without SDK (222 explicit skips, 16.868 s). Both hosts passed all 13 Phase II scenarios and 48 preserved foundation cases with matching digests recorded in DELIVERY. All 11 exact-head CI checks succeeded on documentation head `05ea609f9e1addf5582a4139b60c4f4931548276`, workflow `46446006711`, verified 15:06Z. Refreshed Copilot review `6114608678` reported quota exhaustion, not clearance. Fresh independent Codex receipt `7282489623` at 15:08:14Z found no major issues on that exact head, with zero code/tests/scripts difference from qualified `92e31ac`. All four proven repaired Copilot threads were resolved after those receipts. GitHub reported PR #297 and #305 CLEAN with empty reviewDecision at 15:08Z, so no mandatory human-only protection gate is inferred from normal outstanding review requests. No merge or rollout authority is inferred. The final documentation-only head must pass its own CI. No billing source, budget, quota or protection setting was changed.

## D-119: source-only authenticated civilization compatibility (2026-11-30)
- **Intent.** Operator instruction at 15:15:35Z requests cross-repository living civilization integration. Continue in a separate branch stacked on exact PR305 `1c107edcd3e86586644891ffb56305563e77ac7e`, not the default foundation baseline. Owning contract proposal is Noema-Specs#481, with candidate RFC0145. Root integrates authenticated runtime/client source, strict no-entry observation, isolated legitimate-mechanic campaigns and accepted-scope WATCH changes.
- **Orin scope.** Add source-only compatibility qualification for the official client's strict authenticated observation API and existing PersistenceScope. Expected scope only compares. It cannot supply absent world/genesis identity. Preserve pending report ownership, historical stores and private cognition. Candidate SDK compatibility is not a release or proof of deployed support.
- **Boundaries.** Keep `--agency-phase2` blocked before credentials, client initialization or cognition. No install, service restart, migration, world action, production deployment, client release, actor alteration or charter activation. Independent runtime recovery, normative contract acceptance, compatibility qualification and separately approved operator canary remain gates. Synthetic or loopback evidence is not live effectiveness.
- **Evidence.** OBSERVED starting source and default heads fetched 2026-11-30 15:16Z. Current source-level SDK/runtime changes are candidates only. Exact qualification results and remaining decisions will be recorded in `docs/agency/civilization/DELIVERY.md` and the continuation handoff.

## D-120: staged living-civilization rollout prerequisites (2026-11-30)
- **Intent.** The operator approved the concrete rollout plan with `execute` at 2026-11-30T20:06:16.956Z. Implement and qualify the remaining source prerequisites, refresh the official-client release candidate, prepare reversible single-resident installation and truthful private telemetry. This starts from merged Orin main `5b34105632fec13be04413285dda0c797b920013`.
- **Boundaries.** SDK publication, production package installation, live charter migration, resident activation and fleet widening remain separate approvals, exactly as specified in the approved plan. Keep the Phase II resident CLI fail closed until the released SDK, installation/default correctness and live preflight gates are satisfied. No production restart, world command, new Player, credential expansion, offline research activation or maintenance-role change is authorized by this source phase.
- **Acceptance.** Tests-first hard request deadlines, host-wide request admission and reboot-domain handling, authenticated scope before scoped persistence, unchanged legacy defaults, aggregate dashboard truthfulness, and source-only rollback preparation. Actual server-side GPU cancellation is not inferred from closing a client connection. Specification: `docs/agency/rollout/SPEC.md`.

## D-121: Stage 1 offline qualification reporting (2026-11-30)
- **Intent.** The operator confirmed the existing offline consequence-evaluation report as the only interface for the first Adaptive Edge Cognition slice. Continue D-080 and [Spec #194](https://github.com/Zero-State-LLC/Noema-Orin/issues/194) through [ticket #315](https://github.com/Zero-State-LLC/Noema-Orin/issues/315).
- **Boundaries.** Report matched candidate and training-prevalence Brier scores by allowlisted action, with known-label coverage and explicit denominators. Preserve existing report fields and holdout behavior. No new estimator, policy threshold, ranking, veto, private-data access or operational change.

## D-122: recoverable dependency waits (2026-11-30)
- **Intent.** The operator accepted the three design rounds and confirmed a tests-first Controller-local slice through the existing agenda and receipt journal. [Spec #317](https://github.com/Zero-State-LLC/Noema-Orin/issues/317).
- **Rule.** A verified result proven strictly before prerequisite expiry can clear only its direct dependency edge, even if delivered later. The original dependent keeps its own identity, expiry and normal checks. Rejection, missing or contradictory proof, and expired or manually held dependents do not resume through this mechanism. Preserve the wait and resolution as bounded local history.
- **Boundaries.** Do not reattach abandoned SDK sessions, broaden canonical authority, extend receipt limits, replay actions, enable the resident CLI, deploy, or activate a canary.

## D-123: approved isolated inactive m03 installation (2026-11-30)
- **Intent.** SDK publication was separately approved at 21:42:09.781Z. The operator then answered `yes` at 22:01:57.303Z to a reversible isolated inactive m03 installation, explicitly without service restart or activation. Tracking: #322, child of #310.
- **Change.** A new private mode-0700 candidate `~/noema-inactive-m03-THY3CMwG/.venv` contains only reviewed Orin wheel `cb14c852` from source `7da7bcc` and published SDK 0.3.0 wheel `9cb416d0` from source `9a8ba281`. Offline installation used local wheels, `--no-index --no-deps --no-cache-dir`, and a cleared environment. Existing production SDK 0.2.0 and package source were not changed.
- **Acceptance.** Actual physical Linux aarch64/Python 3.12.3 installed-path acceptance passed at 22:07:36Z, with all 73 Orin and 29 SDK package members matching artifacts, safe synthetic/default CLI behavior and Phase II refusal before client/private-root access. Separate installed SDK byte/METADATA and credential-free refusal acceptance passed at 22:08:42Z. All six resident PIDs, restart counts, starts and public package hashes were identical before/after. Details: `docs/agency/rollout/INACTIVE-INSTALLATION.md`.
- **Boundaries.** No selection, restart, private-state access or migration, live observation/world action, maintenance change, dashboard deployment or activation occurred. Rollback means leaving the disjoint candidate unselected. Bounded live entrypoint, trusted hardware/backend resource controls, authenticated private charter/migration/stop review and separate single-resident activation approval remain gates. Parent #310 remains open; live effectiveness is NOT_COMPUTABLE.
- **Amendment: final acceptance.** The 22:07/22:08 receipts above are initial checkpoints. Two rounds of independent review found verifier-only gaps: installed bytecode that could run instead of verified source, metadata read through symlinks, and an output limit enforced only after exit. Each was reproduced and then repaired tests-first. Startup-hook refusal was added the same way. The final helpers passed the same installed candidate at 22:47:27Z, and the production comparison at 22:47:28Z was unchanged. No package was reinstalled. SDK 0.3.1, released at 22:34Z, is not installed; moving to it needs its own approval.

## D-124: native CPU receipt lab boundaries for #337 (2026-12-01)
- **Authority (ADVERSARY M2).** The terminal-proof rule and the five bullets that follow it are owner decisions (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). The Timeout hold release, Crash after receipt, NEVER_STARTED tombstones, #337 closure, Global single hold, and Enforcement timing bullets are owner decisions (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). The terminal-proof text is copied verbatim from commit `9462493` ("Record owner-confirmed D-124 rule for terminal frames received before death", 2026-12-01 6:03 AM PT, on PR #340), which the owner confirmed as his own decision. A later change to these bullets needs a new owner confirmation cited here.
- **Terminal proof received before backend death. Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). Text verbatim from commit `9462493`:**

  > **Terminal proof received before backend death (operator confirmed).** A peer may commit a fully received terminal frame after the backend dies if it received the whole frame before death, authenticates it for the exact request, verifies the matching batch fence and closure, and holds the current-writer guard through the #333 commit. A lost ACK does not invalidate that proof. Process exit alone, a partial or uncertain frame, or a revoked writer does not release the hold. Applies to the off-board `COMPLETED` path under #330; no new cancellation proof or process-exit recovery rule.

- **Normative model.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). The merged #333 single-hold fixture (`src/noema_orin/terminal_reservation.py`) stays normative for Orin and for #337. The two-slot ledger carried in #339 (`docs/agency/rollout/native-cpu-review/`) is a lab-only model; evidence against it does not satisfy #337 closure. Mapping: `docs/agency/rollout/native-cpu-review/MAPPING-333.md`.
- **HTTP is not completion.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). Only a durable `COMPLETED` receipt counts as completion; HTTP status and tokens never do. This stays a written rule; no `src/` change until an Orin consumer exists.
- **Empty prompts.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). In the lab, an empty prompt is rejected before the hold is claimed and the exact reservation is tombstoned `NEVER_STARTED`.
- **Server time limit.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). A llama.cpp server-side time limit (`t_max_predict_ms`) is a local timeout under #330: no `COMPLETED` publish, the hold is retained.
- **Boundaries.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). Review artifact only; no release, resident inference, service change or live admission. #337 remains open.
- **Timeout hold release.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). After `t_max_predict_ms` fires, the hold is released automatically only after the process is confirmed dead and a durable `FAILED` receipt is written. Until an Orin consumer exists this stays a written rule with no `src/` change.
- **Crash after receipt.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). If `COMPLETED` is durable and the process dies before replying, a same-key retry returns the stored result and nothing reruns.
- **NEVER_STARTED tombstones.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). `NEVER_STARTED` tombstones are kept at least as long as their matching reservations; pruning is undecided.
- **#337 closure.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). #337 closes only with a native CPU run on the #333 single-hold fixture producing durable `COMPLETED` receipts, plus one ADVERSARY pass on that evidence, plus Danny's explicit yes. CI alone never counts.
- **Global single hold.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). At most one `RESERVED` or `RUNNING` hold may exist across all keys, and every gate and script must check every hold, not only the named key. It is enforced in code by the #344 gate fix (`854b715`).
- **Enforcement timing.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). The global single-hold rule is enforced in code now, via the #344 gate fix. Auto-release stays a written rule with no `src/` change until an Orin consumer exists.

## D-125: Strategic Realignment Phase 1 — Hygiene, Canonical Outcomes, and `--independent-mode` (OD-05 through OD-08)

- **Owner approval (`2026-12-01`):** Daniel (CTO) approved `OD-05`, `OD-06`, `OD-07`, and `OD-08` for Phase 1 of the NOEMA Strategic Realignment.
- **Workstream pauses (`#336`, `#337`/`D-124`, `#194`):** Execution of `#336` (PSI kernel), `#337`/`D-124` (native CPU receipt lab — owner rules preserved intact), and `#194` (Stage 2) is **PAUSED** until a follow-up PR upgrades to `noema-client 0.3.2` and a single-resident canary proves non-zero canonical `useful_outcomes`.
- **`noema-client 0.2.0` continuity:** Phase 1 retains `noema-client 0.2.0` compatibility, existing production defaults, and the `--agency-phase2` fail-closed guard; shim removal awaits the `noema-client 0.3.2` upgrade PR. All 6 resident identities (`Aphelia`, `Tallow`, `Rivet`, `Vellum`, `Cantor`, `Perigee`) are preserved.
- **`noema-orin-memory` (`memory_sync.py`):** Formally scoped strictly as an **optional private house-fleet backup** while the physical Jetson Orin house fleet still uses `noema-memory-sync.service`. Passing `--independent-mode` disables `MEMORY_SYNC_URL` / `MEMORY_SYNC_TOKEN` and avoids opening `shared/map.db`, `cohort.tsv`, `shared/home_org`, or SQLite target leases (`claim_target`), enforcing `PSR-1:66` per-resident isolation while lifting legacy `DENY_ALWAYS` bans on standard interactive verbs (`TRADE_PROPOSE`, `CONTEST`, etc.) and keeping destructive/admin guards intact.
- **Hygiene & truthful telemetry:** Reconciles `G-001` (`ADR-013` / `D-082`) and `Zero-State-LLC/noema-client` ownership docs, fixes `ORG_GOVERNANCE_RULE` -> `ORG_OFFICE_ACT` (`governance_rule` arg) in `outcome_memory.py`, removes dead `voice.py` and unreachable `"escalate"` routing branch, documents `NOEMA_TRT_EMBED_URL` accurately as GGUF `llama-server` embeddings (not TensorRT), and replaces hardcoded `NOT_COMPUTABLE` `useful_outcomes` with deterministic `compute_useful_outcomes(...)` backed strictly by verified settled canonical receipts (returning `NOT_COMPUTABLE` only when `denominator == 0`).

## D-126: Strategic Realignment Phase 2 — `noema-client 0.3.2` Upgrade & Shim Removal (OD-08)

- **Pin unification (`2026-12-01`):** Declares `noema-client>=0.3.2; python_version >= '3.11'` in `pyproject.toml`, unifies all CI client jobs (`production-client-suite`, `readonly-rollout-suite`, `official-client-loopback`) on `Zero-State-LLC/noema-client` commit `d64f7cdf5bbbc413b0f17e7873dd441df07513e1` (`v0.3.2`), updates `SUPPORTED_CLIENT_VERSIONS` in `official_client.py` and `official_isolated.py` to `{"0.3.2"}`, and updates `README.md` (`v0.3.2` replaces `D-087`'s `v0.2.0` pin).
- **Compensating shims removed (`OD-08`):**
  - Deletes `src/noema_orin/ws.py`; `players.py` relies on `noema-client 0.3.2`'s native `WebSocketGateway` keepalive (`ping_interval=20, ping_timeout=20`) and `is_retryable_ws_error` (`ConnectionClosed`) handling.
  - Simplifies `PacedAdapter` in `players.py` to stay non-blocking while passing `stop_event=stop` natively to `client.play(...)`, and updates `telemetry.py` to consume `PlayReport.opening_entry` and `PlayReport.turns` natively without bare-`CommandResult` list shims.
  - Delegates transient store/rate/session refusal classification in `transitions.py` (`NOT_ABOUT_ACTION`, `store_failure`, `outcome_of`) and `outcome_memory.py` to `noema-client 0.3.2`'s `FailureClass` (`STORE_UNAVAILABLE`, `RATE_LIMITED`, `PLAYER_UNAVAILABLE`, `WORLD_FORBIDDEN`, `COMMAND_RECEIPT_MISSING`, `IDEMPOTENCY_CONFLICT`) and native `#58` `ACT_RESULT` `ok=false` verdict.
  - Removes `D-097` `convert_mode` manual patching and `D-098` `"enter the world first"` prose-scraping in `orin_adapter.py`, replacing `_needs_reentry` with structured `in_world is False` / `error_code == "NOT_IN_WORLD"`, surfacing `office_lines`, `board_lines`, and `contests` alongside `culture_lines`/`inherited_lines`/`rumor_lines` in `_ask`, and simplifying `_cmd_args` fallback where structured `noema-client 0.3.2` arguments are forwarded natively.
- **Preserved invariants:** Keeps `--agency-phase2` fail-closed guards, all 6 resident identities (`Aphelia`, `Tallow`, `Rivet`, `Vellum`, `Cantor`, `Perigee`), `D-124` (untouched), and `memory_sync.py` (disabled in `--independent-mode`).

## D-127: v1 architecture work order adopted (2026-12-08)

- **Intent.** The owner asked for a work order to get the most out of the Orin before v1. They merged it as #390 (`4bb2dd6`; their words: "Yes, merge it") and then said "continue". [`docs/handoff/V1-ARCHITECTURE-WORK-ORDER.md`](docs/handoff/V1-ARCHITECTURE-WORK-ORDER.md) is therefore the current plan. Its scope rests on Noema-Specs ADR-015 OD-10 (bounded inference optimization, NVIDIA acceleration evaluation, #355, #336, #337, #194 and persistent agency). OD-11's semantic freeze still applies.
- **Boundaries.** This entry authorizes source, documentation and read-only work only. The work order's §8 gates are unchanged, each needing its own owner approval: live installs and restarts, merges (no standing grant), `--agency-phase2`, the #310 canary, #194 Stage 2, a kernel rebuild or reflash, training on other Players' content, #337 closure, and anything in Noema or Noema-Specs. `G-001`, `G-002` and `G-003` stand.
- **First evidence.** Read-only box verification: [`docs/evidence/BOX-VERIFICATION-2026-12-08.md`](docs/evidence/BOX-VERIFICATION-2026-12-08.md). It found MAXN_SUPER on the Super board config, `jetson_clocks` not applied, `CONFIG_PSI` not set and no zram. Since the 2026-12-07 restart the model decided about 15% of fleet turns, all of them m06's. m01, m04 and m05 run almost entirely on the deterministic planner. m02 spends 61% of its turns in idle_skip or loop_break, and m03 spends all of them there. These are `TELEMETRY` shares of log lines, not canonical outcomes. A first count mixed windows across the restart and is corrected in the receipt.

## D-128: v1 cognition loops, one inference scheduler and the operator hub (2026-12-08)

- **Intent.** This is slice 2 of the D-127 work order (§3 to §5, §7.2). The owner's "continue" covers writing the target architecture down before any of it is built. The decision lives in [`docs/adr/0002-v1-cognition-and-scheduler.md`](docs/adr/0002-v1-cognition-and-scheduler.md) (an Orin ADR, distinct from the Noema-Specs cognition-boundary ADR-0002), and the behaviour contract in [`docs/agency/v1/SPEC.md`](docs/agency/v1/SPEC.md).
- **What is decided.**
  - The model gets three roles beyond the turn choice: picking the next goal at goal boundaries (the GoalPlanner), drafting grounded text for the speech the playbooks already send, and local session reflection.
  - The model proposes and code disposes. Output that fails validation abstains; it never falls through to free activity.
  - Every model call goes through one scheduler with priority classes, deadlines, token caps and #337 terminal receipts. Today (`OBSERVED`), production `_chat` reaches llama-server directly outside `--agency-phase2`, and `ScheduledInferenceExecutor` serves only the benchmark harness.
  - Host admission uses signals the stock kernel has, under their real names. PSI stays `NOT_COMPUTABLE` (#336).
  - Hosted admin pages are reached from the Orin dashboard by link-out only: no iframe, no proxy, no Admin token on the Orin (`D-010`). `SPEC-DASHBOARD.md` is amended to match.
- **Boundaries.** Everything new ships source-only, behind config that defaults off, with replay evaluation before any activation. Turning any of it on for residents is a live change and an owner gate (work order §8). There is no new world verb or contract field (OD-11), and nothing changes in Noema or Noema-Specs. D-127's gates and `G-001`, `G-002` and `G-003` stand.
- **Spec and tickets.** Spec issue #393, with tickets T-1 to T-12 (#394 to #405) as sub-issues and native blocking edges. T-1, T-2, T-3, T-6 and T-10 can start in parallel.

## D-129: T-2 builds the class scheduler first, D-124 receipts later (2026-12-08)

- **Owner decision.** On open question O-3 the owner chose option B. Their words, verbatim: "Option B: receipts later".
- **What it means.**
  - T-2 (#395) builds the host-wide class scheduler: priority classes, per-class deadlines and token caps, `reflection` and `batch` gated on an empty queue and green admission (T-3), the caller abstaining on a deadline miss, and Jain's index per resident and class.
  - All of it ships behind `NOEMA_INFERENCE_SCHEDULER=1`, which defaults off.
  - It does not change `TerminalReservationStore` and does not make the Orin a D-124 consumer.
- **Deferred to T-13 (#411).** The #337 terminal receipt for every call and the durable `FAILED` receipt on a deadline miss. T-13 needs the owner to record that D-125's pause on #337/D-124 is lifted (O-3, option A).
- **Unchanged.** Every D-124 bullet, D-125's pause as recorded, and the rule that turning the scheduler on for residents is an owner gate.

## D-130: T-1 ships two Controller fixes for the idle loop (2026-12-08)

- **Owner decision.** The owner approved the bounded idle-WAIT fix that the T-1 diagnosis (#394, #407) left to them. Their words, verbatim: "Yes, ship T-1 fix".
- **A correction to the diagnosis.** A second read-only look at the turn lines showed that m03's WAITs are not S4. m03 has an empty hold, so its goal is its supply verb HARVEST, which is out of stock. m03 also runs `--independent-mode`, which has no world map (D-125). So `idle_skip` never routes (D-044 needs the map), and `_loop_break_move` took the alphabetically first exit every time. From room.civic-exchange that is the archive, and the archive's way out leads back. m02's WAITs in room.civic-exchange are S4: CRAFT, CONVERT and RECHARGE are offered but blocked.
- **Fix 1, for m02: the S4 hold.**
  - An S4 `idle_skip` WAIT is exempt from the repeat guard and from `_idle_exit` for up to `NOEMA_S4_HOLD_TURNS` WAITs in a row in one room. The default is 6.
  - Past that bound the guards act as before. A value of 2 or less restores the old behaviour.
  - A value that is not a whole number stops the resident at startup.
  - The turn line carries `s4_hold`, the WAIT's place in the run.
  - This extends D-065, which exempted only planner refuel WAITs.
- **Fix 2, for m03: the loop break without a map.**
  - When `world_map` is `None`, the loop break takes the exit to the room this session stood in longest ago, or never. The source is the resident's own in-process turn log. Ties go by room id.
  - No shared state is read or written, so PSR-1:66 isolation holds.
  - With a map, `least_recent` is unchanged.
- **Unchanged.** Rule S4 itself, D-044 routing, D-065, the phase-2 and charter paths, and every guard outside idle turns.
- **Not computable.** The effect on `useful_outcomes`. The binding limits are still on the world side: the RECHARGE cooldown against the cycle rate, out-of-stock HARVEST, missing regional material and an empty treasury (work order §8.7). Deploying to residents is an owner gate.

## D-131: `main` deployed to the Orin, and the canary pins retired (2026-12-08)

- **Owner decisions.** Two live steps, each approved separately. The owner's words, verbatim:
  - "Yes, deploy main", to "Deploy main to the Orin, with every v1 flag off?";
  - "Yes, retire the pins", to "Retire the canary pins so m01, m04, m05 and m06 also run main?".
- **Deploy.** `da8b032` replaced `8e0726b` in the shared venv. The dashboard was restarted first, then all seven units in a rolling restart. Every v1 flag stayed off.
- **Pins retired.** Four `90-*canary.conf` drop-ins were removed. Each held only a code pin, and each pinned version is an older commit on `main`'s history:
  - m01: an overlay equal to `67f5f9f`;
  - m04: `04f29a1`;
  - m05: its own venv, equal to `6909e70`, with `noema-client` 0.3.3;
  - m06: `550450e`.

  Backups are in `~/backups/canary-dropins.20261208/`. m03's `psr1-independent.conf` is not a pin and stays.
- **Result (OBSERVED).** All eight units run `noema_orin` from the shared venv at `da8b032`, with `noema-client` 0.3.6. m05 moved up from 0.3.3. Every unit took a turn after its restart, with no tracebacks.
- **Unchanged.** v1 flags, env files, model servers, the kiosk unit and the canary source directories on disk.
- **Not computable.** The effect on `useful_outcomes`, until sessions close.
- **Receipt.** [docs/evidence/DEPLOY-MAIN-2026-12-08.md](docs/evidence/DEPLOY-MAIN-2026-12-08.md).

## D-132: Spec a once-per-cycle WAIT Controller rule (2026-12-08)

- **Owner decision.** The owner approved writing the spec for option A of the decision brief (`docs/handoff/DECISION-BRIEF-2026-12-08.md` §1). Their words, verbatim: "Yes, write the spec", in answer to "Start the once-per-cycle WAIT spec next?".
- **What it authorizes.**
  - `INTENT` → `SPEC` → tickets for a Controller-side rule: each fleet Controller makes sure it has WAITed at least once in every world cycle.
  - The rule sits behind a flag that defaults off.
  - Tickets may be implemented and opened as PRs the usual way.
- **Why** (`OBSERVED` in engine source at `acfac76`):
  - `World.cycle` advances only through `commitCycleIfReady` (`world-time.ts`), and only when every present Player has `wait_until_cycle > cycle`.
  - Only WAIT writes `wait_until_cycle`, and only the WAIT handler calls `commitCycleIfReady` (`world-actions.ts:3075-3084`). So one accepted WAIT per cycle is enough for a Player, and a later non-WAIT action does not undo it.
  - Any action refreshes presence (`ensurePlayer`, `world-actions.ts:972-999`). So a Controller that keeps acting but never WAITs holds the cycle for every present Player.
- **The gate today** (`TELEMETRY`, fleet transition logs):
  - At cycle 24670 (17:21Z to at least 18:26Z), m04 took 56 turns: 55 INSPECT and 1 REPAIR, all from the planner, and no WAIT.
  - m01, m02, m03, m05 and m06 all WAITed in that cycle, and so did the maintenance patrol.
  - Since 14Z, every acting resident WAITed in 5 of 6 cycles.
- **Not computable from this side.** Whether Players outside the fleet are present and not WAITing.
- **Still owner gates.**
  - Merging each PR.
  - Deploying the code.
  - Turning the flag on fleet-wide.
  - Posting the cycle-rate question to the Noema engine owners.
- **Unchanged.** Engine constants, world verbs and contract fields. This adds no verb, field or authority. WAIT is an existing verb, used as RFC-0019 intends.
- **Records.** Spec #422 (`docs/agency/cycle-wait/SPEC.md`), tickets #423 (CW-1), #424 (CW-2) and #425 (CW-3, owner-gated rollout), and planner bug #426 (m04's INSPECT loop).

## D-133: `main` with the cycle-wait rule deployed to the Orin, rule off (2026-12-08)

- **Owner decision.** CW-3 (#425) step 1. The owner's words, verbatim: "Yes, deploy main", in answer to "Deploy main to the Orin with NOEMA_CYCLE_WAIT off?".
- **Deploy.** `1114be6` replaced `da8b032` in the shared venv. The dashboard was restarted first, then all seven Controllers in a rolling restart.
- **Rule off.** `NOEMA_CYCLE_WAIT` is in no unit's process environment and not in `runtime-overrides.env`, so CW-1's rule does nothing and no turn comes from `cycle_wait`.
- **Result (OBSERVED).** All eight units run `noema_orin` from the shared venv at `1114be6`, with `noema-client` 0.3.6. Every Controller took a turn after its restart, with no tracebacks, and no turn came from `cycle_wait`. The model servers kept their PIDs.
- **Unchanged.** Env files, unit files and drop-ins, `noema-client` 0.3.6, every v1 flag, the model servers and the kiosk unit.
- **Found during the deploy** (`OBSERVED`). The `maint` unit loads `maint.env` and `memory-sync.env` but not `runtime-overrides.env`. The installed unit equals `deploy/systemd/noema-maint-patrol.service`. So #425's plan to turn the rule on "through `runtime-overrides.env`" would reach the six residents and not `maint`, which would run without the rule and could still hold a cycle. This is also why `maint` writes no transition log. Both settings need their own path to `maint`, which OPERATIONS.md requires to stay separate from the residents' settings.
- **Next** (#425). Two live steps are owner gates:
  - a transition log for `maint`, which writes none (a restart of `maint` only). Deciding it first lets the "before" window cover all seven Controllers, as the "after" window will;
  - turning the rule on for all seven Controllers in one rolling restart.

  The 24 h "before" and "after" windows only read logs, with CW-2's `scripts/cycle_rate.py`.
- **Receipt.** [docs/evidence/DEPLOY-CYCLE-WAIT-2026-12-08.md](docs/evidence/DEPLOY-CYCLE-WAIT-2026-12-08.md).

## D-134: Transition log on for `maint` (2026-12-08)

- **Owner decision.** A CW-3 (#425) live step. The owner's words, verbatim: "Yes, turn it on", in answer to "Turn on maint's transition log on the Orin?".
- **Change.** The Orin's `noema-maint-patrol.service` now equals `1164267`'s, which loads an optional `maint-overrides.env` last (#431). That file holds only `NOEMA_TRANSITION_LOG=1`. Only `maint` was restarted.
- **Result (OBSERVED).**
  - `maint`'s environment has `NOEMA_TRANSITION_LOG=1`, and no `NOEMA_CYCLE_WAIT` or `NOEMA_CONSEQUENCE_SHADOW`.
  - `~/noema-players/maint/mind/transitions.jsonl` is written. Its first row is from 20:32:18Z.
  - CW-2's script now lists all seven Controllers and none without logs.
  - The six residents, the dashboard and the model servers kept their PIDs.
- **Unchanged.** The residents' settings and `runtime-overrides.env`, `maint.env`, the installed Python package, and the cycle-wait rule, which stays off everywhere.
- **Next.**
  - The 24 h "before" window, 2026-12-08T20:32Z to 2026-12-09T20:32Z. Reading it is not a gate.
  - Then the owner gate to turn the rule on: add `NOEMA_CYCLE_WAIT=1` to both override files, with one rolling restart of all seven.
- **Receipt.** [docs/evidence/MAINT-TRANSITION-LOG-2026-12-08.md](docs/evidence/MAINT-TRANSITION-LOG-2026-12-08.md).

## D-135: Standing grant for this repo (2026-12-08)

- **Owner decision.** The owner's words, verbatim: "yesses are granted". They came after a run of single approvals the same day: "Yes, deploy main", "Yes, merge both", "Yes, turn it on", "Yes, merge #432" and "Yes, schedule it".
- **What it replaces.** "No standing grant in this repo" in AGENTS.md. Before this, every merge and every live Orin step needed its own yes.
- **How it is read.** It covers the kinds of step the owner had just been approving one by one, and nothing beyond them. The tiers live in `.agents/machine.json` (`repo.actions`, `repo.grant`), and `machine.py render` writes them into AGENTS.md's "Standing grant" section.
  - **Pre-authorized:**
    - repo work;
    - merging my own PRs by squash, once every required check is green;
    - read-only Orin checks;
    - deploying merged `main` with every new flag off;
    - CW-3's rollout and stop rule (#425).
  - **Still once per occurrence:**
    - any other runtime flag or override, such as the v1 flags, `NOEMA_SCHED_*` or lifting D-125;
    - posting outside this repo;
    - downloads (T-9);
    - a live attach or anything that needs a credential;
    - repository settings, secrets, deletion, paid services, and admin bypass.
  - **Never:** printing a secret, force-pushing `main`, turning off a check, or moving the Admin JWT off the Mac (D-010).
- **Sequencing rule.** Live Orin changes stay one at a time, and none starts inside a measurement window that its plan does not cover. So a deploy of new behavior waits until CW-3's "after" window ends.
- **Attended only.** Live Orin changes happen in a session someone can watch, not in an unattended scheduled run. When asked on 2026-12-08 to let a scheduled run turn CW-3's rule on, the Claude Code auto-mode classifier refused. Scheduled runs may read, measure and open PRs.
- **Unchanged.** The stop states (`STOPPED`, `ESCALATED`), the evidence labels, and AGENTS.md's limits on authority, credentials and offline-spark.

## D-136: Refused outcome rows keep the world's message (2026-12-09)

- **Why.** On 2026-12-08, 13 of m02's 24 `SUPPLY` offers were refused `FORBIDDEN`. The cause, a recipient who had left the room, stayed `INFERRED`, because the transition log's outcome rows keep the refusal code and not the engine's message ("They are not here to receive supplies."). This is item 1 of the agent work in NEXT.md's next-phase plan. The owner's words: "Yes, start it".
- **What changes.** `record_outcomes` adds `message` to a refused outcome row: the world's message, whitespace collapsed, at most 200 characters. It leaves out a message that the secret-key pattern matches, and it never adds one to an accepted row.
- **What does not change.**
  - `outcome_of`, so outcome memory and the consequence model see the same outcome as before.
  - Every reader (`iter_outcomes`, the consequence report, `postdeploy`, `cycle_rate`), which selects `ok`, `code` and `failure` by name.
  - The training export, which writes only accepted turns, with a fixed `{"ok": true}` outcome.
  - The turn-line telemetry, which stays codes only (`telemetry.py`).
  - The schema version: the key is optional, and older rows still read.
- **How to read it.** On the Orin, with a script that prints counts by verb, code and message. Raw rows do not leave the Orin or enter model context (docs/agency/OPERATIONS.md §4).
- **Live effect.** None until the next deploy (step 2 of the plan). It writes only where `NOEMA_TRANSITION_LOG=1` is already on, which is all seven Controllers.

## D-137: The consequence model keys a command by the offer for its resource (2026-12-09)

- **Finding** (`TELEMETRY`, read-only on the Orin's retained transition logs, 2026-12-09):
  - **The engine lists two offers for the same Player.** For each Player in the room, it lists `SUPPLY` twice: energy first, then storage (`actions.ts`, Noema `acfac76`). Both offers have the same `target_id`.
  - **The matcher took the wrong one.** `consequence._affordance` took the first offer whose target matched, ignoring the resource. So each of m02's 172 `SUPPLY storage` turns was keyed by the energy offer. That offer was `available: false` ("Not enough energy in the treasury."), but in every one of the 172 turns, the storage offer was available.
  - **The free labels were wrong the same way.** They labelled the energy block as a refusal and never labelled a blocked storage offer, because the energy offer shadowed it.
- **Change.** `_affordance` and `features` take the command's arguments. Among offers for the same command and target, the matcher prefers the first whose `OFFER_KEYS` (`resource`, `org_id`, `acting_for`, `office_id`) agree with those arguments. Without arguments, or when no offer agrees, it takes the first offer, as before.
  - **Arguments passed everywhere the model keys a command:** fitting, prediction, the shadow scorer, the Stage 1 log summary and the training export's key.
  - **Free labels:** each label carries its offer's keys, so a blocked storage offer is labelled under its own key.
  - **The lean `model_view`:** it keeps the offer keys.
  - **The Stage 1 reader (`load_observed`):** it had cut each logged command to its action and target. It now also keeps the offer keys among the arguments, and no other argument. Without this, the report scored m02's storage turns against the energy offer whatever the matcher did.
- **Effect on the advertised-unavailable count.** With the fix, the only chosen actions advertised unavailable in the retained logs are 328 restricted-route `MOVE`s, all on 2026-12-05: m05 212, m04 107, m02 4, m06 3, m01 2. 327 of them were refused. The Controller fix for those, which honors an explicit unavailable `MOVE` offer before planning (`04f29a1`, 2026-12-05), was already deployed, and none has occurred since. So agent work item 2 needs no new Controller change.
- **Effect on #194.** The 2026-12-08 Stage 1 report and Stage 2 packet are corrected in place, under dated notes. Their finding that free labels change one verb, SUPPLY on m02, came from this bug. Rerun on m02 with the fix (2026-12-09, `INFERRED`), free labels change no confusion count at either holdout: SUPPLY is 6, 6, 7 (tp, fp, fn) at 25%, not 13, 11, 0. The packet's option B rested on the old numbers. The recommendation, "do not veto yet", stands.
- **Live effect.** None until the next deploy. The model runs in shadow only (`NOEMA_CONSEQUENCE_SHADOW`), and it refits from the log at start, so no stored key goes stale. Stage 2 stays an owner gate (D-080).
- **Rechecked 2026-12-11** (`TELEMETRY`, read-only). Option C was handed out again from the packet's uncorrected text, so it was checked again, in code and on the Orin.
  - **Code.** Every path that turns an offer into a command skips `available: false`: the menu (`_options`), the role fallback, the client's `FirstValidAffordanceAdapter`, and `_idle_exit`. The loop break and the planner's routes read exits, not offers. `decide` closes unavailable `MOVE` exits in the observation before any of them runs (`04f29a1`). `_budget_blocked` only decides whether a room still has work, and never builds a command.
  - **Orin.** A streaming count with this matcher, over every retained segment of all seven members, took 61 s at 13.5 MiB peak (00:13 to 00:14Z). It found none in 40,629 turns from 12-06 to 12-11T00:14Z.
  - **12-05 rows.** Only m05's 212 are still retained: 211 refused, 1 accepted, all chosen by the planner. The other members' 12-05 rows have rotated out.
  - **One correction to "already deployed".** m05 ran its own venv at `6909e70` until D-131 (12-08), and `6909e70` predates `04f29a1`. So m05's zero from 12-06 to 12-08 came from no restricted offer being in force (D-139: no `MOVE_REJECTED` since 12-06; `INFERRED`), not from the fix. Every resident has run `main` with `04f29a1` since D-131, and none has a canary drop-in (checked 2026-12-11).
  - **Still no Controller change.**

## D-138: Capture every goal boundary privately, so T-9 can replay it (2026-12-09)

- **Why.** R9 asks for GoalProposal validity, and T-9 has to measure it for candidate models before any planner flag is on. D-078 transition rows hold no goal boundaries. The planner's input there includes the agenda, the eligible facts and the journal's pending one-shots, none of which is in a transition row. So until now a candidate's validity was `NOT_COMPUTABLE` (GOAL-PLANNER.md).
- **What changes.**
  - **Capture.** At every goal boundary, the GoalPlanner writes its input to `mind/goal_boundaries.jsonl`: mode 0600, at most 1 MiB, keeping the newest half.
    - **Contents.** The fresh facts with their text, the observation's IDs and budgets, the agenda, the default rooms, the transition session, and the journal's pending one-shots for each ID a proposal could ground.
    - **When.** It runs whether or not `NOEMA_GOAL_PLANNER` is on. `from_env` now returns a capture-only planner when the flag is off. `NOEMA_GOAL_BOUNDARY_LOG=0` turns capture off, and then, with the flag off, there is no planner, as before.
  - **Replay.** `planner_prompt(case)` and `validate_case(raw, case)` rebuild the live prompt and verdict. The live planner now builds its prompt with the same function. `goal_replay.py` and `--mode goal-replay` score a policy on held-out cases. Policies:
    - `first-untargeted`, a model-free floor;
    - `endpoint`, a candidate on a `cand-*` slot. The residents' `:8081` is refused.
- **What does not change.**
  - **The planner flag.** It is still off and still an owner gate. A capture-only planner never calls a model, never adopts a goal and adds no session-line counts. Its one extra `active_step` poll comes just before `needs_refresh`'s poll at the same sequence, and `active_step` polling is pure, so the agenda ends each turn as it would have (tested).
  - **The live planner's validation.** It still uses the live journal and agenda.
  - **Privacy.** The cases are private cognition (R8). `memory_sync` reads only `memory.db`, the persona and the digest. Telemetry carries no new field, and OPERATIONS.md §4 now names these logs.
- **Tested.**
  - The replayed system text, user text and `response_format` equal the live ones, byte for byte.
  - Replayed verdicts equal the live validator's on nine proposals, including a target pending in the journal.
  - The ID enumeration covers every substring the validator could ground (brute force).
- **Live effect.** None until the next deploy (NEXT.md step 2). From then, each resident with a catalog writes a few KB per boundary. The bake-off itself stays a live step: each T-9 download, and the window that stops residents, needs the owner's yes.

## D-139: Require noema-client 0.3.6, the first that carries a MOVE refusal to D-104 (2026-12-09)

- **Finding.** This is the read-only diagnosis of the 12-03 to 12-05 `MOVE_REJECTED` burst ([evidence](docs/evidence/MOVE-REJECTED-BURST-2026-12-09.md)): 3,869 refused MOVEs in the retained logs.
  - **Repeats.** 94% repeated a refusal of the same exit, in the same room, session and world cycle, up to 19 times.
  - **The refusal never reached the observation.** After 99.7% of them, the next observation's `last_consequence` was still "You take in `<room>`.", not the refusal. noema-client 0.3.4 and 0.3.5 dropped a `MOVE_REJECTED`'s text. So D-104, which closes an exit when `last_consequence` says the route is restricted, never fired.
  - **The client fix.** The copy (#91, `122deafd`) first shipped in 0.3.6, released 12-07.
  - **The other amplifiers.** The Worker advertised restricted offers as available until `1318f1d2`, and on 12-05 the Controller ignored explicit unavailable offers until `04f29a1`. Both are fixed.
  - **Since 12-06.** No `MOVE_REJECTED` at all.
- **Change.** `pyproject.toml` requires `noema-client>=0.3.6`, up from 0.3.2. With an older client, D-104 is silently dead. `tests/test_restricted_exit.py` and `tests/test_ci_workflow.py` hold the floor. CI already tests against 0.3.7, and the Orin runs 0.3.6.
- **The route-candidate gate moves to the release.** `route-candidate.yml` pinned `a3a43227`, the pre-release candidate of #91, which is stamped 0.3.5, so the new floor rejects it. It now pins the v0.3.6 release `f211ef04`. That release shipped the candidate as `122deafd` and added an end-to-end regression (#95), and `tests_optional/test_move_refusal_handoff.py` passes against it. The gate now covers the floor version, and `ci.yml` covers 0.3.7.
- **What does not change.** D-104 itself, the Worker's marking, `04f29a1`, and the contests Rivet's independent mode permits.
- **Live effect.** None. The Orin's client is already 0.3.6, and step 2 installs 0.3.7.

## D-140: Seven owner approvals for the v1 plan's gated steps (2026-12-09)

- **Owner decision.** The owner's words, verbatim: "Yes, approve all seven". They answered a list of seven named steps, each with its rollback, which followed "my yes is given where it is needed". The steps take the recommendations in [DECISION-BRIEF-2026-12-08.md](docs/handoff/DECISION-BRIEF-2026-12-08.md). This is each step's own yes under D-135's "Needs me, once per occurrence". The grant tiers in `.agents/machine.json` do not change.
- **The seven:**
  1. **D-125, for #337/D-124 receipts only** (brief 3; O-3, option A). The pause is lifted for #337/D-124 terminal receipts and nothing else, so T-13 (#411) may start. Adding `FAILED` to the #333 fixture and making the Orin the first D-124 consumer are approved, source first.
  2. **O-1, a D-124 clarification** (brief 4). The single hold covers chat calls only. Embeddings stay untimed and recorded, which is what the code does now. Revisit if one CUDA context ever serves both.
  3. **The v1 flags** (brief 2). One at a time, each after the previous one's 24 h window:
     1. `NOEMA_INFERENCE_SCHEDULER=1`, with `NOEMA_SCHED_TURN_DEADLINE_S=5`;
     2. `NOEMA_REFLECT_LOCAL_FALLBACK=1`;
     3. `NOEMA_GOAL_PLANNER=1`;
     4. `NOEMA_GROUNDED_SPEECH=1`.

     Each one's rollback is to set it to `0` and do one rolling restart.
  4. **The T-9 batch** (brief 6). Two downloads to `~/models/cand/` on the Orin, both Q4_K_M GGUF from Hugging Face: Qwen3-4B-Instruct-2507 (about 2.5 GB) and Qwen3-1.7B (about 1.1 GB). Each exact file and size goes in its receipt. Then one window of 1 to 2 hours with residents paused, holding `-fa on`, the `jetson_clocks` A/B and the `nsys` profile, in a gap between flag windows.
  5. **Client 0.3.7** (brief 8). Installed with step 2's deploy, one unit first. Rollback is to reinstall 0.3.6.
  6. **Three dispositions:**
     - **#194 Stage 2.** The packet's recommendation: no veto now. Training on the stripped export (R12) stays undecided.
     - **#337 closure.** It closes once T-13's native run has durable `COMPLETED` receipts and one ADVERSARY pass (D-124).
     - **The T-9 finalist.** It moves onto the resident server in its own window, with rollback to Qwen2.5-3B.
  7. **The cycle-rate questions** (brief 1). Posted to the engine owners as Zero-State-LLC/Noema#1160.
- **Not covered:**
  - **#310's m03 canary.** It stays blocked on its own open items: the 2026-12-01 disposition's independent reproduction and cancellation-contract review, and an inactive canary manifest.
  - **A PSI kernel.** It needs a spare non-resident board (#336), so PSI stays `NOT_COMPUTABLE`.
  - **Other repositories' PRs.** The owner's reply was "No, Orin only".
- **Unchanged.**
  - **Sequencing.** Live Orin changes stay one at a time, and none starts inside a measurement window that its plan does not cover. The order is CW-3, then the deploy with 0.3.7, then the soak, then the flags, with T-9 in a gap.
  - **Attended only (D-135).** Scheduled runs read, measure and open PRs.
  - **Also unchanged:** the stop states and the evidence labels.

## D-141: Scheduled local model calls end in a #337 terminal receipt, behind `NOEMA_SCHED_RECEIPTS` (T-13, 2026-12-09)

- **Why.** T-13 (#411) makes the Orin the first D-124 consumer. D-129 deferred receipts to T-13. The owner's 2026-12-09 approval (D-140) lifted D-125's pause for #337/D-124 terminal receipts only, and approved adding `FAILED` to the normative #333 fixture, source first.
- **What changes.**
  - **The fixture gains `FAILED`.** `FixtureReservation` and `TerminalReservationStore` now create schema-2 stores (`user_version = 2`), whose state check allows `FAILED`. `record_terminal(key, 'FAILED')` is allowed only from `RUNNING`.
    - **Schema-1 stores** keep working exactly as before. They cannot hold `FAILED` (the call returns False and the hold stays), and they are never migrated in place.
    - **Unchanged:** the single-hold unique index, `synchronous=FULL`, `BEGIN IMMEDIATE`, open-never-creates and the fail-closed capacity. `summary()` gains a `FAILED` count.
  - **A second flag.** `NOEMA_SCHED_RECEIPTS=1` (default off) works only with `NOEMA_INFERENCE_SCHEDULER=1`. With it on, each scheduled chat call takes the queue's slot as before and then runs under one receipt:
    1. It reserves its WorkKey. Any hold on any key means the caller abstains and the call never runs.
    2. It starts the standalone supervised worker. The new `inference_deadline.run_llama_call` and `inference_call_worker` reuse `run_request`'s exec machinery.
    3. It records the worker's process start identity.
    4. It claims the key.
    5. Only then does it write the request to the worker.
  - **How a call ends.**
    - `COMPLETED` is committed before the result is returned. If that commit fails, the caller abstains.
    - `CANCELLED_EXECUTION_ENDED` follows an explicit HTTP error status.
    - `FAILED` follows a deadline miss, or a transport or worker failure, and is written only after the worker process is confirmed gone. If its exit cannot be confirmed, the hold stays `RUNNING` and the caller abstains.
    - `NEVER_STARTED` means the worker never got the request.
  - **Owner death.** A ledger table in the scheduler database lets any resident's `_reap` finish a dead owner's receipt. `RESERVED` becomes `NEVER_STARTED`. `RUNNING` becomes `FAILED` once the worker is confirmed gone.
  - **Confirmed gone.** `process_identity.py` moves the identity check from `tests/test_inference_owner_death.py` into `src`, with two changes:
    - an unreadable process table is UNKNOWN, never death;
    - the Darwin identity drops the command, because a framework Python re-execs right after spawn, which read as a false death in testing.
  - **The adapter** passes its `call_llama_server` keywords to the scheduler. With receipts off they are ignored.
  - `python3 -m noema_orin.inference_scheduler init-receipts` provisions the store. It never replaces one.
- **What does not change.**
  - Every D-124 bullet.
  - The scheduler with `NOEMA_SCHED_RECEIPTS` off. The T-2 tests are unchanged and green, and a new test shows no store and no ledger table are touched.
  - `call_llama_server`'s behaviour. It is refactored to share its request builder with the new `call_llama_server_outcome`.
  - `run_request`.
  - Embeddings, which stay untimed and unreceipted (O-1).
  - The cloud path.
  - The phase-2 runtime.
  - Remote cancellation: `FAILED` describes local worker termination only.
  - No pruning (D-124: undecided).
- **Liveness cost, stated plainly.** Failing closed keeps the host's one hold, and every resident's chat calls abstain, in these cases:
  - a live owner whose worker's exit cannot be confirmed;
  - a lease past its deadline while the owner lives;
  - an owner that dies between starting its worker and recording the worker's identity. Only this case needs an operator.

  The store is bounded (`NOEMA_SCHED_RECEIPTS_LIMIT`, default 300) and fails closed when full. **Open owner decision before the flag can stay on:** the limit and a pruning rule.
- **Tested.** `tests/test_t13_sched_receipts.py` uses real worker subprocesses, real separate owner processes and real local HTTP. It covers:
  - every receipt state, including `FAILED`;
  - schema-1 compatibility;
  - the single hold across keys and across processes;
  - a deadline miss that ends `FAILED` only after the worker is gone;
  - unconfirmable death keeping the hold;
  - a `COMPLETED` commit failure that abstains;
  - owner death;
  - a crash after `COMPLETED` that reruns nothing;
  - the flag-off path;
  - embeddings.

  The D-124 text guard stays green.
- **Live effect.** None. Both flags are off on the Orin, and no store is provisioned there. Provisioning the store and turning `NOEMA_SCHED_RECEIPTS` on are owner-gated steps. So are the store's limit and a pruning rule.

## D-142: The receipt store limit for #337's native run (2026-12-09)

- **The owner's words.** "Yes, 100,000 limit for the native run". This answers the store-limit half of the open decision in D-141.
- **What is approved.** For #337's native run only:
  - `NOEMA_SCHED_RECEIPTS_LIMIT=100000`, the store's maximum;
  - no pruning;
  - the run lasts 24 h at most;
  - then `NOEMA_SCHED_RECEIPTS` goes back to `0`.
- **The stop rule.** End the run early if `receipts-summary` reports `used_pct` at 90 or more, or if the scheduler `summary` shows chat calls requested but none `DONE` across its 15-minute window, which is how a hold stuck fail-closed shows (D-141). A full store would make every chat call abstain.
  - At one call a second across the host, 24 h is 86,400 calls, so 100,000 rows cover the run at up to about 1.15 calls a second.
  - NEXT.md's earlier "about 8,600 calls a day" was an arithmetic slip and is corrected.
- **What it adds.** `python3 -m noema_orin.inference_scheduler receipts-summary` prints the store's state counts, `total`, `held`, `limit` and `used_pct`.
  - It prints only aggregates, never a key, so its output may leave the Orin (OPERATIONS.md §4).
  - It exits 1 when the store cannot be read, and never creates a store.
  - Tested in `tests/test_t13_sched_receipts.py`.
- **Where the run sits.** The native run needs T-13 deployed and `NOEMA_INFERENCE_SCHEDULER=1` on, so it follows the first v1 flag (D-140 step 3).
  - It runs attended, in a gap between flag windows, outside any measurement window.
  - It provisions the store once with `init-receipts`.
- **Still open.** A pruning rule, before `NOEMA_SCHED_RECEIPTS` can stay on (D-124 records pruning as undecided).
- **What does not change.**
  - D-124 and D-141.
  - The order of live steps.
  - #337 closes only after the native run, one ADVERSARY pass and Danny's explicit yes (D-124).
- **Live effect.** None yet. Both flags are off on the Orin, and no store is provisioned there.

## D-143: Prune terminal #333 receipts 24 h after they resolve (2026-12-09)

- **The owner's words.** "agreed". This answers the recommendation in `docs/handoff/RECEIPT-PRUNING-BRIEF.md` (#457), whose ask was: "Allow pruning of terminal #333 receipts 24 h after they resolve, keeping per-hour counts, as in RECEIPT-PRUNING-BRIEF.md".
- **Scope.** It settles D-124's "pruning is undecided" for T-13's scheduled-call receipts. D-124's own text is unchanged.
- **The rule, as built.**
  - **What is pruned.** Only a store row in a terminal state (`COMPLETED`, `CANCELLED_EXECUTION_ENDED`, `NEVER_STARTED`, `FAILED`) whose T-13 ledger row resolved more than `NOEMA_SCHED_RECEIPTS_KEEP_S` ago, by wall clock, the same clock the ledger writes.
    - **The approved value is 86,400 s (24 h).** The minimum is 3,600 s. A smaller or malformed value stops the resident at start-up.
    - **Held rows are never deleted.** Every delete names the terminal states, so a `RESERVED` or `RUNNING` row is never deleted, and its ledger row is kept too.
    - **A store row with no ledger row is never pruned.**
  - **Counts first.** Under the store's write lock, one ledger transaction adds the rows to `sched_receipts_pruned`, by UTC hour and state, and marks them `pruning`. Then the store rows are deleted, then their ledger rows.
    - A row is counted only when it moves from `resolved` to `pruning`. So when several residents prune at once, or a crash interrupts a pass, nothing is counted twice, and the next pass finishes the batch.
    - Totals can be short, never double. A ledger row whose store row is already gone is deleted uncounted. That covers crash leftovers and calls that abstained before any reservation.
  - **Where it runs.** In the existing throttled reaper, after the dead-owner pass, one batch of at most 500 rows per pass. A pruning error never blocks the reap.
  - **When it runs.** Only when `NOEMA_SCHED_RECEIPTS_KEEP_S` is set, with `NOEMA_SCHED_RECEIPTS=1`. Unset means no pruning and no new table, exactly as before.
  - **The store API.** `TerminalReservationStore.prune_terminal()` is the only delete. `FixtureReservation` has none. The schema is unchanged, and schema 1 and 2 both work.
  - **`receipts-summary`** adds the pruned totals by state, read-only.
- **Its cost.** While a batch holds the store's write lock, another resident's reservation can hit its 0.2 s timeout. That one call abstains, which is fail-closed.
  - **The lock is held briefly.** The ledger wait under the lock is 0.2 s, not the ledger's usual 5 s, so a busy scheduler database rolls the batch back at once.
  - **Why it matters.** A 5 s hold could make a finished call's `COMPLETED` commit fail and lose its answer.
  - **Found and fixed before the merge.** The orchestrator's review of the build found this. A test reproduced the 5.4 s hold, and the fix brought it under 1 s.
- **What does not change.**
  - D-124's other rules, including the global single hold.
  - D-141.
  - D-142: #337's native run keeps `NOEMA_SCHED_RECEIPTS_KEEP_S` unset and prunes nothing. Its store is copied read-only to `~/backups/` before any pruning is turned on.
- **Tested.** `tests/test_receipt_pruning.py` has 17 tests, written first. The first 16 failed with 16 errors before the code; the 17th, the busy-ledger test, failed at 5.4 s before its fix. They cover:
  - age, held and missing-ledger rows;
  - crashes at each step;
  - the batch bound;
  - KEEP unset, and bad KEEP values;
  - v1 stores;
  - the dead-owner reap with pruning on;
  - the summary.

  The D-124 text guard stays green.
- **Live effect.** None. Setting `NOEMA_SCHED_RECEIPTS_KEEP_S=86400` on the Orin belongs with a standing `NOEMA_SCHED_RECEIPTS=1`, and the standing flag needs its own yes after #337's native run.

## D-144: Named stall measures replace PSI; there is no spare board (2026-12-09)

- **The owner's words.** "we wont have a spare board. workaround for those issues?", then "Yes, replace PSI". This answers `docs/handoff/NO-SPARE-BOARD-BRIEF.md` (#460).
- **Why** (`OBSERVED` on the residents' Orin, read-only):
  - The stock R39.2.2 kernel (`6.8.12-1029-tegra`) has no `CONFIG_PSI` and no `CONFIG_TASK_DELAY_ACCT`.
  - The boot has no fallback: one `extlinux` entry, and RootFS A/B is off.
  - So a PSI kernel can be neither qualified off the residents' board (there is no spare) nor booted on it safely.
- **The decision.** Stall is measured with counters the stock kernel exposes without root. Each measure keeps its own name, and none is named or labelled PSI or "pressure"; a test enforces this. The measures:
  - `runq_wait_share` and `cpu_busy_share`, from `/proc/schedstat`;
  - the per-second rates of `allocstall_*`, `pgscan_direct`, `pgsteal_direct`, `compact_stall`, `workingset_refault_*`, `pgmajfault` and `pswpin`, from `/proc/vmstat`;
  - each whole disk's `busy_share` and `queue_depth`, from `/proc/diskstats`;
  - optionally, a process's own `pid_wait_share`.
- **As built.**
  - **`noema_orin.stall_measures`** is read-only and uses the stdlib only. Its same-boot reducer is #330's design: a changed `boot_id` or no interval gives `NOT_COMPUTABLE`, and a counter reset nulls only its own measure. It has a `sample` CLI.
  - **`InferenceScheduler`** takes a snapshot when each call is queued and again when it finishes. It stores the reduced measures in a new nullable `sched_v1.stall` column, added by a race-safe `ALTER TABLE`. A failing probe never changes a call's result or state.
  - **`summarize()`** adds per class `stall`, labelled `INFERRED`: p50 and p95, Spearman against total latency and running time, and `by_outcome`. Each needs at least 5 values. It still reads old databases.
  - **T-6's `hardware_summary`** takes `stall_samples`; the benchmark has `--stall-samples`.
  - **The reference doc** is `docs/agency/STALL-MEASURES.md`.
- **Qualification is on the target, read-only.** It uses flag 1's 24 h window (the summary at +24 h with `--window-s 86400`) and the T-9 window (the sampler beside `tegrastats`). The bundle row `336-psi` becomes `stall-measures`.
- **Checked.**
  - 26 new tests, written first. Before the code: 1 failure and 27 errors, for the missing module.
  - The full suite: 1,524 OK.
  - The sampler's source, piped to Python on the Orin over stdin (nothing installed or written), gave run-queue wait shares of 0.067 to 0.254 and NVMe busy shares of 0 to 0.012, with no resets.
- **Issues.** #336 closes as not planned. #330 is re-scoped from PSI to these measures; its terminal-receipt half (#337) is unchanged. #310's target-pressure condition is replaced; its other prerequisites stand.
- **Not decided here: tracepoint timing.** Measuring time spent in direct reclaim from tracepoints needs root and its own yes, and is only for the case where these counts prove too coarse.
- **Live effect.** None until step 2's deploy. The scheduler, and so the per-call measures, stay off until flag 1.

## D-145: Step 3's soak counts useful outcomes from a journal mark, exact or a lower bound (2026-12-10)

- **The problem.** NEXT.md's step 3 is done when "every role at 1 or more, or each zero explained", over a 24 h soak. A canonical receipt in `outcome-journal.json` is `{id, useful, kind}`, with no time or session key, and the journal keeps only its last 256 (`MAX_PROCESSED`). So the journal's totals cannot say what happened inside a window, and the soak had no count.
- **The decision.** Count a journal delta. `noema_orin.soak_outcomes mark` saves each resident's receipt ids and its `accepted` plus `rejected` counter total. `report` counts the receipts new since that mark with `compute_useful_outcomes`'s validity rules, per role from `replay_eval.DEFAULT_ROLES`.
- **Exact or a lower bound.** In `OutcomeJournal.reconcile` every receipt write sits in the same `if not duplicate` block as one `accepted` or `rejected` increment, so the counters' rise bounds the receipts written. A new receipt leaves the ring only after 256 later writes. So a count is `EXACT` when the rise is 256 or less, and `LOWER_BOUND` otherwise. A lower bound still proves "at least one"; a zero under it is `UNKNOWN`. A receipt scored again after the mark is not new. A journal missing, unreadable, or with counters that went back is `NOT_COMPUTABLE`.
- **The cadence.** Readings are every 3 h, and each writes the next mark from the same reads, so the windows chain without a gap. The +1 h CW-3 reading gave about 67 turns per unit per hour, about 200 in 3 h.
  - **Measured on 2026-12-10, 01:52Z to 04:52Z** (counts only, #355): each resident settled 64 to 161 receipts in 3 h. That is at most 63% of the ring, with the v1 flags off and client 0.3.6.
- **Privacy.** A mark holds receipt ids, so it stays on the Orin at mode 0600 and is never overwritten. The CLI prints counts only, and a test checks that no 64-character id is printed.
- **Checked.** 10 new tests, written first, failed on the missing module before the code and pass after.
- **Live effect.** None. It ships with step 2's deploy and runs only when invoked. No unit calls it.

## D-146: A Traceback that is a Wi-Fi drop is not a Controller raise in steps 2 and 3 (2026-12-10)

- **The problem.** Steps 2 and 3 pass only if `Traceback` is 0 after the mark. CW-3's +6 h reading counted 28 Tracebacks. All of them were `websockets` `ConnectionClosedError` 1011 "keepalive ping timeout", logged by the library's keepalive task while the Orin's Wi-Fi was down. They came in two groups, each in all seven units, at 03:15Z and 05:05–05:10Z, matching `CTRL-EVENT-DISCONNECTED` and `activated -> failed` in the NetworkManager and wpa_supplicant journal (`OBSERVED`). Every unit reconnected and kept taking turns, with no restart. The same 1011 shape appears before the mark too, 7 to 27 per unit. A "0 Tracebacks" check would roll back a deploy for a Wi-Fi drop.
- **The decision.** For steps 2 and 3, a `Traceback` counts as a network drop, not a raise, only when both hold:
  - every one is `ConnectionClosedError` 1011 keepalive;
  - the journal shows a Wi-Fi disconnect in the same window.
  Anything else is a raise, and `NRestarts` climbing is still a failure. The checks are in V1-FLAG-WINDOWS.md, "Telling a network drop from a raise". Neither prints a message or a value.
- **Not decided here: CW-3's stop rule.** That was the owner's call. See D-147.
- **Watch out.** The Orin's clock is `America/Los_Angeles`, so `journalctl --since` must run with `TZ=UTC`, or a UTC time is read as local and the result is silently empty.
- **Live effect.** None. These are runbook checks only.

## D-147: CW-3 stays on; a network drop is not a stop (owner, 2026-12-10)

- **The question.** CW-3's +6 h reading tripped the stop rule's literal trigger with 28 Tracebacks. All of them were network drops by D-146's checks: two Orin Wi-Fi drops, at 03:15Z and 05:05Z. No unit restarted, and the displaced share was 0.0.
- **The owner's answer, quoted.** "Keep it on" (2026-12-10, #425).
- **The rule from now on.** A `Traceback` stops CW-3 only if it is a raise by D-146's checks. A network drop is not a stop. Record two things, and list them as exclusions in the after receipt: the Wi-Fi journal's disconnect and reconnect times, in UTC, and the turn time lost, from each member's turn gaps. `NRestarts` climbing, a 6 h displaced share above 0.02, and the owner saying stop are unchanged.
- **Live effect.** None. CW-3 stays as it was, on since 2026-12-09T23:25Z.

## D-148: The Orin stays on Wi-Fi; its logs move to the NVMe (owner, 2026-12-10)

**The findings (#470, `OBSERVED`).**
- **The network.** The Orin's default route is Wi-Fi, on 5260 MHz (channel 52, a DFS channel) at −50 dBm. Its Ethernet port has no cable. NetworkManager blocks a failed connection for 300 s after 4 retries, which fits the 05:05Z drop exactly.
- **The journal.** It was in RAM (`/run/log/journal`, about 150 MB of the 7.5 GB that the GPU shares) and held about 3.5 h, because llama-server writes about 1,400 INFO lines a minute into it.
- **syslog.** `ForwardToSyslog=yes` copied everything to `/var/log/syslog`: 4.3 GB, never rotated, because `logrotate` is not installed.

**The owner's answers, quoted:**
- "Keep Wi-Fi";
- "yess is fine for all of that. cant we move the logs to the nvmw drive instead of gpu? makes more sense";
- "Apply both now", to applying the two changes that restart nothing inside CW-3's window.

**Done, 2026-12-10, no restarts:**
- **07:33:46Z.** The journal moved to the NVMe: `mkdir /var/log/journal`, `systemd-tmpfiles --create`, `journalctl --flush`. It is now max 4.0 G. Shared memory went from 151 to 49 MB.
- **07:34:13Z.** The Wi-Fi profile's `connection.autoconnect-retries` went from −1 to 0, so it retries forever. The link stayed connected.
- **Units.** All 9 were active with NRestarts 0, before and after.

**Planned at step 2 (2d), since both restart something:**
- llama-server's output goes to `~/noema-players/logs/llama-server.log`, rotated by `noema-logrotate`;
- journald gets `ForwardToSyslog=no`.

**The old syslog: compress, decided later the same day.**
- **The owner's answer, quoted:** "Yes, compress it".
- **Why keep it.** It is the Orin's only system history since 2026-07-01. That history shows no kernel or systemd-oomd OOM kill and no llama-server allocation error (#405).
- **When.** At 2d, right after the forward stops, it is renamed and compressed with zstd. The expected ratio is about 10.5, so about 410 MB. It is tested before the uncompressed copy is gone.
- **logrotate** is not installed. Nothing new reaches syslog once the forward is off.

**Not decided here:** the AP's channel, which is on the owner's router.

**Live effect.** The two changes above. No Controller was touched.

## D-149: A Wi-Fi band move is a network drop too; CW-3 stays on (owner, 2026-12-10)

- **The question.** The +15 h reading counted 2 new Tracebacks (m01, m05). Both were `ConnectionClosedError 1011-keepalive`, but the Wi-Fi logged no disconnect. Read literally, D-146's check called them a raise, which is a stop under D-147.
- **What the Wi-Fi journal showed (OBSERVED, event types only).**
  - Since CW-3's mark, the router moved the Orin from 5 GHz to 2.4 GHz and back 13 times. That was 26 switches, from 03:54:10Z to 14:17:31Z. The journal before 03:54Z is gone.
  - Each switch was a `CTRL-EVENT-STARTED-CHANNEL-SWITCH`, then a reassociation and a DHCP restart.
  - None of them logs a disconnect.
  - **The AP's 5 GHz channel changed around the 05:05Z drop.** Before it, the moves ran between 5805 MHz (channel 161) and 2412 MHz (channel 1). After it, they ran between 5260 MHz (channel 52, a DFS channel) and 2437 MHz (channel 6).
  - **Most moves cost nothing visible.** Only the moves between 11:33Z and 14:33Z match new 1011s, the 2 at +15 h. The 6 other round trips after the 05:05Z drop added none.
- **The turn record (OBSERVED).**
  - From 11:33Z to 14:33Z, every member's longest turn gap was at most 115 s, which is normal pacing.
  - No unit restarted, and the 6 h displaced share was 0.0.
- **The owner's answer, quoted.** "Yes, keep it on" (2026-12-10, #425). The question was whether to count these band moves as network drops and keep CW-3 on.
- **The rule from now on.**
  - **Check (2).** D-146's check (2) also lists `CTRL-EVENT-STARTED-CHANNEL-SWITCH`. A 1011 keepalive with a band move in the same window is a network drop under D-147, not a raise.
  - **Exclusions.** Band moves are exclusions in the after receipt, like other network drops. Each span runs from the switch away − 60 s to the switch back + 300 s, merged where spans overlap.
  - **Unchanged.** Any other exception class, and a 1011 with none of the three network events, is still a raise.
- **The likely cause, not decided here.** The router picks its own channels, and since about 05:10Z its 5 GHz has been on DFS channel 52. A fixed non-DFS channel, for example 161 as before 05:05Z, or 36–48, may cut the moves.
  - **Not proven.** Moves also happened on channel 161, at 03:54Z and 04:03Z.
  - **Whose call.** The channel is set on the owner's router, after 23:33Z (D-148).
- **Live effect.** None. CW-3 stays as it was, on since 2026-12-09T23:25Z.

## D-150: CW-3 is done; the cycle-wait rule stays on (2026-12-11)

- **The step.** CW-3 (#425), as specified and pre-authorized (D-135). `NOEMA_CYCLE_WAIT=1` went into both override files with one rolling restart on 2026-12-09 at 23:25:14Z. Then came a 24 h after window, 2026-12-09T23:33Z to 2026-12-10T23:33Z, with the stop rule applied at every reading.
- **The result (`TELEMETRY`, [receipt](docs/evidence/CYCLE-WAIT-AFTER-2026-12-10.md)).** With 24 Wi-Fi spans excluded (13,052 s, D-147, D-149):
  - **M1.** 94 cycles committed, against 0 before. After 24670, the longest hold was 1,064 s and the median 993 s, inside the 1,800 s bound.
  - **M2.** 0.9677, or 0.9892 counting late WAITs (`INFERRED`).
  - **M3.** 101 RECHARGE and 343 HARVEST accepted, against 0 and 0.
  - **M4.** Forced WAITs were 0.69% of turns, all m04's. There was no displaced role work.
  - **Restarts.** No unit restarted. All 30 Tracebacks were network drops.
- **Against R5's starting thresholds.** Every threshold is met except M2's 100%.
  - The three holdouts are 24711, 24752 and 24755. Each cycle committed without one member's WAIT, so none held the clock.
  - Late WAITs explain two of them. The third, 24752 (m02, SUPPLY then HARVEST), is `NOT_COMPUTABLE` from the logs.
  - R5 re-derives its thresholds after the first window. M2's holdouts are not a stop and not a cost.
- **The decision.** The rule stays on, as specified, and #425 closes with this receipt (runbook 1f). The stop rule never tripped on a raise, displaced role work was 0, and the owner did not say stop.
- **Rollback.** Rollback stays available at any time: runbook 1e sets the flag to `0`, then runs one rolling restart.
- **Recorded along the way.**
  - **A memory squeeze.** At 20:41–20:46Z I ran two readers at once. That squeezed the Orin's memory, with no restart or OOM kill. It now runs one reader at a time (runbook 1d).
  - **A reader race.** A reader that raced a log rotation undercounted. #479 fixes it, and every count in the receipt was read twice.
  - **A scheduled run that stopped.** The after-receipt task stopped at a permission prompt, so the attended session wrote the receipt.
- **Live effect.** None from this decision. The rule was already on, and it stays as it was.
- **Next.** Step 2: deploy `main` (b7b4ce40… expected at `8bff15b`), then client 0.3.7. That deploy carries #436 (m04's INSPECT loop, #426) and #479.

## D-151: The MOVE burst ended when the world's restrictions expired; a recurrence on 12-08 to 12-10 cost one refusal (2026-12-11)

- **Finding.** This is a read-only recheck of D-139, and option D of the #194 Stage 2 packet ([evidence](docs/evidence/MOVE-REJECTED-BURST-2026-12-09.md#recheck-2026-12-11-d-151)).
  - **The stop was the world** (`INFERRED`). On 12-06 and 12-07, no member's observation offered a restricted route, and the restrictions had expired at cycle 24656 late on 12-05. No Controller change landed then.
  - **The trigger recurred, and the fixes held** (`TELEMETRY`). On 12-08 to 12-10 the residents saw 924 restricted-route offers, all after D-131's deploy put every resident on `main` with `04f29a1`. They made 8,929 MOVEs. None chose an exit marked unavailable. One was refused `MOVE_REJECTED` (m03, 12-10), and D-104 then closed the exit.
  - **Who declared them is `NOT_COMPUTABLE`.** No resident's logged turn declared a contest in the retained windows.
- **Correction to D-139.** Its check for D-104 lines read the journal, which holds no unit lines. The unit log files show D-104 fired 10 times in the burst, not never, and once on 12-10.
- **Change.** Docs only. There is no Controller fix and nothing to report to the engine owners: the engine marks restricted exits and the Controller honors the mark. When an exit is not marked in the observation, as in m03's case, D-104 closes it after one refusal.
- **For Stage 2.** It supports the packet's "do not veto yet": a MOVE veto has nothing left to save.

## D-152: `main` (`f32200e`) and client 0.3.7 are deployed; the journal no longer copies to syslog (2026-12-11)

- **The step.** Step 2 of the v1 phase, right after CW-3's receipt merged (#482, `f32200e`).
  - **Authorization.** D-135 pre-authorizes the deploy with every new flag off. D-148 approved the log changes and the syslog compression. D-140 approved client 0.3.7.
  - **Receipt.** [DEPLOY-f32200e-2026-12-11.md](docs/evidence/DEPLOY-f32200e-2026-12-11.md).
- **What runs now (`OBSERVED`).**
  - **The package.** `noema_orin` at `f32200e`: package digest `b7b4ce40…314e0750f`, installed from a wheel built offline on the Mac with `--no-index` on the Orin.
  - **The client.** `noema-client` 0.3.7, installed with `--require-hashes` from PyPI.
  - **Every Controller.** All seven run them from the shared venv, with `NOEMA_CYCLE_WAIT=1` (D-150) and no other new flag.
  - **The dashboard.** Restarted on the new code.
- **The log changes.**
  - **llama-server.** `noema-llama-server` now writes to `~/noema-players/logs/llama-server.log`.
  - **The syslog copy.** journald no longer copies to syslog. The file `/etc/systemd/journald.conf.d/zz-noema.conf` has to sort after rsyslog's `/usr/lib/systemd/journald.conf.d/syslog.conf`, which sets `ForwardToSyslog=yes`; under the runbook's name `noema.conf` it lost.
  - **The old syslog.** 4.53 GB, now kept as a 427 MB `.zst` that passed `zstd -t`.
- **Corrected from D-148.** The 1,400-lines-a-minute flood is `noema-embed-server`'s, not `noema-llama-server`'s. Both run the `llama-server` binary under the same syslog identifier. The embed server was not changed. Its lines stay in the journal, which journald caps, and no longer reach syslog. Moving its output to a file too would be its own small live change, with a restart of the embed server.
- **Checks.**
  - **After the deploy roll.** 0 Tracebacks, 0 restarts and the dashboard answering 200. `maint`'s unit file equals the repo's.
  - **m01 on 0.3.7.** 16 turns in its first 16 minutes and 0 Tracebacks, before the other six units rolled.
- **Behaviour that changes with no setting.** It starts with this deploy, so readings must not be compared across it without saying so:
  - m04's INSPECT loop ends (#436, #426);
  - refusal messages are kept (D-136);
  - goal-boundary capture starts (D-138);
  - the consequence shadow's offer keys change (D-137).
- **Rollback.** Runbook 2g, from `~/backups/*.1114be6.20261211` and `~/backups/wheel-1114be6/`. The client goes back to 0.3.6 by hash. Code `1114be6` must not run with client 0.3.7.
- **Next.** Step 3: the 24 h #355 soak, observation only. It starts with mark 0 once the client roll is done.

## D-153: The owner's nine answers on the open decisions after step 2 (2026-12-11)

- **What was asked.** Nine open decisions, each put to the owner with a recommendation on 2026-12-11, after step 2's deploy.
- **The answer.** The owner's words: "Yes, all nine". Each recommendation below is now the decision.

1. **CW-3's M2 target is re-derived, and #422 closes.**
   - **The new target.** M2, counting late WAITs (`late_waits`), reaches at least 98% of cycles. M1's limit still applies: no fleet Controller holds a cycle past twice `NOEMA_CYCLE_WAIT_MIN_SECONDS` (1,800 s at the default).
   - **CW-3 meets it.** It reached 0.9892 and a longest hold of 1,064 s.
   - **Why 100% was dropped.** Every one of CW-3's holdout cycles committed anyway, so a holdout measures nothing that holds the clock. M1's hold limit does that.
   - **Cycle 24752.** Its holdout (m02) stays `NOT_COMPUTABLE` unless the pattern recurs.
   - The spec's success section now carries this.
2. **The stalled receipt session is archived.** This is the one-time task `noema-cw3-after-receipt`. It had stopped on a permission prompt and opened no PR or branch. Its receipt was written by hand and merged as #482.
3. **`noema-embed-server`'s output stays in the journal,** which caps it. Revisit only if journal history falls below a week.
4. **The router's 5 GHz channel is pinned by the owner** to a non-DFS channel (36 to 48, or 149 to 161) before flag 1 (#470). The agent records the time when told.
5. **The soak's verdict does not gate flag 1.** Flag 1 starts after the soak's 24 h if health is clean. Clean means:
   - every unit is active with `NRestarts` unchanged;
   - every Traceback is a network drop.

   A role that ends `ZERO` without an observed cause gets its own #355 investigation. It does not block step 4.
6. **Flag 1 starts without waiting for the owner,** as soon as the soak's last reading is in. It is still attended: an agent session starts it and watches its stop rules. D-140 approved the flag.
7. **The order after flag 1's window.** T-9's window comes first (1 to 2 h, residents paused), then #337's native run (up to 24 h), then flag 2.
   - **The runbook's order is swapped.** It had the native run first.
   - **Why the swap is safe.** Neither step depends on the other. The native run needs only flag 1 on, and T-9's window ends by restarting only what it paused.
   - **What it gains.** The native run then runs its 24 h unbroken.
   - **The finalist swap stays its own later step.**
8. **Noema#1160 has its follow-up.** It went to the engine owners, outside this repo, as comment 7606331093. It carries CW-3's before and after numbers and asks whether a cycle about every 16 minutes (median 993 s) is acceptable for the live world.
9. **T-11's export on live data is deferred** until after the four v1 flags, and so is moving its file off the Orin. Nothing in steps 4 and 5 needs it.

**Two follow-on answers, the same day.** The owner's words: "Yes, both".

10. **Flag 1 starts even if the router's channel is not pinned yet.**
    - **Wi-Fi.** Band moves stay network drops and exclusion spans (D-149).
    - **A pin during the window** is a router change, not an Orin change. Its time is recorded, and it does not break "one change at a time".
    - **Why.** Flag 1's measures are scheduler deadlines and waits, which do not depend on the Wi-Fi band.
11. **The finalist swap comes after flag 4's window,** as its own 24 h window with all four flags on. It applies only if T-9 finds a candidate that beats Qwen2.5-3B.
    - **What it measures.** Only the swap.
    - **What it gives.** The bundle's peak-RAM row under the real v1 configuration.
    - **Why not between flags.** A model change there would confound the flag windows: flag 2's stop rule compares against flag 1's reading, and a different model changes call times.

## D-154: A journal snapshot keeps the action's target in a long entity or scar list (#355, 2026-12-11)

- **The bug.** The outcome journal stores a reduced copy of each observation. That copy dropped any list longer than 24 items, so in a room listing more than 24 entities the copy had no entities at all.
  - **Uncredited repairs.** A REPAIR there could never be credited as `infra_repaired`, because the target was in neither the before nor the after copy.
  - **Stuck goals.** A REPAIR_INFRA goal there could never complete, because `agenda._consequence` reads the same copies.
  - **Scars.** Scar lists longer than 24 blocked RECONSTRUCT credit and INSPECT_SCAR goals the same way.
- **Found by** the #355 soak, which read every role at zero.
  - **The data.** Accepted REPAIRs from 2026-12-10T15:00Z to 2026-12-11 ~03:20Z, read from the Orin's transition logs (`INFERRED`: counts only, read-only).
  - **What it showed.** m03 had 15, m04 24 and m06 15. Every one raised its target's condition in the raw observations. Every one was in a room listing more than 24 entities. None was credited.
- **The fix.** When a room's entity list or a scar list is longer than 24, the copy keeps only the row of the action's own target.
  - **Before** uses the proposal's target; **after** uses the row's target.
  - **Why only those two lists.** Every reader of them only looks up that target or intersects before with after, so the kept row preserves exactly what they read.
  - **Every other long list stays all-or-nothing.** That covers contracts, listings, inventory and exits. A partial copy there would read as fulfilled or new rows by set difference.
  - **The size cap.** When the 8 KB cap trims a copy, it also keeps the target's entity row.
  - **A marker.** A filtered copy is marked `snapshot_filtered`.
- **Checks.**
  - **Tests.** 12 new tests in `tests/test_snapshot_long_lists_355.py`, plus 68 existing ones in the outcome, goal and role suites. One existing assertion changed: a long list without the target is now stored as `[]`, not `None`. Both mean the target is absent.
  - **Replay on the Orin.** The patched code ran over the same 12 h of real rows. It changed the score of exactly 54 of 4,517 accepted turns, all REPAIR from not useful to `infra_repaired`. No other verb changed in either direction.
- **The effect is behavioural, not only a count.** Repair goals in busy rooms can now complete, so residents move on to their next goal. The deploy therefore needs a slot outside every measurement window.
- **Not changed.** Scar remediation (REMEDIATE) has no useful kind: it was accepted 60 times and weakened a scar 55 times, and none of it counts. Whether it should count is a question for the useful-outcomes spec (Noema-Specs), not for this fix.

## D-155: The founder and speaker post civic contracts from a treasury only the quartermaster sees (#355, 2026-12-11)

- **Why the residents skip useful verbs.** Measured on the Orin, read-only, counts only, from 2026-12-10T15:00Z to 12-11 ~03:40Z (`INFERRED`).
  - **The playbooks choose, not the model.** Role playbooks (`planner`) or the scripted no-role-verb path (`idle_skip`) choose almost every turn. The model rarely decides.
  - **Planner-only verbs.** TRADE, CONTRACT_POST and ORG_OFFICE_ACT are planner-only (D-051, D-059, D-067), so the model never picks them.
  - **TRADE.** Outside independent mode the client policy has `allow_trade=False`.
  - **The menu drops nothing.** Every watched useful verb was affordable, role-allowed and in the planner's menu on every turn it was offered. The playbooks chose something else.
  - **AGREEMENT_FORM.** The founder (m01) and speaker (m05) already have an agreement with every peer they are offered: 6 of 6 peers, on 484 of 484 and 546 of 546 turns. One agreement per peer is by design.
  - **The playbook rules that win** (D-092 `step` counts from the unit logs):
    - FOUNDER_SEEK_CIVIC_WORK, on 4,744 turns;
    - SPEAKER_SEEK_CIVIC_WORK, on 2,952 turns;
    - the archivist's EVIDENCE_INSPECT, on 4,447 turns.
- **The bug: contract posting.**
  - **The gate.** The contract planner (`plan_civic_contract`) posts only when the home org's treasury can escrow the reward.
  - **Who sees the treasury.** The engine shows that treasury to m02 (a member), whose vault ran 8 to 64 storage. It never shows it to m01 (the org's creator) or m05 (its notice-office holder): their view of the org has no `treasury` key.
  - **What the engine allows.** The engine (`world-actions.ts` CONTRACT_POST, Noema `acfac76f`) lets the creator or a notice-office holder post, and escrows the reward from the treasury.
  - **The result.** The planner read the missing treasury as empty. Neither m01 nor m05 had ever attempted a CONTRACT_POST in the retained history, although the engine offered it on every turn for 1 compute.
- **A second gap the fix would have exposed.**
  - **The mismatch.** An observation lists only the current room's open contracts (`open_contracts` filters `c.room_id === room.room_id`), but the engine caps an org at 3 open contracts across all rooms (`MAX_OPEN_CONTRACTS_PER_ORG`).
  - **The danger.** A refused post releases the one-shot. So an undercount would let the founder and speaker post into rooms that look empty, then retry a refused 4th post every turn.
- **Change.**
  - **Shared treasury level.** Every member writes each org treasury it can see to `shared/map.db` (`org_vaults`). A newer level is never replaced by an older one. When a Player's own view has no treasury, `org_treasury` uses that shared level if it was seen within 120 world sequences, about 30 min at ~229 sequences an hour. Unknown or stale stays empty, so it never posts on a guess.
  - **Shared contract list.** Every member also writes the open contracts it sees in its room (`org_contracts`); each new view of a room replaces that room's rows. `org_open_contracts` counts the org's contracts across rooms, dropping those past `expires_cycle` (24 cycles). That keeps the org at the planner's own limit of 2, below the engine's 3.
  - **The founder's return to the exchange.** It now fires only when the exchange would actually post something (CRAFT_ITEM or DELIVER_LOT). A funded treasury alone would have pulled m01 back to an exchange with nothing to post, and out again.
- **Expected effect, from a replay on the Orin's real turns.** The patched planner, given m02's vault levels, would have had a fundable ATTEST_ROOM contract on 284 of m01's 702 turns and 354 of m05's 698. Before the fix, both counts were 0. The 2-open limit holds actual posts to a few whenever a slot frees up.
- **Residual risk.** A post can still be refused in a hidden room (NOT_OBSERVABLE), or when the vault dropped between the shared reading and the post. Such a refusal costs a turn, not resources: the engine refuses before it debits. The loop breaker and D-136's refusal counts cover a repeat.
- **Not changed.** Governance publication stays paused (#362). The archivist's inspect loop and the quartermaster's SUPPLY refusals need their own look.
- **The deploy.** It changes behaviour, so it waits for a slot outside every measurement window, like D-154.

## D-156: D-154 and D-155 deployed inside the step 3 soak, and the soak restarted on them (2026-12-11)

- **The owner's call.** The question was "Deploy both fixes now and restart the soak on them?", and the owner's answer was "Yes, deploy now".
- **Why now.**
  - **The first soak was measuring a broken counter.** D-154's snapshot bug meant busy-room repairs could not count.
  - **It was missing a behaviour.** D-155's treasury bug meant the founder and speaker could not post contracts.
  - **It is also flag 1's baseline** (step 4). Deploying after it would have measured flag 1 against code it does not run on.
  - **The cost.** About 3 h of delay to flag 1.
- **Done.** `main` at `2a64f33` was deployed with every flag off, and the fleet rolled with clean health ([receipt](docs/evidence/DEPLOY-2a64f33-2026-12-11.md)).
- **The soak.**
  - **The first soak closed.** It ended at its mark 2 (03:46Z) after two readings, all ZERO and EXACT, with health clean.
  - **The new soak.** It started at mark 0, 2026-12-11T03:54:51Z, in `~/backups/soak-355-r2/`, and its 24 h end about 2026-12-12T03:55Z.
- **What moves.** Flag 1 starts when the new soak ends on clean health. D-153's other rules for flag 1 hold: the soak's verdict does not gate it, and it does not wait for the owner.

## D-157: Rotated transition-log segments are archived on the Orin's NVMe before the prune deletes them (2026-12-11)

- **The owner's words.** The question was "Copy the Orin's transition logs to an on-device archive so pruning stops deleting them?". The owner answered "Yes, archive them", then "yes should kep the archive on the orins nvme drive".
- **Why.** Each Controller keeps only its newest 32 segments (`NOEMA_TRANSITION_LOG_KEEP`, D-078), which is 3 to 6 days of rows.
  - On 2026-12-11 m01's oldest kept segment was number 50 and m03's was 96. About 60–75% of every row logged so far was already gone (`OBSERVED`).
  - Training on the fleet's own rows is authorized (D-079). Any later training or evaluation needs that history.
- **Why not raise KEEP.** `cycle_rate`, `soak_outcomes` and the other readers scan every segment in `mind/`, and each already holds about 1.9 GB (runbook 1d). More segments there make every reading heavier. Raising KEEP is also an env change and a rolling restart of the residents.
- **What.** `deploy/jetson/archive-transitions.py`, stdlib only, copies each rotated segment into `~/noema-archive/transitions/<member>/` on the Orin's NVMe.
  - **It never deletes or overwrites.** A name already archived is skipped when its size and mtime, or its bytes, match. A reused name with new bytes (a mind reset) is kept apart as `transitions-NNNNNN.<sha256[:12]>.jsonl.gz`.
  - **It copies only finished segments.** Never the live `transitions.jsonl` or a `.part`. Each copy is hashed while written and compared again before it takes its final name.
  - **It is private.** Directories `0700`, files `0600`. The archive must sit outside `~/noema-players`, so no reader, memory sync or export globs it, and nothing leaves the device.
  - **It is bounded.** It stops before a copy would leave under 20 GB free (exit 3). One run at a time (flock). Counts only in its log, no row content.
  - **The hourly timer.** `noema-transition-archive.timer` (user unit) runs it at `Nice=19`, idle I/O, `MemoryMax=64M`, from `~/noema-orin-src/`, like the kiosk. A segment lives about 3.5 days before its prune, so an hourly copy has a wide margin.
- **Done before this PR.**
  - 2026-12-11T18:40Z: a one-time `cp -n -p` of all 213 segments (six residents' 32 each, and `maint`'s 21), 333 MB. Each copy was compared byte for byte with its source (0 differ) and passed `gzip -t`.
  - 18:53Z: the script's first run on the Orin (Python 3.12.3) read all 213 as already archived and copied 0.
- **Installed (2026-12-11T19:04Z).** #490 merged as `69f3881`; the script and both units were copied from it, hashes checked, and the timer enabled. Its first run copied the 2 segments m03 and m04 had rotated since the one-time copy, with no resident restarted ([receipt](docs/evidence/TRANSITION-ARCHIVE-2026-12-11.md)). Rollback: `systemctl --user disable --now noema-transition-archive.timer`; the archive stays.
- **The cost.** About 85 MB a day compressed at the current rate of about 9,400 turns a day, so a year is about 31 GB against 300 GB free (`INFERRED` from the rate).
- **Not changed.** Capture, KEEP, the residents and their env files, and what the step 3 soak measures. The timer touches no Controller.
- **Still owner gates.** Exporting from the archive, moving it off the device, and training on it (D-079, #404). The archive is not a reader input: pointing a reader or the export at it is its own step.

## D-158: The owner's go on training a Noema model; goal cases stay on the Orin, and its capped logs are archived (2026-12-11)

- **The owner's words.** The agent wrote that exporting training rows from the archive and training on them "stays off until you say go". The owner answered "go".
- **Recorded scope (interpretation, not the owner's words).**
  - **Allowed by the go.** Stripped training rows from this fleet's own logs may leave the Orin for the operator Mac, and models may be trained on them there. This closes #404's two gates for that use (D-079).
  - **Not covered.** Downloading base model weights: the standing grant asks for each file, source and size first. Running a trained model on the Orin, on a `cand-*` slot or on residents. Any paid service. Training on other Players' content (O-2 stays Noema-Specs' call, so rows stay stripped).
- **Where the model would add most, and why it is not trained off the Orin.**
  - **The turn choice.** 94% of turns are decided by playbooks, idle skips and loop-breaks. The model decided 5.6% (2,275 of 40,409 retained turns on 2026-12-11), and 2,170 of those were m06's. A model trained on those rows would mostly copy code that already runs for free.
  - **The goal planner (flag 3).** There the model really decides. Its inputs are captured (D-138), about 1,000 a day across the fleet. The live validator scores a proposal offline (`goal_replay`, `validate_case`), with a held-out split by session (`d078-heldout-v1`, 20%). But its cases may not leave the Orin (below).
- **Step 1, in this PR: the capped goal logs are archived.** `goal_boundaries.jsonl` is capped at 1 MB and `goal_proposals.jsonl` at 256 KB (`goal_planner._append_bounded`). Past the cap the writer keeps only its newest half.
  - **Why now.** m03's boundary log held 585 KB after 18 h, so it would start dropping rows within about a day.
  - **How.** The D-157 timer now also appends every complete line it has not archived to `~/noema-archive/transitions/<member>/<name>`. `<name>.last` holds the last archived line's sha256. A trim only drops a prefix, so a missing last line means the whole file is new.
  - **Tested.** A dry run on the Orin into a temporary directory read 818 lines across the six residents, then the directory was removed.
- **Goal cases stay on the Orin (owner, 2026-12-11).** D-138 says a boundary case "is private cognition (R8): never synced, never in telemetry, never read into model context off the box". OPERATIONS.md §4 says never to fetch "goal boundary or proposal logs … into model context". The go answered a question about the transition archive, so the agent asked whether stripped goal cases could go to the Mac for local-only training. The owner answered "Keep them on Orin".
  - **So no goal case, proposal or model input built from one leaves the Orin.** The archive keeps them there.
  - **Off the Orin, training uses only the stripped transition export** (T-11, R12), which the spec already plans to move off the device.
  - **The goal planner's own evaluation stays on the Orin.** That is `goal_replay` on a `cand-*` slot in the T-9 window (step 5).
- **What validity does not show.** Validity means a proposal is legal: catalog, role, grounding, staleness, duplicates. It does not show the goal is useful. Only a live window with `useful_outcomes` shows that, and running the model there is its own gate.
- **Installed (2026-12-11T19:21Z).** #492 merged as `b798d4a`; the script and service unit are on the Orin with their hashes checked. One run appended 2 new lines; every resident's archived boundary log equals its live file ([receipt](docs/evidence/TRANSITION-ARCHIVE-2026-12-11.md)).
- **Training is held (owner, 2026-12-11).** The agent's [brief](docs/handoff/TRAINING-BRIEF.md) found three problems with a model trained on the stripped transition export, the only data that may leave the Orin:
  - It would mostly copy the playbooks, which decide 94% of turns.
  - It could not see what `_ask` shows the live model: labels, memories, room, board and relation lines.
  - Its offline score would measure copying, not better choices.

  It also found no way to train on the Orin: llama.cpp's LoRA training is an unmerged, CPU-only draft, and the Orin has no PyTorch. The owner chose "Hold training".
  - **So nothing is exported, downloaded or trained.** The archive keeps running.
  - **The T-9 window still runs as approved (D-140).** It scores the two downloaded candidates' goal-planner validity on the Orin, with no training.
  - **Revisit when one of these changes:** Noema-Specs rules on O-2 and the owner lifts D-138 for training; llama.cpp's LoRA training lands and a spike shows it fits the Orin; the v1 flags produce proposals and drafts worth learning from.

## D-159: The route-candidate gate qualifies on client 0.3.7, and #337 is reopened (2026-12-11)

- **Why.** The cross-repo drift report ([CROSS-REPO-DRIFT-2026-12-11.md](docs/handoff/CROSS-REPO-DRIFT-2026-12-11.md), #494) ranked four risks highest. The owner asked for all four to be fixed. This entry covers two of them, rows 2 and 6, plus rows 13 and 14.
- **Row 2: the gate's client.** `route-candidate.yml` still checked out, installed and asserted noema-client v0.3.6 (`f211ef04`, D-139). But the Orin has run 0.3.7 since D-152, and `ci.yml` pins 0.3.7. Its `candidate` job runs on every pull request and push to `main`, so every route qualification used a client production no longer runs.
  - **Change.** Both checkouts, both SHA checks and the version assert now use `7c9cae9e2bbb62e33d94163f2d048c7e6afe7ad8` / `0.3.7`.
  - **Guard.** `tests/test_ci_workflow.py` now reads `route-candidate.yml` too and requires the same pin as `ci.yml`, so the two cannot drift apart again.
  - **Unchanged.** `pyproject.toml` keeps `noema-client>=0.3.6`: the code still supports 0.3.2 to 0.3.7, and 0.3.6 by hash is D-152's rollback client.
- **Rows 13 and 14: the client prose.** FACTS.md said the Orin ran 0.3.6, and the README cited v0.3.2. Both now say 0.3.7, `7c9cae9e`, D-152.
- **Row 6: #337.** It closed at 2026-12-09T04:40:45Z, in the same second #456 merged. #456's body said "Danny's yes to close #337", and GitHub read "close #337" as a closing keyword. Nobody commented, and the board still showed it Blocked. D-124 says #337 "remains open" until three things happen: a native run with durable `COMPLETED` receipts, one ADVERSARY pass, and Danny's explicit yes. That bullet is hash-locked by `tests/test_decisions_d124_authority.py`.
  - **So it is reopened**, with a comment naming the auto-close. The order ahead is unchanged: flag 1, T-9, the native run (D-142), ADVERSARY, Danny's yes.
  - **Watch out.** GitHub closes an issue when a merged PR's body, or a commit landing on `main`, puts any of nine keywords right before its reference: close, closes, closed, fix, fixes, fixed, resolve, resolves, resolved. Case does not matter, and a colon between them still counts. Past tense counts too: #497's body said a trap had "closed" issue 337, with the keyword right before its reference, and the merge closed it again at 2026-12-11T20:11:53Z (reopened the same minute). Before `gh pr create` or `gh pr edit --body`, grep the body with `grep -n -i -E '\b(close[sd]?|fix(e[sd])?|resolve[sd]?):?\s+([a-z0-9_.-]+/[a-z0-9_.-]+)?#[0-9]+'`, and after creating, check that `gh pr view <n> --json closingIssuesReferences` lists only the issues meant. To mention an issue without closing it, write "issue 337" or put the reference first ("#337 was closed by …").
  - **Not done.** Noema-Specs' ADR-0015 still cites #336 as open bounded work, though #336 closed `NOT_PLANNED`. Telling Specs needs the owner's approval to post there.
- **Live state.** No Orin change. The gate is CI only.

## D-160: Copied engine rules live in one pinned module; the adapter's REFINE and CONVERT checks are retired (2026-12-11)

- **Why.** Row 1 of the cross-repo drift report, its highest risk. The adapter and FACTS.md copied engine rules from Noema source with no engine pin, and the engine had changed under three of them. Before this change the agent re-read the engine at `acfac76f` (the commit that pins the live Worker `d841ac46`, Noema #1159) and found:
  - **REFINE** consumes exactly 2 SOUND lots (`world-actions.ts:6164`), never REFINED (Noema #990, `1d8b3f61`, 2026-11-30). REFINE is listed only when the reconciled lots hold 2 SOUND units, and `available` means it can be paid for (`actions.ts:5802`).
  - **CONVERT's `available`** checks the reconciled lots and the hold. Compute needs 2 SILICA_CELL. Power needs 2 SILICA_CELL or 3 unreserved cargo excluding item bulk (`actions.ts:5966-6005`).
  - **The hold** is 16 (`construction.ts:35`), and 22 with an operational cargo rig (`items.ts:26`). The adapter's comments said a rig "adds 8", and its tests said 24. Item bulk is not material cargo (`items.ts:211-219`). WAIT burns material cargo only, and only while energy is below 80 (`cargo.ts:50-63`, `8f3c265c`).
  - **Refusals.** `failedAction` refusals now carry `inventory`, `equipment`, `material_lots` and `lot_lines`. REFINE, CONVERT, CRAFT, trades and construction still refuse with a bare `fail` and no observation. FACTS.md:44-45 described the old engine.
  - **Unchanged:** `harvestGrade`, the 40-cycle fossilization rule and `transport.ts`.
- **Change.**
  - **One pinned module.** `src/noema_orin/engine_rules.py` holds every copied value, with its engine file and line, and `ENGINE_PIN`. Covered: the hold, the rig bonus, WAIT fuel, MOVE cost, the harvest grade thresholds and the deep-time horizon. `cargo_aboard(free_storage)` is the one place for "capacity - free storage". The adapter, `strategy.py`, `institutional.py` and `rsi.py` read it, and `tests/test_engine_rules.py` fails on a bare hold of 16 in the hold rules.
  - **Retired.** `_convert_has_material` (D-100, D-109) and `_refine_has_sound` (D-102), with their lot squaring, are removed. `_options` already drops any affordance with `available: false`, and the engine now sets it correctly for both verbs. The generic-fallback guards (D-097, D-100, D-102) stay: they still send the menu's CONVERT with its `convert_mode`, or WAIT.
- **No live effect expected (`OBSERVED`).** A read-only aggregate on the Orin at about 19:50Z covered m01 to m06: the newest 3 segments plus each live file, 4,090 turns. None carried inventory or equipment, and none had free storage above 16, so `cargo_aboard` gives today's numbers. None chose REFINE or CONVERT.
  - **What still does not match.** With items or a rig aboard, the hold rules overcount material cargo, and `_can_afford_move` ignores the rig's waiver. Both are documented in `engine_rules.py` and the functions' docstrings. If a resident starts carrying items, model them there.
- **Deploy.** This ships with the next ordinary deploy of `main` under the FACTS procedure, in a gap between measurement windows. It is not deployed during the #355 soak (until about 2026-12-12T03:55Z) or any flag window.

## D-161: The Noema-Specs source pin `619d0674` is frozen and labelled (2026-12-11)

- **Why.** Rows 3 and 4 of the cross-repo drift report.
  - **Where the pin appears.** `619d0674` (Specs `main` on 2026-10-31) is linked from SPEC.md, the README, SPEC-FOUNDATION, SPEC-T4A, SPEC-T5A and the execplans. It is also stamped into every runner receipt as `source_sha`: `receipts.py` sets it, five modules stamp it, and `ci.yml` checks the exact record.
  - **How far behind it is.** Specs `main` is 124 commits ahead (`4268334b`). Seven of the nine Specs files SPEC.md links have changed. Spec 014 at the pin still says "SPEC DEFECT (open)", though ADR-013 resolved it.
- **The owner's choice: "Freeze and label".** The alternative was to bump the pin to `e42851f6`.
- **So `619d0674` stays everywhere.** SPEC.md:3, the README and `receipts.py` now say three things: it is the historical approval pin, it is frozen, and where the current state is (the glossary pin `e42851f6`, ADR-013, ADR-015). `tests/test_spec_contract.py` requires that label in all three.
- **Unchanged.**
  - The receipt contract (D-082): every receipt still carries `source_sha` `619d0674`.
  - SPEC-FOUNDATION, SPEC-T4A, SPEC-T5A, the execplans and the evidence JSON. They record what was approved.
- **Two Specs pins, two jobs.**
  - `619d0674` is what the foundation was approved against.
  - `e42851f6` is the current vocabulary (GLOSSARY.md, AGENTS.md).

  Moving the source pin needs a review of Specs since `619d0674` and its own decision.

## D-162: A definitive "already commemorated here" refusal records the commemoration (2026-12-11)

**Corrected by D-163 the same day.** The cause below is wrong: the 27 refusals came from the model's proposals, which never named their memory. As merged, this rule would have recorded an open scar as commemorated. It now applies only to a proposal that names its ref.

- **Why.** In the #355 soak, all 27 of m01's COMMEMORATEs since mark 0 were refused `FORBIDDEN` with "That memory has already been commemorated here."
  - **The cause.** The engine refuses when an entity in the room already has the target as its `commemorated_ref` (`world-actions.ts:5279-5281` at `acfac76f`). A MONUMENT was in view on all 27 turns, but observed entities carry no `commemorated_ref`, so the Controller cannot tell which memory it marks.
  - **Why it looped.** Only an accepted COMMEMORATE wrote the `commemorated` fact the founder's planner checks. A rejection released the attractor, so the founder proposed it again on every visit.
- **The rule.** `OutcomeJournal.reconcile` writes the row's `commemorated` marker on a rejection only when all of these hold:
  - the action is COMMEMORATE;
  - the rejection is definitive (`_definitive_rejection`, so a transport failure never counts);
  - the code is `FORBIDDEN`;
  - the world's message equals `engine_rules.COMMEMORATED_ALREADY`.
  Every other refusal still releases the attractor. A change in the engine's text only brings back today's retries.
- **The precedent.** D-104 also matches one engine refusal text (`RESTRICTED_ROUTE`).
- **Deploy.** It ships with D-160 in the next deploy of `main`, in a gap between measurement windows.
- **Not done: needs the owner.** The cleaner fix is in Noema: show `commemorated_ref` on a MONUMENT, or mark COMMEMORATE unavailable where its target already has one. Filing it there needs the owner.

## D-163: A COMMEMORATE or REMEDIATE names its memory in `scar_id`; D-162 is narrowed to named refs (2026-12-11)

- **Why.** All 27 of m01's refused COMMEMORATEs in the #355 soak were the model's (`source: model`). Each named one scar, in one room, as its `target_id`. The scar was offered on 504 turns, and the engine offers only memories not yet commemorated (`actions.ts:5505-5545` at `acfac76f`), so it was still open.
  - **Where the target was lost.** The pinned client sends a COMMIT proposal's target as `entity_id` (noema-client `7c9cae9e`, `actions.py`). The engine's COMMEMORATE reads its memory only from `attractor_id` or `scar_id` (`world-actions.ts:5254`). With neither, it checks the room's first crystallized lore, which already has a monument, and refuses.
  - **The same gap in REMEDIATE.** It reads only `scar_id` (`world-actions.ts:5325`).
  - **What was already right.** The archivist playbook and the founder planner set the ref themselves (`archivist.py:58`, `shop_planner.py:992`).
- **The rule.**
  - **`_with_memory_ref`.** In `decide()`, before the pending check and the journal, a COMMEMORATE or REMEDIATE with a target and no `attractor_id` or `scar_id` gets `scar_id` set to the target. This is what the engine's own text command does with a bare ref (`actions.ts:3146-3156`).
  - **The verbs.** They are `engine_rules.MEMORY_REF_VERBS`.
  - **An explicit ref** is kept as it is.
- **D-162 is narrowed.** It records `commemorated` on the "already commemorated here" refusal only when the proposal named `attractor_id` or `scar_id`. Only then is that ref the memory the engine checked.
  - **As merged, D-162 was wrong.** It took the refusal at its word for the proposal's target. Here that would have marked the open scar as done, so the archivist would never have commemorated it.
  - **Live effect.** None: D-162 never reached the Orin.
- **Deploy.** It ships with D-160 in the next deploy of `main`, in a gap between measurement windows.
- **Unchanged.** D-162's note that the engine could show `commemorated_ref` still stands, but it is no longer needed for this loop.

## D-164: A cut-off HTTP response ends the session, never the process (2026-12-11)

- **What happened (`OBSERVED`, [SOAK-355-RESTARTS-2026-12-11.md](docs/evidence/SOAK-355-RESTARTS-2026-12-11.md)).** During the #355 soak, maint-patrol exited at 21:55:22Z and m06 at 22:05:17Z, each with status 1, and systemd restarted both. Each time the Orin's Wi-Fi was moving between bands. Each stack ends in noema-client's `default_http` raising `http.client.IncompleteRead`: a command response was cut off mid-body.
- **Why it reached the process.**
  - **noema-client 0.3.7.** `send_command` retries only `TimeoutError`, `URLError`, `ConnectionError` and `OSError`. `IncompleteRead` is an `HTTPException`.
  - **`_run_player`.** It treated only `ConnectionError`, `EOFError`, `OSError` and retryable websocket errors as a transport drop, and re-raised anything else.
- **The rule.**
  - `players._is_transport_drop` adds `http.client.HTTPException` to the transport drops. The session ends, the loop reconnects after one cooldown, and the process stays up.
  - **What still raises.** Anything that is not a network fault, such as a `ValueError` or `KeyError` from our own code.
  - **A turn whose response was lost** is handled like any other dropped session. Its receipt stays unknown and is never replayed (`outcome_journal.begin_session`).
- **Not done.** Retrying within the turn, under the same request id and idempotency key, belongs in noema-client's `send_command`. That is another repository.
- **Deploy.** It ships with D-160 and D-163 in the next deploy of `main`, in a gap between measurement windows.

## D-165: The Orin moves to the router's Ethernet; Wi-Fi stays as the fallback (owner, 2026-12-12)

**Withdrawn by D-166 the same hour.** The owner's intent was a direct cable between the Mac and the Orin, not a move to the router. Nothing below was carried out: the cable never left the Mac, and the fleet stayed on Wi-Fi.

- **The owner's words.** "Yes, use the router", answering "Move the Orin's cable from the Mac to the router after the 03:56Z reading?". Then: "yes use the router for the ssh connection".
- **What it reverses.** D-148's "Keep Wi-Fi". Its other parts stand: the journal stays on the NVMe, and the Wi-Fi profile retries forever.
- **Why (#470).** The Wi-Fi's band moves caused 46 keepalive drops and both #355 soak restarts (D-164, [SOAK-355-RESTARTS-2026-12-11.md](docs/evidence/SOAK-355-RESTARTS-2026-12-11.md)).
- **The change.**
  - The owner moves the Orin's Ethernet cable from the Mac's USB adapter to the router, after the soak's last reading (`mark-7.json`) and outside any flag window.
  - No setting changes on the Orin. NetworkManager's `Wired connection 1` (DHCP, autoconnect) takes the default route at metric 100, ahead of Wi-Fi's 600. Wi-Fi takes over if the cable fails.
  - `ssh orin` on the Mac then points at the wired address, with `HostKeyAlias linux.local`. `orin-wifi` keeps `linux.local`.
- **One at a time.** The move goes alone. The deploy of D-160, D-163 and D-164 comes after it is verified.
- **Verified by:**
  - the default route via `enP8p1s0`;
  - every unit active with `NRestarts` unchanged since the soak's close;
  - the Traceback shape since the soak's `log-marks`.

  The receipt is a short evidence note.

## D-166: The Orin's Ethernet cable is a direct link to the Mac; the fleet stays on Wi-Fi (owner, 2026-12-12)

- **The owner's words.** "cable should just provide faster comms from the mac to the orin".
  - It withdraws D-165, which read "Yes, use the router" as moving the fleet off Wi-Fi.
  - D-148's "Keep Wi-Fi" stands.
- **The link.** The cable runs from the Orin's `enP8p1s0` to the Mac's USB Ethernet adapter (`en7`, 1000 Mbit/s). Neither end has a DHCP server, so only IPv6 link-local addresses work on it.
- **Why it was not usable yet (`OBSERVED`, 03:17Z).**
  - NetworkManager's `Wired connection 1` asks for DHCP. Each attempt times out after 45 s, and the device goes to `disconnected`. Then it removes its link-local address until the next attempt.
  - So between attempts the Mac cannot reach the Orin over the cable. ssh worked at 02:26Z only because that was during an attempt.
- **The change, on the owner's approval, after the #355 soak's last reading:**
  - **On the Orin.** Set `Wired connection 1` to `ipv4.method disabled` and `ipv6.method link-local`. It then activates without DHCP, keeps its link-local address, and installs no default route. The fleet's route stays `wlP1p1s0`.
  - **On the Mac.** `ssh orin` uses the cable whenever it answers, and Wi-Fi otherwise. A `Match exec` test of port 22 on the Orin's link-local address picks the path. A `ProxyCommand` over the cable keeps `ssh -4 orin` working, and `HostKeyAlias linux.local` keeps the known host key.
- **Not done.** No IPv4 on the link: that would need a manual address on the Mac's adapter, which is a macOS system setting.
- **Done, 2026-12-12T04:08:48Z (owner: "Yes, set it up").**
  - **Verified.** The Orin's link holds its address. The fleet's routes and units are unchanged. `ssh orin`, including `ssh -4 orin`, runs over the cable, and `orin-wifi` over Wi-Fi.
  - **Speed.** The cable gave 97.8 MB/s and 0.8 ms; Wi-Fi gave 32.6 MB/s and 17 ms. The [receipt](docs/evidence/MAC-ORIN-CABLE-2026-12-12.md) has the details.

## D-167: The #355 soak is flag 1's baseline despite two restarts; D-160, D-163 and D-164 are deployed first (owner, 2026-12-12)

- **The owner's words.** "Yes, count it", answering "Count the soak as flag 1's baseline despite the two restarts?".
- **Why it needed the owner.** Flag 1 starts on its own only on clean health, with `NRestarts` unchanged (D-153). maint-patrol and m06 each restarted once.
  - **The cause.** A command response was cut off during a Wi-Fi band move (`http.client.IncompleteRead`), and the session loop re-raised it.
  - **The fix.** D-164 fixes it in source ([SOAK-355-RESTARTS-2026-12-11.md](docs/evidence/SOAK-355-RESTARTS-2026-12-11.md)).
- **The soak's result** ([SOAK-355-2026-12-12.md](docs/evidence/SOAK-355-2026-12-12.md), #511). Five roles are `AT_LEAST_ONE`. The quartermaster is `ZERO` in 7 of 7 `EXACT` windows, with its observed cause in [SOAK-355-ROLE-LOOKS-2026-12-11.md](docs/evidence/SOAK-355-ROLE-LOOKS-2026-12-11.md). Before merging the report, the agent re-read all seven reports on the Orin, and each count matched.
- **The order.**
  1. Deploy `main`, carrying D-160, D-163 and D-164, with no new flag.
  2. Check the deploy's health.
  3. Start flag 1 by [V1-FLAG-WINDOWS.md](docs/handoff/V1-FLAG-WINDOWS.md).

  These are separate live changes, made one after another.
- **Done, 2026-12-12.**
  - **The deploy.** `dfe1ba6` was rolled at 04:19:44 to 04:27:09Z ([receipt](docs/evidence/DEPLOY-dfe1ba6-2026-12-12.md)). The fleet was then healthy for 10 minutes.
  - **Flag 1.** It was applied at 04:37:46Z, and its roll reached `done` at 04:44:36Z. All seven units are on the scheduler, with `NRestarts` 0.
  - **The window** runs to about 2026-12-13T04:45Z, under V1-FLAG-WINDOWS.md's stop rules.
- **What flag 1 compares.** Its window runs on code that differs from the soak's in D-160, D-163 and D-164. Flag 1 is judged by its own measures (scheduler state counts, `DEADLINE_MISSED`, p95 wait and Jain's index), not by `useful_outcomes`, so the soak serves as the health and load baseline.

## D-168: The T-9 window is one detached job that always closes itself; goal replay is capped at 90 cases (2026-12-12)

- **What it changes.** How D-140's approved batch runs, not what it runs: the same two files, the same comparisons, one window with residents paused, 2 h at most.
- **Why the pasted procedure was not safe (`OBSERVED` from the runbook and the code).**
  - Its run helper lived in one shell. A dropped ssh connection after step 2 would have left all six residents stopped, and nothing enforced step 6 or the 2 h limit.
  - Goal replay had no case cap. 235 held-out cases at up to 15 s each is up to 59 minutes per model, past each server's 1,500 s limit and, for three models, past the window.
  - `--max-cases` took cases in member order. With 20, all 20 were the founder's.
- **The job.** `scripts/t9_window.py` runs as a transient systemd user unit. Its `ExecStopPost` restores the clocks and starts exactly the units it stopped, however the batch ends. `RuntimeMaxSec=7200` ends it.
- **The cap.** `--max-cases` now gives each member an equal share, spread over its log, and every candidate answers the same cases. The window uses 90: 22.5 minutes per model at worst, and a rate good to about ±10 points.
- **`--reasoning off` for both Qwen3 candidates.** Qwen3-1.7B thinks by default on this build (`INFERRED`), which would spend the planner's 400 tokens before it answers. A resident would run it the same way.
- **What is proven.** Tests run all six runs with the real receipt wrapper and benchmark, against a stand-in server and `nsys`. They also check the close after a failure, a partial stop and a repeat.
- **Not proven yet.** Nothing has run on the Orin. The runbook's `selftest` proves the unit's close there before any resident stops, and no candidate has been loaded.
- **Where.** The harness goes to `~/noema-bakeoff/`, beside the deployed package, so the fleet's code does not change. The runbook is [T9-BAKEOFF-WINDOW.md](docs/handoff/T9-BAKEOFF-WINDOW.md).

## D-169: Admission reads the model servers' cgroup memory, and the gate is qualified in flag 2's window (2026-12-12)

- **The gap (`OBSERVED` in the code).** SPEC R4 says admission reads each unit's cgroup `memory.events` and `memory.current`. The live scheduler built its sampler with no units, so under flag 1 it has read only the host's signals: `MemAvailable`, swap-in, GPU load and temperature.
- **No effect so far.** Flag 1 runs only `survival` and `turn`, which every level admits. `reflection`, flag 2's class, is the first that AMBER holds.
- **The fix.** The scheduler passes `noema-llama-server`, `noema-embed-server` and the resident's own unit, each only if it runs on that host. `NOEMA_ADMIT_UNITS` (comma-separated) names other units; a named unit that is absent reads AMBER. A `high` event since the last sample is AMBER; an `oom` or `oom_kill` is RED. The level returns to GREEN at the next sample, at least 1 s later, so one event does not cost a reflection its 30 s deadline.
- **Evidence from flag 1's window, read at 16:23Z (`TELEMETRY`).**
  - 135 scheduled chat calls. None was held by admission. Swap-in during a call was at most 8.2 pages/s, p95 1.7; AMBER starts above 64.
  - `high`, `oom` and `oom_kill` are 0 for all six residents and maint-patrol since flag 1's roll restarted them.
  - llama-server's `high` count is 840 and did not move between 16:19Z and 16:23Z. Its peak, 3,274 MiB, is above its `MemoryHigh` of 3,200 MiB and it holds 2,662 MiB now, so the events probably date from its start on 2026-12-11 (`INFERRED`). Nothing here recorded when they happened.
- **What this changes for the bundle.** Row `336-substitute-admission` was to close on flag 1's live signals. Flag 1 can show that the signals read and where they sit, but not that the gate works. So the row now closes on flag 2's receipt: how many reflections admission held, and which signal held them.
- **New commands, read-only.** `python3 -m noema_orin.admission_signals sample` records the signals once a second, with and without the units, and `summary` reduces the file to level shares, reasons and the longest stretch that was not GREEN. A 10 s trial on the Orin used 1.5% of one core, start-up included, and 15 MB.
- **Not live yet.** It must be deployed before flag 2, in a gap between windows, by the ordinary procedure in FACTS.md.


## D-170: Add offline exact-identity evaluation of goal-bound settled outcomes (2026-12-15)

- **Intent.** The user-authorized Noema upgrade requires outcome-grounded evaluation of resident goal proposals. T-9 currently measures proposal validity, not useful settled outcomes. Add a separate read-only evaluator under Spec #594 / T-14 #595.
- **Evidence boundary.** It may inspect only copied/local resident mind records and deterministic fixtures. It joins an adopted planner proposal's exact `step_id` to the OutcomeJournal's exact bound `goal_id`, then to canonical settlement by the same receipt ID. It never infers identity from goal kind, target, timestamp, or sequence. Report only aggregates; expose malformed, duplicate, unresolved, refused, unsettled and right-censored records as explicit unknowns.
- **Claim boundary.** Exact linked canonical useful receipts are observed records under that goal identity, not proof the goal caused the outcome or improved on deterministic refresh. Offline report is `INFERRED`, causal effect is `NOT_COMPUTABLE`. A live/crossover canary, flag activation, Orin attach, model call, runtime behavior change, deployment and production action are not authorized by this decision.
- **Implementation boundary.** No changes to GoalPlanner prompts/validation, agenda selection, world actions, receipt classification, canonical contracts, resident identity or runtime flags. Preserve existing T-9/T-7/T-6 behavior. Any missing identity invariant must remain NOT_COMPUTABLE and become a separately reviewed contract proposal.
- **Source.** Noema generation objective, T-9 #402, Spec #594, T-14 #595; current Orin main `c8e66070d279b8312450bc0a7699542cfef633c5`.

## D-171: Flag 1's 24 h window: no rollback rule fired, and the scheduler stays on (2026-12-13)

- **The verdict.** Flag 1 stays on (D-140). Evidence: [V1-FLAG-1-2026-12-13.md](docs/evidence/V1-FLAG-1-2026-12-13.md).
- **The closing reading was late:** +37.5 h (2026-12-13T18:15Z), not +24 h. Nothing else changed on the units in between.
- **What it rests on (`TELEMETRY`).**
  - Over the last 24 h, `turn` finished 239 calls and missed 0. `survival` finished 162 and missed 8 (0.049), all m01's, under that class's default 2 s deadline.
  - Jain's index is 0.9996 over 5 members, under light load.
  - Every unit is active with `NRestarts` 0. No Traceback has a scheduler frame, and no reading found a call running.
- **The drops.** There were 39 keepalive drops (1011). 19 match a Wi-Fi event and 20 do not, and their cause is not known. They are not from the flag's code path, so the stop rule does not apply. The soak logged 46 in 24 h with the flag off.
- **The T-6 replay has no result.** It took 9.5 GB of RAM and swap on the residents' board, and the reading task stopped it after 11.7 minutes. No unit restarted or missed a deadline. The replay must not run on the Orin again until its loader stops holding the whole fleet's logs in memory.
- **The bundle.** `scheduler-fairness` is `OBSERVED`. `stall-measures` stays `PENDING` until the T-9 window, and `336-substitute-admission` until flag 2.
- **Next, in V1-FLAG-WINDOWS.md's order.** The T-9 window ([T9-BAKEOFF-WINDOW.md](docs/handoff/T9-BAKEOFF-WINDOW.md)), which an attended session starts. Then #337's native run, then flag 2, with D-169 deployed before it.

## D-172: The T-9 window ran; Qwen3-1.7B is the finalist, and nothing is swapped now (2026-12-18)

- **The window.** It ran as D-140 approved and T9-BAKEOFF-WINDOW.md wrote: one detached job, 2026-12-18T04:44:25Z to 05:17:20Z, with the residents stopped for 33 minutes. It closed itself with the clocks restored and every unit back, and every resident took a turn after it. Evidence: [T9-BAKEOFF-2026-12-18.md](docs/evidence/T9-BAKEOFF-2026-12-18.md).
- **The finalist, by the runbook's rule (`INFERRED`).** Qwen3-1.7B ties Qwen2.5-3B on GoalProposal validity, 60 of 90 cases each. It decodes 52% faster (23.50 against 15.49 tok/s) and kept 501 MiB more free RAM. Qwen3-4B-Instruct-2507 ties too (61 of 90), but decodes 20% slower and kept 715 MiB less, so it is not a finalist.
- **What happens next for the model.** Nothing now. The swap is approved (D-140) and is its own 24 h window after flag 4, with all four flags on (D-153). Its rollback is Qwen2.5-3B.
- **Found: two roles' goal proposals are never grounded.** The archivist and custodian scored 0 or 1 of 15 under every model, every rejection a target the cited observation or fact does not name. The same for every model, so the cause is in the cases, the prompt or the rule. It needs a look before flag 3 turns the planner on.
- **Measured, no change.** `-fa on` beats `-fa off` slightly, and the resident's `-fa auto` with a `q8_0` V cache most likely resolves to on. `jetson_clocks` raised decode 19% for 17% more power and the same energy per useful outcome; it stays a measurement.
- **The bundle.** `bakeoff-winner`, `nsight-profile` and `stall-measures` are `OBSERVED`. `memory-power-budget` stays `PENDING` until the swap window, which runs the finalist with the residents.
- **Next, in V1-FLAG-WINDOWS.md's order.** #337's native run, then flag 2, with D-169 deployed in a gap before flag 2.

## D-173: Flag 1's T-6 replay ran under a memory cap, and every T-6 replay runs that way (2026-12-18)

- **What ran (`OBSERVED`).** D-171 left flag 1's T-6 replay owed.
  - It ran on the Orin on 2026-12-18 from 05:26:28Z, as the transient unit `noema-t6-replay-flag1` with `MemoryMax=1200M` and `MemorySwapMax=0`.
  - It took under 2.5 minutes and exited 0 with its report ([receipt](docs/evidence/V1-FLAG-1-T6-REPLAY-2026-12-18.md)).
  - `MemAvailable` was 3.17 GB before and 3.25 GB after.
- **Why it fits now.** #610 streams the fleet's retained turns instead of holding them all, which was D-171's cause. Since D-157 the minds also hold only 52 to 76 MB each.
- **Results (`INFERRED`).**
  - JSON schema validity: 6,941 of 6,941 held-out turns.
  - Agreement with the accepted action for `repeat-previous`: 1,618 of 6,667 (0.243).
  - GoalProposal validity and speech citation survival: `NOT_COMPUTABLE` while flags 3 and 4 are off.
  - The rubric's observed subset is 0.495, over 60% of the weight.
- **The decision.** Every later flag's T-6 replay runs the same way: a transient user unit with `MemoryMax=1200M`, `MemorySwapMax=0`, low CPU and IO weight, and `RuntimeMaxSec=5400`.
  - Over the cap, the kernel kills the replay in its own cgroup. The worst outcome is a missing report, never the live units' memory.
  - The command is in [V1-FLAG-WINDOWS.md](docs/handoff/V1-FLAG-WINDOWS.md) step 5.
  - Until `main` at `701c516` or later is deployed, the replay needs a checkout of `main` through `PYTHONPATH`, as this run had.
- **Not decided here.** Why the quartermaster (17.5%) and the surveyor (7.0%) are refused more often than the other roles (under 1% each).

## D-174: `main` is deployed, and #337's native run ends itself within 24 h (2026-12-18)

- **The owner's words.** "Approve all three": the rolling restart that finishes `main`'s deploy, and the restarts that start and end #337's native run. The session's permission mode had blocked the deploy's restart.
- **The deploy (D-169).** `main` at `7665f66` went live at 05:49:42Z ([receipt](docs/evidence/DEPLOY-7665f66-2026-12-18.md)).
  - Admission now reads the model servers' cgroup memory.
  - No resident database changed. The new evidence store attaches only through Phase II, which `rollout_runtime.py` sets up and the residents do not use.
  - It ran 30 minutes before the native run started, and that watch was clean (06:19:46Z: the same PIDs, 0 restarts, 0 Tracebacks, 33 to 77 turns a unit).
- **The native run (D-142).** Receipts are on from 2026-12-18 06:20:36Z in both override files. The store is `~/noema-players/shared/inference-receipts.db`, with a limit of 100,000 and no pruning.
- **It ends itself, as the T-9 window did (D-168).** Two transient user units run on the Orin:
  - `noema-337-read.timer`, hourly, appends one line of aggregates to `~/noema-native-337/readings.jsonl`: `receipts-summary`, the 15-minute scheduler summary, and each unit's `NRestarts` and Traceback count.
  - `noema-337-end.timer`, at 2026-12-19 06:05:36Z, takes a final reading, sets `NOEMA_SCHED_RECEIPTS=0` in both files and rolls, keeping the store.
  - The reader starts the end early on D-142's stop rules (`used_pct` at 90 or more, or a confirmed stuck hold) and on a restart loop (`NRestarts` 2 or more in any unit). Tracebacks are counted, not acted on: some are network drops (D-159's check).
  - The scripts are in [n337-native-run-2026-12-18/](docs/evidence/n337-native-run-2026-12-18/).
- **Why it ends itself.** D-142 caps the run at 24 h, and the session that starts it may not be there at the end. The owner approved the end restart in advance.
- **Not automatic.** The receipt, the ADVERSARY pass and #337's closure, which needs Danny's explicit yes (D-124). The scheduled task `n337-native-run-close` on the Mac reads the result at 07:00Z on 2026-12-19 and opens the receipt PR without merging it. It changes nothing on the Orin. The session's permission mode first blocked it; the owner then approved it ("Approve the scheduled task").
- **If the Orin reboots during the run,** the transient timers are lost and receipts stay on. The close task reports it, and an attended session ends the run.

## D-175: Goal targets are pinned to grounded world IDs; the validator is unchanged (2026-12-18)

- **The cause T-9 left open is narrowed (D-172).** Two counts-only checks on the Orin ([evidence](docs/evidence/GOAL-TARGET-GROUNDING-2026-12-18.md)):
  - **Every captured case** of the archivist (266) and custodian (433) has a target the live validator accepts: a world ID the observation names, with the observation cited. The archivist has 2 to 5 per case, the custodian 8 to 95.
  - **No fact names a world ID** in any of those cases. A target can only be grounded through the observation.
  - So the rule and the cases were fine. A model failed by inventing an ID, using the wrong slot, or leaving out the observation's cite (`INFERRED`: T-9 kept no replies).
- **Decided: prompt version 2.** For a role with a targeted goal, `target.id` and `target.room` are pinned enums of the case's grounded world IDs, as goals, steps and cites already were. A slot with nothing to pin is left out. The system text says which slot each target kind fills, and that a target taken from `observation.ids` needs `observation.id` in cites. Roles without a targeted goal keep the free target object. Over every case, the pinned slots were never empty, and every observed value in them validated with the observation cited (1,294 of 1,294 archivist, 12,670 of 12,670 custodian).
- **Kept: the validator.** Requiring the observation's cite stays, and so do T-9's rates as the baseline. Relaxing it would have changed what T-9 measured.
- **Added: the cause of each target rejection,** counted in the goal replay (`target_detail`), with `prompt_version` in its report. The next replay says why, not only that.
- **Next, before flag 3:** a goal replay of prompt version 2 on a model, on a candidate slot, since the replay refuses the residents' server (R10). That needs a short window like T-9's, which stops the fleet. It waits until #337's native run has ended and its receipt is written. Flag 3 also needs a deploy that carries this change.
- **Not changed:** the validator still accepts any observed world ID for `REPAIR_INFRA`, players and contracts included. Pinning narrows nothing there; it is open before flag 3.

## D-176: The quartermaster's and surveyor's refusals are lost races on a stale observation; nothing changes now (2026-12-18)

- **Question.** Flag 1's T-6 replay found the world refusing the quartermaster 17.5% of the time and the surveyor 7.0%, against under 1% for the other roles, with the cause open.
- **Found** (`TELEMETRY` counts on the Orin, D-136's reading; [evidence](docs/evidence/REFUSALS-QM-SURVEYOR-2026-12-18.md)):
  - The quartermaster: 380 treasury HARVESTs refused "Not enough stock available." (57% of its harvests), and 376 SUPPLYs refused "They are not here to receive supplies.", all chosen by its planner.
  - The surveyor: 310 pack HARVESTs refused "Not enough stock available." (309 chosen by the model), and 54 REPAIRs refused "That is not repairable here.".
  - Every refused action was offered as available and matched its observation: the stock covered the amount, the entity was repairable, the recipient was an offered target.
  - The next observation showed the change in 636 of the 744 refused harvests and repairs: stock below the amount, or condition 100. A refusal takes nothing, so someone else acted between the observation and the action (`INFERRED`).
- **So** this is the mechanism the #355 soak recorded: a decision uses the previous command's observation, at least one cooldown old. These two roles act on the most contested things.
- **Decided: no change now.** A refusal costs one turn and no energy or stock, and both roles spend over half their turns on WAIT. The candidate fix stays as recorded: observe again before HARVEST, REPAIR and SUPPLY. It changes behaviour and load, and for the surveyor it would change what the model sees.

## D-177: An entity goal's observed target must be one its verbs are offered for (2026-12-18)

- **Question.** D-175 left the goal validator accepting any observed world ID as a `REPAIR_INFRA` target, players and contracts included, open before flag 3. A step completes only on an offered action with one of its goal's verbs and the step's target, so such a goal could never complete.
- **Found** (`TELEMETRY` counts over the custodian's 9,565 retained observations; [evidence](docs/evidence/REPAIR-GOAL-TARGETS-2026-12-18.md)): D-175's entity slot held 9 to 101 IDs (median 13). Only 0 to 2 (median 0) were offered REPAIR, RESTORE or REMEDIATE, in 27% of observations. The rest were players, orgs, offices, listings, contracts, unrepairable entities and IDs with no namespace.
- **Decided.**
  - An observed entity-goal target must be the target of an offered affordance with one of `TARGET_VERBS[goal]`, available or not. For `REPAIR_INFRA` that is REPAIR, RESTORE and REMEDIATE: the verbs `refresh()` and `propose_projects` bind it through. CONTRACT_FULFILL completes the goal too, but no binder targets a contract, so it is left out.
  - A target named only in a cited fact is unchanged; a fact cannot ground a target the observation shows without its verbs.
  - The entity slot holds only those targets, and an entity goal with none leaves the goal menu: prompt version 3. The system text is unchanged.
  - A boundary case records `goal_targets`. A case captured before this has none, keeps the old rule and gets version 2's request, so D-175's re-measure on the cases captured so far is unchanged.
- **Not measured.** Validity with the narrower slot: it needs cases captured after a deploy that carries this, then a goal replay. Flag 3 needs that deploy.

## D-178: From #337's native run to the bundle, each step runs on one approval, and each window minds itself (2026-12-18)

- **Question.** After #337's native run, the remaining live steps are:
  - the deploy of D-175 and D-177;
  - flags 2 to 4;
  - the goal re-measure;
  - the finalist's goal check and swap;
  - closing the phase.

  Each step was approved (D-140, D-153), but not what runs without asking, what bar flag 3 needs, or what stops the chain. The owner checks in rarely, and the swap had no written procedure.
- **Decided** in a grilling with the owner, in four rounds and a confirmation ("Yes, all five", "Yes, all four", "Yes, all three", "Yes, all four", "Yes, record it"):
  - **Order.** The native run's receipt; the deploy, so goal boundary cases record `goal_targets` from flag 2 on; flag 2; the re-measure, `base-fa-on` alone; flag 3; flag 4; the finalist's goal check (`qwen3-1.7b` alone); the swap; the bundle.
  - **Without asking at each check-in:**
    - merging a receipt PR once every check passes;
    - the deploy, with its 30-minute watch;
    - starting the next window when the one before stayed on;
    - the re-measure, whether or not flag 2 stayed on;
    - the finalist's check;
    - the swap, if the finalist clears the bar.
  - **The bar for flag 3 and for the swap.** The archivist and the custodian each have 8 or more of their 15 held-out goal cases valid, with no target rejected as `id_not_offered` or `id_not_a_world_id`. Below it, fix the cause in source and ask again. A finalist below it means no swap, and `memory-power-budget` closes on flag 4's window, the resident model with all four flags on.
  - **Stops.**
    - Any rollback sends the next live step back to the owner with its cause.
    - A receipt titled "ACTION NEEDED", or a deploy watch that is not clean, stops the chain.
    - #337 closes only on the owner's yes, after an ADVERSARY pass (D-124).
  - **Each window minds itself** through `scripts/v1_window.py` on the Orin. It runs an hourly reader of aggregates and an unattended rollback, and ends at +24 h with the change kept on when clean. A Mac task at +24.5 h opens the receipt PR without merging it.
    - Stop rules for all four windows: the `turn` class has 20 or more finished calls since the change with more than 10 % `DEADLINE_MISSED` (flag 2's rule); or a resident's `NRestarts` reaches 2.
    - A flag's roll that never reached `done` is also a stop.
    - The swap also stops if the llama-server restarts, or MemAvailable is under 1,536 MiB at a reading.
  - **The swap** writes `llama-server.env`, whose settings override the unit's own: the finalist, reasoning off and flash attention on, as T-9 measured it. Then it restarts the server alone. Rollback moves the file aside and restarts the server on Qwen2.5-3B.
  - **Parked until the last window's receipt:**
    - the quartermaster's credit options;
    - re-observing before contested verbs (D-176);
    - the archivist's re-inspect rule.

    Then one page compares them, and the owner picks, together with closing #393, #402 and #405.
- **Tested.** 43 tests. They include three fixes from #621's automated review:
  - The watchers are made before any change, and a failure changes nothing.
  - A rollback judges by the running processes as well as the file, so a roll that stopped partway is resumed, up to 3 attempts in all.
  - Log counts follow rotations through a cursor.

  A read-only run on the Orin: both pre-checks refused while #337's reader runs, and a dry reading took the served model from the server's command line.
- **Where.** NEXT.md, "The chain from here"; V1-FLAG-WINDOWS.md, "Windows that mind themselves" and "The finalist swap".
- **Amendment: check-in A's live steps confirmed (owner, 2026-12-18 21:35Z).** "Yes, at check-in A", answering "At check-in A, may I deploy main, start flag 2 and schedule its close task?". It covers, at check-in A only:
  - installing `main` and the one rolling restart;
  - starting flag 2, only after a clean 30-minute watch;
  - creating flag 2's one-time Mac close task at +24.5 h.

  Auto mode blocks the restart and new scheduled tasks unless the owner approves them directly, so this was asked ahead of time. A dirty watch, an "ACTION NEEDED" receipt or any rollback still stops the chain. Check-ins B to D keep D-178's terms.

## D-179: Trade credit goes only to a trade the Player is a party to, and lots are read as the engine sends them (owner, 2026-12-18)

- **The owner's words.** "Fix both now", answering "Fix both counting gaps in source now?".
- **Why it needed the owner.** It changes how `useful_outcomes` counts the `trade_completed` and `item_crafted` kinds, the rule behind D-167's baseline.
- **The gaps** ([QUARTERMASTER-ISOLATION-355-2026-12-18.md](docs/evidence/QUARTERMASTER-ISOLATION-355-2026-12-18.md)).
  1. A settled TRADE earned `trade_completed` when any listing in the room lost a fill, or any item or lot arrived, whoever traded.
  2. The journal read lots by `lot_id` and `quantity`, which the engine never sends, so a trade or craft paid out in lots never counted.
- **Decided.** `trade_completed` counts only one of these, seen between the turn's two observations:
  - **A purchase.** The listing the proposal named, by its `listing_id`, lost a fill or sold out, and another Player owns it.
  - **A sale.** A listing the Player owns lost a fill. One of its own that leaves is not counted, since it may have been unlisted.
  - **An accepted trade.** The trade the Player accepted, by its `trade_id`, settled and left. Before, the Player was its counterparty and it was not yet settled.
  - **A settled trade row.** A trade row with the Player as proposer or counterparty newly shows a settled status. A row already settled that moves to another settled status (`ACCEPTED`, `SETTLED`, `COMPLETED`) is not counted again.
  - **A posting.** A new listing the Player owns, with fills left.

  A proposal alone, a rejection or cancellation, and goods arriving with no bound trade count nothing.
  The parties come from the observation, never from the proposal: a purchase needs the listing's `owner_id`, and naming a trade does not make the Player a party to it. Only rows noted before this change bind by target.
- **How.**
  - The journal now keeps a TRADE-family proposal's `phase`, `listing_id` and `trade_id`, identifiers only.
  - Its snapshot keeps a listing's `owner_id`, a trade's `proposer_id` and `counterparty_id`, and a lot's `amount` and `grade`.
  - Lots are keyed by material and grade, as the engine merges them (Noema `239b5bd6`, `lots.ts`). Older rows with a `lot_id` and `quantity` still count.
  - Rows noted before this change, which have no phase, bind to their target alone.
  - Each listing, trade, lot or item comparison runs only when the snapshot kept that list on both sides. A list dropped past 24 rows, or at the size cap, would otherwise read as every listing sold out or every lot newly crafted. The craft rule's item comparison had the same flaw before; it is guarded too.
- **Effect on counts so far.** `OBSERVED` 2026-12-18 10:01Z: no Player's retained receipts (the last 256 each) hold a `trade_completed` or `item_crafted`. The useful kinds held are `contract_posted` (m01, m05) and `infra_repaired` (m03, m04, m06). So D-167's baseline and the soak's per-role results stand as counted.
- **When it goes live.** With check-in A's deploy of `main` (D-178), as part of that one change. No window's bar or stop rule reads these two kinds.
- **Unchanged.** The quartermaster's credit options stay parked until step 5 (D-178), where they can now be compared fairly. The definitions in Noema-Specs#492 are unchanged; this only tightens which Player a trade is credited to.
- **Tested.** `tests/test_trade_credit_355.py` covers each case. The two tests in `tests/test_quartermaster_isolation_355.py` that pinned the gaps now check the fix, and they fail on the old source.

## D-180: #310's canary is `OWNER_GATED` in the v1 bundle (owner, 2026-12-18)

- **The owner's words.** "Mark it OWNER_GATED", answering "Should #310's canary row become OWNER_GATED, or should I start the offline work toward it?".
- **Why it needed the owner.** The work order (§8, item 3) keeps the canary an owner gate, and D-140 lists it under "Not covered". The bundle and NEXT.md had said "Authorized (D-140)"; #625 corrected that.
- **Decided.** The bundle's `310-canary` row is `OWNER_GATED`. Its gate is the owner's approval of the single-resident canary itself. Before that can be asked:
  - an independent re-run of #339 and #340's lab results (none exists);
  - the cancellation-contract review (no document exists yet);
  - an inactive canary manifest, pinned to the client actually installed (m03's inactive install holds 0.3.0, D-123; D-140 approved 0.3.7);
  - the real preflight on the Orin ([DELIVERY.md](docs/agency/rollout/DELIVERY.md), step 3; the approval is its step 4).
- **Effect.** The T-12 bundle can become `COMPLETE` once its three `PENDING` rows close in D-178's chain. It qualifies v1's hardware without a live canary and does not claim one.
- **Unchanged.**
  - #310 stays open.
  - The live command still refuses with exit 4.
  - No offline work toward the canary starts now. Pursuing it later is a new owner ask.

## D-181: #337's native run: ENDED CLEAN (2026-12-19)

- **What ran.** Receipts on (`NOEMA_SCHED_RECEIPTS=1`, limit 100,000) in both override files from 2026-12-18 06:20:36Z, after `7665f66`'s deploy (D-142, D-174). The end timer started the end on schedule at 2026-12-19 06:05:38Z: receipts set to `0` in both files, one rolling restart (exit 0 at 06:13:03Z, 7 `took a turn`), store kept. 23 h 45 min in all.
- **Counts** (`TELEMETRY`, [receipt](docs/evidence/V1-337-NATIVE-RUN-2026-12-19.md)). 324 receipts: 316 `COMPLETED`, 8 `FAILED`, 0 `NEVER_STARTED`, 0 `CANCELLED_EXECUTION_ENDED`, none held, `used_pct` 0.324. The final reading and `receipts-summary` at 07:00Z agree. 2 of the 8 `FAILED` match a `survival` deadline miss (`INFERRED`); 6 are not attributed.
- **No stop rule fired.** `used_pct` stayed under 1, `held` was 0 at all 25 hourly readings, and every unit's `NRestarts` stayed 0, with 0 Tracebacks since the marks.
- **After the end** (`OBSERVED`, 07:00Z). All 7 units active on new PIDs, `NRestarts` 0, each environment with 0 `NOEMA_SCHED_RECEIPTS=1` lines and 1 `=0` line. Both override files hold `NOEMA_SCHED_RECEIPTS=0` and no `=1`. No `noema-337-*` timer is left.
- **"No `COMPLETED` without a commit" is `NOT_COMPUTABLE`** from aggregates. In source, `COMPLETED` is committed before a result is returned (D-124, D-141), but no aggregate-only command matches delivered results to receipts. It is left to the ADVERSARY pass.
- **Next.** One ADVERSARY pass, then Danny's explicit yes to close #337 (D-124). #337 stays open until then. The bundle's `337-receipts` row stays `PENDING`. Then D-178's check-in A: the deploy and flag 2, live steps for an attended session.

## D-182: Check-in A: #337's ADVERSARY pass meets D-124 with caveats; `main` deployed; flag 2 started (2026-12-19)

- **The check-in.** The owner's "continue" at 08:53Z, the first message after #337's receipt PR opened (D-178). It ran on D-178's approval and its amendment, "Yes, at check-in A" (owner, 2026-12-18 21:35Z). The session's permission mode blocked none of its steps.
- **The receipt PR, #630,** merged at 08:57:40Z as `9495326`, once every check passed. One job first failed on a timing flake: `test_real_stop_event_interrupts_wait_without_network` took 0.344 s against a 0.3 s bound, and its re-run passed. #631 gave that bound and two like it room for loaded runners (merged as `348c57a`, test-only).
- **The ADVERSARY pass** ([page](docs/evidence/V1-337-ADVERSARY-2026-12-19.md)), by a fresh-context subagent working from repo files only: **MEETS D-124 WITH CAVEATS.**
  - It holds that the store is the #333 fixture, that `COMPLETED` is committed before any result is returned (from source and 37 tests), and that the receipt's numbers match its 25 readings.
  - Its caveats: the run was on the GPU llama-server, not a native CPU build. D-140 reframed the closure as "T-13's native run", but D-124's bullet was never amended. The 8 `FAILED` have no known cause. D-124's "Crash after receipt" says a same-key retry returns the stored result; the store keeps no answer text, so it returns the receipt.
  - #337 stays open: it closes only on Danny's explicit yes (D-124), which is asked with these caveats.
- **The deploy** ([receipt](docs/evidence/DEPLOY-9495326-2026-12-19.md)). `main` at `9495326` (package `cb82f0ec…`, from the wheel staged on 2026-12-18), so D-175, D-177 and D-179 are live. One rolling restart reached `done` at 09:05:59Z with 7 `took a turn`. The 30-minute watch at 09:36:11Z was clean: the same PIDs, `NRestarts` 0, 0 Tracebacks, 33 to 77 turns a unit.
  - **`MemAvailable` was 1.98 GB at the pre-check,** against 3.1 GB at the 12-18 deploy. `noema-llama-server`'s cgroup held 2.87 GB and 903 MiB of swap was in use. No rule of the deploy or flag 2 reads it; flag 2's readings record it each hour.
- **Step 5's mark.** `soak_outcomes mark` wrote `~/backups/step5-marks/mark-0.json` at 09:36:27Z, every resident `OK`, with `log-marks` beside it. Step 5 counts each role's useful outcomes under D-179 from it.
- **Flag 2 (local reflection, `NOEMA_REFLECT_LOCAL_FALLBACK=1`) started at 09:36:39Z** by `$W start flag2 --apply`, after its pre-check passed. Its roll reached `done` at 09:44:06Z with 7 `took a turn`.
  - **Reading 0 (09:44:25Z).** All 6 residents carry the line (maint never does), `NRestarts` 0, no Traceback, the llama-server on its same PID serving Qwen2.5-3B, `MemAvailable` 2,240 MiB, no stop.
  - It ends itself at 2026-12-20 09:36:39Z. The one-time Mac task `v1-flag2-close` reads it at 2026-12-20 10:07Z and opens the receipt PR without merging. Its stop rules and unattended rollback are V1-FLAG-WINDOWS.md's.
- **Next.** Danny's yes or no on #337. Check-in B after flag 2's receipt PR (D-178): merge it, then the goal re-measure.

## D-183: #337 is closed on Danny's yes (2026-12-19)

- **The yes.** "Yes, close #337" (owner, 2026-12-19), answering "Close #337 on this evidence, accepting the ADVERSARY pass's caveats?" It is the last of D-124's three closure conditions, after the native run (D-181) and the ADVERSARY pass (D-182). #337 was closed at 21:05:55Z as completed, with a comment that links both and lists the caveats.
- **What the owner accepted with it.**
  - The run was on the residents' GPU llama-server, not a native CPU build. The yes accepts it as D-124's native run, under D-140's framing. D-124's text is pinned by `tests/test_decisions_d124_authority.py` and is unchanged; this entry is where the yes is cited.
  - The 8 `FAILED` receipts have no known cause: 2 match a `survival` deadline miss (`INFERRED`), 6 are not attributed.
  - D-124's "Crash after receipt" bullet says a same-key retry returns the stored result. The store keeps no answer text, so the code returns the stored receipt. The bullet is unchanged, and it is not built as written.
- **What does not change.** Receipts stay off: `NOEMA_SCHED_RECEIPTS=0` in both override files and all 7 processes (D-181). A standing `NOEMA_SCHED_RECEIPTS=1` still needs its own yes. D-125's pause on #194 Stage 2 is unchanged.
- **Records.** The bundle's `337-receipts` row is `OBSERVED`, leaving two `PENDING`: `336-substitute-admission` (flag 2) and `memory-power-budget` (the finalist swap). On the board, #337 is Done with Blocker Class None.
- **Next.** Check-in B after flag 2's receipt PR (D-178).

## D-184: Qualify reuse of unchanged private fact embeddings offline (2026-12-20 UTC)

- **Operator request.** Measure repeated embedding work separately from generation, reuse unchanged vectors within the same private scope, and move inference out of SQLite write transactions. Keep stale facts out of recall and compare bounded retrieval with the exact ranking.
- **Scope.** Use synthetic facts and disposable databases. Preserve the existing scheduler and exact ranking by default. Enable reuse only with an explicit immutable model revision, dimension and preprocessing identity. No shared cache, data export, live experiment, deployment, change to the D-178 sequence or training authorization follows.
- **Evidence boundary.** The flag 1 receipt counts calls, without unique inputs. A synthetic replay can quantify repeated work in the fixture only. It cannot establish fleet savings or a change in useful outcomes.

## D-185: Flag 2 stayed on after the local reflection window (2026-12-20)

- **Basis.** D-140 approved the window, D-178 set the stop rules and D-182 recorded its start. The Orin end record at 09:36:48 UTC kept the change on. There was no stop or rollback across 25 readings.
- **Evidence.** The [receipt](docs/evidence/V1-FLAG-2-2026-12-20.md) records 19 completed reflections, no admission holds and five turn deadline misses out of 220. This supplies the #336 count under D-169. It leaves admission behavior under pressure unmeasured. The delayed T-6 replay used retained history under the D-173 cap.
- **Next.** Check-in B follows the receipt PR under D-178. The incumbent goal re-measure still precedes flag 3. No additional live change is authorized by this record.

## D-186: Check-in B holds flag 3 for missing observation citations (2026-12-21)

- **Basis.** D-178 required the incumbent replay after #642 and a source repair if the bar failed. The [receipt](docs/evidence/T9-BAKEOFF-2026-12-21.md) records Archivist 2/15, Custodian 11/15 and 17 missing observation citations. Recovery verified all six residents and dynamic clocks.
- **Repair.** Prompt version 4 gives the exact observation citation for targeted goals and restricts a room-only menu to that source when no fact grounds a candidate room. The validator is unchanged. Mixed menus keep fact citations.
- **Boundary.** Version 3 was measured. Version 4 is source only. The window authorization is spent. Ask before another fleet pause and before flag 3. Flags 1 and 2 stay on. No swap, deployment or new window follows from this entry.

## D-187: One guarded incumbent replay of prompt version 4 (2026-12-21)

- **Owner scope.** “Approve one guarded version 4 Orin replay. Continue the mission autonomously through the remaining approved gates.” This covers the repeat requested after D-186. D-178 still requires a separate decision before flag 3.
- **Window.** The isolated harness from #643 ran only `base-fa-on` with the 2,380-second limit and automatic recovery. The installed planner and runtime flags were outside the change. See the [aggregate receipt](docs/evidence/T9-GOAL-V4-2026-12-21.md).
- **Outcome.** The incumbent cleared the D-178 threshold. The Archivist scored 15/15 and the Custodian 13/15, with 0 disallowed ID rejections. All six residents resumed. The replay authorization is spent. Flag 3 stayed off pending D-188.

## D-188: Guarded deployment of version 4 and conditional Flag 3 (2026-12-21)

- **Owner scope.** After D-187 the owner selected “Approve the guarded deployment and conditional Flag 3 window”. The approval includes the journal, memory and dashboard updates. Back up first, reinstall the previous package on deployment failure and keep Flag 3 off through a clean 30-minute watch after the rolling restart.
- **Condition.** Only after the clean watch, start one 24-hour goal-planner window with the D-178 stop rules. A failed roll, two restarts in any resident, or a turn miss rate over 10% after at least 20 finished calls invokes the flag rollback. Flag rollback sets the override to zero and rolls the Controllers. The previous flags remain in place.
- **Limits.** No swap, further replay, training or canary follows from this authorization. Check-in C remains conditional on the closing receipt and the owner’s next message.
- **Opening evidence.** The [deployment receipt](docs/evidence/DEPLOY-794bf4f-2026-12-21.md) records 31 clean observations, two completed rolls and Flag 3 active on six residents. The end decision and closing receipt are pending.

## D-189: Controller tokens expired; the re-mint keeps the Orin's own env lines (2026-12-24)

- **What happened (OBSERVED).** All eight Controller tokens were minted 30 days long on 2026-11-23 (D-021). They expired on 2026-12-24 from about 02:10 UTC, and the first failed starts came between 02:33 and 03:21 UTC. From then on, every resident and `noema-maint-patrol` exited at start with `NoemaAuthError: NOT_AUTHORIZED: stored credential is expired`. systemd restarted each one every 30 s (`maint` every 60 s). At 04:26 UTC, `NRestarts` read 53 to 137. The llama-server, embedder and dashboard stayed up. The Flag 3 window had already ended clean on 2026-12-22 (its receipt is a separate PR), so no window was running.
- **Why nobody re-minted.** `noema-token-watch.timer` logged `WARN` daily from 2026-12-17 into `logs/token-watch.log`, which nothing reads. The reminder to renew around 12-17 was in the 12-05 hand-off, which moved to RECOVERY-HISTORY. Open decision O4, automating the re-mint, was never decided.
- **A second fault, found before any re-mint (OBSERVED).** `deploy/remint-tokens.py --apply` copied the Mac's `mXX.env` over the Orin's with `scp`. The Mac's copies hold only `NOEMA_SERVER` and `NOEMA_TOKEN`. The Orin's `m01` to `m06` also hold `NOEMA_INFERENCE_MODE`, `NOEMA_LOCAL_LLM_BASE`, `NOEMA_LOCAL_LLM_MODEL` and `NOEMA_TRT_EMBED_URL`, and m06 also has `NOEMA_CONSEQUENCE_SHADOW` and `NOEMA_TRANSITION_LOG`. Re-minting as written would have dropped them without notice, moving the residents off local inference and the embedder.
- **The fix (source, this PR).** The script now replaces only the `NOEMA_TOKEN=` line on each copy. It patches the Orin first, in place over ssh, with the token on stdin and never in argv, after a 0600 backup to `~/backups/<file>.<UTC>.pre-remint`. It refuses a file with no token line or more than one. Only after the Orin patch succeeds does it write the Mac copy. `tests/test_remint_tokens.py` runs the remote patch against a scratch HOME. It also ran once over ssh on a scratch folder on the Orin (Python 3.12.3).
- **Still needs the owner.** The re-mint itself (`admin_login.py`, then `remint-tokens.py --apply`) needs the Admin path and mints new tokens, so the standing grant leaves it to the owner, once. The looping units re-read their env file at each automatic restart, so they should resume without a rolling restart. The next expiry is 30 days after the re-mint. O4 stays open.

## D-190: flag3: stays on, with 85% of goal calls late (2026-12-22)

- **Verdict (OBSERVED).** The goal-planner window ran from 2026-12-21 01:37:39 UTC to its end at 2026-12-22 01:37:49 UTC. No stop rule fired, and `end.json` kept `NOEMA_GOAL_PLANNER=1` on all six residents. No rollback ran. `turn` missed 3 of 239 finished calls (1.26%), against D-178's 10% threshold. There were no restarts and no Tracebacks. [Receipt](docs/evidence/V1-FLAG-3-2026-12-22.md).
- **The caveat (TELEMETRY).** The `goal` class missed its deadline on 716 of 841 finished calls (85.1%), every one `late`. It ran on the defaults, a 6.0 s deadline and a 400-token cap. V1-FLAG-WINDOWS.md says to raise `NOEMA_SCHED_GOAL_DEADLINE_S` or lower the cap rather than guess. Either is a runtime override and needs the owner.
- **The measure.** In the capped T-6 replay, GoalProposal validity is 483 of 522 model answers (92.53%). 39 were rejected as `duplicate_pending`, and 2,554 attempts had no answer. It reads the retained bounded logs, not the window alone. Step 4's "done when" holds for this flag: its rate is no longer `NOT_COMPUTABLE`.
- **The receipt was late.** The scheduled Mac close task was not on this Mac, and no closing PR existed on 2026-12-24 at 04:26 UTC. This session wrote the receipt from the official `summary flag3` and ran the single capped replay. Nothing else changed on the Orin.
- **Next (D-178).** Check-in C is the owner's next message after this PR opens. Flag 4 may follow, but its pre-check refuses until the residents run again after the re-mint (D-189). The goal deadline question comes first.

## D-191: Tokens re-minted; the mint sends its own User-Agent (2026-12-24)

- **Approval.** The owner answered "Yes, re-mint now" on 2026-12-24. Under D-178 that message is also check-in C for Flag 3. The window's `end.json` reads `stays_on` at 01:37:49 UTC on December 22, with no `rollback.json`, no `start-failed.json` and no ACTION NEEDED, so the receipt (#647, D-190) merged as `efd40d2`.
- **The first try stopped safely (OBSERVED).** `admin_login.py` stored a one-hour Admin session (role `ADMIN`). `remint-tokens.py --apply` then got HTTP 403 on its first mint (m01), before any file was patched. Requests without a bearer showed the cause. Cloudflare in front of noema.guru answers Python's default `Python-urllib` User-Agent with 403, `error code: 1010`. It lets `noema-orin-ops/1` through to the app, which answers 401 without a bearer. `admin_login.py` already sent that User-Agent, but `mint()` did not. Why the 2026-11-23 mint got through is not known.
- **The fix (source, this PR).** `mint()` sends `User-Agent: noema-orin-ops/1`, and a test checks it. Because the fleet was down, the re-mint ran at once from this branch's first commit (`2541e44`, on `main` at `56cd3b2`). That commit carries the same one-header change as this PR, which had not yet run CI.
- **The re-mint (OBSERVED).** All eight tokens were minted from 09:49:46 to 09:49:50 UTC, 30 days each. They expire on 2027-01-23 between 09:49:46 and 09:49:50 UTC (read from each token's `exp`, value not printed). Each Orin file kept its own lines: 5 for m01 to m05, 7 for m06, and 1 for `maint` and `tester`. Each has a 0600 backup in `~/backups/`. No token appeared in any output or log.
- **Recovery (OBSERVED).** Each resident's next automatic restart came between 09:49:55 and 09:50:24 UTC, after its own file was patched. `noema-maint-patrol` restarted once more and was running by 09:51. From 09:50:30 there were 0 `NOT_AUTHORIZED` lines and 0 Tracebacks. After a log mark at 09:52:58, all six residents wrote a turn by 09:53:48 on the same PIDs, and `NRestarts` stopped climbing. No rolling restart was needed. `NOEMA_GOAL_PLANNER=1` is still set.
- **Next.** The next expiry is 2027-01-23 09:49 UTC, and token-watch starts warning about a week before. O4, automating the re-mint, stays open. Flag 4 waits for the owner's call on the goal deadline.

## D-192: The goal deadline goes to 10 s before Flag 4 (2026-12-24)

- **Approval.** On 2026-12-24 the owner answered "Raise to 10 s first" to the question "Before Flag 4, should the goal deadline go from 6 s to 10 s?". That yes covers this one runtime override (D-135).
- **Why.** In Flag 3's window, `goal` missed its deadline on 716 of 841 calls (D-190). A late call is cut off at the 6.0 s deadline. At the measured 20.6 tok/s, 6 s holds about 100 generated tokens, so most proposals never finished. 10 s holds about 190.
- **The change (OBSERVED).**
  - `NOEMA_SCHED_GOAL_DEADLINE_S=10` was appended to `runtime-overrides.env` at 11:33:22 UTC. The file before the change is backed up at `~/backups/runtime-overrides.20261224T113322Z.pre-goal-deadline.env`.
  - One rolling restart ran as the unit `noema-goal-deadline-roll`. Every unit took a turn, and the log shows `[rolling-restart] done` at 11:40:02 UTC.
  - All six residents' processes carry the line. `noema-maint-patrol` does not, because it reads `maint-overrides.env` and makes no goal calls.
  - Every unit's `NRestarts` went from the outage's 237 to 675 back to 0. The windows' restart rule reads the absolute count, so Flag 4 starts clean.
  - The first goal call after the change had a 10.0 s budget and finished in 6.86 s.
- **The watch.** It runs for two hours from 11:40:02 UTC, with a reading of aggregates every 15 minutes. It uses D-178's stop rules. Any one of these rolls the override back:
  - 20 or more finished `turn` calls, with more than 10 % `DEADLINE_MISSED`;
  - a restart count of 2;
  - an inactive unit.
- **Rollback.** Delete the line from `runtime-overrides.env`, or restore the backup. Then run one rolling restart.
- **Next.** After a clean watch, Flag 4 starts under D-140 and D-178, with its Mac close task at +24.5 h. Its pre-check passed as a dry run during the watch, and the Orin's `v1_window.py` matches `main`. During Flag 4's window, its own stop rules cover both changes together.

## D-193: O4: a read-only expiry check and a reminder issue; each re-mint still needs the owner's yes (2026-12-24)

- **What O4 is.** O4 asks how the 30-day Controller tokens (D-021) get re-minted in time. It had been open since 2026-11-24. The 2026-12-24 outage (D-189) happened because the only warning went to a log that nobody read. [The brief](docs/handoff/O4-TOKEN-REMINT-BRIEF.md) weighs three options:
  - (a) a read-only check and a notice;
  - (b) an unattended re-mint on the Mac;
  - (c) a longer token lifetime.
- **Built (source, this PR).** None of this logs in, mints or adds a credential path, so D-135 covers it.
  - `scripts/token_expiry.py` prints days left per env file and never a token. It reads three sources: the Mac copies, the Orin's installed watchdog over `ssh -4 -o BatchMode=yes orin`, and `deploy/token-expiry.json`. It exits 1 from 7 days out and prints the re-mint steps. It prints DRIFT when the sources disagree. It is now step 1 at every session start in NEXT.md.
  - `.github/workflows/token-expiry.yml` runs daily and reads only the committed record. From T-7 it opens one issue assigned to the owner. From T-3 it comments daily. It closes the issue once the record shows a later expiry. Pull requests run it dry, with a 40-day window.
  - `deploy/token-expiry.json` holds the earliest `exp`, `2027-01-23T09:49:46Z`, written from the Mac copies. It holds no token. Refresh it with `--write-record` after each re-mint.
  - `token_watch` lines now carry `checked_utc`, and each row carries `expires_utc`. Before this, a line had no time: the line written at 08:00 UTC on 2026-12-24 read `EXPIRED`, though the re-mint came at 09:49. The Orin picks up the change at its next deploy.
- **First run (OBSERVED, 2026-12-24 at about 11:40 UTC).** All three sources agree: 29.9 days left, earliest expiry 2027-01-23 09:49 UTC. The reminder window opens 2027-01-16 09:49 UTC. No drift, and no token in any output.
- **Not taken now.**
  - (b) would put an Admin login on a timer with nobody watching. It needs a Keychain ACL change, and it saves the owner one yes a month.
  - (c) is blocked. The engine caps Admin-issued Controller tokens at 30 days (`workers/noema/src/auth.ts:319-320` at Noema `e1fa9b26`), so `remint-tokens.py --days 90` still gets 30 days, and no error says so.
- **Asked of the owner, once.** Keep approving each re-mint (recommended), or approve (b). Until the owner answers, the re-mint stays theirs under D-135.

## D-194: flag4: the window opens after a clean watch on the 10 s goal deadline (2026-12-24)

- **The watch (TELEMETRY, `sched_v1` aggregates, 11:40:02 to 13:41 UTC).**

  | Class | State | Calls | Total p50 / p90 | Queue wait p50 / p90 |
  |---|---|---:|---|---|
  | goal | DONE | 97 | 7.86 / 9.27 s | 0.21 / 0.53 s |
  | goal | DEADLINE_MISSED | 11 | 10.01 / 10.01 s | 4.72 / 7.11 s |
  | turn | DONE | 5 | 1.18 / 4.78 s | 0.25 / 0.57 s |
  | turn | DEADLINE_MISSED | 1 | 5.00 s | 0.18 s |

  - `goal` missed 10.2 % of its calls (11 of 108), against 85.1 % in Flag 3's window (716 of 841, D-190). Finished proposals took 7.9 s at the median, more than the old 6 s allowed. Most late calls queued behind another goal call before they ran.
  - `turn` finished only 6 calls, under the rule's minimum of 20, so the turn rule never applied. The one miss queued for 0.18 s, and its own run took 4.83 s.
  - No unit restarted or went inactive.
- **Why `turn` is quiet (OBSERVED, label counts only).** Only `local_first` calls pass through the scheduler. The six residents are `local_first`, and `noema-maint-patrol` is `cloud_first`. From 11:58 to 12:13 UTC, the residents decided 73 turns by the planner and none by the model. All 7 model-decided turns were maint's, and they went to Workers AI. So the `turn` class has few calls, not hidden ones.
- **Flag 4 opened (OBSERVED).**
  - `v1_window.py start flag4 --apply` started the window at 13:41:27 UTC, after its pre-check passed. Its roll logged `done` at 13:48:59 UTC, and all seven units took a turn.
  - Reading 0: the six residents' processes carry `NOEMA_GROUNDED_SPEECH=1` and the 10 s goal line, and maint carries neither. Restart counts are 0. The server is the same Qwen2.5-3B process. MemAvailable is 2,101 MiB. There is no stop and no rollback.
  - The end is due at 2026-12-25 13:41:27 UTC. The Mac task `v1-flag4-close` runs at 14:12 UTC that day: the summary, the capped T-6 replay and the receipt PR, which it does not merge.
- **During the window** nothing else changes on the Orin. That includes the deploy that would install #650's `token_watch` change, which waits until after the window ends. The window's stop rules now cover the goal deadline and grounded speech together.
- **Next.** Check-in D (D-178) follows the receipt.

## D-195: flag4: the first run rolled back on turn misses caused by the 10 s goal calls, not by speech (2026-12-25)

- **The rollback (OBSERVED).** At the reading at 02:42:18 UTC, 3 of 20 finished `turn` calls had missed (15%), over the 10% stop line. The unattended rollback set `NOEMA_GROUNDED_SPEECH=0`, rolled once (exit 0, all 7 units took a turn) and ended with `flag_off` at 02:52:40 UTC. The 14 readings showed no restart, no Traceback and the same server process. [Receipt](docs/evidence/V1-FLAG-4-2026-12-25.md).
- **The cause (TELEMETRY and INFERRED).** None of the 17 `turn` calls that finished on time waited behind another call. Two of the 3 misses waited behind a `goal` call. The scheduler runs one call at a time without preemption, so a `turn` call with 5 s (D-167) cannot always outwait a `goal` call with 10 s (D-192). All 13 `speech` calls finished, and no `turn` call waited behind one. `goal` missed 31 of 528 (5.9%), against 85.1% at 6 s, so D-192 did what it was for.
- **Also seen.** `survival` (2 s) missed 8 of 28, against 9 of 100 in Flag 3's window. That is the same queueing. No stop rule reads it.
- **A power cut after the rollback** (about 03:17 UTC, boot 03:25:34 UTC) needed no action. Every unit, server and timer came back by itself.
- **The owner's choice** ("Turn to 12 s, re-run"): raise the turn deadline from 5 to 12 s and run Flag 4's window again (D-196). Speech citation survival stays `NOT_COMPUTABLE` until that run's T-6 replay.

## D-196: The turn deadline goes to 12 s, and Flag 4 runs again (2026-12-25)

- **Approved** by the owner after D-195: "Turn to 12 s, re-run."
- **The change (OBSERVED).** At 03:38:48 UTC, `NOEMA_SCHED_TURN_DEADLINE_S=5` became `=12` in both `runtime-overrides.env` and `maint-overrides.env` (one line each, counted only). Backups: `~/backups/runtime-overrides.20261225T033848Z.pre-turn-deadline.env` and `~/backups/maint-overrides.20261225T033848Z.pre-turn-deadline.env`. The roll (`noema-turn-deadline-roll`) logged `done` at 03:50:07 UTC. All seven processes carry the 12 s line, and the six residents keep the 10 s goal line. Restart counts are 0.
- **The watch (TELEMETRY, 03:50 to 04:20 UTC).** `goal` 17 DONE and 1 missed, `turn` 1 DONE, `survival` 6 DONE. No unit restarted or went inactive. MemAvailable stayed at 1,824 MiB or more.
- **Flag 4's second run (OBSERVED).** Run 1's folder moved aside to `~/noema-window-flag4.run1/`. The pre-check passed, and `v1_window.py start flag4 --apply` started the window at 04:20:45 UTC. Its roll logged `done` at 04:32:15 UTC, and all seven units took a turn. Reading 0 at 04:34:11 UTC: six residents carry the flag, maint does not, restart counts 0, no Traceback, the same server process, MemAvailable 2,014 MiB, no stop. The end is due at 2026-12-26 04:20:45 UTC.
- **Rollback.** For Flag 4, the window's own rule. For the turn deadline, put the line back to `=5` in both files and roll, after Flag 4's window has ended or rolled back.
- **Next.** The receipt for this run, then check-in D (D-178).

## D-197: flag4: the second run was clean, and grounded speech stays on (2026-12-26)

- **The result (OBSERVED).** The window ran from 04:20:45 UTC on December 25 to its end record at 04:20:51 UTC on December 26, which says `stays_on`. The 25 readings showed no stop, no rollback, no restart, no Traceback and the same server process. [Receipt](docs/evidence/V1-FLAG-4-2026-12-26.md).
- **D-196's test passed (TELEMETRY).** `turn` missed 0 of 48 calls at 12 s, against 3 of 20 at 5 s in the first run (D-195).
- **The other classes (TELEMETRY).** `goal` missed 59 of 870 (6.8%), against 31 of 528 (5.9%) in the first run and 716 of 841 (85.1%) in Flag 3's window. `survival` missed 24 of 166 (14.5%), against 8 of 28. `speech` missed 3 of 27 (11.1%), against 0 of 13.
- **Citation survival (TELEMETRY).** The capped T-6 replay reads 38 of 38 drafted sentences kept, from one member's log across both runs. Only 5 of 41 drafts changed the text. Most of the rest repeated the template (INFERRED).
- **For the owner.** `speech` misses are few but over 10%. Raising `NOEMA_SCHED_SPEECH_DEADLINE_S` from its 6 s default needs a yes. Nothing was changed.
- **Rollback.** `v1_window.py rollback flag4 --reason <why>`: the flag to `0`, then one rolling restart.
- **Next.** Check-in D (D-178): merge the receipt, run the finalist's goal check, and swap only if it clears the bar.
