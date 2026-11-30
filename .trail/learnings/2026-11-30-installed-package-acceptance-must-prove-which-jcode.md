---
title: Installed-package acceptance must prove which code actually runs
author: Jcode
date: 2026-11-30
branch: docs/installed-verifier-learning
id: l-cedee5cc
scope: repo
status: active
src: agent
touches:
  - scripts/verify-inactive-installation.py
  - tests/test_inactive_installation.py
  - tests/test_inference_exec.py
---

## Decided
Matching source bytes is not enough: the verifier must prove the code that runs is the code it compared. `scripts/verify-inactive-installation.py` gives each child a fresh `-X pycache_prefix`, requires the exact installed member set (only `__pycache__` exempt), checks the real `.dist-info` path before reading versions, refuses startup hooks (`.pth`, `sitecustomize`, `usercustomize`), and caps child output with `RLIMIT_FSIZE`.

## Tried and ruled out
`-B` stops bytecode writes, not reads: an unchecked-hash `.pyc` ran stale code. Ignoring all `.pyc` lets a sourceless `pkg/_version/__init__.pyc` shadow `_version.py`. `dist.locate_file('')` returns site-packages even when `.dist-info` is an outside symlink.

## Watch out
The startup-hook check only detects drift; a hostile hook has already run. In `tests/test_inference_exec.py`, a fixture server that closes without draining the request body lets Linux reset the connection and drop the reply. Read fixture versions from source, not literals.
