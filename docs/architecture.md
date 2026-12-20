# Architecture

## 1. Why the Pi is needed

The JODU51642 ODU is a 5G SA data router built on a Qualcomm SDX65
(`SDXLEMUR`) with QTI Linux. Its firmware has **no host SIP/VoLTE client**:
QMI/QRTR exposes IMS and WMS services and the modem carries a Reliance MCFG
with IMS settings, but no process registers to IMS on the ODU itself. The
factory ODU also has no circuit-switched fallback.

The Raspberry Pi therefore runs:

- `gsm-sip-bridge` (upstream v8.29.0, Docker) — a VoWiFi/ePDG bridge that uses
  the physical SIM via PC/SC to perform EAP-AKA/IMS-AKA, maintain a strongSwan
  ePDG IPsec tunnel, register SIP with Jio IMS, bridge RTP, and expose IMS SMS.
- `Asterisk 22` (Docker) — the local SIP PBX that phones register to.

The ODU remains the data router and SIM owner. The Pi only borrows the SIM's
USIM application over AT `AT+CSIM`; it does not modify or emulate the SIM.

## 2. Component diagram

```mermaid
flowchart TB
    subgraph LAN["Home LAN"]
        PC["PC softphone<br/>extension 1001"]
        ODU["JODU51642 ODU<br/>LAN <ODU_LAN_IP><br/>/dev/smd11"]
    end

    subgraph Pi["Raspberry Pi (Debian arm64, Docker host network)"]
        direction TB
        A["Asterisk 22 container<br/>SIP UDP 5060<br/>PJSIP endpoints: 1001, gsmbridge"]
        B["gsm-sip-bridge container<br/>privileged, host network<br/>IMS/ePDG/SMS/web UI"]
        P["at_proxy.py (systemd)<br/>PTY / ttyODU -> /dev/pts/N"]
        U["vowifi-usim-bridge child<br/>PC/SC client -> vpcd :15963"]
        V["pcscd + vsmartcard vpcd<br/>reader 'Jio ODU SIM 00 00'"]
        A ---|"SIP trunk 127.0.0.1:5060<br/>endpoint gsmbridge"| B
        B --- U
        U -->|"PC/SC APDU over vpcd (TCP 127.0.0.1:15963)"| V
        V -->|"PTY /dev/ttyODU"| P
    end

    PC -->|"SIP REGISTER/INVITE<br/>UDP 5060"| A
    P -->|"SSH + flock + atcli"| ODU
    ODU --- SIM[(USIM)]
    B ==>|"IKEv2 ePDG (epdg.epc...)<br/>Gm IPsec, IMS SIP/SMS"| Jio["Jio 5G / IMS core"]
```

## 3. Container layout

| Container | Image | Runtime details |
|---|---|---|
| `asterisk` | `local/asterisk-pbx:22` (built locally) | `--network host --init --restart=unless-stopped`; config files bind-mounted read-only from `deploy/pi/asterisk/`; runs `/usr/sbin/asterisk -f -U asterisk -G asterisk -vvv`; image ~481 MB. |
| `gsm-sip-bridge` | `ghcr.io/selvakn/gsm-sip-bridge:latest` (v8.29.0) | `--network host --privileged --init --restart=unless-stopped`; `/dev/net/tun`; host `/sys` read-only; `/var/run/netns` shared `rshared`; `/data` volume; `/dev/ttyODU` bind-mounted to the host PTY; `/container_entry.sh` entrypoint; `.env` passed with `--env-file`. |

The bridge container is privileged because strongSwan needs XFRM/network
namespace controls and a `tun` device to build the ePDG tunnel and Gm IPsec
SAs.

### Network namespaces

`gsm-sip-bridge` creates network namespace `ims0`, visible at
`/var/run/netns/ims0` on the host because `/var/run/netns` is bind-mounted
`rshared`. Inside `ims0`:

- `tun23-0` gets the IPv4/IPv6 VIP assigned by the ePDG.
- IPv4 and IPv6 default routes use the tunnel.
- The ePDG IKE SA, CHILD SA, and IMS Gm IPsec SAs live in this namespace.

**Stale namespace risk:** after a forced `docker rm -f`, `ims0` can survive
with old VIPs. The replacement container reuses the namespace, old and new
VIPs accumulate, and Agent A logs `Host is unreachable`. Prefer graceful
`docker stop`; if the namespace is stale, remove `/var/run/netns/ims0` (and
`veth-sip0` if present) before starting the container again.

## 4. SIM access path (the non-obvious part)

The ODU's modem is integrated on-die, not enumerated over USB, so
`gsm-sip-bridge` cannot auto-discover a `/dev/ttyUSB*` modem. Instead the SIM
is exposed as a PC/SC reader:

1. The ODU's own software continuously polls `/dev/smd11` through
   `atcli`. Attaching a persistent raw reader to `/dev/smd11` would steal
   those replies. `at_proxy.py` therefore creates a local PTY
   (`deploy/pi/ttyODU`) and, for each AT command written to it, runs:
   ```sh
   flock -x /var/lock/scm_atcli_lock timeout -s SIGKILL 10 atcli '<command>'
   ```
   over SSH to the ODU. The lock matches the ODU's own `atcli` wrapper, so
   requests do not interleave.
