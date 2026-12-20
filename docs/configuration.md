# Configuration reference

All committed templates use placeholders. Generated files (`.env`,
`askpass.sh`, `config.toml`, `asterisk/pjsip.conf`) are git-ignored so secrets
and per-line values never enter the public repository.

## Placeholders

| Placeholder | Meaning |
|---|---|
| `ODU_LAN_IP` | ODU LAN address. Factory default is `192.168.225.1`. |
| `PI_LAN_IP` | Raspberry Pi's LAN address (reachable by the phone). |
| `LAN_SUBNET` | LAN CIDR used by phones, e.g. `192.168.0.0/16` or your actual subnet. |
| `YOUR_IMSI` | 15-digit USIM IMSI. Read via `atcli 'AT+CIMI'`. |
| `YOUR_IMEI` | 15-digit ODU modem IMEI. Read via `atcli 'AT+CGSN'` or `atcli 'ATI'`. |
| `YOUR_MSISDN` | SIM phone number in international format, digits only (e.g. country code `91` + 10 digits). Read via `cricli msisdn` or `atcli 'AT+CNUM'` if supported. |
| `MCC` / `MNC` | Mobile country/network codes. Jio India: `405` / `856`. |
| `CHANGE_ME_*` | Secret values you choose; never commit the real values. |

## `deploy/pi/.env`

Copy `.env.example` to `.env`. Passed into the `gsm-sip-bridge` container with
`--env-file`, and referenced from `config.toml` through `env:VAR` syntax.

| Variable | Used by | Notes |
|---|---|---|
| `PBX_TRUNK_PASSWORD` | `config.toml` `[sip] password = "env:PBX_TRUNK_PASSWORD"` | Must match `asterisk/pjsip.conf` `[gsmbridge]` auth password. |
| `WEBUI_PASSWORD` | `config.toml` `[webui] password = "env:WEBUI_PASSWORD"` | Web UI login password. |
| `PHONE_PASSWORD` | Documentation/reference only | Set the same value in `asterisk/pjsip.conf` for endpoint/auth `1001`. Asterisk does not read `.env`. |
| `SMS_API_KEY` | Optional SMS API (`sms-api` container) | Required only to run `start_sms_api.sh`; send as `Authorization: Bearer <key>` or `X-API-Key: <key>`. Must be a long random string. |
| `SMS_API_PORT` | Optional SMS API | Listen port, default `8090`. |
| `SMS_API_DEFAULT_TO` | Optional SMS API | Recipient used when a request omits `to`. |
| `SMS_API_COUNTRY_CODE` | Optional SMS API | Prefix bare 10-digit recipients with `+<code>` (e.g. `91`). |
| `BRIDGE_WEBUI_URL` | Optional SMS API | Bridge web UI URL, default `http://127.0.0.1:8080`. |
| `BRIDGE_LINE_ID` | Optional SMS API | IMS line id, default `pcsc0` (see `vowifi-status`). |

Recommended permissions: `chmod 600 .env`.

## `deploy/pi/askpass.sh`

Copy `askpass.sh.example` to `askpass.sh`, `chmod 700`. It must print the ODU
SSH root password on stdout with no prompt reaction:

```sh
#!/bin/sh
echo 'YOUR_ODU_ROOT_PASSWORD'
```

`at_proxy.py` invokes SSH with `SSH_ASKPASS=askpass.sh`,
`SSH_ASKPASS_REQUIRE=force`, and `DISPLAY=:0`, so no terminal is required.

## `deploy/pi/config.toml`

Copy `config.toml.example` to `config.toml`. This is the upstream
`gsm-sip-bridge` configuration in **PBX trunk mode** (not built-in SIP server
mode).

### `[logging]`

- `level = "info"` — container log verbosity (default, streamlined).
  Set `debug` or `trace` in `config.toml` only when detailed logs are needed;
  `warn` and `error` reduce output further. `RUST_LOG`, if set in the
  container environment, overrides this setting.

### `[sip]`

The bridge acts as a SIP UAC/trunk toward Asterisk.

| Key | Value | Meaning |
|---|---|---|
| `server` | `127.0.0.1` | Asterisk is on host networking. |
| `port` | `5060` | Asterisk PJSIP UDP transport. |
| `username` | `gsmbridge` | Trunk endpoint/auth/AOR name in Asterisk. |
| `password` | `env:PBX_TRUNK_PASSWORD` | Resolved from `.env` inside the container. |
| `transport` | `udp` | Loopback UDP. |
| `local_port` | `5062` | Bridge local SIP port config. |
| `display_name` | `Jio ODU` | From-header display name. |

