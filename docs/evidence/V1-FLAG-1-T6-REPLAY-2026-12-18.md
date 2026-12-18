# v1 flag 1's T-6 replay, 2026-12-18 (D-173, #393)

**Verdict: it ran to the end under a memory cap, and its two computable metrics are in.** Flag 1's 24 h window owed this replay; the first try, on 2026-12-13, used up the board's memory and was stopped ([flag 1 receipt](V1-FLAG-1-2026-12-13.md)).
- **JSON schema validity:** 6,941 of 6,941 held-out turns (1.000).
- **Agreement with the accepted action,** for the `repeat-previous` baseline policy: 1,618 of 6,667 (0.243).
- **GoalProposal validity and speech citation survival are `NOT_COMPUTABLE`,** as expected while flags 3 and 4 are off: no model answers and no drafted sentences.

- **Labels.** The replay's scores are `INFERRED`: they score a baseline policy on logged turns. Counts from the logs are `TELEMETRY`. The run's own facts (times, exit, memory) are `OBSERVED`.
- **Receipt.** [v1-flag-1-t6-replay-2026-12-18.json](v1-flag-1-t6-replay-2026-12-18.json) holds the replay's whole report and the run's facts.
- **Its window is every turn the logs retain,** not only flag 1's 24 h. So it is not a before-and-after of the flag. It is the T-6 replay that step 4 asks of each flag.

## How it ran

- **On the Orin, 2026-12-18, from 05:26:28Z; it had ended by 05:28:59Z.** It used 1 min 47 s of CPU, exited 0 with an empty stderr, and wrote a 6,024-byte report.
- **As a capped transient unit,** `noema-t6-replay-flag1`: `MemoryMax=1200M`, `MemorySwapMax=0`, `CPUWeight=10`, `IOWeight=10`, `RuntimeMaxSec=5400`. Over the cap, the kernel kills the replay inside its own cgroup, and the live units keep their memory.
- **Memory.** `MemAvailable` was 3,166,276 kB before and 3,251,632 kB after. Its peak was not kept, because the unit was collected. It stayed at or under 1,200 MiB: a kill would have left no report.
- **The code.** `main` at `7e988dd`, from the T-9 harness copy through `PYTHONPATH`, because the installed package (`dfe1ba6`) predates the fix. That code has #610, which streams the fleet's retained turns instead of holding them all.
- **Why it now fits.** Besides #610, the logs are smaller: since D-157 the archive timer moves old segments off the minds, which held 52 to 76 MB each this morning.
- **The command** is the runbook's ([V1-FLAG-WINDOWS.md](../handoff/V1-FLAG-WINDOWS.md) step 5), with the split salt `d078-heldout-v1` and 20% held out.
- **What left the Orin:** the report alone. Before it was copied, every key was read: it holds counts, shares and status labels, no text from a log.

## The split

1,098 sessions; 220 held out (20%, by `sha256(salt:session)[:8] mod 100 < heldout_pct`), with 6,941 held-out turns.

## By role (`TELEMETRY`, every logged turn)

| Role | Sessions | Turns | Accepted | Refused | World refused | Unknown | Model-decided |
|---|---|---|---|---|---|---|---|
| founder | 204 | 5,544 | 5,527 | 7 (0.1%) | 1 | 9 | 439 (7.9%) |
| surveyor | 196 | 5,150 | 4,781 | 358 (7.0%) | 1 | 10 | 745 (14.5%) |
| quartermaster | 185 | 4,480 | 3,685 | 786 (17.5%) | 1 | 8 | 14 (0.3%) |
| speaker | 267 | 7,251 | 7,216 | 10 (0.1%) | 13 | 12 | 0 (0.0%) |
| custodian | 161 | 9,580 | 9,501 | 60 (0.6%) | 1 | 18 | 69 (0.7%) |
| archivist | 85 | 2,266 | 2,241 | 16 (0.7%) | 0 | 9 | 0 (0.0%) |

- **34,271 turns in all.**
- **Refusals stand out for the quartermaster** (17.5%) **and the surveyor** (7.0%). Every other role is under 1%. This replay does not say why; D-176 since does: they lose races on a stale observation ([evidence](REFUSALS-QM-SURVEYOR-2026-12-18.md)).
- **Model-decided** is the share of turns where the model, not a rule, chose the action. It is highest for the surveyor (14.5%) and the founder (7.9%), and 0 for the speaker and the archivist.

**Useful outcomes** (`OBSERVED`, from each member's last 256 canonical receipts): surveyor 21, archivist 9, custodian 8, founder 2, quartermaster 0, speaker 0.

## The v1 rubric

- **Observed subset: 0.495,** over 60% of the weight: JSON schema validity (0.2) and offline-replay agreement (0.4).
- **The full score is `NOT_COMPUTABLE`.** GoalProposal validity waits for flag 3, and peak RAM headroom needs hardware samples, which this run did not take.

## Not measured

- **Energy, peak RAM and stall** during the replay. It ran without samples, so the report marks them `NOT_COMPUTABLE`.
- **Blocked and expired turns.** They are not in the D-078 log.
- **Useful outcomes per closed session.** Canonical receipts carry no session id.
- **Why the quartermaster and the surveyor are refused more often.**
