---
title: "After a llama-server restart, the Orin's free memory falls for about 15 hours as the prompt cache refills; it is not a leak"
author: Daniel
date: 2026-12-11
branch: docs/orin-memory-2026-12-11
id: l-9de6a7d1
scope: repo
status: active
src: agent
touches:
  - docs/evidence/ORIN-MEMORY-2026-12-11.md
---

## Decided
- A steady fall in MemAvailable after llama-server restarts is its host prompt cache refilling, not a Controller leak. On 2026-12-11 it fell from 3.5 GB to about 2.2 GB over about 15 hours, then held at 2.12 to 2.22 GB. The six residents' RSS stayed flat (439 to 444 MB in all).
- Judge a window's memory against the full-cache level (about 2.2 GB), never against the level right after a restart.

## Tried and ruled out
- Looking for cache-state lines in llama-server's log: they are trace level and never appear. Eviction warnings appear only when the cache passes `--cache-ram`, and a reused prompt leaves the cache silently, so a drop in llama-server's RSS without an eviction line is normal.
- Calling the 1.5 GiB line a BOX-VERIFICATION floor: it is the model-promotion floor in the TensorRT guide and the admission floor (1,536 MiB).

## Watch out
- Find the growing counter with numbers-only /proc samples (MemAvailable, swap, per-process RssAnon and RSS), never with log text.
- llama-server's anonymous memory moves in steps of about 46 MB, one cached prompt of about 2,400 tokens (Qwen2.5-3B, q8_0 KV).

In the code: deploy/jetson/noema-llama-server.service (`--cache-ram 1024`, MemoryHigh/MemoryMax); evidence in docs/evidence/ORIN-MEMORY-2026-12-11.md; llama.cpp 69812f6 tools/server/server-slot-sched.cpp (`server_prompt_cache::update` and `::load`).
