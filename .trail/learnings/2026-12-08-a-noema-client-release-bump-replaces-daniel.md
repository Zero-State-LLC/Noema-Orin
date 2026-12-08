---
title: "A noema-client release bump replaces the CI pin with the release commit, not the tag object"
author: Daniel
date: 2026-12-08
branch: claude/quirky-kilby-9a6f2b
cost: { minutes: 5, tokens: 200059 }
id: l-a051bed3
scope: repo
status: active
src: agent
touches:
  - docs/handoff/NEXT.md
  - ".github/workflows/ci.yml"
  - src/noema_orin/official_client.py
  - src/noema_orin/official_isolated.py
  - tests/test_ci_workflow.py
---

## Decided
Supporting a new noema-client release follows #389 and #437. Add the version to both SUPPORTED_CLIENT_VERSIONS sets and keep the older ones. Then replace the CI pin in all three client jobs; do not test old and new side by side. Check the release diff first: when no module Noema-Orin imports changes, a source-only PR is enough, and the Orin install is a separate step.

## Watch out
- Release tags can be annotated. `gh api repos/Zero-State-LLC/noema-client/git/ref/tags/vX.Y.Z` then returns a tag object, not a commit: v0.3.7 gave tag object 3ef8fa13…, and its commit is 7c9cae9e…. CI checks `git rev-parse HEAD`, so dereference with `gh api .../git/tags/<sha> --jq .object.sha`. If `.object.type` is already "commit", use that SHA as it is.
- The "Repository review gate (exact client and no client)" job runs only on workflow_dispatch, in route-candidate.yml. It is skipped on every PR, and that is expected.
- `main` has no required status checks, so renaming a job (its name carries the client version) strands nothing.
- A normal Orin deploy (`pip install --no-deps --force-reinstall .`) never upgrades the client. The live client install is its own step into the shared venv.

In the code: src/noema_orin/official_client.py and official_isolated.py (SUPPORTED_CLIENT_VERSIONS); .github/workflows/ci.yml (three `ref:` lines, three `rev-parse` checks, two `__version__` asserts); tests/test_ci_workflow.py (PINNED_SHA, PINNED_VERSION, the stale-SHA list).
