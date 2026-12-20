# Troubleshooting

## First diagnostics

```bash
systemctl status gsm-at-proxy --no-pager
docker ps -a --filter name=asterisk --filter name=gsm-sip-bridge
docker logs --tail 200 gsm-sip-bridge
docker logs --tail 200 asterisk
docker exec asterisk asterisk -rx 'pjsip show endpoints'
docker exec asterisk asterisk -rx 'pjsip show contacts'
ip netns list
```

## AT proxy / SIM issues

### `ttyODU` missing or container exits immediately

- `start_container.sh` requires `<deploy-dir>/ttyODU` to be a char device.
- Check `systemctl status gsm-at-proxy` and `logs/at_proxy.log`.
- Verify the ODU is reachable and `askpass.sh` exists, is executable (`chmod
  700`), and prints the ODU root password.
- If SSH host keys change (e.g., after an ODU reboot), the proxy uses
  `StrictHostKeyChecking=no` + `UserKnownHostsFile=/dev/null`, so changes do
  not block it. This is acceptable on a trusted LAN but does not authenticate
  the host cryptographically.

### AT commands return `ERROR` or empty

- The ODU's own `atcli` service polls the modem continuously. The proxy uses
  `flock -x /var/lock/scm_atcli_lock`. Make sure the ODU lock path matches
  `ODU_AT_LOCK` (default `/var/lock/scm_atcli_lock`).
- Do not attach another persistent reader to `/dev/smd11` on the ODU; it would
  steal replies. Use `atcli` via the proxy.
- Normal AT timeout is 4.5 s at the proxy; `AT+CSIM=` gets 18 s. Slow SSH links
  may need a higher proxy timeout, but the bridge's AT layer expects a 5 s
  response for non-APDU commands. Keep the Pi-to-ODU LAN path fast.
- Check `at_proxy.log` for `timeout` stderr or SSH errors.

### Reader not detected inside the bridge

Symptoms: bridge logs show no SIM reader or `pcsc_reader` waits; `vowifi-imsi`
fails.

- Confirm `container_entry.sh` starts the standalone `vowifi-usim-bridge` loop
  with `--modem /dev/ttyODU --vpcd-host 127.0.0.1 --vpcd-port 15963`.
- Confirm `vpcd.conf` is mounted at `/etc/reader.conf.d/vpcd` inside the
  container and uses `FRIENDLYNAME "Jio ODU SIM"`. The upstream PC/SC reader
  transport filters for the default `Virtual PCD` name; the custom name is
  required.
- Confirm `pcscd` is running inside the container (upstream image) and
  listening on 15963. First `vowifi-usim-bridge` attempts can fail before
  `pcscd` is ready; the loop retries after 1 s and this is expected.
- If `AT+CSIM` lines never appear in `at_proxy.log`, the usim bridge is not
  reaching the PTY.

### AT+QCFG / "ims" errors

The bridge's Quectel-specific `modem-ims` path is not used. The SDX65 returns
`ERROR` for `AT+QCFG="ims"`. Keep `pcsc_reader = true` and `[cs] enabled =
false`; do not enable USB-modem auto-discovery.

## Tunnel / IMS registration

### ePDG tunnel up but IMS not registered

- Check `vowifi-plmn` and `vowifi-imsi` inside the container.
- First EAP attempt after startup can fail while the SIM/PCSC path initializes;
  wait/restart gracefully and check for a later REGISTER `200 OK`.
- Confirm `.env`/`config.toml` settings match the reference: `server =
  127.0.0.1`, `port = 5060`, username `gsmbridge`, password from env; `[vowifi]
  register_request_uri = "home-domain"`, `respond_on_client = true`,
  `sms_delivery_report = true`.
- Validate that the USIM is still active and the ODU has 5G data
  (`rmnet_data0` up, APN1 connected). The Pi needs internet/LAN reachability
  to the ePDG through the ODU's network path.
- Check container logs for Gm IPsec SA installation after REGISTER `401`.
  Missing `xfrm` kernel modules on the host breaks the tunnel; load
  `xfrm_user` and `xfrm_interface`.

### "Host is unreachable" after a container restart

Cause: a forced `docker rm -f gsm-sip-bridge` can leave `/var/run/netns/ims0`
with stale VIPs. The new container reuses it and old/new VIPs accumulate,
breaking IMS routing.

