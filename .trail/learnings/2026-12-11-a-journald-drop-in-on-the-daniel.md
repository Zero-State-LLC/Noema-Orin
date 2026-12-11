---
title: "A journald drop-in on the Orin must sort after rsyslog's, or the journal keeps copying to syslog"
author: Daniel
date: 2026-12-11
branch: docs/deploy-f32200e
id: l-e99ef3ef
scope: repo
status: active
src: agent
touches:
  - DECISIONS.md
  - docs/handoff/CW3-AND-DEPLOY-WINDOWS.md
  - docs/handoff/NEXT.md
---

## Decided
The Orin's journald drop-in is `/etc/systemd/journald.conf.d/zz-noema.conf` (Storage=persistent, ForwardToSyslog=no). The `zz-` prefix is required.

## Tried and ruled out
`noema.conf`, as the runbook first had it. rsyslog ships `/usr/lib/systemd/journald.conf.d/syslog.conf` with `ForwardToSyslog=yes`, and journald applies drop-ins in filename order across /etc, /run and /usr/lib. So `syslog.conf` came after `noema.conf` and won, and syslog kept growing at the old rate (233 KB a minute) after the restart.

## Watch out
- Check the effective value with `systemd-analyze cat-config systemd/journald.conf | grep '^ForwardToSyslog' | tail -1`, not by reading your own file.
- The 1,400-lines-a-minute flood tagged `llama-server` is `noema-embed-server`'s, not `noema-llama-server`'s: both run the same binary under the same syslog identifier. Tell them apart by `_SYSTEMD_USER_UNIT`, never by `-t llama-server`.

In the code: docs/handoff/CW3-AND-DEPLOY-WINDOWS.md step 2d, D-152.