2. `container_entry.sh` starts a standalone `vowifi-usim-bridge` loop inside
   the container:
   ```sh
   gsm-sip-bridge --config /etc/gsm-sip-bridge/config.toml \
       vowifi-usim-bridge --modem /dev/ttyODU \
       --vpcd-host 127.0.0.1 --vpcd-port 15963
   ```
   This process forwards PC/SC APDUs to `AT+CSIM` on `/dev/ttyODU`. It retries
   every second because the first attempt can start before `pcscd` binds the
   vpcd port; the failure is harmless.
3. `pcscd` (inside the container) loads `/etc/reader.conf.d/vpcd`, which uses
   `libifdvpcd.so` and the friendly name **`Jio ODU SIM`** from `vpcd.conf`.
   The bridge's PC/SC transport filters for `Virtual PCD` by default; renaming
   the reader to `Jio ODU SIM` makes it selectable. It appears to the bridge
   as `Jio ODU SIM 00 00`.
4. The line uses `pcsc_reader = true`, `[cs] enabled = false`, and overrides
   for IMSI, IMEI, MSISDN, MCC, MNC (because there is no USB modem AT port to
   query for identity). `AT+QCFG="ims"` (Quectel-specific) is not used; the
   SDX65 returns `ERROR`.

## 5. SIP and media flows

### Phone registration

1. Softphone sends `REGISTER sip:<PI_LAN_IP>` from the LAN to Asterisk
   `:5060/UDP`.
2. Asterisk challenges (`401`), verifies digest against endpoint/auth `1001`,
   and stores the contact in AOR `1001` (`200 OK`).
3. Simultaneously `gsm-sip-bridge` registers its trunk toward
   `sip:127.0.0.1:5060` with username `gsmbridge`; Asterisk AOR `gsmbridge`
   holds that contact.

### Outbound call (phone -> mobile)

1. Phone sends `INVITE` with dialed digits to Asterisk, context `from-phone`.
2. Dialplan normalizes:
   - leading `+` stripped (`_+X.`),
   - 10-digit Indian mobile numbers get `91` prepended,
   - any other digits pass through.
3. Asterisk runs `Dial(PJSIP/<number>@gsmbridge,60)`.
4. `gsm-sip-bridge` sends the call over the IMS/ePDG path using Jio quirks
   configured in `[vowifi]` (`register_request_uri = "home-domain"`,
   `respond_on_client = true`, `sms_delivery_report = true`, and upstream
   P-Access-Network-Info handling).
5. Media is negotiated between Asterisk and the bridge (G.722/PCMU/PCMA) and
   between the bridge and the IMS core.

### Inbound call (mobile -> phone)

1. Jio IMS sends the INVITE to the bridge's registered IMS contact.
2. Bridge forwards the call to the PBX's `[bridge] sip_destination = "1001"`,
   which matches Asterisk endpoint `gsmbridge`, context `from-bridge`.
3. `[from-bridge]` dials `PJSIP/1001`; the registered softphone rings.

## 6. Ports and listeners

| Port | Protocol | Bind | Process / purpose |
|---|---|---|---|
| 5060 | UDP | `0.0.0.0` | Asterisk PJSIP SIP transport. Softphones and the bridge trunk use it. |
| 10000–20000 | UDP | host | Asterisk RTP range (container image exposes it; RTP uses dynamic ports). |
| 8080 | TCP | `0.0.0.0` | `gsm-sip-bridge` web UI (SMS, line status, login). **LAN only** — do not expose to WAN. |
| 9091 | TCP | host | `gsm-sip-bridge` Prometheus metrics. **LAN only**. |
| 15963 | TCP | `127.0.0.1` inside container | vpcd/vsmartcard PC/SC virtual reader port. |
| 5072 | UDP | `127.0.0.1` inside container | Bridge SIP UAC source port observed toward Asterisk. |
| 22 | TCP | Pi | Host SSH. |

The bridge's `local_port = 5062` is its configured local SIP port; Asterisk's
contact observation showed the trunk REGISTER arriving from `127.0.0.1:5072`
(upstream internal UAC port). Both are loopback-only.

## 7. State, logs, and persistence

| Path on host | Purpose | Git-tracked? |
|---|---|---|
| `deploy/pi/config.toml` | Bridge config (rendered from `.example`). | No (ignored by pattern; copy template) |
| `deploy/pi/.env` | `PBX_TRUNK_PASSWORD`, `WEBUI_PASSWORD`. | No |
| `deploy/pi/askpass.sh` | ODU root password for SSH askpass. | No |
| `deploy/pi/asterisk/pjsip.conf` | Rendered Asterisk endpoint/auth/AOR config. | No |
| `deploy/pi/ttyODU` | Symlink to current PTY. | No |
| `deploy/pi/data/store.db` | SMS store database (inside container `/data`). | No |
| `deploy/pi/logs/at_proxy.log` | AT proxy command log (may contain SIM output; keep local). | No |

The generated files are intentionally not committed. The templates
(`.env.example`, `askpass.sh.example`, `config.toml.example`,
`pjsip.conf.example`) are committed and contain only placeholders.

## 8. Restart and ordering

1. Kernel modules `xfrm_user` and `xfrm_interface` must be loaded before
   starting the bridge.
2. `gsm-at-proxy.service` must be running so `ttyODU` exists before
   `start_container.sh` runs.
3. Start Asterisk before `gsm-sip-bridge`; the bridge immediately registers
   its SIP trunk to `127.0.0.1:5060` and will retry if Asterisk is not yet
   listening.
4. Graceful `docker stop gsm-sip-bridge` cleans up `ims0`. Forced removal can
   leave `ims0`; clean it before starting again.
