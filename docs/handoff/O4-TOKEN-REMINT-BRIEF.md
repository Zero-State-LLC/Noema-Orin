# O4: making sure the Controller tokens are re-minted in time (2026-12-24)

**Status.** Option (a) is built (D-193): it is read-only and needed no yes. Options (b) and (c) wait on one question to the owner, at the end of this brief.

**Deadline.** The eight tokens expire at **2027-01-23 09:49:46 UTC** (D-191). The reminder window opens 7 days before, at 2027-01-16 09:49 UTC.

## Why the last expiry was missed (D-189)

- `noema-token-watch.timer` wrote `WARN` every day from 2026-12-17 into `~/noema-players/logs/token-watch.log`, which nothing reads. The only reminder was in the 12-05 hand-off, which had moved to RECOVERY-HISTORY.
- So nobody saw the warning; the re-mint itself was easy. Once the owner said yes, all eight tokens were minted in 4 seconds (D-191).
- **Found while writing this brief (OBSERVED).** The log line had no timestamp. On 2026-12-24 its last line, written at 08:00 UTC, still read `EXPIRED`, two hours after the 09:49 re-mint. It stays that way until the next daily run, and nothing in the line shows it is old. D-193 adds `checked_utc` to each line and `expires_utc` to each row. The Orin picks this up at its next deploy.

## The options

| | (a) Read-only check and a notice | (b) Unattended re-mint on the Mac | (c) Longer token lifetime |
|---|---|---|---|
| What runs | A session-start check, and a daily GitHub reminder from T-7 | A launchd job runs `admin_login.py` and `remint-tokens.py --apply` from T-7 until one succeeds | Tokens minted for more than 30 days |
| Credentials | None | The AgentMail key (Keychain `agentmail-api`) and an Admin session, with nobody present | None new, but each token on the Orin stays valid longer |
| Owner's part | One yes every 30 days | None after one yes | One yes per longer cycle |
| How it fails | The owner does not answer within 7 days | The Mac is asleep, off or a different machine; a Keychain prompt blocks the job; the magic-link mail is slow (INCIDENT 12); or a silent failure | Renewal is still needed, and a rarer one is easier to forget |
| Under the grant (D-135) | Pre-authorized; built | Needs the owner: it uses the Admin path and runs unattended | Needs the owner, and a change in another repository |

### (a) What is built (D-193)

- **`scripts/token_expiry.py`, run at every session start.** It is read-only and reads three sources:
  - the Mac's own env copies (exact `exp`);
  - the Orin's installed watchdog, run once over `ssh -4 -o BatchMode=yes orin`; only its JSON line comes back;
  - `deploy/token-expiry.json`, so a machine with neither of the first two still gets an answer.

  It prints days left per file and never a token. It exits 1 inside the 7-day window and prints the re-mint steps. It prints a DRIFT line when the sources disagree.
- **`.github/workflows/token-expiry.yml`, daily at 10:17 UTC.** It reads only the committed record. From T-7 it opens one issue assigned to the owner. From T-3 it comments daily, and it closes the issue once the record shows a later expiry.
  - It runs on GitHub, so it needs no Mac to be awake and no agent session to run.
  - It sends no credential and does not reach the Orin.
- **`deploy/token-expiry.json`.** It holds the earliest `exp`, `2027-01-23T09:49:46Z`, and no token. Refresh it with `--write-record` after each re-mint. If someone forgets, the session-start check prints a DRIFT line.
- **Why not a notification on the Mac.** The owner works across several machines. A notice on one Mac that is asleep would go unread, like the log. A GitHub issue reaches the owner's phone.
- **The dashboard** already shows the fewest days left (`app.js`), but only on the Orin's monitor and through the ssh tunnel.

### (b) What an unattended re-mint would need

- A launchd job on the operator Mac, the one that holds `admin_login.py`, `admin.jwt` and the AgentMail Keychain item. It would run daily from T-7 until a re-mint succeeds.
- **Keychain access.** The job must read `agentmail-api` with nobody at the Mac. A lookup can wait on a Keychain dialog (FACTS). Only the owner can set the item's access to allow the job; agents never change Keychain ACLs.
- **A reachable Mac.** It must be awake, and able to reach noema.guru and `ssh -4 orin`.
- **D-010 still holds**: the Admin session stays on the Mac (0600, 1 hour). But a timer would start the system's most privileged session with nobody watching. And a mint can be refused: D-191's first try got a Cloudflare 403 on its first mint.
- **It still needs (a).** A failed unattended run must reach someone.
- **Rollback.** `launchctl bootout` the job and delete its plist. Tokens already minted stay valid, and each Orin file keeps a 0600 backup in `~/backups/`.
- **What it saves.** One "yes" from the owner every 30 days. The agent already runs both steps once the owner says yes (D-191).

### (c) What a longer lifetime would need

- `remint-tokens.py` already takes `--days`, but the engine caps Admin-issued Controller tokens at 30 days. At Noema `main` `e1fa9b26`, `workers/noema/src/auth.ts:319-320` sets `maxAge = issuedByAdmin ? 30 * 24 * 3600 : 7 * 24 * 3600`. So `--days 90` still gets a 30-day token, and no error says so.
- **An engine change.** Raising the cap means a change in `Zero-State-LLC/Noema`, under code-owner review. Posting there needs the owner.
- **Costs.** A leaked Orin token would stay useful for longer. Renewal would still be needed, and every 90 days is easier to forget than every 30.
- **Rollback.** Revert the cap. Tokens already minted stay valid until their `exp`.

## Recommendation

**Keep (a) and the owner's yes for each re-mint. Do not turn on (b) or (c) now.**

1. **Visibility was the failure, and (a) fixes it.** The days left now show in three independent places: the session-start check, a GitHub issue assigned to the owner, and the dashboard. Each re-mint costs the owner one word.
2. **(b) is a poor trade.** It saves one yes a month. In return, an Admin login runs on a timer, the owner has to loosen a Keychain ACL, and it still needs (a) to report its failures.
3. **(c) is blocked and riskier.** It needs an engine change in another repository, keeps a leaked token useful for longer, and still leaves a renewal to forget.

The 2026-11-28 research ([open decisions](../research/open-decisions-20261128.md#o4-token-re-mint)) recommended (b). Two things have happened since:
- D-189 showed that the warning was what failed.
- D-191's first mint got a Cloudflare 403. A launchd job set up in November would have hit the same 403 on its first mint, with nobody there to see it.

Revisit (b) only if an expiry arrives with the reminder issue still open.

## The question for the owner

> Keep approving each 30-day re-mint yourself, prompted by the reminder issue from 2027-01-16 (recommended)? Or approve (b): a launchd job on the operator Mac that, from 7 days before each expiry, runs `admin_login.py` and `remint-tokens.py --apply` with nobody present, after you allow it to read the `agentmail-api` Keychain item? Rollback for (b) is `launchctl bootout` and deleting the plist; tokens already minted stay valid.

(c) is not on offer: it needs an engine change in Noema first.
