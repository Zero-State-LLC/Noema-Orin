# Authenticated civilization integration delivery

Status: SOURCE QUALIFIED, NOT ACTIVATED. D-119 / Spec #306 / ticket #307. This candidate is stacked on PR #305 (`1c107edcd3e86586644891ffb56305563e77ac7e`), itself dependent on unmerged PR #297. It does not supersede either review or rollout gate.

## Exact evidence

| Evidence | Source identity | OBSERVED result |
| --- | --- | --- |
| Orin source | `0a10186e4fabb1d474ed0bcb724bb0c0aa04295e` | Strict official-client helper and eight regressions, no activation wiring |
| SDK source paired in qualification | `dcefad847c9c87eef763b2df94cfe100ed226e7b` | Candidate PR #64, unreleased; its later independent review requires a socket-binding repair before promotion |
| Local repository REVIEW | Orin source above, candidate SDK | 892 tests OK, one skip, 100.178 s; without SDK 892 OK with 230 explicit skips, 49.774 s, completed 2026-11-30 16:00:27Z |
| Legacy SDK compatibility | Same Orin source, existing 0.2.0 source | 892 OK, two explicit unsupported-capability skips, 103.470 s |
| Physical Orin archived source | Both exact source pins above | 892 tests OK, zero skips, 134.815 s, completed 2026-11-30 16:00:57Z |
| Foundation evaluator | Same paired source | 48/48 pass on both hosts, digest `34ef848f142579ab21455bbbde92567ce2cde15f991e7791d6b4b7a5d2a31a4c` |
| Phase II evaluator | Same paired source | 13/13 pass on both hosts, digest `bb019472e989a84039b2fef1814608d42b7311a288a81be206dd45397c85fb65` |

Physical qualification used git archives in a new isolated directory, empty HOME and the existing interpreter, with SDK source on PYTHONPATH. No installation, credential read, persona migration, live command or service change occurred. Harness elapsed time was 135.976 s and test-process peak RSS 56,708 KiB. These are fixture-process measurements, not fleet/model/GPU performance. Later documentation-only commits do not change qualified source/tests/scripts. A later SDK source repair needs separate paired requalification, not reuse of this receipt as its own proof.

## Behavior and boundaries

The helper calls only `observe_readonly(require_identity=True, expected_genesis_id=...)`, which explicitly negotiates Draft `noema.hosted-observation/1`. It validates response identity before projection, compares all scope components and rejects unsupported capability, malformed identity/counters, changed bindings and missing evidence. Expected scope is a constraint, never an identity source. No legacy observe/auto-ENTER fallback, raw Gateway, readiness substitution, persistence or inference is used.

`--agency-phase2` remains blocked before credentials/client initialization. The existing CLI stop regression now waits for real SIGTERM-handler installation rather than an arbitrary sleep; actual CLI behavior and STOPPED/count assertions remain unchanged.

## Review and rollout decision packet

1. Accept or revise Draft RFC-0145 through Noema-Specs #483. Generic protocol and default runtime observation remain unchanged. Shape validation is not authentication.
2. Resolve independent SDK #64 review findings, rerun exact-head tests and qualify the paired SDK/runtime/Orin candidates. No release permission is inferred from source CI.
3. Independently qualify world persistence and settlement recovery, including Noema #1004 or a verified successor. Readiness alone does not prove canonical progress.
4. Review and merge the existing Orin #297 and #305 dependency stack normally, then this bounded compatibility slice as applicable. No standing merge grant is inferred.
5. Separately authorize runtime deployment, client release, fleet installation and named charter canary. Preserve Player identities, founder history, stop controls and pending receipt ownership.

The staged activation and rollback criteria in [Phase II ACTIVATION](../phase2/ACTIVATION.md) remain controlling. For every stage require exact source/deployment identities, authenticated same-world/genesis evidence, observed settlement progress, explicit success and stop thresholds and operator authorization. Missing evidence means stop, not inferred readiness. Before a live action, rollback can restore prior software/configuration and stop the canary. Already settled world consequences cannot be rolled back by local configuration.

## Claims and continuation

OBSERVED: source correctness in isolated fixtures and on the physical test interpreter. INFERRED: this narrow interface is suitable for later gated integration. NOT_COMPUTABLE: live usefulness, causal improvement, production freshness, fleet resource cost, independent research readiness or full cross-repository rollout safety.

Next: publish source review, monitor exact-head CI and independent findings, requalify against repaired candidate SDK, and preserve the blocked CLI until separate activation approval. No production action is part of this delivery.
