# T-9 bake-off window (#402): the approved batch, ready to run

The owner approved this batch on 2026-12-09 (D-140, step 4): "Yes, approve all seven". It is one attended window.
- **When.** Right after flag 1's 24 h window and before #337's native run (D-153). Never inside a measurement window, and with no other live change in flight.
- **How long.** 2 h at most, with residents paused.
- **Abort rule.** If any step fails, or 2 h pass, the window closes itself.

The downloads are done (2026-12-10). **The window ran on 2026-12-18, 04:44:25Z to 05:17:20Z** ([receipt](../evidence/T9-BAKEOFF-2026-12-18.md), D-172). Qwen3-1.7B is the finalist.

## One detached job owns the window (D-168)

`scripts/t9_window.py` runs the whole batch as a transient systemd user unit, `noema-t9-window`. No ssh session holds it open.
- **It always closes.** The unit's `ExecStopPost` runs `close` whether the batch finishes, fails, is killed or reaches `RuntimeMaxSec=7200`.
- **`close` gives back exactly what was taken.** `open` records which units were running before it stops any. `close` restores the clocks, then starts those units, trying each up to three times. One failure does not skip the rest. It is safe to run again.
- **A reboot also brings the residents back,** because their units are enabled.
- **What stays up:** embeddings (:8082), the dashboard and `noema-maint-patrol`. maint is `cloud_first`; during the window its fallback to the local model fails, so it has cloud answers only.

## Checked beforehand (read-only, 2026-12-12T10:00Z, `OBSERVED`)

- **Files.** Both candidates are in `~/models/cand` with the sizes below. Their sha256 matched on 2026-12-10, and `start --apply` checks them again.
- **Host.** 300 GB free, port 8091 free, `sudo -n` works, linger is on, `MAXN_SUPER` with dynamic clocks, systemd 255. Every tool is on the user manager's `PATH`.
- **llama.cpp.** Build `69812f6` takes `-fa on|off|auto` and `--reasoning on|off|auto`.
  - The resident server runs `-ctk q8_0 -ctv q8_0` with `-fa` at `auto`. What `auto` resolved to is not logged (`NOT_COMPUTABLE`), so the A/B sets it explicitly.
- **Goal cases.** 1,178 captured and 235 held out: founder 30, quartermaster 38, custodian 56, archivist 47, speaker 53, surveyor 11. The count grows until the window.

## The two approved files

| File | Source (repo at commit) | Bytes | SHA-256 | License |
|---|---|---|---|---|
| `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` | `unsloth/Qwen3-4B-Instruct-2507-GGUF` at `a06e946bb6b655725eafa393f4a9745d460374c9` | 2,497,281,120 | `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597` | Apache-2.0 |
| `Qwen3-1.7B-Q4_K_M.gguf` | `unsloth/Qwen3-1.7B-GGUF` at `d7f544eead698dbd1f15126ef60b45a1e1933222` | 1,107,409,472 | `b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897` | Apache-2.0 |

- **Read from.** Hugging Face's public API and file headers, on 2026-12-09.
- **Why unsloth.**
  - Qwen publishes no GGUF of the 2507 instruct model, and its own `Qwen/Qwen3-1.7B-GGUF` holds only Q8_0 (1.83 GB).
  - Unsloth's 1.7B file matches the approved "about 1.1 GB"; bartowski's Q4_K_M is 1.28 GB.
  - One quantizer for both keeps them comparable.
- **Not approved.** Llama-3.2-3B, Phi-4-mini and Qwen3.5-4B+MTP each need their own yes.

## Procedure

**1. Put the harness beside the fleet's code, not over it.** Run this on the Mac, in a checkout whose `origin/main` is current. The residents keep running the deployed package.

```bash
SHA=$(git rev-parse --short=7 origin/main); git archive origin/main src scripts | ssh orin "mkdir -p ~/noema-bakeoff/harness-$SHA && tar x -C ~/noema-bakeoff/harness-$SHA && ln -sfn harness-$SHA ~/noema-bakeoff/harness"
```

The rest runs on the Orin. Set this in each new shell:

```bash
T9="$HOME/noema-players/.venv/bin/python $HOME/noema-bakeoff/harness/scripts/t9_window.py"
```

**2. Check, with residents still running.** Each must pass.

```bash
$T9 check       # files, tools, units, port, power mode, VDD_IN
$T9 selftest    # a 2 s unit that stops nothing: proves ExecStopPost runs after a timeout, with sudo and systemctl
$T9 start       # dry run: prints the systemd-run command
```

**3. Run the window.**

```bash
$T9 start --apply                            # hashes both candidates first, and starts nothing if a check fails
tail -f ~/noema-bakeoff/run-*/window.log    # a dropped connection changes nothing
systemctl --user stop noema-t9-window       # only to abort: the window closes itself
```

