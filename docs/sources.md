# Sources and references

Accessed 2026-12-19/20. Upstream docs are the primary authority for
`gsm-sip-bridge` behavior and Jio quirks; device-specific findings come from
the read-only reconnaissance summarized in
[odu-reconnaissance.md](odu-reconnaissance.md).

## Upstream bridge

- Repository: <https://github.com/selvakn/gsm-sip-bridge>
- Container image: `ghcr.io/selvakn/gsm-sip-bridge:latest` (arm64; reports
  version 8.29.0 at deployment time)
- Documentation used:
  - <https://github.com/selvakn/gsm-sip-bridge/blob/main/README.md>
  - <https://github.com/selvakn/gsm-sip-bridge/blob/main/docs/configuration.md>
  - <https://github.com/selvakn/gsm-sip-bridge/blob/main/docs/vowifi-bridge.md>
  - <https://github.com/selvakn/gsm-sip-bridge/blob/main/docs/omnikey-pcsc-vowifi.md>
  - <https://github.com/selvakn/gsm-sip-bridge/blob/main/docs/operations.md>
  - <https://github.com/selvakn/gsm-sip-bridge/blob/main/docs/ec20-internet-plus-vowifi.md>
- Load-bearing upstream facts:
  - PC/SC reader mode expects a reader name; stock vsmartcard vpcd exposes
    `Virtual PCD`, while the deployed custom `vpcd.conf` presents `Jio ODU
    SIM` so the bridge can select it.
  - In `pcsc_reader` mode, the supervising process does not spawn
    `vowifi-usim-bridge`; the container entrypoint runs it in a retry loop
    against `vpcd-host 127.0.0.1 --vpcd-port 15963`.
  - Jio settings: `register_request_uri = "home-domain"`,
    `respond_on_client = true`, `sms_delivery_report = true`; ePDG FQDN
    `epdg.epc.mnc856.mcc405.pub.3gppnetwork.org`; P-Access-Network-Info
    outbound fix (`IEEE-802.11`).
  - No USB modem enumerated on the ODU; `pcsc_reader = true` plus
    `imsi_override`/`imei_override`/`msisdn`/`mcc`/`mnc` is the supported
    path. `[cs] enabled = false` for VoWiFi-only.

## Asterisk / FreePBX on arm64

- Asterisk project: <https://www.asterisk.org/> (Asterisk 22 LTS).
- Precompiled arm64 Asterisk 22.12.0 build used in `asterisk/Dockerfile`:
  <https://github.com/slythel2/freepbx-arm64-install/releases/tag/asterisk-22.12.0-build20>
  (built from upstream Asterisk sources).
- FreePBX arm64/Debian compatibility note (basis for choosing plain Asterisk):
  <https://github.com/slythel2/freepbx-arm64-install> (official FreePBX
  packages are amd64-only; the arm64 installer targets Debian 12/bookworm,
  while the Pi runs Debian 13/trixie).
- PJSIP config/AOR behavior: section names in `pjsip.conf` must match the
  REGISTER To-URI username; endpoint/auth/AOR names were kept identical
  (`[1001]`, `[gsmbridge]`).

## Device / platform research

- JODU51641/51642 model guide (recovery/fastboot/ADB, `.ffw`, ACS/FOTA notes):
  <https://github.com/Frozenxc/JioAF/blob/main/docs/models/51641-51642.md>
- ODU list / model lineage:
  <https://github.com/JFC-Group/AF-Customisation/blob/main/instructions/List-OF-IDU's-and-ODU's.md>
- ODU reverse-engineering report (hardware, interfaces, ports):
  <https://github.com/marufagul/unlock-jio-router/blob/main/docs/ODU_REVERSE_ENGINEERING.md>
- Sercomm `.ffw` firmware toolkit (AES-256-CBC container, UBI/UBIFS):
  <https://github.com/themayankraut/Jio_Airfiber_ODU_5164x>
- Teardown/photos context (note: blog unit has an M.2 modem, whereas this
  JODU51642 is integrated SDXLEMUR):
  <https://deepakmathew1.wordpress.com/2026/02/08/i-opened-a-jio-airfiber-outdoor-unit-heres-what-i-found-and-what-you-can-do-with-it/>
- Jio AirFiber voice/VLAN/NAT64 background:
  <https://github.com/marufagul/openwrt-jiofiber-voice-lan>
- Jio AirFiber ODU/Fiber research:
  <https://github.com/marufagul/unlock-jio-router>

## Supporting software

- strongSwan: <https://www.strongswan.org/> (ePDG/IMS IPsec engine bundled in
  the upstream bridge image; project includes osmocom `strongswan-epdg`
  work).
- vsmartcard / vpcd (PC/SC virtual reader driver):
  <https://github.com/frankmorgner/vsmartcard>
- Docker: <https://docs.docker.com/> (host networking, privileged, network
  namespace bind).
- Raspberry Pi OS / Debian arm64: <https://www.raspberrypi.com/software/>.

## Jio-specific observations confirmed in this deployment

- PLMN `405 856`; IMS-AKA REGISTER `401` → `200 OK`; Gm IPsec SAs
  (`hmac-md5-96`/`aes-cbc`) installed.
- Inbound/outbound SIP path through Asterisk → bridge verified with
  `100 Trying` → `183 Session Progress`; media negotiated PCMU↔L16 in the test
  trace.
- Self-call to the SIM's own MSISDN returned `484 Address Incomplete`; use a
  third-party number for real call tests.
- SMS over IMS send/receive loopback verified; outbound delivery to a
  third-party number depends on recipient/carrier routing.
- ePDG IKE/CHILD SA negotiates through the Pi's network path via the ODU;
  P-CSCF pool and VIPs are dynamic per session and not listed here.