Fix:

```bash
docker stop gsm-sip-bridge          # graceful cleanup preferred
# If stale after a forced removal:
sudo ip netns exec ims0 ip addr show || true
sudo rm -f /var/run/netns/ims0
sudo ip link del veth-sip0 2>/dev/null || true
./start_container.sh
```

Always prefer `docker stop` over `docker rm -f` for the bridge.

### Pi name resolution / ePDG FQDN

The ePDG FQDN is
`epdg.epc.mnc856.mcc405.pub.3gppnetwork.org`. The Pi must have working DNS and
internet access through the ODU. If only IPv6 or only IPv4 works on your
network, note that the reference design used the host network through the ODU;
check `ip route` and connectivity from the Pi.

## Asterisk / SIP issues

### Bridge trunk not registering (`pbx_registered: false`)

- Ensure Asterisk is running and listening on `0.0.0.0:5060` UDP before the
  bridge starts. `start_asterisk.sh` then `start_container.sh`.
- Confirm `.env` `PBX_TRUNK_PASSWORD` equals `asterisk/pjsip.conf`'s
  `gsmbridge` auth password.
- Check `pjsip show contacts`: trunk contact should come from `127.0.0.1`.
- AOR section names must match REGISTER To-URI usernames: `[gsmbridge]` for
  endpoint, auth, and aor; `[1001]` for phone. Mismatched AOR names caused
  registration/routing issues during setup.
- Check Asterisk logs for 401/403 (password mismatch) or 404 (wrong
  endpoint/AOR).

### Phone cannot register

- Server `<PI_LAN_IP>`, UDP port `5060`, username `1001`, password matching
  `pjsip.conf`.
- Verify no other SIP service owns port 5060 on the Pi.
- `pjsip show endpoints` must list `1001`; `pjsip show contacts` should show
  the phone's contact after successful REGISTER.
- If softphone is on a different subnet/firewall, allow UDP 5060 and the RTP
  range (10000–20000) to the Pi.

### Outbound call fails / no audio

- Dialplan normalizes `+91XXXXXXXXXX`, `91XXXXXXXXXX`, and 10-digit Indian
  numbers to the 10-digit national form; other digit strings pass through.
  Check Asterisk logs for the resulting `${EXTEN}`. A leading `+` in the
  outbound Request-URI drew a `487` from Jio in testing.
- Test a third-party number, not the SIM's own number: self-calls can return
  `484 Address Incomplete` from Jio.
- Check both legs negotiate compatible codecs: Asterisk allows G.722, PCMU,
  PCMA; the bridge bridges PCMU/G.722/AMR internally. If audio is one-way, make
  sure `direct_media=no`, `rtp_symmetric=yes`, `rewrite_contact=yes`,
  `force_rport=yes`, and correct `local_net`/external addresses are set.
- Check `docker logs asterisk` for `No matching endpoint`, `404`, `488`, or
  AOR issues.

### Outbound call rings, then drops with `487` when the callee answers

Symptoms:

- Softphone places an outbound call; carrier `180 Ringing` / `183 Session
  Progress` (early media) arrives, then the call is torn down around answer.
- Bridge log has:
  `outbound: carrier rejected the call; ... reason=487 Request Terminated`
  (older captures carry Jio's boilerplate
  `P - 14018 - invalid SDP offer or answer`, which does not reliably describe
  the SDP).
- The phone side receives `487` and may show a generic internal-server error.

Cause: Jio sends an in-dialog `UPDATE` carrying an SDP offer after its
reliable `183` and before the final `200 OK` (the offer repeats the media
address/codec in the observed call). Upstream `gsm-sip-bridge` v8.29.0 treats
an `UPDATE` naming an outbound call still being set up as `405 Method Not
Allowed`; the carrier then aborts the INVITE with `487`. This is not a DTMF
problem — telephone-event is still offered.