Do **not** add a `[sip_server]` section in this mode; the bridge registers out
to Asterisk instead of listening for phones itself. `[bridge] sip_destination`
is the extension called when a mobile call arrives.

### `[bridge]`

- `sip_destination = "1001"` — inbound mobile calls are sent to extension
  `1001` in the PBX.

### `[outbound]`

- `enabled = true` — allow the PBX to place calls through the Jio line.

### `[cs]`

- `enabled = false` — the ODU has no usable circuit-switched voice path; the
  bridge is VoWiFi/ePDG-only.

### `[vowifi]`

| Key | Value | Purpose |
|---|---|---|
| `enabled` | `true` | Enable the VoWiFi/ePDG line. |
| `tunnel_engine` | `strongswan` | Use strongSwan ePDG/IPsec. |
| `register_request_uri` | `home-domain` | Jio IMS expects home-domain in REGISTER. |
| `respond_on_client` | `true` | Jio quirk for IMS negotiation. |
| `sms_delivery_report` | `true` | Request SMS delivery reports. |

### `[[vowifi.line]]`

| Key | Value | Meaning |
|---|---|---|
| `pcsc_reader` | `true` | Use PC/SC SIM access instead of auto-detecting a USB modem. The line discovers the custom `Jio ODU SIM` vpcd reader. |
| `imsi_override` | `YOUR_IMSI` | Required; no USB modem to query. |
| `imei_override` | `YOUR_IMEI` | Required; terminal identity for IMS. |
| `msisdn` | `YOUR_MSISDN` | SIM number used as IMS public identity/CLI. |
| `mcc` | `405` | Jio India. |
| `mnc` | `856` | Jio India. |

### `[sms]`

- `enabled = true`
- `db_path = "/data/store.db"` — backed by host `deploy/pi/data/` (git-ignored).
  Contains SMS history; treat as private local state.

### `[webui]`

- `enabled = true`
- `listen_addr = "0.0.0.0"` — reachable on the Pi's LAN interfaces.
- `port = 8080`
- `password = "env:WEBUI_PASSWORD"`

The web UI is plain HTTP on the LAN. Do not port-forward it to the internet
unless you add TLS/reverse-proxy and stronger access control.

## `deploy/pi/asterisk/pjsip.conf`

Copy `pjsip.conf.example` to `pjsip.conf`. Section names must match the
REGISTER To-URI usernames: each endpoint, auth, and AOR for `1001` use the
section name `[1001]`; each for `gsmbridge` use `[gsmbridge]`. Mismatched
section names caused registration/routing trouble in testing.

### Transport `[transport-udp]`

```ini
[transport-udp]
type=transport
protocol=udp
bind=0.0.0.0:5060
local_net=<LAN_SUBNET>
external_media_address=<PI_LAN_IP>
external_signaling_address=<PI_LAN_IP>
```

- `bind=0.0.0.0:5060` — listens on the LAN.
- `local_net=<LAN_SUBNET>` — CIDR considered local (not rewritten as external).
- `external_media_address` / `external_signaling_address` — Pi LAN IP placed in
  SDP/Contact when needed; replace with the actual address.

### Softphone endpoint `[1001]`

| Setting | Value | Notes |
|---|---|---|
| `type=endpoint` | | |
| `context=from-phone` | | Dialplan context for outbound calls. |
| `disallow=all` / `allow=ulaw,alaw,g722` | | PCMU, PCMA, G.722. |
| `auth=1001`, `aors=1001` | | References the auth/AOR sections. |
| `direct_media=no` | | Keep RTP through Asterisk/bridge for reliable NAT/topology handling. |
| `rewrite_contact=yes`, `rtp_symmetric=yes`, `force_rport=yes` | | Symmetric signaling/media for softphones behind NAT/rewrite. |
| auth `password` | `CHANGE_ME_PHONE_PASSWORD` | Same value as `PHONE_PASSWORD` in `.env` documentation/notes. |
| AOR `max_contacts=5`, `remove_existing=yes` | | Allow re-registration from the phone without stale contacts. |

### Bridge trunk `[gsmbridge]`

| Setting | Value | Notes |
|---|---|---|
| `context=from-bridge` | | Dialplan context for inbound mobile calls. |
| `auth=gsmbridge`, `outbound_auth=gsmbridge` | | Accept REGISTER/INVITE from bridge and authenticate outbound INVITEs to it. |
| `password` | `CHANGE_ME_TRUNK_PASSWORD` | Must equal `.env` `PBX_TRUNK_PASSWORD`. |
| Same codec/NAT settings as above | | G.722, PCMU, PCMA; symmetric media. |

## `deploy/pi/asterisk/extensions.conf`

Dialplan behavior:

