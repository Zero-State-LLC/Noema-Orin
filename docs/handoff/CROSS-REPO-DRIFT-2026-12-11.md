# Cross-repo drift — 2026-12-11

This report lists every pin, copy and cross-reference between Noema-Orin and the other Noema repos. For each one it compares the pinned value with the upstream state on 2026-12-11. It changes nothing: each fix below is a suggestion for the owner. A fix in another repository also needs the owner's approval before anything is posted there (AGENTS.md, "Standing grant").

Claim labels follow this repo's rule: `OBSERVED` (read today from git, the GitHub API or a public endpoint), `INFERRED` (reasoned from observed facts), `SPECULATIVE`, `NOT_COMPUTABLE` (could not be checked, with the reason).

## Method and snapshot

All reads were made on 2026-12-11 between about 19:25Z and 19:45Z, using `gh` and `git` only. Nothing outside Noema-Orin was edited.

| Repo | Default branch head | Latest release |
|---|---|---|
| Zero-State-LLC/Noema-Orin | `7a56f89` (2026-12-11T19:25Z, D-158) | none |
| Zero-State-LLC/Noema-Specs | `4268334b` (2026-12-08T23:01Z, Specs #527) | `v0.1.0-rc2` (2026-08-09) |
| Zero-State-LLC/Noema (engine, Gateway, Worker) | `acfac76f` (2026-12-08T08:56Z, #1159) | `hosted-alpha-0.12.0` (frozen) |
| Zero-State-LLC/noema-client | `7c9cae9e` = tag `v0.3.7` (2026-12-08T00:42Z) | `v0.3.7` |
| mattpocock/skills (vendored procedures) | `26fa27ad` (2026-12-11T13:49Z) | none |
| Gateway `GET https://noema.guru/version` | Worker `d841ac46`, `official_client` `noema-client==0.3.7`, `specs_git` `9ab9887a` | — |

`OBSERVED`: `gh repo list Zero-State-LLC --limit 200` lists 74 repos. The Noema suite is Noema-Orin, Noema-Specs, Noema and noema-client; their shared `.agents/machine.py` names exactly these four as `CORE_REPOS`. A GitHub code search for "Noema-Orin" across the org found references only in those four repos. Homer, agent-context and JChain returned none. Code search covers default branches only and can lag, so a reference added in the last few hours could be missing (`NOT_COMPUTABLE` beyond that).

## Summary

- **Highest risk.** The adapter and FACTS.md copy engine rules from Noema source files without a commit pin, and the engine has changed under three of them (row 1). Noema #990 (2026-11-30) made REFINE spend exactly SOUND lots and made refused commands return the Player's holdings. FACTS.md:44–45 and the D-102 docstring still describe the old engine.
- **CI and production disagree on the client.** The manual route-candidate gate qualifies against noema-client 0.3.6, but the Orin has run 0.3.7 since D-152 (row 2).
- **The Specs source pin is 124 commits old.** That is `619d0674`, from 2026-10-31. It is used in docs and is also stamped into every receipt by `receipts.py` (rows 3 and 4). The spec text it links to still calls the Spark writer conflict open, though ADR-013 resolved it.
- **Other repos pin Noema-Orin at old commits.** Specs is 48 commits behind; Noema and noema-client are 126 behind. Their notes describe an Orin state that is a week old (rows 5 and 7).
- **Current and in step.** The GLOSSARY pin (`e42851f6`) and the noema-client CI pin (`7c9cae9e`, 0.3.7) are current. Every referenced ADR, RFC and OD id still exists. The shared `.agents` tooling is byte-identical in all four repos.

## Findings, ranked by risk

Risk means the chance that the drift changes what Noema-Orin does or claims, weighted by how much harm that would do. Live behaviour ranks above CI qualification, CI above evidence, and evidence above prose. Notes after the table give the detail for each row.

| # | Risk | What | Where (file:line) | Pinned value | Upstream now | Impact | Suggested fix |
|---|---|---|---|---|---|---|---|
| 1 | High | Engine rules copied into the adapter and FACTS.md | `src/noema_orin/orin_adapter.py:2274`, `:2297`, `:2333-2372`, `:2437`; `src/noema_orin/roles.py:39`; `src/noema_orin/rsi.py:19`; `FACTS.md:16`, `:44`, `:45` | No pin: Noema file names only. Written 2026-11-28 (D-100, D-102) against an engine no later than `b0601c5e` | `acfac76f`: since 2026-11-28, `world-actions.ts` has 15 commits, `lots.ts` 2, `cargo.ts` 1, `deep-time.ts` 2 and `transport.ts` 0 (`OBSERVED`). REFINE now spends exactly SOUND, and refused commands carry the Player's holdings (Noema #990) (`OBSERVED`) | FACTS.md:44–45 and the D-102 docstring are now false (`OBSERVED`). The filters stay safe but may hide valid REFINEs when items sit in the hold (`INFERRED`) | Re-read the five engine files at `acfac76f`. Correct FACTS.md:44–45 and the D-102 docstring. Add the engine commit to each copied rule's comment. Decide whether the D-100/D-102 filters are still needed |
| 2 | High | Client version used by the route-candidate gate | `.github/workflows/route-candidate.yml:34-35`, `:49`, `:59`, `:92`; `pyproject.toml:11` | `f211ef04` = v0.3.6. The comment says 0.3.6 "is the client on the Orin". The pyproject floor is `>=0.3.6` | The Orin runs 0.3.7 since D-152 (2026-12-11, `OBSERVED` in this repo's receipt). `ci.yml` and the Gateway use 0.3.7 (`OBSERVED`) | A dispatched route-candidate run qualifies a candidate on a client that production no longer runs (`INFERRED`) | Move the gate to `7c9cae9e` (v0.3.7) and fix the comment. Raise the pyproject floor to 0.3.7 only if 0.3.6 support is dropped |
| 3 | Medium | Specs source pin, docs | `SPEC.md:3`, `:38`, `:59-65`; `README.md:22`; `SPEC-FOUNDATION.md:3`; `SPEC-T4A.md:24`, `:42`; `SPEC-T5A.md:3` | Noema-Specs `619d0674` (2026-10-31) | `4268334b`, 124 commits ahead, 247 files changed (`OBSERVED`). Seven of the nine linked files changed (note 3) | Readers who follow the links get pre-ADR-013 spec 014 text ("SPEC DEFECT (open)") and a PSR-1 client pin of 0.1.21. AGENTS.md and DECISIONS.md G-001 say otherwise (`OBSERVED`) | Owner's choice: keep `619d0674` as the historical approval pin and add one line saying so, pointing to ADR-013 and ADR-015; or move the links to a reviewed Specs commit |
| 4 | Medium | Specs source pin in code and receipts | `src/noema_orin/receipts.py:3` (`SOURCE_SHA`); `tests/test_receipts.py:14`; `tests/test_preflight.py:333`; `tests/test_spec_contract.py:25`; `tests_optional/test_official_client.py:83`; `.github/workflows/ci.yml:95`, `:142` | `619d0674` | `4268334b` (`OBSERVED`) | Every runner receipt records `source_sha` = a Specs commit 124 commits old. A reader may take that as current alignment (`INFERRED`). Changing it changes the receipt contract and the tests (`OBSERVED`) | Owner decision: freeze it (as D-082 froze `BLOCKED_SPEC_DEFECT`) and document that, or bump it in one PR with its tests and CI fixtures |
| 5 | Medium | Specs' pin of Noema-Orin (reverse direction) | Noema-Specs `docs/handoff/NEXT.md:1-5`, `:10` | Orin `0775c3e` (2026-12-08). The note says the Orin runs 0.3.6 and `1114be6`. The release set lists Orin `5787cfc` | Orin `main` is `7a56f89`, 48 commits after `0775c3e`. 29 files under `src/`, `deploy/`, `.github/` and `pyproject.toml` changed (+2,449/−186) (`OBSERVED`). The Orin runs 0.3.7 on `2a64f33`, whose `src/` matches `main` (`OBSERVED`) | Specs' record of Orin state is three days stale (`OBSERVED`). No contract depends on it (`INFERRED`) | Specs PR, which needs the owner's yes: re-pin Noema-Orin to `7a56f89` and update the live line to 0.3.7 / `2a64f33` |
| 6 | Medium | Specs cites Orin #336 and #337 as open bounded work | Noema-Specs `docs/adr/0015-…md:17`, `:52-56`; `docs/POPULATION-AND-STUDY-READINESS.md:97`; `docs/evidence/INTERNAL-V10-ACCEPTANCE-2026-12-06.md:64`. Orin `docs/handoff/NEXT.md:17`, `:110`, `:121` | Open | #336 is CLOSED `NOT_PLANNED` (2026-12-09T05:54Z). #337 is CLOSED `COMPLETED` (2026-12-09T04:40Z), closed by hand with no linked commit (`OBSERVED`) | Orin's NEXT.md still plans #337's native run, and D-140 says #337 closes only after that run. The issue state contradicts this repo's plan (`OBSERVED`). Whether the close was intended is `NOT_COMPUTABLE` | Owner confirms #337: reopen it until the native run, or record why it closed. Then tell Specs (needs approval) |
| 7 | Low | Noema and noema-client handoffs pin Noema-Orin | Noema `docs/handoff/NEXT.md:433`; `docs/handoff/WATCH-VISUAL-EXCELLENCE.md:16`; noema-client `docs/handoff/NEXT.md:7-8`, `:28` | Orin `ba83743` (2026-12-02) and `39dad7b` (2026-12-03). The notes say "0.3.3 canary" and "production SDK 0.2.0" | Orin `7a56f89`, 126 and 120 commits later (`OBSERVED`) | Stale prose only. Nothing in those repos computes from these pins (`INFERRED`) | Refresh on each repo's next handoff, with approval |
| 8 | Low | Vendored Pocock procedures (the 27 that `docs.py` counts) | `skills-lock.json`; `.hermes/skills/*`; `.agents/procedures.json` "vendored" | `mattpocock/skills`, vendored 2026-10-31 (`3812866`), pinned by `computedHash` | `26fa27ad`, 53 upstream commits since. 16 of 27 skills differ, 11 are identical (`OBSERVED`, note 8) | Agents read 6-week-old procedure text. No runtime effect (`INFERRED`). `docs.py check` compares names only, not hashes (`OBSERVED`) | Owner's choice: refresh all 27 in one PR, or keep the snapshot. Teach `docs.py` to verify `computedHash` either way |
| 9 | Low | Two ADRs numbered 0002 | `src/noema_orin/agenda.py:5`, `transitions.py:15`, `consequence.py:8`; `docs/DASHBOARD.md:19`; `SPEC-DASHBOARD.md:36`; `DECISIONS.md:276`, `:283`, `:295`; `execplan/03-role-depth-and-orin-gpu.md:11` | Bare `ADR-0002` (meaning Specs' private-cognition ADR) | Orin's own `docs/adr/0002-v1-cognition-and-scheduler.md` uses the same number. ADR-0001 collides the same way (`OBSERVED`) | A reader resolving a bare `ADR-0002` inside this repo lands on the wrong document (`INFERRED`). Orin's ADR 0002 already warns about this in its own text (`OBSERVED`) | Write `Noema-Specs ADR-0002` at the bare references, or give Orin ADRs a prefix |
| 10 | Low | "Steward" means two things | Orin: `DECISIONS.md:196`, `:679`; `docs/agency/phase2/INSTITUTION.md:40`; `run_steward_playbook` and `configure_steward` in `src/` | Orin: an in-world role (Civic Steward charter, steward playbook) | Specs GLOSSARY: "Steward" is the Zero-State human release authority. Specs RFC-0144 also uses an in-world `steward_id` (`OBSERVED`) | 32 capitalised "Steward" hits in Orin (`OBSERVED`). This may confuse "Steward sign-off" in evidence (`SPECULATIVE`) | Add a local GLOSSARY.md entry: "Civic Steward (role) is not the Specs Steward" |
| 11 | Low | Controller processes named "player" | `noema-player@mXX` units and `~/noema-players/`: 401 and 236 hits in 46 and 74 files | Unit and path names | Specs GLOSSARY: a Controller is never a Player, and "Agent" should not name the Controller process (`OBSERVED`) | Naming only. Renaming units would be a live change (`INFERRED`) | Add a GLOSSARY.md note that `noema-player@` is a Controller unit. No rename |
| 12 | Low | Offline refusal code names a resolved defect | `src/noema_orin/profiles.py:14`; `src/noema_orin/receipts.py:4`; `DECISIONS.md:311` | `BLOCKED_SPEC_DEFECT` | Specs `current-state.v1.yaml`: the spec 014 defect is "resolved by scoping (ADR-013)". The blocker is now unreachable hardware (`OBSERVED`) | D-082 froze the code on purpose, so this is known (`OBSERVED`). The name misleads new readers (`INFERRED`) | Keep it. If the receipt contract is ever versioned, add a hardware-unreachable code |
| 13 | Low | FACTS.md client line | `FACTS.md:33` | "Orin venv runs noema-client 0.3.6 … install waits for the next deploy" | 0.3.7 is installed on all seven Controllers (D-152, 2026-12-11) (`OBSERVED` in this repo) | FACTS.md is read before deploying, and its rollback sentence now points one version back (`INFERRED`) | Update the line to 0.3.7 with D-152, and name 0.3.6 as the rollback |
| 14 | Low | README client pin | `README.md:14`, `:53` | v0.3.2 (`d64f7cdf`) | v0.3.7 (`7c9cae9e`), used by CI and the Orin (`OBSERVED`) | Prose only (`INFERRED`) | Update both lines to v0.3.7 and D-152 |
| 15 | Low | Noema WATCH projector link | `docs/WATCH-RESIDENT-OUTCOMES.md:22` | Noema `92a6dd99` `workers/noema/src/watch-live.ts` | `acfac76f` is 73 commits later. The file changed in #1089 (resident bindings), #1127 and #1151 (appearance) (`OBSERVED`) | The doc asks for a snapshot "at the corresponding revision", so the old pin is deliberate (`INFERRED`) | Re-pin when WATCH qualification next runs |
| 16 | Low | RFC-0145 called Draft | `docs/agency/civilization/SPEC.md:3`; `docs/agency/civilization/DELIVERY.md:9`; `DECISIONS.md:699` | "Draft RFC0145", "candidate RFC0145" | RFC-0145 is Accepted in the Specs RFC index (`OBSERVED`) | Historical text. Spelled `RFC0145`, so a search for `RFC-0145` misses it (`OBSERVED`) | Leave the history. Add "(since Accepted)" where a current doc cites it |
| 17 | Low | RFC-0141 pins client v0.2.0 alignment | `README.md:14` (cites RFC-0141 for `ClientPolicy`) | RFC-0141, Accepted: "official client v0.2.0 alignment" | No superseding RFC found. Orin runs 0.3.7 (`OBSERVED`) | CI passes on 0.3.7, so the policy shape still works (`INFERRED`). Whether Specs means RFC-0141 to cover 0.3.x is `NOT_COMPUTABLE` | None now. Ask Specs only if a policy field changes |
| 18 | Low | Local Mac drift | `$HOME/.jcode/scratch/wt/client` (outside the repo); `/Users/appliedalchemylabs/Noema-Orin` (main checkout) | Client 0.2.0 (`89a1fca`, 2026-11-26). Main checkout at `09e9654`, with GLOSSARY pin `619d0674` | CI uses 0.3.7 (`OBSERVED`). The main checkout is 131 commits behind `origin/main`. It has an uncommitted 28-line deletion of AGENTS.md's generated workflow block (`OBSERVED`) | The client-backed local suite fails on this Mac (`OBSERVED` earlier today, per the brief). An agent reading the main checkout sees a stale GLOSSARY pin and no workflow block (`OBSERVED`) | Owner: move the scratch client to v0.3.7 for the local review gate, and decide what to do with the main checkout's edits. Left untouched here |
| 19 | None | GLOSSARY pin | `AGENTS.md:3`; `GLOSSARY.md:3` | Noema-Specs `e42851f6` (since Orin #441) | `4268334b`, 1 commit ahead, touching only `docs/handoff/NEXT.md`. GLOSSARY.md has not changed since `b3927767` (2026-12-01) (`OBSERVED`) | Current. The brief's `619d0674` is the main checkout's value, not `origin/main`'s (`OBSERVED`) | None |
| 20 | None | noema-client pins in CI and code | `.github/workflows/ci.yml:178-198`, `:214-239`, `:273-282`; `src/noema_orin/official_client.py:16`; `src/noema_orin/official_isolated.py:19` | `7c9cae9e` (v0.3.7). Supported versions are 0.3.2 to 0.3.7 | Client `main` = `v0.3.7` = PyPI = Gateway `official_client` = Specs `official_client_pin` (`OBSERVED`) | In step | None |
| 21 | None | Gateway and Specs alignment | `docs/handoff/NEXT.md` cross-repo section | — | `/version` `specs_git` `9ab9887a` = Specs `production_implements_specs`. It is 6 commits behind Specs `main`, and those commits are pin syncs, handoffs and the Draft RFC-0151 and RFC-0152 (`OBSERVED`). Orin's tests use world `world.perihelion-reach-3`, which matches `/version` (`OBSERVED`) | No contract Orin uses changed (`INFERRED`) | None |
| 22 | None | Referenced ADR, RFC and OD ids, and shared tooling | `AGENTS.md:7`; `DECISIONS.md:25`, `:307-311`; the RFC, ADR and OD references across the repo; `.agents/machine.py`; `.agents/docs.py` | ADR-013, ADR-014, ADR-015, ADR-0002, ADR-0012; 23 RFC ids; OD-01 to OD-11; D-082 (Orin's own) | Each exists in Specs `main`. ADR-013, ADR-015 and ADR-0002 are unchanged since Orin cited them. Statuses are as Orin describes them: RFC-0128 Review, RFC-0151 and RFC-0152 Draft. `machine.py` and `docs.py` are byte-identical in all four repos (`OBSERVED`) | In step | None |

## Notes

**1. Engine rules copied into the adapter and FACTS.md.**
- `OBSERVED` in Noema source at `acfac76f`:
  - **REFINE.** It now consumes `{ exactGrade: "SOUND" }` (`world-actions.ts:6164`). Noema #990 (`1d8b3f61`, 2026-11-30) tests that it refuses to substitute REFINED.
  - **Occupied cargo.** It now excludes item bulk (`occupiedCargoExcludingItems`), and capacity is `effectiveStorageCapacity`.
  - **WAIT fuel.** `applyCargoFuel` now subtracts item bulk (`cargo.ts:51-62`, `8f3c265c`, 2026-12-03).
  - **Refused commands.** Since #990, `failedAction` observations carry `inventory`, `equipment`, `material_lots` and `lot_lines`. Bare `fail` paths, including some material refusals, still return no observation.
  - **Unchanged.** `harvestGrade`, the 40-cycle fossilization rule and `transport.ts`.
- `OBSERVED` in this repo: FACTS.md:44 says REFINE "spends SOUND-or-better (REFINED too)", and FACTS.md:45 says a refused command's observation has no `material_lots`, `inventory` or `equipment`. Both are now false for `failedAction` refusals. The `_refine_has_sound` docstring (orin_adapter.py:2335-2347) gives the same old reasoning.
- `INFERRED`:
  - **Still safe.** `_refine_has_sound` counts only SOUND units, so it is at least as strict as the engine, and the REFINED-for-REFINED loss it guards against can no longer happen.
  - **Where it diverges.** The hard-coded hold of 16 and the "keep it on offer when equipment is present" shortcut no longer match the engine's capacity rule. The filter can hide a valid REFINE, or leave one the engine refuses, when portable items sit in the hold.
  - **Which way it fails.** A refused command, not a loss.

**3. Specs files linked from SPEC.md, `619d0674` to `4268334b`.** `OBSERVED`:
- CONTEXT.md: the client repository is renamed to `Zero-State-LLC/noema-client`.
- GLOSSARY.md: adds StudyAdmin, Steward and Tier-3 Operator, and renames the client repository.
- spec 014: "SPEC DEFECT (open)" becomes "resolved by scoping (ADR-013)".
- `current-state.v1.yaml`: grows from about 25 KB to 33 KB. It now records `official_client_pin` `noema-client==0.3.7` and defers PSR-1 to after v1.0 (ADR-015).
- RFC-0116: the canonical repository is renamed.
- AGENT-HARNESS.md and OFFICIAL-AGENT-CLIENT.md: the hierarchy becomes `AGENT_PLAYER └── CONTROLLER`, and `observe_readonly` is added.
- PSR-1 contract: the client pin follows `current-state` (0.3.7), not 0.1.21, and PSR-1 becomes a deferred external-validation track.
- spec 014 `plan.md` and RFC-0114 are unchanged.
- `SPECULATIVE`: AGENT-HARNESS.md now draws an `AGENT_PLAYER` node and, a few lines later, still says "Do not create `AGENT_PLAYER`". That inconsistency is inside Specs; Orin uses "Agent Player" as Specs' CONTEXT.md does.

**8. Vendored procedures that differ from upstream `26fa27ad`.** `OBSERVED`, by git blob hash per file:
- **Differ (16).** ask-matt, code-review, domain-modeling (with its ADR and GLOSSARY formats), grilling, handoff, implement, implement-spec, improve-codebase-architecture, prototype, retro, setup-matt-pocock-skills, tdd, teach, to-tickets, wayfinder and wizard.
- **Identical (11).** codebase-design, diagnosing-bugs, grill-me, grill-with-docs, pr, research, to-questionnaire, to-spec, triage, wait-what and writing-for-agents.
- **Not checked.** The lock's `computedHash` algorithm could not be reproduced here (`NOT_COMPUTABLE`), so the local files were compared with upstream directly.

## What was not checked

- **The Orin itself.** It was not read over ssh for this report. Live versions come from this repo's own receipts (D-152, D-156), not from the device (`NOT_COMPUTABLE` today).
- **Other branches and open pull requests in the sibling repos.** Only default branches were compared.
- **The private Worker `noema-orin-memory` (`cloud/memory-sync`).** It deploys with `wrangler@latest`, which is an unpinned outside tool, not a Noema repo. It is out of scope here.

## Fixes, in the order suggested

None of these was done in the report's own pass. Each item says when it was done since.
1. **Row 1.** Re-read the five engine files, correct FACTS.md:44–45 and the D-102 docstring, add engine commit pins to the copied rules, and decide on the REFINE and CONVERT filters. **Done in source (D-160):**
   - Every copied rule is in `engine_rules.py`, pinned to `acfac76f`.
   - The REFINE and CONVERT filters are retired, because the engine's `available` is now exact.
   - FACTS.md:16, :44 and :45 are corrected.
   - Deploying it waits for a gap between measurement windows.
2. **Row 2.** Move `route-candidate.yml` to v0.3.7. **Done (D-159):** it pins `7c9cae9e`, and `tests/test_ci_workflow.py` now holds both workflows to one pin.
3. **Row 6.** Confirm #337's state. **Done (D-159):** #337 was auto-closed by a keyword in #456's body and is reopened. Specs' citation of #336 as open is unchanged; changing it needs the owner's approval to post there.
4. **Rows 13 and 14.** Fix FACTS.md:33 and the README client lines. **Done (D-159).**
5. **Rows 3 and 4.** Decide whether `619d0674` is a frozen historical pin or a tracking pin, and say so in SPEC.md and `receipts.py`. **Done (D-161):** the owner chose to freeze and label it. SPEC.md, the README and `receipts.py` say so, and receipts are unchanged.
6. **Rows 9, 10 and 11.** Glossary and ADR-name hygiene in this repo.
7. **Rows 5 and 7.** Re-pin Noema-Orin in Specs, Noema and noema-client. This needs the owner's approval to post in those repos.
8. **Row 8.** Refresh or freeze the vendored procedures, and add hash checking to `docs.py`.
9. **Row 18.** Local Mac hygiene, for the owner.
