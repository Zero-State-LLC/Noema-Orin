---
title: "Check cross-repo pins file by file, because GitHub's compare view hides changes"
author: Daniel
date: 2026-12-11
branch: docs/cross-repo-drift-2026-12-11
id: l-f9f4bad1
scope: repo
status: active
src: agent
touches:
  - skills-lock.json
  - FACTS.md
  - ".agents/docs.py"
  - docs/handoff/CROSS-REPO-DRIFT-2026-12-11.md
  - src/noema_orin/orin_adapter.py
---

## Decided
A cross-repo drift check compares each pinned file's blob hash at the pin and at the upstream head. The file list from GitHub's compare endpoint is not enough on its own. Copied engine rules count as pins too, even with no commit named: date them, then read the engine files at both commits.

## Tried and ruled out
Taking the compare endpoint's file list as complete. It stops at 300 files, so between two Noema commits 73 apart it left out a file that had changed in 3 commits. It also lists big files as "modified +0 -0" with no patch: Specs' spec 014 and current-state.v1.yaml looked unchanged that way, yet both had changed in substance.
Reproducing skills-lock.json's computedHash with plain sha256 schemes, which did not match. The vendored skills were compared with upstream by git blob hash per file instead.

## Watch out
- The adapter's REFINE, CONVERT and MOVE filters and FACTS.md's engine facts copy Noema source rules with no commit pin. Noema #990 (2026-11-30) changed REFINE to spend exact SOUND and made refused commands carry the Player's holdings, and nothing here noticed.
- `.agents/docs.py check` counts vendored skills by name only; it never checks their hashes.
- GitHub code search covers default branches only and can lag, so a missing reverse reference is not proof that none exists.

In the code: `gh api repos/<owner>/<repo>/contents/<path>?ref=<sha> --jq .sha` at both refs; `git hash-object` per local file against `gh api repos/mattpocock/skills/git/trees/main?recursive=1`; report `docs/handoff/CROSS-REPO-DRIFT-2026-12-11.md`; adapter `src/noema_orin/orin_adapter.py` (`_refine_has_sound`, `_convert_has_material`, `_can_afford_move`), FACTS.md:44-45.
