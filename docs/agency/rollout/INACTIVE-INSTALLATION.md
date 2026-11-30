# Isolated inactive m03 installation

Status: **INSTALLED_INACTIVE**, not activation authority. Operator approval:
2026-11-30T22:01:57.303Z, specifically a reversible isolated m03 installation
without a service restart or activation. Tracking: Orin #322, child of #310.

## Exact installed artifacts

A new mode-0700 directory, `~/noema-inactive-m03-THY3CMwG`, contains its own
`.venv`, wheel copies, empty acceptance HOME and temporary directory. No service
selects this environment. The existing `~/noema-players/.venv` was not replaced.
The host is Linux aarch64 with Python 3.12.3. No private configuration, credential
or cognition files were inspected or copied.

| Distribution | Source pin | Wheel SHA-256 |
| --- | --- | --- |
| noema-orin 0.0.1 | `7da7bcc8752c65a9a2e9cd232a91b52b6e1f67e7` | `cb14c852ffc33d80a14111ce2b9d77f0330c15d7678b77ded3c91fabf1855a41` |
| noema-client 0.3.0, published wheel | `9a8ba2818407082376ebeee7156318972cc7bfe9` | `9cb416d074d110c553777d912ccbe9a6b80cafe23d7150c2fa5efafca873232e` |

The Orin source equals the reviewed rollout tree merged in PR #314. Newer
unrelated offline metrics at main `509ced1`, dependency recovery `51da406` and
hosted-contract reporting `ea308a5` are deliberately not in this installed
artifact. All upstream runtime source is preserved in the source PR's normal
main-line reconciliation. The SDK wheel is the public artifact, not a locally rebuilt
wheel. Before transfer, every package member matched its pinned git source:
73 Orin members and 29 SDK members. Host wheel hashes matched before install.
A public installation-artifact lock is labelled `NOT_ACTIVATION_AUTHORITY`,
SHA-256 `fba3bc5b5938bc07bda913fe1603cf03b27d8110e685ef64d57eb998080c908a`.
It is not an activation manifest. No missing private migration/configuration
hashes were invented to pass that separate validator.

## Commands and actual installed acceptance

Only the new private directory was written. A fresh system-Python venv was
created using `python3 -I -m venv --copies`. Installation used the two local
wheel files with a cleared environment and:

```sh
.venv/bin/python -I -m pip install --isolated --no-index --no-deps --no-cache-dir \
  wheels/noema_client-0.3.0-py3-none-any.whl \
  wheels/noema_orin-0.0.1-py3-none-any.whl
.venv/bin/python -I -m pip check
```

No registry request, dependency resolution, pip upgrade, running-environment
change or service mutation was involved. `pip check` reported no broken
requirements. The SDK core is dependency-free; optional WebSocket extras are
not installed or claimed qualified here.

The root executed [the installed-path verifier](../../../scripts/verify-inactive-installation.py)
with the candidate interpreter, `-I -B`, explicit candidate root and both exact
wheel hashes, from outside the checkout. At **22:07:36Z** it returned
`PASS INACTIVE_INSTALLATION`. It verifies:

- Exact venv/distribution/import paths and all installed wheel package members,
  including static assets. Metadata versions are 0.0.1 and 0.3.0.
- Real installed synthetic dry-run succeeds without a world or model backend.
  Missing profile and hosted-without-dry-run invocations refuse.
- Real `players --agency-phase2 --member m03` exits 4 before official-client
  import or private-root access, without creating the requested missing root.
- Child environments have disposable HOME/config/cache, network/socket and
  process-execution audit denial, bounded time/output and unchanged sandbox.

