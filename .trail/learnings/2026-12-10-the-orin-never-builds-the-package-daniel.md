---
title: "The Orin never builds the package: deploys install a wheel built offline on the Mac"
author: Daniel
date: 2026-12-10
branch: docs/step2-offline-wheel
id: l-c27823fe
scope: repo
status: active
src: agent
touches:
  - docs/handoff/CW3-AND-DEPLOY-WINDOWS.md
  - docs/handoff/NEXT.md
---

## Decided
Step 2 (and any later deploy or rollback) builds the pure-Python noema_orin wheel on the Mac with `uv build --wheel --offline`, checks the wheel's package digest against the expected one, copies it to ~/backups/wheel-<sha>/ on the Orin and installs it with `pip install --no-index --no-deps --force-reinstall`. Nothing is downloaded on the Orin.

## Tried and ruled out
`pip install --no-deps --force-reinstall .` on the Orin: the venv has no setuptools and pip has no built wheel cached, and pyproject needs setuptools>=61, so build isolation fetches an unpinned setuptools from PyPI each time, a download with no receipt. The 12-08 deploy's receipt names none (INFERRED: it happened). The Mac's system Python has setuptools 58, too old; Homebrew Pythons have none.

## Watch out
`--offline` fails rather than download when uv's cache lacks setuptools; then a setuptools download needs its own receipt (name, source, size). Wheel files must keep their standard name for pip, so separate them by folder, not by renaming. Tested 2026-12-10: 1114be6 gives 631157c5…, 332c4d8 gives b7b4ce40…, with setuptools 84.2.1.

In the code: docs/handoff/CW3-AND-DEPLOY-WINDOWS.md 2c and 2g.
