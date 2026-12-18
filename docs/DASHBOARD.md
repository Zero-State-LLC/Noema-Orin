# Native Always-On Mission Control Dashboard (`D-077`)

`noema-dashboard.service` runs natively on the Jetson Orin Nano (`127.0.0.1:8787`, pure Python stdlib, `MemoryMax=96M`) and drives an attached always-on monitor via `deploy/jetson/noema-dashboard-kiosk.service`.

## Enable on Jetson Orin Nano

```bash
cp deploy/systemd/noema-dashboard.service ~/.config/systemd/user/
cp deploy/systemd/noema-player@.service ~/.config/systemd/user/
cp deploy/jetson/noema-dashboard-kiosk.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now noema-dashboard.service
systemctl --user enable --now noema-dashboard-kiosk.service
```

## Optional Auth & Remote Access

- **Dedicated attached monitor (default):** `noema-dashboard.service` binds strictly to `127.0.0.1:8787` with `NOEMA_DASHBOARD_ALLOW_LOCAL_CONTROL=1`, so the local monitor can view and run audited controls without exposing any LAN port.
- **LAN / Tailscale / Cloudflare Access:** Create `~/.config/noema-orin/dashboard.env` (`0600`) with distinct `NOEMA_DASHBOARD_READ_TOKEN` and `NOEMA_DASHBOARD_CONTROL_TOKEN` values before binding beyond loopback or pointing a `cloudflared` Zero Trust tunnel at `http://127.0.0.1:8787`. Never expose this dashboard publicly without authentication. Keep private cognition off public surfaces (`Noema-Specs ADR-0002`).
- **Sending the token (`D-127`):** API clients send `Authorization: Bearer <token>`. The browser UI keeps the token in a `noema_dash_token` cookie with `SameSite=Strict` for the SSE stream. The server no longer accepts `?token=`, because a query string leaks into history, logs and `Referer`.
- **Response headers (`D-127`):** every response carries a `Content-Security-Policy` (`default-src 'self'`, `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`. The dashboard cannot be framed. Hosted admin pages are reached by link-out, never embedded.

## Operator hub (T-10, `D-128`)

The **OPERATOR HUB** tab (kiosk slide 04) has two read-only cards, served from `GET /api/operator`, which needs the read token.

- **Hosted admin pages.** Links to `/admin`, `/admin#agent-watch`, `/connect` and `/watch`, plus `/admin/studies` when `NOEMA_DASHBOARD_ADMIN_STUDIES=1`.
  - Each link opens in a new tab (`target="_blank" rel="noopener noreferrer"`), and its full URL is shown as text for the kiosk.
  - Admin sign-in happens in that browser, on the operator's Mac. The Orin never frames, proxies or holds an Admin page or token (`D-010`).
- **Hosted health.** The daemon reads `/health`, `/ready`, `/version` and `/v1/watch/live` itself, and only these whitelisted scalar fields reach the page: status, env, world cycle and sequence, deployed version and similar. The result is labelled `TELEMETRY`.
  - Each fetch sends no credentials, does not follow redirects, and is capped at 64 KiB and 5 s. The result is cached for 60 s.
  - The browser never contacts the hosted origin, so the CSP stays `connect-src 'self'`.
- **Configuration** (all optional, in `dashboard.env`):

| Variable | Default | Effect |
|---|---|---|
| `NOEMA_DASHBOARD_PROFILE` | `hosted` | `offline-spark`, or any other value, shows no links and reads no hosted health. |
| `NOEMA_DASHBOARD_HOSTED_ORIGIN` | `https://noema.guru` | Must be a bare https origin; plain http only on loopback. An invalid value shows no links, with reason `INVALID_ORIGIN`. |
| `NOEMA_DASHBOARD_ADMIN_STUDIES` | off | `1` adds the `/admin/studies` link. |
| `NOEMA_DASHBOARD_HOSTED_HEALTH` | on | `0` turns the health fetch off. |

The dashboard exits promptly on SIGTERM. Before T-10 the signal handler deadlocked in `shutdown()`, and systemd had to wait out `TimeoutStopSec`.

## Alert banner levels

The banner reads `ALERTS (n)` and counts every alert that is not `expected`. It turns red when one of them is `crit`. The kiosk shows only the banner; the desktop view also lists the `expected` ones, muted. The 24 h digest (`metrics.py`) writes the alert lines and `dashboard/state.py` `classify_alerts` sets their levels:

| Level | Alerts |
|---|---|
| `crit` | `energy 0` streaks, tracebacks, a world `INCIDENT`, a failed or inactive infrastructure unit, RAM under 512 MiB |
| `warn` | sessions ended early, cost alarms, RAM under 1024 MiB, an `rsi_rollback` forced by a hard limit (`rejection_rate`, `zero_energy_streak`, `unequipped_broken_tool_turns`) or with no reason |
| `expected` | `idle_rate`, and an `rsi_rollback` for `fitness_regression` |

A `fitness_regression` rollback is the RSI ratchet working as designed: the candidate scored worse over its 3-session canary window, and the last good persona and knobs came back (`rsi.py`). On 2026-12-08 the fleet had 8 rollbacks and 68 promotions. No rollback is `crit`.

## Constitutional Guardrails

- All observation SQLite opens use `?mode=ro` so the dashboard never stalls an agent turn.
- Every control call passes strict unit/member/knob allowlists and logs a secret-free record to `~/noema-players/logs/dashboard-audit.jsonl`.
- No manual in-world command submission, no token/Admin JWT viewing or minting, and no `offline-spark` toggles (`G-001`).