Fix: [`patches/gsm-sip-bridge-8.29.0-jio-setup-update.patch`](../patches/gsm-sip-bridge-8.29.0-jio-setup-update.patch)
adds setup-time `UPDATE` handling to `PendingOrigination::answer_update`:
it answers a body-carrying offer with `200 OK` and an SDP answer (or `488` if
the offer cannot be answered), and a body-less `UPDATE` as a session refresh.
The repository ships the cross-compiled arm64 binary at
`deploy/pi/patched/gsm-sip-bridge`; `start_container.sh` bind-mounts it over
`/usr/local/bin/gsm-sip-bridge` when present. Verified live on Jio: carrier
`UPDATE` -> `200 OK` with SDP answer -> final INVITE `200 OK` -> call bridged.

If building from source instead, apply the patch to upstream v8.29.0 and
compile the `gsm-sip-bridge` binary with `pjsip-linked,amr-linked`; replace
`deploy/pi/patched/gsm-sip-bridge` and restart the bridge.

To disable the patched binary (temporary test of upstream), move
`deploy/pi/patched/gsm-sip-bridge` aside and run `start_container.sh` again.

### Inbound calls do not ring

- The softphone must be registered as `1001`.
- Inbound calls arrive at the bridge and are forwarded to `sip_destination =
  "1001"` in `config.toml`; Asterisk context is `from-bridge`; dialplan rings
  `PJSIP/1001`.
- Check `everything` on the bridge web UI (`lines` status) and Asterisk logs
  for the INVITE arriving from `gsmbridge`.

### Self-call returns 484

Observed behavior: calling the SIM's own MSISDN from the same SIM line
returned `484 Address Incomplete` after ~11 s. Use a different destination
number to test real outbound calls.

## SMS / web UI

### Web UI unreachable or login fails

- URL `http://<PI_LAN_IP>:8080/`; password from `.env` `WEBUI_PASSWORD`.
- Confirm port 8080 is listening inside host network (`ss -ltnp | grep 8080`)
  and not blocked by the Pi firewall.
- The login endpoint sets a `gsb_session` cookie; use a browser or a cookie jar
  with curl.
- The web UI is HTTP-only on the LAN; do not expose it directly to the WAN.

### SMS send fails or stays pending

- The line must be registered (`registration_state: registered`, `uplink: up`).
- Check outbox status in `GET /api/sms/outbox` and `/data/store.db`.
- Self-SMS worked in verification; third-party delivery depends on carrier
  routing/recipient. Delivery reports are requested (`sms_delivery_report =
  true`).
- SMS store permissions: container must be able to write `/data` (host
  `deploy/pi/data/`).

### No SMS history after container recreation

`data/` on the host is mounted at `/data`. If you removed `deploy/pi/data/` or
started the container without the bind mount, the database is lost/recreated.
Keep `data/` backed up locally if needed.

## Docker / host issues

### Bridge exits with tun or netns errors

- Needs `--privileged`, `/dev/net/tun`, `/var/run/netns` mounted rshared, and
  `/sys` read-only as in `start_container.sh`.
- Ensure `/var/run/netns` exists and Docker is run as root on the host.
- If running Docker inside WSL2 or a VM without XFRM/NET_NS support, the
  tunnel may fail; deploy on the Pi host as documented.

### Pi memory pressure

The reference Pi 3B+ has ~954 MB RAM and ran both containers comfortably, but
upstream bridge plus Asterisk image (~481 MB) is the main disk use. Monitor
`free -m` and `docker stats`; if memory is tight, avoid unnecessary extra
containers and keep logs trimmed.

## ODU-side caveats

- **`mtd2` (`efs2`) read caveat:** repeated read attempts of `/dev/mtd2`
  returned no bytes and reset the ODU. `mtd2` raw backup was not captured; all
  other 29/30 MTD partitions were read without issue. Do not rely on repeated
  `mtd2` reads; avoid touching it during normal operation.
- **ACS:** keep `EnableCWMP=0` (C0) if you want ACS effectively off. Do not set
  a reachable ACS URL or enable periodic inform unless intended.
- **C1/APN2:** enabled and saved in the reference deployment but not used by
  the Pi ePDG architecture. It can be reverted with `cml_client set
  Device.Cellular.AccessPoint.2.Enable=0` + `cml_client save`.
- **ODU flashes/reboots:** no flash writes or reboots were needed for the Pi
  bridge. If you change CML values, save via `cml_client save` only; back up
  first.
- **`jio_hb_service` heartbeat:** logs can show IPv6 DNS lookup failures for
  the Jio heartbeat host; observed pre-existing and did not affect data/voice
  operation.