- `[from-phone]`:
  - `_+91XXXXXXXXXX` — `+91XXXXXXXXXX` is reduced to the 10-digit national number.
  - `_+X.` — any other `+...` number: strips the leading `+`.
  - `_91XXXXXXXXXX` — 12-digit `91...` without `+`: strips `91`.
  - `_XXXXXXXXXX` — 10-digit number: passes through unchanged.
  - `_X.` — any other dialed digits pass through unchanged.
- `[outbound]`:
  - `Dial(PJSIP/${EXTEN}@gsmbridge,60)` — send to bridge trunk with 60 s
    timeout, then hang up.
- `[from-bridge]`:
  - `1001` — ring the registered softphone (`Dial(PJSIP/1001,45)`).
  - `_X.` — fallback: any inbound extension rings `1001`.

Adjust prefix logic if you use a different country/calling convention.

## `deploy/pi/at_proxy.py`

Environment variables (set in the systemd unit or shell):

| Variable | Default | Meaning |
|---|---|---|
| `ODU_HOST` | `192.168.225.1` | ODU SSH/LAN address; use `<ODU_LAN_IP>` if different. |
| `ODU_USER` | `root` | SSH user. |
| `ODU_ASKPASS` | `<script-dir>/askpass.sh` | Askpass script path. |
| `ODU_SSH_PORT` | `22` | SSH port. |
| `ODU_AT_LOCK` | `/var/lock/scm_atcli_lock` | Shared ODU lock file; keep matching the ODU wrapper. |
| `ODU_AT_TIMEOUT` | `10` | Remote `timeout` seconds for `atcli`. |

Runtime behavior:

- Creates PTY symlink `<script-dir>/ttyODU`; logs to
  `<script-dir>/logs/at_proxy.log` (git-ignored; may contain command output).
- Normal AT commands use a 4.5 s SSH budget (fits the bridge's 5 s AT
  timeout); `AT+CSIM=` commands get 18 s for USIM APDU work.
- Any reply lacking `OK`/`ERROR` is converted to `ERROR` so callers fail cleanly.

## Container start scripts

`deploy/pi/start_container.sh`:

- Uses its own directory as the deployment root.
- Requires `.env`, `config.toml`, and `ttyODU` (char device).
- Creates `/var/run/netns` and `data/`.
- Runs `ghcr.io/selvakn/gsm-sip-bridge:latest` with `--privileged --network
  host --init --restart=unless-stopped --env-file .env`, mounts, and
  `/container_entry.sh`.
- If `patched/gsm-sip-bridge` exists, bind-mounts it read-only over
  `/usr/local/bin/gsm-sip-bridge` (Jio setup-time `UPDATE` fix; see
  [troubleshooting.md](troubleshooting.md)). Override the image with
  `GSM_IMAGE` if needed.

`deploy/pi/start_asterisk.sh`:

- Requires rendered `asterisk/{pjsip.conf,extensions.conf,logger.conf}`.
- Builds `local/asterisk-pbx:22` from `asterisk/Dockerfile` if absent.
- Runs the `asterisk` container with `--network host --init
  --restart=unless-stopped` and read-only config mounts.
- Override image name with `ASTERISK_IMAGE` if desired.

`deploy/pi/container_entry.sh` (inside the bridge container):

- Starts an infinite loop running `gsm-sip-bridge vowifi-usim-bridge --modem
  /dev/ttyODU --vpcd-host 127.0.0.1 --vpcd-port 15963`, with a 1 s retry.
- Then `exec`s `gsm-sip-bridge --config /etc/gsm-sip-bridge/config.toml
  supervise`.
- Do not remove the loop: PC/SC reader mode relies on this standalone
  usim-bridge process.

## `vpcd.conf`

Installed into the container as `/etc/reader.conf.d/vpcd`. `FRIENDLYNAME "Jio
ODU SIM"` is intentional: the bridge's `pcsc_reader` transport filters readers
named `Virtual PCD`, so the reader name must be changed. `LIBPATH
/usr/lib/pcsc/drivers/serial/libifdvpcd.so` is the vsmartcard vpcd driver.
Port `15963` is the default vpcd TCP port used by both pcscd and
`gsm-sip-bridge`'s usim bridge child.

## `xfrm.conf`

```text
xfrm_user
xfrm_interface
```

Loaded by systemd-modules-load at boot. Required by strongSwan to create the
XFRM interface/netns for the ePDG tunnel.

## `gsm-at-proxy.service`

Example systemd unit; install as `/etc/systemd/system/gsm-at-proxy.service`.
It runs `at_proxy.py` with `Restart=always`, after `network-online.target`.
Adjust `ExecStart` and optional `Environment=` lines if you deploy outside
`/opt/gsm-sip-bridge`.
