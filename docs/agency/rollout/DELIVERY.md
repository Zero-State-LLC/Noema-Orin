# Living-civilization rollout: source delivery and next gates

2026-11-30. D-120 / Noema-Orin#310..313. **Source qualification, not activation.**

## What advanced

- Engine/hosted compatibility, lossless storage, WATCH and accepted RFC-0145/0147
  landed earlier. This slice does not implement Draft RFC-0146 agreement mechanics.
- SDK PR64 is merged. Source-only version preparation PR65 normally merged at
  20:50:32Z, commit `9a8ba2818407082376ebeee7156318972cc7bfe9`, after exact
  `91dc935b17bc4676c1383ec8840539f86ed10973` CI success and independent no-major-
  issues receipt7291534028. This is **not a0.3.0 publication**.
- Orin source now has host-wide request exclusion across namespaces, boot-domain
  fail-closed SQLite admission, one standalone exec worker/deadline around the
  entire backend chain, strict observed-identity-first runtime composition, inactive
  manifest validation and honest dashboard process/freshness/evidence distinctions.
- Existing production0.2.0 CI pins remain unchanged. Two additional x86/ARM source
  jobs pin readonly SDK91dc935 and exercise the new composition. Source CI and
  independent review must clear on the exact PR head before normal landing.

## Initial local acceptance at source8991ef1, no production writes

These original receipts are historical. Final repaired-source qualification is
recorded separately below, rather than treating the initial head as accepted.

| Check | Observed result |
| --- | --- |
| SDK exact version candidate, full suite |331 passed,7 unrelated cleanup warnings, no skips/deselection; owning REVIEW guard also passed |
| SDK artifact import |0.3.0 wheel metadata/API/CLI, all28 Python members match source, no install |
| Orin mandatory `NOEMA_CLIENT_SRC=<qualified-client>/src bash scripts/check.sh` |948 tests,1 skip in84.934s with SDK;948 tests,239 explicit optional-profile skips in23.446s without SDK |
| Linux ARM cached Python3.12, read-only mounts, no network/install |948 tests,1 skip in89.043s |
| Root actual exec/runtime focused checks |29 passed with DeprecationWarning fatal, real slow HTTP and threaded parent, no skips |
| Foundation evaluator |48/48, digest34ef848f142579ab21455bbbde92567ce2cde15f991e7791d6b4b7a5d2a31a4c |
| PhaseII evaluator |13/13, digest68c7de662dc0b5b1be617386bf5b576e820831f4bb7d64bad1042c0a7b71515d, action ranking NOT_PERFORMED |
| Complete actual Gateway/DO + SDK + Orin + Specs campaign |67 tests/16 files, schema PASS and source-stability PASS with unchanged domains |
| Dashboard reader/local HTTP/SSE/privacy |Focused tests and full suite passed, native JS syntax clean; no deployed UI claim |
| Inactive manifest/migration/rollback previews |7 tests, fixture-only dry-run, no private-state reads or migration |

Exact commands and original REDs/fixture repairs are retained in
[RUNTIME.md](RUNTIME.md), [DEADLINE.md](DEADLINE.md), [ADMISSION.md](ADMISSION.md),
[DASHBOARD.md](DASHBOARD.md), [PREPARATION.md](PREPARATION.md),
[CI-PROFILES.md](CI-PROFILES.md) and [OWNER-DEATH.md](OWNER-DEATH.md). The one SDK-profile
skip and239 no-SDK skips are disclosed, not presented as zero-skip qualification.
No test was deselected from either owning full profile. ResourceWarnings concern
inherited fixture cleanup. They were not suppressed to claim readiness.

Local noninstalled artifacts:

| Artifact | SHA-256 |
| --- | --- |
| `noema_client-0.3.0-py3-none-any.whl` |1e4e3a4263165f669137433299412f04c424278db84558f8e8e3039d2197ac20 |
| Repaired `noema_orin-0.0.1-py3-none-any.whl` |cb14c852ffc33d80a14111ce2b9d77f0330c15d7678b77ded3c91fabf1855a41 |

These identify local files, not registry availability, signed provenance or
reproducible future build bytes. Root verified every packaged Orin source/static
member matches the checkout and that exec/runtime modules import directly from
the wheel without installation. SDK artifact details live in its
`docs/qualification/readonly-0.3.0.md`.

## Review and CI repair after initial8991ef1

