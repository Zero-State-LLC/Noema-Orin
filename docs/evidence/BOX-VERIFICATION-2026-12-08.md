# Box verification receipt — 2026-12-08 (v1 work order §4.1)

- **Evidence label:** `OBSERVED / sampled runtime`, under ADR-015 class `PHYSICAL_HARDWARE_QUALIFICATION`. These are point-in-time, read-only reads. They are not a benchmark, not proof of world progress, and not a change authorization.
- **Captured:** 2026-12-08 10:00–10:03Z over `ssh -4 -o BatchMode=yes orin` (stdin from `/dev/null`).
- **Scope:** No unit, file, setting or service was changed. No env file was printed: only the three keys named below were grepped. No memory, prompt or token contents were read.
- **Work order:** [V1-ARCHITECTURE-WORK-ORDER.md](../handoff/V1-ARCHITECTURE-WORK-ORDER.md) §4.1.

## Platform and power

| Item | Observed | Note |
|---|---|---|
| L4T | `R39 (release), REVISION: 2.2`, kernel `6.8.12-1029-tegra` | JetPack 7.2 line |
| Model | `NVIDIA Jetson Orin Nano Engineering Reference Developer Kit Super`, compatible `nvidia,p3768-0000+p3767-0005-super` | Super board config is flashed. The non-super reflash trap in the work order does **not** apply. |
| Power mode | `nvpmodel -q` → `MAXN_SUPER` (id 2). Config `/etc/nvpmodel/nvpmodel_p3767_0003_super.conf` offers 15W / 25W / MAXN_SUPER. | Already at the highest mode |
| `noema-power-profile.service` | `not-found` (not installed) | The repo unit (`deploy/jetson/`) is not on the box. MAXN_SUPER persists from nvpmodel itself. |
| Clocks | CPU governor `schedutil`, min 729.6 MHz, max 1728 MHz (cpu4 and cpu5 at 729.6 MHz when sampled). GPU `17000000.gpu` governor `nvhost_podgov`, **cur = min = 306 MHz**, max 1020 MHz. | `jetson_clocks` is **not** applied. Whether pinning clocks helps TTFT or decision latency enough to justify idle power is `NOT_COMPUTABLE` until the §4.3 bake-off measures it. Applying it is a live change (§8 gate 1). |
| PSI | `# CONFIG_PSI is not set`; `/proc/pressure` absent | Same as the 2026-12-06 receipt. PSI admission stays `NOT_COMPUTABLE` (#336). |
| EMC rate | `Permission denied` on the debugfs read without root | `NOT_COMPUTABLE` |

## Memory and swap

| Item | Observed |
|---|---|
| MemTotal / MemAvailable | 7,661,320 kB / 1,947,828 kB (about 1,902 MiB, above the 1,536 MiB floor) |
| Swap | `/swapfile` 16 GiB, 918 MiB used. **No zram.** |
| Swap activity | Cumulative since boot (uptime about 14.4 days): `pswpin` 738,365, `pswpout` 3,121,471. Over 10 s at 10:02Z: 0 in, 0 out. |

Per-unit cgroup memory, read with `systemctl --user show -p … --value`:

| Unit | Restarts | MemoryCurrent | MemoryPeak | Swap | Active since |
|---|---:|---:|---:|---:|---|
| noema-player@m01 | 0 | 60 MiB | 71 MiB | 0 | 2026-12-07 16:11 PST |
| noema-player@m02 | 0 | 64 MiB | 72 MiB | 0 | 2026-12-07 16:11 PST |
| noema-player@m03 | 0 | 80 MiB | 82 MiB | 0 | 2026-12-07 16:11 PST |
| noema-player@m04 | 0 | 79 MiB | 85 MiB | 0 | 2026-12-07 16:11 PST |
| noema-player@m05 | 4 | 31 MiB | 32 MiB | 0 | 2026-12-08 01:31 PST |
| noema-player@m06 | 0 | 69 MiB | 69 MiB | 0 | 2026-12-07 16:11 PST |
| noema-maint-patrol | 0 | 48 MiB | 49 MiB | 0 | 2026-12-07 16:11 PST |
| noema-llama-server | 0 | 2,664 MiB | 3,200 MiB | 183 MiB | 2026-11-27 21:04 PST |
| noema-embed-server | 0 | 36 MiB | 487 MiB | 459 MiB | 2026-11-27 05:21 PST |
| noema-dashboard | 0 | 38 MiB | 41 MiB | 0 | 2026-12-07 16:12 PST |

- Kiosk processes (RSS): `WebKitWebProcess` about 222 MiB (below the 260 MiB target), `WebKitNetworkProcess` 53 MiB, `Xorg` 214 MiB.
- llama-server's `MemoryCurrent` includes the page cache of the memory-mapped GGUF, so it is not all anonymous memory (`INFERRED`).
- The embed server has most of its peak in swap and an idle resident size of 36 MiB.

## Model stack

| Item | Observed |
|---|---|
| Chat server | `llama-server --model …/Qwen2.5-3B-Instruct-Q4_K_M.gguf --n-gpu-layers 99 --ctx-size 4096 --parallel 1 --cache-ram 1024 --cache-reuse 256 -ctk q8_0 -ctv q8_0 --metrics`, build `b1-69812f6`, 1 slot, n_ctx 4096. Matches the repo unit (D-088). |
| Embed server | `llama-server -m …/bge-small-en-v1.5-f16.gguf --embedding --pooling cls --port 8082 -ngl 99 --ctx-size 512 -np 1` |
| Cumulative `/metrics` | prompt tokens evaluated 1,647,270 in 2,820 s (about 584 tok/s); **prompt tokens served from cache 22,838,900**; tokens predicted 225,534 in 10,936 s (about 20.6 tok/s); `n_tokens_max` 2,561; `n_busy_slots_per_decode` 1; speculative-decoding counters 0 |
| Agent modes | All six residents have `NOEMA_INFERENCE_MODE=local_first` and `NOEMA_TRANSITION_LOG=1`; maint has `NOEMA_TRANSITION_LOG=1`. No agent sets `NOEMA_REFLECT_LOCAL_FALLBACK`, so it is at its default `0`. |
| Independent mode | Only m03 (`psr1-independent.conf` drop-in). Canary drop-ins also exist for m01, m04, m05 and m06. |

`INFERRED`: the prompt cache already serves about 93% of prompt tokens. Per-role prefix ordering (§4.2) therefore has little headroom on the prompt side. Decode speed and the number of model calls are the levers.

## Who decides turns (`TELEMETRY`, counted about 10:20Z)

These counts come from each `logs/noema-player@mXX.log`, using the script under Reproduce. They are aggregate counts of JSON turn lines (lines with both `turn` and `source`). Turn lines carry no timestamp, so each log is split at every process start (the line carrying `stagger_offset_s`). "Since the last start" is the code that is running now. For most residents that means the 2026-12-07 16:11 PST restart, about 20 sessions ago.

**Correction (same day).** The first version of this table counted the last ≤4,000 log lines per resident. That window straddled the restart, so it mixed old and current behaviour. Its m02 row (51% `fallback`) described code that is no longer running. The two tables below replace it.

### Since the last process start (current code)

| Resident | Turns | Sessions | model | planner | fallback | idle_skip | loop_break |
|---|---:|---:|---:|---:|---:|---:|---:|
| m01 | 482 | 19 | 0 | 481 (99%) | 0 | 0 | 1 |
| m02 | 478 | 21 | 0 | 179 (37%) | **0** | **170 (35%)** | **129 (26%)** |
| m03 (independent) | 966 | 19 | 0 | **0** | 0 | **644 (66%)** | **322 (33%)** |
| m04 | 481 | 21 | 0 | 481 (100%) | 0 | 0 | 0 |
| m05 | 38 | 1 | 0 | 38 (100%) | 0 | 0 | 0 |
| m06 | 482 | 19 | **446 (92%)** | 0 | 0 | 0 | 36 (7%) |

m05 restarted recently, so its segment is one session long.

### Whole current log file (since the 2026-12-02 rotation, mixed code)

| Resident | Turns | model | planner | fallback | idle_skip | loop_break | pending_wait | other |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| m01 | 4,587 | 48 (1%) | 3,460 (75%) | 37 | 0 | 191 (4%) | 851 (18%) | 0 |
| m02 | 6,786 | 0 | 913 (13%) | 4,936 (72%) | 555 (8%) | 382 (5%) | 0 | 0 |
| m03 | 2,933 | 0 | 6 | 0 | 1,950 (66%) | 977 (33%) | 0 | 0 |
| m04 | 4,374 | 69 (1%) | 2,185 (49%) | 0 | 8 | 395 (9%) | 1,717 (39%) | 0 |
| m05 | 4,399 | 0 | 3,866 (87%) | 33 | 0 | 430 (9%) | 70 (1%) | 0 |
| m06 | 4,126 | 2,910 (70%) | 413 (10%) | 274 (6%) | 0 | 524 (12%) | 0 | 5 claim_wait |

### Findings

- **Fleet model share.** Since the last start, the model decided 446 of 2,927 turns, **about 15%**, and all of them were m06's. m01, m04 and m05 run 99 to 100% on the deterministic planner, so the model is never consulted for them. This is a re-measurement of the 2026-11-28 figure of about 9%.
- **m02, history.** All 4,936 `fallback` turns in the file fall in sessions 0 to 185 of 257, which is before the last restart. In the sessions that were 100% fallback, the per-process local model call counter (`health.local_s1_calls`) stayed at 0. `INFERRED`: `_ask` ended before any model call. The code that did this is no longer running, so the exact cause is `NOT_COMPUTABLE` from the logs.
- **m02, now.** m02 has no fallbacks and no model turns. Its turns split planner 37%, idle_skip 35% and loop_break 26%, so on most turns the planner has nothing for it.
- **m03, the independent-mode canary.** Since its last start, every turn is `idle_skip` or `loop_break`, with no planner turns. It is wandering or waiting with no role work on offer.
- **What these are.** These are shares of log lines, not rates, and they are not canonical outcomes.

## Reproduce

```bash
ssh -4 -o BatchMode=yes -o ConnectTimeout=8 orin 'nvpmodel -q; tr -d "\0" < /proc/device-tree/model; zcat /proc/config.gz | grep CONFIG_PSI; swapon --show; cat /sys/class/devfreq/17000000.gpu/{cur_freq,min_freq,max_freq,governor}' < /dev/null
ssh -4 -o BatchMode=yes orin 'curl -s -m 3 http://127.0.0.1:8081/metrics | grep -v "^#"' < /dev/null
```

The decision-source counts. This is read-only: it parses the logs and prints aggregates only. The logs are live, so a rerun differs by the turns played since.

```bash
ssh -4 -o BatchMode=yes orin 'python3 -' <<'EOF'
import json, collections
for m in ("m01", "m02", "m03", "m04", "m05", "m06"):
    whole, seg, sessions = collections.Counter(), collections.Counter(), 0
    for line in open(f"/home/scrimshawlife/noema-players/logs/noema-player@{m}.log", errors="replace"):
        if not line.startswith("{"):
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if "stagger_offset_s" in r:      # a process start
            seg, sessions = collections.Counter(), 0
        elif "decisions" in r:           # a session summary
            sessions += 1
        elif "turn" in r and "source" in r:
            whole[r["source"]] += 1
            seg[r["source"]] += 1
    print(m, "whole", dict(whole), "| since last start", dict(seg), "sessions", sessions)
EOF
```

`ssh orin` without `-4` failed with "No route to host" at 10:00Z: `linux.local` resolved only to IPv6 addresses (see FACTS.md).
