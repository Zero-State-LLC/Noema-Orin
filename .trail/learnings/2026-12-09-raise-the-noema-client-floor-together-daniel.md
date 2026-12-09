---
title: "Raise the noema-client floor together with route-candidate's pin"
author: Daniel
date: 2026-12-09
branch: docs/t12-bundle-skeleton
id: l-5b458734
scope: repo
status: active
src: agent
touches:
  - pyproject.toml
  - src/noema_orin/orin_adapter.py
  - ".github/workflows/route-candidate.yml"
  - ".github/workflows/ci.yml"
  - tests/test_ci_workflow.py
  - tests/test_inference_owner_death.py
  - tests/test_llama_terminal_receipt.py
---

## Decided
- `pyproject.toml` requires noema-client>=0.3.6 (D-139). Older clients drop a MOVE_REJECTED's text, so `_restricted_exits` in `src/noema_orin/orin_adapter.py` (D-104) never fires; that turned the 12-03..12-05 restrictions into ~3,900 repeated refusals.
- `.github/workflows/route-candidate.yml` pins the floor release (0.3.6, f211ef04); `.github/workflows/ci.yml` pins the newest (0.3.7). Between them both ends are tested.

## Tried and ruled out
- Leaving `route-candidate.yml` on a3a43227: it is a pre-release candidate stamped 0.3.5, so pip refuses it against the floor (ResolutionImpossible).

## Watch out
- Three places pin the client: `pyproject.toml`'s floor, `ci.yml`'s three refs (`tests/test_ci_workflow.py` checks them), and `route-candidate.yml`'s two refs plus its version assert (no test checks those). Move them together.
- Timing tests (`tests/test_inference_owner_death.py`, `tests/test_llama_terminal_receipt.py`, `tests/test_rollout_runtime.py`) flake when the Mac's load average is high; rerun them alone before suspecting a diff.