Independent review6120446825 / finding4745410535 identified a real local orphan:
Controller SIGKILL could release the host flock while its HTTP worker continued.
Actual-process tests captured RED on macOS and Linux before source repair. The
repaired worker receives a dedicated owner pipe, enforces its own absolute
monotonic deadline and retains the same host flock until actual process exit.
Linux parent-death supervision supplements the portable pipe/deadline checks.
This is local-worker crash safety, not cancellation of remote GPU work.

Initial exact-head CI46511213733 had10 successful jobs and3 failures. Two fast
Python3.10 profiles exposed an owned SSE test-handler lifetime leak into unchanged
fork-only tests. The production0.2.0 profile exposed candidate composition tests
running without the required readonly capability. Fixtures now reap their own
handlers, positive composition tests require the actual readonly API, and an
unconditional test proves real old-SDK refusal before stores/backend access.
Neither the production SDK pin nor existing safety/deadline assertions changed.

Repaired artifact validation: all73 packaged source/static members match this
checkout. Direct-wheel execution outside the source tree passed21 real exec and
SDK-composition tests with deprecation warnings fatal, without installation.
The actual SDK/Orin/Specs/runtime campaign was repeated:67 tests/16 files,
schema PASS and unchanged source digests. Final macOS owning profiles passed:
952 discovered /1 skip in92.572s with the readonly SDK, and952 /239 explicit
optional-profile skips in39.279s without it. Actual Controller SIGKILL and
SIGSTOP deadline controls passed on macOS and Linux3.12, including repeated
stability runs documented in OWNER-DEATH.md.

An additional local Docker Python3.10 full run discovered952 tests with239 skips
and one pre-HTTP listener timeout in the crash fixture. An isolated synthetic
Controller diagnostic reported `inference_deadline_exceeded` before the required
HTTP upload. This is a failed fixture precondition, not passing crash evidence
or permission to extend the unchanged0.8-second deadline. Native exact-head CI
and the remaining final Linux profiles must clear before landing. Historical
failed receipts remain available, not overwritten or represented as passing.

## Read-only operational baseline

Public READY at20:07:47Z: ACTIVE/HEALTHY, cycle23967, committed sequence107133,
4 players. At20:48:44Z: ACTIVE/HEALTHY, cycle23974, sequence107289,2 players. This
shows world progress, not per-resident attribution, durable receipt qualification
or six canonical Players. READY is not authenticated Player identity.

Six resident processes were active/running at20:07:50Z and20:48:45Z, with unchanged
cumulative restart counts `[869,712,606,535,473,420]` and unchanged start times.
This interval has no observed restart-count increase. It does not prove healthy
role work or activated cognition. Memory available1932MiB, swap used855MiB at the
later sample. Installed SDK remains0.2.0 and lacks `observe_readonly`. No running
service, package, private store, charter or runtime setting was changed here.

## Next decision, in order

1. **Separate publication approval:** publish official SDK0.3.0 from the reviewed
   merged source through the existing release workflow. Verify registry artifacts
   and provenance/hash after publication, rather than assuming this local hash.
2. **Separate inactive-install approval:** install only the reviewed exact artifacts
   into one isolated, inactive m03 custodian environment, preserving existing units,
   credentials, pending receipts, historical cognition and rollback artifacts. Do
   not point existing services at the new environment or set PhaseII flags. No
   deployment/restart is included in a source merge.
3. **Before any activation request:** independently qualify authenticated runtime
   scope without inventing identity, common trusted host root, bound live hardware
   probe, backend cancellation/accounting, available memory, supervisor stop, exact
   charter/migration dry-run and immutable rollback artifact/config. Bind the actual
   human operator privately. Syntax-valid manifest hashes do not prove any of these.
   The live `--agency-phase2` CLI remains blocked. A separately reviewed bounded
   activation entrypoint is still required, not an ad-hoc bypass of exit4.
4. **Separate single-canary activation approval:** one named resident, finite time
   and turn window, first-limit-or-human-stop semantics. No maint or offline research.
   Measure exact accepted/refused/unknown outcomes across at least3 eligible closed
   sessions, preserve receipt identity and ensure no new restarts/resource pressure.
5. **Separate widening decision:** review canary evidence, then bounded stages and
   a proposed24-hour fleet soak. Neither local tests, role-verb share, inferred
   shadow fitness, live SSE nor process ACTIVE establishes useful work or causal
   improvement. Stage2 ranking/veto and Draft0146 remain outside this rollout.

Local rollback restores software/configuration only. It cannot undo committed
canonical actions, erase receipts, rewind settlement or restore a world snapshot.
Remote backend work may continue after local cancellation, so host exclusion alone
is not physical GPU-capacity proof. Live effectiveness remains NOT_COMPUTABLE.