Verifier SHA-256:
`f9d018c234893838bf35504d68526ef106397149a3efa96808a04d47a2e7dc4f`.
Tests-first missing-implementation RED preceded implementation. Root reran all
**8 harness regressions**, zero skips, successfully before the host run. These
are harness controls, not eight live fleet campaigns. Before reconciliation
with later main `ea308a5`, the repository guard passed **961 tests with the SDK
(1 explicit skip)** and **961 without it (239 explicit skips)**, in 89.326 s and
29.258 s respectively. Scoped Ruff, agent/document machine checks and whitespace
checks pass. Fresh post-reconciliation owning checks and independent review are
required on the published PR head; their receipts belong on the PR, not in a
recursive documentation-only commit. None changes the installed artifact pin.

At **22:08:42Z**, the separate official-client `scripts/verify_installed.py`
also passed inside this same installed environment. It verified all 29 members
and exact wheel METADATA, safe CLI rejection, `AUTH_REQUIRED` for credential-free
read-only observation, `ADMIN_REQUIRED` for isolated binding, and an unchanged
disposable sandbox with socket operations denied. No observation was sent.

## Independent-review hardening

The 22:07 and 22:08 acceptance results above are initial checkpoints, not the
final verification receipt. Independent review identified two executable-cache
and metadata-path gaps in the SDK verifier, and an executable-cache and
write-time output-bound gap in the Orin verifier. These do not establish a
corrupt installation, but the original checks alone were insufficient proof.

Before repairing Orin acceptance, unchanged source `f9d018c2` reproduced four
assertion failures: unchecked-hash bytecode executed `stale` instead of verified
source, an extra installed asset was accepted, and both an external `.dist-info`
symlink and a symlinked METADATA file were accepted. A separate actual child
write regression reproduced `UNBOUNDED` output growth before the output repair.
All original eight tests remain unchanged. The repaired harness selects a fresh
bytecode-cache lookup namespace at interpreter startup, validates the actual
metadata directory/file before reading versions, compares exact installed
package-member sets, and imposes a non-increasable 16 KiB kernel file-size limit
on each child output sink while it runs. The existing 20-second child timeout
and post-read size checks remain. This helper is qualified on macOS and Linux,
not asserted portable to platforms without those POSIX resource controls.

The unchanged final focused suite passed **12 tests** on both native macOS and
Linux Python 3.12 with networking disabled. At **22:23:38Z**, the root reran the
final repaired helper against the same physical candidate and received
`PASS INACTIVE_INSTALLATION`. Final helper SHA-256:
`f8a7fe61da08934039e67e395958672a7a2b73e278fe3f11920dd72eb0cd2f9b`.
The repair changes verification helpers only. No wheel, installed package,
production service, private state or selection configuration is changed. The
companion repaired SDK check and unchanged-production receipt, followed by
complete owning checks and fresh independent review, are recorded on the source
PRs after the helper hashes are frozen.

## Production preservation and rollback

Immediately before installation and again at **22:07:59Z**, a restricted helper
read only public installed package source and systemd process metadata. The
complete before/after results were identical:

- All six residents remained active/running, with identical PIDs, restart counts,
  start times, unit fragment paths and drop-in path metadata.
- Production SDK remained **0.2.0** and Orin remained 0.0.1. Public package source
  hashes and import roots were identical. No resident executable uses the new
  candidate directory.
- No unit, environment, charter, private store, maintenance role or live dashboard
  was changed. No enrollment, ENTER, Gateway observation or world action occurred.

Detailed baselines remain private under the candidate's `verification/`, alongside
`installation-receipt.json`. Public evidence contains aggregate results only,
not credential/private-state digests. Rollback is **leave the candidate
unselected**. Nothing old was overwritten, so no restoration or deletion is
needed. This does not prove rollback of a future canonical world action.

## Remaining gates

Installation is complete, but the running fleet and dashboard still use the old
production environment. Do not describe this as a deployment or activation.
Before selecting any new environment: qualify the bounded live entrypoint,
trusted hardware/backend resource accounting and cancellation, authenticated
identity/private charter and migration review, named stop owner, exact candidate
manifest and reversible selection procedure. Then obtain **separate single-m03
canary activation approval**, evaluate actual outcomes, and separately decide any
widening. Live effectiveness and useful outcomes remain NOT_COMPUTABLE.
