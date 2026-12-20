# Verification

This page records the checks performed on the reference deployment and the
commands to repeat them. Values are placeholders; no personal identifiers are
included.

## 1. Host and prerequisites

```bash
uname -a
docker --version
lsmod | grep -E '^xfrm_(user|interface)'
systemctl is-active gsm-at-proxy
systemctl is-enabled gsm-at-proxy
```

Expected: 64-bit Linux, Docker installed and running, both XFRM modules loaded,
AT proxy active and enabled.

## 2. ODU AT path and SIM

On the ODU (read-only):

```bash
ssh root@<ODU_LAN_IP> "atcli 'ATI'"
ssh root@<ODU_LAN_IP> "atcli 'AT+CIMI'"
ssh root@<ODU_LAN_IP> "atcli 'AT+CGSN'"
ssh root@<ODU_LAN_IP> "cricli msisdn"
```

Expected: modem responds with model/firmware and IMEI; IMSI is 15 digits;
MSISDN matches `<YOUR_MSISDN>` without punctuation.

Through the Pi proxy:

- `logs/at_proxy.log` shows `cmd='AT+CSIM=...'` lines once the bridge starts
  reading the SIM, with `rc=0` and `OK` in the output.
- `AT+CSIM` replies may be multi-line; the proxy ensures a final `OK`/`ERROR`.

## 3. Bridge container health

```bash
docker ps --filter name=gsm-sip-bridge
docker exec gsm-sip-bridge gsm-sip-bridge --config /etc/gsm-sip-bridge/config.toml vowifi-plmn
docker exec gsm-sip-bridge gsm-sip-bridge --config /etc/gsm-sip-bridge/config.toml vowifi-imsi
```

Expected:

- Container status `Up ... (healthy)`.
- `vowifi-plmn` prints `405 856` (MCC MNC).
- `vowifi-imsi` prints `<YOUR_IMSI>`.

Logs (`docker logs gsm-sip-bridge`) should show:

- `gsm-sip-bridge` version `8.29.0`.
- PC/SC reader `Jio ODU SIM 00 00` selected; USIM AID discovered from EF_DIR
  (AID is a technical constant, not personal data).
- ePDG IKE SA `ims0` to the carrier's ePDG FQDN
  (`epdg.epc.mnc856.mcc405.pub.3gppnetwork.org`), EAP_AKA success, CHILD_SA
  established.
- `tun23-0` inside netns `ims0` with IPv4/IPv6 VIPs and default routes.
- IMS `REGISTER` → `401 Unauthorized` → AKA → Gm IPsec SAs (`hmac-md5-96` /
  `aes-cbc`) → `REGISTER 200 OK`.
- Agent A state `Registered`, `gm_connection: up`, `reg_subscription: confirmed`,
  `can_answer: true`, `uplink: up`.

Do not publish the full log without checking it: logs can include simulator
identifiers, VIPs, and carrier addresses beyond the sanitized placeholders.

