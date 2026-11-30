# Persistent agency foundation

Status: SPEC. Intent D-117. Baseline `5c769c98317a807d22564b9a035b8db386734b2a`, inspected November 30, 2026. This is Controller-local work, not a world protocol extension.

## Problem and scope

OBSERVED: AgendaManager.mark_progress marks goals before the proposal is submitted, permits missing targets for target-specific goals, and treats some activity verbs as completion. Founder helpers and reconstruction paths write completion memories before settlement. Existing identities, bounded persona reflection, advertised affordances and the official client remain authoritative boundaries.

Build on agenda.json, private Memory and shared WorldMap. No new model process or world authority is introduced. Source implementation is authorized by the operator's November 30 program. Live package installation, service restarts, charter application and migration remain separately authorized.

## Behavior contract

1. A selected proposal is not a completed fact. Keep bounded private pending records with observation provenance and proposal identity. Unsent, refused, masked-rejected, ambiguous or unmatched results never write completion facts.
2. Reconcile actual client turn results, including the existing masked rejection normalization. A matched successful result establishes only that action's settlement. Goal completion also requires goal-specific evidence in canonical observations. Missing or delayed evidence keeps work pending, not done.
3. Targeted goals require an explicit matching target. MOVE alone does not prove a frontier surveyed. Unrelated governance does not prove a contract posted. REPAIR completion requires an observed condition improvement, not its verb alone.
4. Persist stable goal identity, progress and bounded evidence. Periodic refresh preserves useful unfinished work. Expiry and blocked status are not success. Duplicate result application is idempotent. Session loss and restart do not infer acceptance or blindly replay commands.
5. Charters are versioned Controller-local configuration. Controller role keys, Player IDs, world/genesis binding, persona names, historical persona files, memories and permissions do not change. Founder remains the compatibility key. Civic Steward is an explicitly activated behavioral charter and presentation label, not an office grant.
6. Each resident charter names an enduring mission, personal ambition and small objective set. Maintenance stays separate. Objective evaluation is deterministic, event driven with bounded periodic fallback, using existing scheduling. Quiet monitoring is valid progress-neutral behavior.
7. A stewardship play maps only to existing advertised and policy-permitted actions. It prioritizes observed needs and continuity without dictating other Controllers' actions or generating activity just to avoid idle turns. Unavailable diplomacy, succession or contract outcomes stay blocked with an honest reason.
8. Relationships and coordination use observed provenance and bounded existing leases. No invented trust, private human profiling, canonical reservations or privileged fleet director. Claims remain advisory.
9. Reflection cannot mutate immutable missions, permissions, deployments or stop controls. Existing role knob admission, canary ratchet and rollback remain intact. Outcome metrics are initially observational, not new RSI rewards.
10. The loopback dashboard exposes redacted operational categories and objective evidence counts, never raw prompts, reasoning, private memories, message text, credentials or unrestricted relationship stores.

## Lifecycle and evidence

Logical states: identified, planned, active, proposed, submitted, settled, outcome_verified, completed, rejected, blocked, expired and unknown_settlement. Implement only states supported by the existing execution seam, with explicit evidence rather than claiming an unavailable submitted callback. Pending proposal persistence does not establish world truth. Results must match action, target and arguments where present, and be scoped to one client session. Canonical observations can corroborate a consequence but cannot assign an ambiguous receipt to a different proposal.

A journal-bound original goal must remain available until its matching session receipt can be reconciled, even if normal agenda refresh expires or prunes its runnable slot. Keep bounded receipt-only history in the existing agenda store, not a competing scheduler. Retention must not renew the original TTL, make expired work runnable, bypass identity checks or treat unknown settlement as success. Only a matching accepted pre-expiry action with the required canonical delta may complete that original goal. A processed receipt cannot complete a replacement goal.

Observed facts remain distinguishable from settled-action markers and local inferences. Completion markers retain compatibility only when their semantics are restricted to a successful matching action. Any stronger world claim requires a later canonical observation. Old speculative markers are historical local data, not automatically revalidated or deleted.

Pending one-shot proposals are temporarily ineligible for duplicate selection while receipts are unavailable. This is local scheduling suppression, not completed work or inferred acceptance. Match the semantic recipient, commemorated subject or focus track rather than requiring identical generated text. A known rejection releases eligibility. A failed transport attempt, protocol failure, HTTP 5xx or store/settlement ambiguity does not establish such a rejection, even when the SDK labels the envelope ACTION_REJECTED. It remains unknown and unprocessed, writes no fact or agenda progress, and retains one-shot suppression. Only definitive rejection evidence releases eligibility. A later matching terminal receipt in the same cumulative ordered report may resolve that unknown once. Retained unresolved one-shot records remain suppressed across normal session boundaries and restart within the journal's explicit retention bound, without replaying the mutation. Known Player/world/genesis contradictions must not suppress work in a different observed scope. Repeatable resource actions are not one-shot work. Apply suppression before planner/model selection where possible, with a final WAIT guard before loop breaking or proposal logging.

## Migration contract

Dry-run is default. Apply requires an explicit matching identity-binding manifest and operator authorization, validates role/player/world/genesis, writes only charter configuration atomically and records a version. Repeated application is idempotent. Rollback restores prior charter configuration only. Wrong bindings, partial files, unknown versions and interruption fail closed. No weakening of persona role/name immutability. No enrollment or canonical rename.

## Validation and delivery

Tests first through public seams. Rejected, missing, delayed, duplicate, mismatched and masked-rejected outcomes must not become facts or success. Verify strict target matching, repair deltas, survey evidence, agenda restart persistence, atomic charter migration and unchanged historical identity bytes. Run synthetic and official-client suites, redacted dashboard tests, reproducible multi-role fixture evaluation and fault recovery checks. Report measured resource figures with workload/time scope. Live behavior after these changes is NOT_COMPUTABLE until separately authorized activation and a healthy world.

Ship small dependency-ordered slices: correctness, charter and strategy, coordination and evaluation, dashboard and runbooks. Maintain current capability and gap matrices, authority assessment, security/failure review, operator decisions and NEXT handoff. A green test suite does not authorize deployment. Historical evidence remains unchanged.
