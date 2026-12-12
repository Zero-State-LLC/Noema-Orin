# The Mac-to-Orin cable is set up (D-166, 2026-12-12)

**Class: TELEMETRY.** The owner approved the change: "Yes, set it up". It ran after the #355 soak's last reading: `report-7.json` was written at 03:57:33Z, and the change came at 04:08:48Z. Each fact is `OBSERVED` unless marked.

## On the Orin

`Wired connection 1` (`enP8p1s0`), set with `sudo -n nmcli connection modify` and then `up`:

| | Before (04:08:36Z) | After (04:08:48Z) |
|---|---|---|
| `ipv4.method` | `auto` (DHCP, no answer on this link) | `disabled` |
| `ipv6.method` | `auto` | `link-local` |
| Device state | `connecting (getting IP configuration)` | `connected` |
| Link-local address | `fe80::3456:cb36:e49:a82c`, only during a DHCP attempt | `fe80::3456:cb36:e49:a82c`, kept |
| IPv4 default route | `wlP1p1s0`, metric 600 | unchanged |
| IPv6 default route | `wlP1p1s0`, metric 600 | unchanged |
| Route to an outside address | via `wlP1p1s0` | unchanged |
| Units | all active; `NRestarts` 1 for m06 and maint-patrol, 0 for the rest | unchanged |

- **The fleet is unaffected.** It still reaches the Gateway over Wi-Fi (D-148).
- **The link has stopped cycling.** Before the change, NetworkManager asked for DHCP, waited 45 s and dropped the address. From the change through the recheck at 04:10:10Z, it logged no DHCP attempt and no state change on `enP8p1s0`.

## On the Mac

`~/.ssh/config` was backed up to `~/.ssh/config.bak-2026-12-12`. This is the owner's machine, not this repository. A block placed before `Host orin`:

```
Match originalhost orin exec "/usr/bin/nc -z -G 1 fe80::3456:cb36:e49:a82c%%en7 22 >/dev/null 2>&1"
  ProxyCommand /usr/bin/nc fe80::3456:cb36:e49:a82c%%en7 22
  HostKeyAlias linux.local
```

There is also a new `Host orin-wifi`: `linux.local` with `AddressFamily inet`. The cable carries no IPv4, so that alias always takes the Wi-Fi.

**Which path each command takes**, read from `SSH_CONNECTION` on the Orin:

| Command | Path | Client address |
|---|---|---|
| `ssh orin` | the cable | `fe80::1480:f15e:706a:f68d` |
| `ssh -4 orin` | the cable (through `ProxyCommand`) | `fe80::1480:f15e:706a:f68d` |
| `ssh orin-wifi` | Wi-Fi | `192.168.1.66` |

**Falling back to Wi-Fi.** When the cable does not answer, the `nc` test fails within about 1 s and `orin` uses `linux.local` as before. A test with the check pointed at a closed port connected about 1 s later.
- `linux.local` now also resolves, by mDNS, to the cable's link-local address, so a plain `linux.local` connection may take the cable.
- `orin-wifi` is pinned to IPv4 for that reason.

## Speed

| | The cable | Wi-Fi |
|---|---|---|
| Ping, 5 packets: min / avg / max | 0.55 / 0.84 / 1.16 ms | 4.7 / 17.3 / 61.3 ms |
| Through ssh, zeros to `/dev/null` | 500 MB in 5.1 s: 97.8 MB/s | 50 MB in 1.5 s: 32.6 MB/s |

The Wi-Fi run was kept short because the fleet shares that link. Its time includes ssh's connection setup, so 32.6 MB/s understates Wi-Fi somewhat.

## Limits

- **Port names.** `%en7` is the Mac's name for the USB adapter. If the adapter moves to another port and takes another name, the block's test fails and `ssh orin` falls back to Wi-Fi. Then update the two `%en7` in `~/.ssh/config`.
- **The address.** `fe80::3456:cb36:e49:a82c` is NetworkManager's stable link-local address for this profile.
- **Undo.**
  - On the Mac: `cp -p ~/.ssh/config.bak-2026-12-12 ~/.ssh/config`.
  - On the Orin: `sudo nmcli connection modify "Wired connection 1" ipv4.method auto ipv6.method auto`.
