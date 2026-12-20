# Design decisions

## 1. Use `gsm-sip-bridge` for VoWiFi/IMS

- **Chosen:** upstream [gsm-sip-bridge](https://github.com/selvakn/gsm-sip-bridge)
  v8.29.0 (Docker image on Pi).
- **Why:** it already implements the hard parts for a Jio USIM: EAP-AKA/IMS-AKA
  over PC/SC, strongSwan ePDG tunnel, IMS SIP with Jio quirks (home-domain
  REGISTER, `respond_on_client`, SMS delivery reports, P-Access-Network-Info
  handling), media bridging, IMS SMS, and a management/SMS web UI.
- **Tradeoff:** depends on an external image and its pinned/`latest` tag;
  container must be privileged and use host networking. For reproducibility,
  pin a digest/tag in `start_container.sh` if you need stable upgrades.

## 2. Put the bridge on a Raspberry Pi instead of the ODU

- **Chosen:** Pi runs Docker workloads; ODU remains the 5G router + SIM holder.
- **Why:** the ODU has a single Cortex-A7, ~214 MiB RAM, read-only rootfs,
  QTI Linux 5.4, no host IMS client, and a production role (radio unit). It
  lacks a SIP stack and is tight on RAM/storage for a tunnel + PBX. The Pi has
  disk/RAM and a standard Debian/Docker environment.
- **Tradeoff:** the Pi depends on the ODU for network/internet and needs SSH
  access for the AT proxy. Mitigated with a locked AT proxy and graceful
  container handling; the ODU itself is untouched at runtime.

## 3. SIM access via PC/SC reader mode + AT proxy

- **Problem:** the SDX65 modem is integrated (not USB-enumerated), so the
  bridge cannot auto-detect `/dev/ttyUSB*`. The ODU's own software polls
  `/dev/smd11` through `atcli`; a persistent raw reader steals replies.
- **Chosen:** `at_proxy.py` creates a local PTY and serializes each AT request
  over SSH with the ODU's own `flock` lock. `vowifi-usim-bridge` speaks
  `AT+CSIM` over the PTY. `pcscd` + vsmartcard `vpcd` present a custom
  `Jio ODU SIM` reader; `pcsc_reader = true` with identity overrides. `[cs]
  enabled = false`.
- **Why:** no ODU-side daemon or persistent modem reader; works without USB
  enumeration; uses the existing vendor AT interface safely.
- **Tradeoff:** AT commands require SSH round-trips (LAN-local, low latency)
  and the ODU's periodic polling mandates locking. `AT+QCFG="ims"` is
  Quectel-specific and unsupported on this modem; using PC/SC avoids it.
- **Details that mattered:**
  - Upstream's `pcsc_reader` transport filters for reader name `Virtual PCD`;
    `vpcd.conf` renames it to `Jio ODU SIM`.
  - `supervise` does not spawn `vowifi-usim-bridge` in PC/SC mode, so
    `container_entry.sh` runs a standalone retry loop. Early attempts before
    `pcscd` binds port 15963 fail harmlessly and retry after 1 s.
  - `AT+CSIM` APDUs need a longer timeout (18 s) than normal AT commands
    (4.5 s).

## 4. Asterisk as the local PBX (not FreePBX, not built-in SIP server)

- **Chosen:** Asterisk 22 LTS in Docker, PJSIP endpoints `1001` (softphone)
  and `gsmbridge` (bridge trunk).
- **Why Asterisk:** user requirement was a self-hosted PBX; Asterisk is a
  complete SIP PBX with a tiny footprint and no PHP/MariaDB/Apache stack.
- **Why not FreePBX:** official FreePBX packages are amd64-only, and the ARM64
  installer targets Debian 12 (bookworm); the Pi runs Debian 13 (trixie).
  Asterisk gives the required SIP/PBX functionality directly. Tradeoff: no
  FreePBX web admin UI; configuration is text files.
- **Why not the bridge's built-in SIP server:** the built-in server is simpler
  (phone could register directly to `gsm-sip-bridge`), but Asterisk provides
  standard PBX features, dialplan control, and room for more extensions.
  Tradeoff: one more container and a trunk registration between services.
- **PJSIP gotcha:** AOR names must match REGISTER To-URI usernames; endpoint,
  auth, and AOR sections all use `[1001]` or `[gsmbridge]`. Mismatched section
  names caused contact/routing issues in setup.

## 5. ODU-side changes

- **C0 ACS off:** `Device.ManagementServer.EnableCWMP=0`; leave URL
  `https://0.0.0.0` and `PeriodicInformEnable=0` unchanged. Keeps ACS
  effectively unreachable without altering unrelated networking.
- **C1 APN2 enabled:** Enabled the existing `ims` APN with IPv4v6 and saved it.
  It was explored for the original ODU-side IMS design, but the final Pi ePDG
  architecture does not use APN2. It remains reversible and harmless
  (disconnected); revert if a minimal ODU config is preferred.
- No flash partition writes. Only CML config persistence changed. Both changes
  were verified against final ODU health (PS attached/registered, APN1
  connected, data working).

## 6. Deployment host choice: Pi vs WSL2

- **Chosen:** Pi as the production host.
- **Why:** WSL2 is a development environment, may be off when calls arrive,
  and its kernel may not provide XFRM/NET_NS features needed by strongSwan/
  the container. The Pi is always-on on the LAN and has host networking.
- **Tradeoff:** physical Pi power/availability is now part of the phone
  service; keep it powered and on Wi-Fi/Ethernet.

## 7. Privacy / public repository policy

- **Chosen:** strict placeholder-only templates + git-ignored generated
  configs, data, logs, backups.
- **Why:** public upload must never leak IMSI, IMEI, ICCID, MSISDN, MACs,
  device serial, passwords, local IPs/hostnames, SMS contents, or raw backups.
- **Tradeoff:** users must copy templates and fill placeholders; docs list
  every value and how to obtain it. Rotation is required if a generated file
  is ever committed accidentally.
