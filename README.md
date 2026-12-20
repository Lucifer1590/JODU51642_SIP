<p align="center">
  <img src="assets/educational-purpose-banner.svg" alt="For educational purposes only" width="100%">
</p>

# Jio ODU VoIP / SMS Bridge (`JODU51642`)

A self-hosted VoIP gateway for a **Jio AirFiber JODU51642 ODU**: keep the
factory ODU and USIM, and add a Raspberry Pi running
[gsm-sip-bridge](https://github.com/selvakn/gsm-sip-bridge) (VoWiFi/ePDG + IMS)
and [Asterisk 22](https://www.asterisk.org/) as the local SIP PBX. A PC
softphone registers to Asterisk and can place/receive calls and use SMS
through Jio's IMS core, without an external PBX or a second SIM.

This repository contains the complete sanitized deployment: configs,
Dockerfiles, systemd unit examples, scripts, documentation, and the
ODU-side reconnaissance notes. **No personal data, secrets, device-unique
identifiers, or raw backups are included.**

See [docs/privacy.md](docs/privacy.md) for the sanitization rules and the
placeholder list.

## Architecture

```mermaid
flowchart LR
    Phone["PC softphone (SIP 1001)"]
    PBX["Asterisk 22 PBX<br/>Docker, host network"]
    Bridge["gsm-sip-bridge 8.29.0<br/>Docker, host network"]
    Proxy["at_proxy.py<br/>PTY / ttyODU"]
    ODU["JODU51642 ODU<br/>/dev/smd11 AT port"]
    SIM[(USIM)]
    Jio["Jio ePDG / IMS"]

    Phone -->|"UDP 5060"| PBX
    PBX -->|"PJSIP trunk gsmbridge<br/>127.0.0.1:5060"| Bridge
    Bridge -->|"IKEv2 ePDG + IMS SIP<br/>Gm IPsec"| Jio
    Bridge -->|"PC/SC via vpcd:15963"| Proxy
    Proxy -->|"SSH + flock + atcli"| ODU
    ODU --- SIM
```

Detailed component diagrams, port map, and data flow are in
[docs/architecture.md](docs/architecture.md).

### Key pieces

| Component | Role |
|---|---|
| **ODU `JODU51642`** | 5G SA data router; its integrated modem exposes the USIM over AT (`/dev/smd11`). No host SIP client exists, so the Pi supplies one. |
| **`gsm-sip-bridge`** | Rust VoWiFi bridge: performs USIM EAP-AKA/IMS-AKA, builds the strongSwan ePDG tunnel, registers IMS SIP with Jio, bridges media (G.722/PCMU), handles SMS over IMS, and provides a management web UI. |
| **`vowifi-usim-bridge` + `pcscd`/`vpcd`** | Presents the ODU SIM as a PC/SC reader (`Jio ODU SIM 00 00`) inside the bridge container, forwarding `AT+CSIM` APDUs to the ODU. |
| **`at_proxy.py`** | Host-side PTY proxy that runs one locked `atcli` command per AT request on the ODU over SSH, avoiding collisions with the ODU's own periodic AT polling. |
| **Asterisk 22** | Local SIP PBX in Docker. Endpoint `1001` is the PC softphone; endpoint `gsmbridge` is the bridge's SIP trunk. Dialplan routes calls in both directions. |

## Quick start (on a Raspberry Pi)

Requirements: Raspberry Pi 3B+ / 4 / 5 (64-bit), Debian 12/13 or Raspberry Pi OS
64-bit, network access to the ODU's LAN address, and SSH root access to the ODU.

1. Install packages on the Pi:
   ```bash
   sudo apt-get update
   sudo apt-get install -y python3 openssh-client docker.io docker-cli ca-certificates
   ```
2. Copy `deploy/pi/` to `/opt/gsm-sip-bridge` (or any directory; scripts derive
   their own location; adjust the systemd example accordingly).
3. Create secrets/config from the templates:
   ```bash
   cd /opt/gsm-sip-bridge
   cp .env.example .env
   cp askpass.sh.example askpass.sh && chmod 700 askpass.sh
   cp config.toml.example config.toml
   cp asterisk/pjsip.conf.example asterisk/pjsip.conf
   ```
   Fill in the placeholders in `.env`, `askpass.sh`, `config.toml`, and
   `asterisk/pjsip.conf`. See [docs/configuration.md](docs/configuration.md).
4. Load XFRM modules and install the AT proxy service:
   ```bash
   sudo cp xfrm.conf /etc/modules-load.d/xfrm.conf
   sudo modprobe xfrm_user xfrm_interface
   sudo cp gsm-at-proxy.service.example /etc/systemd/system/gsm-at-proxy.service
   # edit the path in the unit if you did not deploy to /opt/gsm-sip-bridge
   sudo systemctl daemon-reload
   sudo systemctl enable --now gsm-at-proxy
   ```
5. Start Asterisk, then the bridge:
   ```bash
   ./start_asterisk.sh
   ./start_container.sh
   ```
   See [docs/deployment.md](docs/deployment.md) for the step-by-step sequence,
   the ODU-side choices, and how to avoid stale network namespaces.
6. Configure a softphone on a PC on the same LAN:
   - Server: `<PI_LAN_IP>`, port `5060`, UDP
   - Username/extension: `1001`
   - Password: the value you set for `PHONE_PASSWORD` / `pjsip.conf`
   - Codecs: G.722, PCMU/G.711u, PCMA/G.711a

### What works

- **Inbound calls** to the ODU's SIM number ring extension `1001`.
- **Outbound calls** from the softphone go through Asterisk → bridge → Jio
  IMS. Dialed Indian numbers are normalized to the 10-digit national form
  (`+91...`, `91...`, and 10-digit input all work). The shipped patched arm64
  bridge binary also answers Jio's setup-time SDP `UPDATE` so calls survive
  the callee answering (see [docs/troubleshooting.md](docs/troubleshooting.md)).
- **SMS over IMS** (send, receive, outbox history) and the web UI at
  `http://<PI_LAN_IP>:8080/`.
- **Prometheus metrics** at `http://<PI_LAN_IP>:9091/metrics`.

## Screenshots

<p align="center">
  <img src="docs/images/bridge-webui-overview.png" alt="Bridge Web UI — Overview" width="48%">
  <img src="docs/images/bridge-webui-calls.png" alt="Bridge Web UI — Calls" width="48%">
</p>

## Optional SMS notification API

The three services are independent: run only the bridge for SMS/web UI
operation, and start Asterisk only when you want SIP phones. The optional
SMS API is a third container (Python stdlib, no extra dependencies) that talks
to the bridge's local web UI API; it does not require Asterisk.

Requirements in `.env`: `WEBUI_PASSWORD` (already used by the bridge),
`SMS_API_KEY` (long random secret), and optionally `SMS_API_DEFAULT_TO`,
`SMS_API_COUNTRY_CODE`, `SMS_API_PORT`, `BRIDGE_WEBUI_URL`, `BRIDGE_LINE_ID`.
The bridge config must have `[webui].enabled = true` and `[sms].enabled = true`.

```bash
# On the Pi, after the bridge container is up
./start_sms_api.sh
curl -sS http://127.0.0.1:8090/health
```

Send an SMS (auth required; `X-API-Key` is also accepted):

```bash
curl -sS -X POST "http://<PI_LAN_IP>:${SMS_API_PORT:-8090}/sms" \
  -H "Authorization: Bearer ${SMS_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"to":"<10-digit-mobile>","text":"Notification from Jio bridge"}'
```

`to` may be omitted when `SMS_API_DEFAULT_TO` is set. The service forwards the
bridge's response (`202` with `{"id": ..., "parts": ...}` when queued; errors
are passed through as JSON). Unauthenticated requests get `401`.

## Logs and first-start password

- `[logging].level = "info"` is the default in `config.toml.example`; use
  `debug` or `trace` only when needed for troubleshooting (the bridge also
  accepts `warn`/`error`). Changing the level requires a container restart.
- On bridge container startup, `container_entry.sh` logs
  `[entrypoint] Web UI password: <value>` when `WEBUI_PASSWORD` is set, so the
  first-time Web UI credential is visible in `docker logs gsm-sip-bridge`.

## GitHub Actions packages

[`.github/workflows/package.yml`](.github/workflows/package.yml) runs on
pushes to `main`, `v*` tags, and manual dispatch:

- Builds and pushes the arm64 overlay image
  `ghcr.io/<github-owner>/jodu51642-sip-gsm-sip-bridge` with tags `latest`,
  `8.29.0-jio-update-fix`, and `sha-<commit>`.
- Builds and pushes the optional SMS API image
  `ghcr.io/<github-owner>/jodu51642-sip-sms-api` (amd64/arm64, tag `latest`
  and `sha-<commit>`).
- Uploads the `jodu51642-voip-bridge-pi-arm64` Actions artifact containing a
  tarball of `deploy/pi/` (configs, scripts, SMS API, and
  `patched/gsm-sip-bridge`).
- A `v*` tag also creates a GitHub Release with that tarball, the source
  patch, and `SHA256SUMS`.

On a 64-bit Raspberry Pi, use the published image with the existing start
script (the patched binary is already inside the image; the bind mount is
optional):

```bash
docker pull ghcr.io/<github-owner>/jodu51642-sip-gsm-sip-bridge:latest
GSM_IMAGE=ghcr.io/<github-owner>/jodu51642-sip-gsm-sip-bridge:latest ./start_container.sh
```

For a private repository/package, authenticate first with a GitHub token:

```bash
echo "$GH_TOKEN" | docker login ghcr.io -u <github-user> --password-stdin
```

The image is `linux/arm64` only, matching the Raspberry Pi deployment.

## Repository layout

| Path | Contents |
|---|---|
| `deploy/pi/` | Pi deployment files: AT proxy, container wrappers, systemd unit, XFRM modules, `vpcd` config, config templates, optional `patched/` arm64 bridge binary, and `sms-api/`. |
| `patches/` | Source patches applied on top of upstream `gsm-sip-bridge` v8.29.0. |
| `deploy/pi/asterisk/` | Asterisk Dockerfile, PJSIP config template, dialplan, logger config. |
| `docs/architecture.md` | Component design, network namespaces, SIM path, ports, call flows. |
| `docs/deployment.md` | Prerequisites and step-by-step deployment. |
| `docs/configuration.md` | Every config file, placeholder, and runtime setting. |
| `docs/verification.md` | Health checks and verified behavior. |
| `docs/troubleshooting.md` | Known failure modes and fixes. |
| `docs/odu-reconnaissance.md` | Sanitized ODU hardware/software/network/VoIP findings. |
| `docs/odu-changes.md` | Changes made inside the ODU (C0/C1 CML values, on-device backup, rollback) and the SIP/VoWiFi files added on the Pi/repo. |
| `docs/decisions.md` | Why this design (Pi vs. ODU, `pcsc_reader`, Asterisk vs. FreePBX). |
| `docs/privacy.md` | Sanitization rules and what is intentionally excluded. |
| `docs/sources.md` | References and upstream documentation links. |

## Secrets and public repository hygiene

- Never commit `.env`, `askpass.sh`, `ttyODU`, `data/`, `logs/`, or any backup.
  They are listed in `.gitignore`.
- Templates use `YOUR_*` and `CHANGE_ME_*` placeholders. The repository contains
  no real IMSI, IMEI, ICCID, MSISDN, MAC addresses, serial numbers, passwords,
  local IPs, or hostnames.
- Raw ODU backups and firmware dumps are intentionally **not** committed; they
  contain device-specific identifiers and are large. See
  [docs/privacy.md](docs/privacy.md).

## Credits and upstream

- [gsm-sip-bridge](https://github.com/selvakn/gsm-sip-bridge) by selvakn
  (GPL-3.0) — VoWiFi/ePDG, IMS-AKA, SMS, web UI. This project deploys its
  v8.29.0 arm64 container image.
- strongSwan ePDG fork from the osmocom `strongswan-epdg` work, bundled in the
  upstream image; vpcd from vsmartcard.
- Asterisk 22 LTS is built from precompiled arm64 artifacts published by
  [slythel2/freepbx-arm64-install](https://github.com/slythel2/freepbx-arm64-install),
  compiled from upstream Asterisk sources (GPL-2.0).
- Jio IMS behavior/quirks documented by the upstream project (see
  `docs/sources.md`).

The deployment files and original documentation in this repository are
released under the MIT License (see [LICENSE](LICENSE)).
