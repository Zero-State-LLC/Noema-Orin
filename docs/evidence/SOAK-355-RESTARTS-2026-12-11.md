# Two restarts in the #355 soak, and the Mac-to-Orin cable (2026-12-11)

**Class: TELEMETRY.** Read-only on the Orin at 2026-12-12T02:25Z, counts and stack frames only: no log message, row or prompt. Each fact is `OBSERVED` unless marked.

## What happened

Two units restarted after reading 6 (21:15:55Z). At reading 6 every unit had `NRestarts=0`.

| Unit | Exited (UTC) | Exit | Restarted (UTC) | `NRestarts` now |
|---|---|---|---|---|
| `noema-maint-patrol` | 21:55:22Z | status 1 | 21:56:23Z | 1 |
| `noema-player@m06` | 22:05:17Z | status 1 | 22:05:47Z | 1 |

The other five units are active with `NRestarts=0`.

## The Tracebacks since mark 0

The runbook's shape count ([V1-FLAG-WINDOWS.md](../handoff/V1-FLAG-WINDOWS.md#telling-a-network-drop-from-a-raise)) against `~/backups/soak-355-r2/log-marks` gives 48:

| Unit | 1011 keepalive drops | Other |
|---|---|---|
| m01 | 6 | 0 |
| m02 | 5 | 0 |
| m03 | 10 | 0 |
| m04 | 4 | 0 |
| m05 | 10 | 0 |
| m06 | 7 | 1 `http.client.IncompleteRead` |
| maint-patrol | 4 | 1 `http.client.IncompleteRead` |

At reading 6 there were 25, all keepalive drops. By the runbook, the two `IncompleteRead`s are raises.

## The Wi-Fi at the time

From the system journal (`wpa_supplicant`, `NetworkManager`), 21:00Z to 22:30Z:

| Time (UTC) | Event |
|---|---|
| 21:50:47Z | Band move to 2412 MHz |
| 21:55:54Z | Band move back to 5260 MHz |
| 22:05:26Z | Band move to 2412 MHz, with a disconnect |
| 22:05:31Z | Reconnected on 2412 MHz |
| 22:06:03Z | Band move back to 5260 MHz |

- **maint-patrol raised** at 21:55:22Z, while the Orin was on 2.4 GHz.
- **m06 raised** at 22:05:17Z, 9 s before the logged disconnect. The link was failing before the journal recorded it (`INFERRED`).

## Why a network blip ended the process

Both stacks are the same (module, line and function only):

```
noema_orin/players.py:438 in _run_player
noema_client/client.py:824 in play
noema_client/runner.py:274 in turn
noema_client/transport.py:347 in send_command
noema_client/transport.py:272 in call_http
noema_client/transport.py:100 in default_http
http/client.py:650 in _safe_read
```

1. **The turn's command went over HTTP.** The response body was cut off, and `resp.read()` raised `IncompleteRead`.
2. **noema-client 0.3.7 did not retry it.** `send_command` retries only `TimeoutError`, `URLError`, `ConnectionError` and `OSError`. `IncompleteRead` is an `http.client.HTTPException`, which is none of those.
3. **Our session loop did not catch it.** `_run_player` treats `ConnectionError`, `EOFError`, `OSError` and retryable websocket errors as a transport drop: it ends the session, waits one cooldown and reconnects. It re-raised everything else, so the process exited with status 1 and systemd restarted it.

**The fix (D-164, in source).** `_run_player` now also treats `http.client.HTTPException` as a transport drop. A cut-off response ends the session, and the loop reconnects without a restart. A bug in our own code still raises. It reaches the Orin with the next deploy.

**The deeper fix is in noema-client, not built.** `send_command` could retry an `HTTPException` within the turn under the same request id and idempotency key, as it does for timeouts. That is a change in another repository.

## The Mac-to-Orin cable (#470)

The owner plugged an Ethernet cable from the Mac into the Orin at 02:24:27Z.

- **On the Orin.** `enP8p1s0` has link at 1000 Mbit/s and an IPv6 link-local address. NetworkManager's `Wired connection 1` asks for DHCP every 45 s and gets no answer.
- **On the Mac.** The cable is on `en7`, a USB Ethernet adapter, with only a self-assigned address. Internet Sharing is off, so nothing on this link hands out addresses.
- **The fleet's route is unchanged.** Both IPv4 and IPv6 default routes are still `wlP1p1s0`, metric 600. Nothing in the soak's window changed.
- **What the cable does give.** A direct management path that does not need the Wi-Fi. A ping over it took 0.9 ms, and ssh worked, checked against the Orin's known host key:
  ```bash
  ssh -6 -o HostKeyAlias=linux.local scrimshawlife@fe80::3456:cb36:e49:a82c%en7
  ```
  The `%en7` part names the Mac's port and changes if the adapter moves.
- **What it does not do.** The fleet still reaches the Gateway over Wi-Fi. To take the fleet off Wi-Fi, the cable would go to the router or a switch on it. NetworkManager would then prefer it (metric 100 over 600) and keep Wi-Fi as the fallback. That reverses "Keep Wi-Fi" (D-148), so it is the owner's call. It also changes the fleet's route, so it waits until the soak's last reading is taken.