## 4. Web UI and metrics

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://<PI_LAN_IP>:8080/
curl -s http://<PI_LAN_IP>:9091/metrics | head
```

- Web UI returns `200` and a login page.
- The reference deployment verified login via `POST /api/login` (204 + session
  cookie), `GET /api/overview`, `GET /api/sms`, and `GET /api/sms/outbox`.
- `GET /api/overview` should report `pbx_registered: true` and a line with
  `transport: "vowifi"`, `health: "ok"`, `tunnel_up: true`,
  `gm_connection_up: true`, `registration_state: "registered"`, `uplink: "up"`.

## 5. Asterisk PBX

```bash
docker ps --filter name=asterisk
docker exec asterisk asterisk -rx 'core show version'
docker exec asterisk asterisk -rx 'pjsip show transports'
docker exec asterisk asterisk -rx 'pjsip show endpoints'
docker exec asterisk asterisk -rx 'pjsip show contacts'
docker exec asterisk asterisk -rx 'pjsip show aors'
```

Expected:

- `Asterisk 22.12.0` (or the version built into your image).
- Transport `transport-udp` bound `0.0.0.0:5060`.
- Endpoints `1001` and `gsmbridge` loaded.
- Contacts: `gsmbridge` registered from loopback (`127.0.0.1`), and `1001` once
  the softphone registers.
- AOR names match endpoint/auth names (`1001`, `gsmbridge`).

## 6. Phone registration and call path

Register a softphone with the settings from [configuration.md](configuration.md).
Asterisk logs should show `REGISTER` challenged `401` then `200 OK` for `1001`.

Reference test results:

| Check | Observed |
|---|---|
| Phone digest REGISTER | `401 Unauthorized` → `200 OK` |
| Outbound INVITE path | Phone UA `1001` INVITE → Asterisk `from-phone` → `Dial(PJSIP/...@gsmbridge)` → bridge `100 Trying` → `183 Session Progress` |
| Media negotiation | Active (`PCMU` ↔ `L16` in the test trace) |
| Setup-time carrier `UPDATE` | Patched bridge answered Jio's `UPDATE` with `200 OK` and SDP answer; final INVITE `200 OK`; call placed and bridged |
| Self-call test | Calling the SIM's own number returned `484 Address Incomplete` after ~11 s; Jio self-call behavior. Test a third-party number for real calls. |
| Inbound ring | Requires a registered phone; routes `[from-bridge]` → `PJSIP/1001` |
| Two-way audio | Requires a physical handset/softphone; signaling/media negotiation is verified, audio path is the user acceptance check |

Repeat with a real third-party number after deployment:

- Outbound: dial `<10-digit-mobile>` or `+91<number>`; verify ringback and
  two-way audio.
- Inbound: call the SIM's `<YOUR_MSISDN>` from another phone; extension `1001`
  should ring.

## 7. SMS over IMS

Through the web UI (or API):

- Send an SMS from the line to a number (the reference test used the SIM's own
  number): API returned HTTP `202` with an id and parts count; outbox showed
  `send_status: sent`, `parts_sent: 1/1`.
- The looped-back SMS arrived in the inbox with the matching body.
- For a third-party number, verify actual delivery.

The SMS store lives at `/data/store.db` inside the container
(`deploy/pi/data/` on the host). It contains message history; keep it out of
git.

## 7a. Optional SMS notification API

```bash
curl -sS http://127.0.0.1:8090/health
curl -sS -i -X POST http://127.0.0.1:8090/sms \
  -H "Content-Type: application/json" \
  -d '{"to":"<TEST_RECIPIENT>","text":"test"}'
curl -sS -i -X POST http://127.0.0.1:8090/sms \
  -H "Authorization: Bearer $SMS_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"to":"<TEST_RECIPIENT>","text":"test"}'
```

Reference result: `/health` -> `200`; missing auth -> `401`; authorized ->
`202` with `{"id": ..., "parts": 1}`; bridge outbox reported
`send_status: "sent"` and `parts_sent: 1/1`. The bridge and SMS API still
report healthy while the Asterisk container is stopped.

## 8. ODU final state

Read-only checks on the ODU confirmed:

- `Device.ManagementServer.EnableCWMP=0`; URL `https://0.0.0.0`,
  `PeriodicInformEnable=0`, `X_SC_CWMP_Status=None` — ACS effectively off.
- APN1 (`jionet`) connected, IPv4+IPv6; PS attached, NR5G_SA registered, data
  internet reachable. The APN1 interface name is assigned dynamically by the
  ODU (seen as `rmnet_data0` at reconnaissance and `rmnet_data1` on a later
  reconnect); the active APN/profile is the meaningful state.
- APN2 (`ims`, enabled by C1) configured as PDP `IPv4v6`, disconnected and
  not used by the final Pi VoWiFi design. See
  [odu-changes.md](odu-changes.md) for exact CML values and the on-device
  backup.
- No flash partition write, erase, or format during deployment; only CML
  config save for C0/C1.
- `mtd2` (`efs2`) raw read caveat from reconnaissance: repeated read attempts
  reset the ODU; raw backup unavailable (see
  [odu-reconnaissance.md](odu-reconnaissance.md)).

## 9. Container restart checks

After any restart:

```bash
docker inspect -f '{{.State.Health.Status}}' gsm-sip-bridge
docker inspect -f '{{.RestartCount}}' gsm-sip-bridge asterisk
ip netns list
```

- Bridge health returns `healthy` after the initial startup window.
- Restart counts do not climb.
- `ims0` exists once; if not, check logs and stale namespace cleanup in
  [troubleshooting.md](troubleshooting.md).
