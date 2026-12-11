# The Orin's memory through the #355 soak, 2026-12-11

MemAvailable fell through the morning of the step 3 soak and then levelled off near 2.2 GB. The fall was llama-server's host prompt cache refilling after its restart, not a Controller. This note is for the soak's close and for flag 1's health checks.

- **Labels.** The counters are `TELEMETRY` from `/proc`, the llama-server cgroup and its log, read over `ssh -4 -o BatchMode=yes orin`, read-only. The cause is `INFERRED`, from the counters and the llama.cpp source.
- **Captured.** A sampler logged `/proc` every 15 minutes from 12:56Z, as numbers only, to `~/noema-release-evidence/soak-355-r2/mem-samples.tsv` on the Mac. Point checks of llama-server ran at about 15:56Z, 17:52Z, 18:55Z and 21:55Z.
- **What ran.** `2a64f33` with client 0.3.7 and every v1 flag off ([deploy receipt](DEPLOY-2a64f33-2026-12-11.md)). llama-server is unit `noema-llama-server` with `--ctx-size 4096 --parallel 1 --cache-ram 1024 -ctk q8_0 -ctv q8_0`, `MemoryHigh=3200M` and `MemoryMax=3800M`, built from llama.cpp `69812f6`.
- **Units.** GB and MB here are `/proc`'s kB divided by 1,000 and 1,000,000, as in the deploy receipts. In that unit the 1,536 MiB admission floor is 1.57 GB.

## The trend

| When (UTC, 2026-12-11) | MemAvailable | Source |
|---|---|---|
| 00:20Z, after step 2's deploy | 3.53 GB | [DEPLOY-f32200e](DEPLOY-f32200e-2026-12-11.md) |
| 03:54Z, after the soak's roll | 3.15 GB | [DEPLOY-2a64f33](DEPLOY-2a64f33-2026-12-11.md) |
| 06:55Z, 09:55Z, 12:55Z (soak readings 1 to 3) | 2.73, 2.55, 2.35 GB | soak readings |
| 15:41Z to 21:41Z (25 samples) | 2.12 to 2.22 GB | the sampler |

The fall averaged about 80 MB an hour from 03:54Z to 15:41Z. For the six hours after that, MemAvailable stayed between 2.12 and 2.22 GB.

## Which counter

- **llama-server's anonymous memory.** From 12:56Z to 15:56Z, MemAvailable fell 181 MB and llama-server's `RssAnon` rose 137 MB, in steps of about 46 MB.
- **Not the residents.** The six players' RSS stayed at 439 to 444 MB in all, the whole time.
- **Not the journal.** journald's RSS rose and fell between 163 and 298 MB, a sawtooth with no trend.
- **The rest.** Buffers and page cache shrank as anonymous memory grew. Swap in use rose about 115 MB from 12:56Z to 21:41Z, mostly llama-server's: its `VmSwap` went from 88 MB at 15:56Z to 162 MB at 21:55Z.

## Why the prompt cache (`INFERRED`)

- **It started empty.** llama-server last started at 2026-12-11T00:19:02Z, for D-152's log-to-file change, so its host prompt cache refilled from nothing all day.
- **One step is one prompt.** Qwen2.5-3B with a `q8_0` KV cache is about 19 KiB a token, and the server's largest prompt (`n_tokens_max`) was 2,546 tokens. So one cached prompt of about 2,400 tokens is about 46 MB, the size of each step.
- **It is capped at 1024 MiB.** In llama.cpp `69812f6` (`tools/server/server-slot-sched.cpp`):
  - `server_prompt_cache::update` evicts the oldest entry once the cache passes `--cache-ram`, and logs that as a warning;
  - `server_prompt_cache::load` erases an entry when it restores that prompt into the slot, and logs that only at trace level.
- **It moves both ways now.** After 15:41Z, llama-server's `RssAnon` went up and down by one step at a time (3.20 to 3.45 GB), with no eviction in the log. That is a cache near its working size: a new prompt adds an entry, and a reused one leaves the cache.

## llama-server's cgroup

| When | memory.current | swap | `high` events | `oom` |
|---|---|---|---|---|
| about 15:56Z | 3.07 GB | 90 MB | 840 | 0 |
| 21:55Z | 2.90 GB | 167 MB | 840 | 0 |

The 840 `high` events all came before 15:56Z, and none since. There is no `max` or `oom` event since 00:19Z.

## What it means

- **No Controller leak.** The residents' memory was flat all day.
- **The floor.** At 2.1 to 2.2 GB, MemAvailable is 550 to 650 MB above the 1.5 GiB (1.57 GB) model-promotion floor in [NVIDIA-TENSORRT-EDGE-LLM-GUIDE.md](../NVIDIA-TENSORRT-EDGE-LLM-GUIDE.md), the same 1,536 MiB as the admission floor. It is also above FACTS.md's "about 1.5 GB available" steady state.
- **For flag 1.** Its baseline is about 2.2 GB with a full prompt cache, not the 3.1 to 3.5 GB right after a restart. A llama-server restart empties the cache, so MemAvailable will rise and then fall back over about 15 hours. Compare like with like.
- **Not checked.** Which prompts are cached, and the cache's own size, which llama-server logs only at trace level. A restart with a smaller `--cache-ram` would test the cause directly, but it is a live change and is not proposed here.