**4. Confirm the fleet is back,** after `window closed` in the log.

```bash
$T9 verify ~/noema-bakeoff/run-<stamp>       # every resident took a turn since; the GPU minimum is 306 MHz again
$T9 close ~/noema-bakeoff/run-<stamp>        # only if verify names a unit that is not active
```

## A subset of the runs (D-175)

`--runs` does only the named runs, in the batch's order. The unit's `RuntimeMaxSec` is sized to them: each run's worst case, plus one more overhead for opening and closing, at most 2 h. The fleet is stopped only that long. Everything else is the same: the checks, `close` in `ExecStopPost`, `verify` and `summary`.

```bash
$T9 start --runs base-fa-on              # dry run: prints the unit, with its limit and --runs
$T9 start --runs base-fa-on --apply
```

- **The re-measure of D-175** is `base-fa-on` alone: the resident model on port 8091, its live benchmark and 90 goal cases. It takes 40 min at most (2,380 s), with the fleet stopped. It needs the owner's yes, like any window that stops the fleet.
- **Refresh the harness first** (step 1), and check the report’s `prompt_version` and `target_detail`. [Check-in B](../evidence/T9-BAKEOFF-2026-12-21.md) measured version 3 and missed the bar. The owner approved one [version 4 repeat](../evidence/T9-GOAL-V4-2026-12-21.md). It cleared the threshold and used that authorization.
- **`summary`** lists the runs that were not chosen as `did not run`.

## The runs, in order

| Run | Model | Flags besides the common ones | Goal replay |
|---|---|---|---|
| `base-fa-on` | Qwen2.5-3B (the resident) | the resident's, with `-fa on` | yes |
| `base-fa-off` | Qwen2.5-3B | `-fa off`, so an f16 KV cache: a quantized V cache needs flash attention | no |
| `base-clocks-max` | Qwen2.5-3B | the resident's; `jetson_clocks` raised for this run only | no |
| `qwen3-4b` | Qwen3-4B-Instruct-2507 | the resident's, and `--reasoning off` | yes |
| `qwen3-1.7b` | Qwen3-1.7B | the resident's, and `--reasoning off` | yes |
| `base-nsys` | Qwen2.5-3B | the resident's, under a 300 s `nsys` profile | no |

- **The resident's flags:** `-fa on -ctk q8_0 -ctv q8_0 --cache-ram 1024 --cache-reuse 256`, at default clocks.
- **Every run** has its own D-124 receipt wrapper on port 8091, the synthetic live benchmark, `tegrastats` and the D-144 stall measures. A live report that is not `OBSERVED` is a failed step.
- **`--reasoning off`.** Qwen3-1.7B thinks by default on this build (`INFERRED` from its template and the build's source). Thinking would spend the goal planner's 400 tokens before any answer. The 4B 2507 model has no thinking mode, so the flag should change nothing there.
- **Goal replay is capped at 90 cases,** shared equally by the six members and spread over each one's log. Every candidate answers the same cases.
  - **Why a cap.** A case may take its full 15 s. All 235 would take up to 59 minutes per model, and three models would not fit the 2 h. 90 cases take 22.5 minutes at worst, which does.
  - **What it costs.** With 90 cases a rate is good to about ±10 points (95 %, worst case), and one role's 11 to 16 cases show only large differences. Do not call a smaller gap a win.

## What leaves the Orin (OPERATIONS.md §4: aggregates only)

- **Leaves:** what `$T9 summary <run dir>` prints, and the `nsys stats` CSVs. The summary holds, per run:
  - the receipt's `terminal_state` and wall time (a server ended by SIGTERM is expected, not a failure);
  - the live report's `backends` and `hardware_telemetry_by_backend` (the workload is synthetic);
  - the goal report: rates, case counts and latency quantiles only;
  - minimum free RAM and peak power from `tegrastats`, and p50, p95 and max of the stall measures.
- **Stays:** the raw logs, the receipts' output previews, the `.nsys-rep` file and the GGUFs.
- **The write-up.** It goes in `docs/evidence/T9-BAKEOFF-<date>.md`, with a JSON receipt. It moves the T-12 bundle rows `bakeoff-winner`, `nsight-profile` and `memory-power-budget`.

## After the window

- **The finalist swap.** Swapping the finalist onto the resident server is approved (D-140), with rollback to Qwen2.5-3B. The finalist's goal check (`--runs qwen3-1.7b`) and the swap's procedure: [V1-FLAG-WINDOWS.md](V1-FLAG-WINDOWS.md), "The finalist swap" (D-178).
  - It is its own attended step after this window, and never part of it.
  - **When.** After flag 4's window, as its own 24 h window with all four flags on (D-153).
  - It is the only way to measure peak RAM under the full six-resident load.
- **If neither candidate beats Qwen2.5-3B,** on GoalProposal validity, decode speed and free RAM together, nothing is swapped.
