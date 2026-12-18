# Source-only authenticated observation compatibility

> OBSERVED The [Noema-Specs RFC index](https://github.com/Zero-State-LLC/Noema-Specs/blob/main/rfcs/README.md) lists RFC-0145 as Accepted on 2026-12-12. Draft wording below records the earlier D-119 review. Activation remains separate.

D-119, proposed owning contract Noema-Specs#481 / RFC0145. This extends PR305, not the default branch and not a release.

## Behavior

`official_client.read_authenticated_observation(client, expected_scope)` requests one strict official-client `observe_readonly(require_identity=True, expected_genesis_id=...)`. The candidate SDK explicitly requests the proposed `noema.hosted-observation/1` contract using the OBSERVE argument `observation_schema`. Legacy observation and mutating command responses do not opt in and remain unchanged. The helper requires the supported response identity schema and compares every observed identity component with an existing explicit PersistenceScope. Expected values never fill absent evidence. It returns the SDK's normalized context only after both raw response identity and projected canonical identity agree.

No fallback to legacy observe, ensure_in_world, raw Gateway, public readiness, configured genesis or private store is permitted. Missing SDK capability, incomplete identity, conflicting scope, malformed counters and transport failure abstain without persistence, inference or mutation. Source qualification does not establish deployment identity or freshness beyond the response's snapshot coordinates.

## Workflows

1. A source-only isolated fixture Controller uses the candidate strict SDK, then obtains a verified normalized context for exact expected scope.
2. An old SDK lacks strict observation and is rejected before legacy observe can auto-enter.
3. A changed or missing world/genesis/Player/Controller/profile/protocol is rejected, preserving all historical local state and report ownership.
4. `--agency-phase2` remains blocked before credentials/client initialization. This helper does not enable activation.

## Acceptance

Tests-first assertion failures, exact positive and negative scope checks, no legacy calls, and owning SDK integration. Run existing phase2 session/runtime/scope tests unchanged. Keep foundation and Phase II evaluators passing. Qualify candidate SDK and legacy installed SDK separately, labeling unsupported capability instead of inventing evidence.

## Gates

RFC acceptance, owning runtime/client release and deployment, progressing-world recovery, installation review and explicit named canary authorization remain independent. No live command, installation, migration or service restart is authorized here.
