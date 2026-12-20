# Deployment

This walkthrough deploys the complete stack on a Raspberry Pi running Debian
12/13 (or Raspberry Pi OS 64-bit), with Docker and network access to the ODU.

## 1. Prerequisites

### Hardware / network

- Raspberry Pi 3B+ or newer, 64-bit OS, at least 1 GB RAM recommended (the
  reference deployment used a Pi 3B+ with ~954 MB RAM and a 30 GB rootfs).
- Pi and ODU reachable from each other on the LAN. The ODU factory LAN address
  is `192.168.225.1`; this guide uses `<ODU_LAN_IP>`.
- PC softphone on the same LAN as the Pi (`<PI_LAN_IP>`).
- Jio USIM active in the ODU; ODU attached to the 5G network and data APN
  connected.

### ODU SSH access

- SSH enabled on the ODU, root password known.
- The modem AT port is `/dev/smd11`, accessed through the ODU's `atcli`
  wrapper. Test from the Pi:
  ```bash
  ssh root@<ODU_LAN_IP> "atcli 'ATI'"
  ```
  The reply should include the modem model/firmware; `AT+CSIM` is used later
  by the bridge.
- The ODU's own periodic AT poll continues to run; do not disable it. The
  proxy serializes access with the same lock file (`/var/lock/scm_atcli_lock`)
  used by the ODU wrapper.
- ODU-side configuration changes are optional for this architecture and
  documented in [odu-reconnaissance.md](odu-reconnaissance.md). Ensure ACS
  stays disabled (the reference deployment set `EnableCWMP=0` and left the
  unreachable URL/periodic settings alone).

### Required data from the SIM/ODU

Collect these before filling the templates (all values are placeholders in
this repository):

| Value | How to obtain (read-only) | Example format |
|---|---|---|
| IMSI | `AT+CIMI` through `atcli`, or `cricli` | 15 digits |
| IMEI | `AT+CGSN` / `ATI` through `atcli`, or `cricli imei` | 15 digits |
| MSISDN | Operator/USIM `EF_MSISDN` via `cricli msisdn` | country code + number, digits only (no `+`) |
| MCC / MNC | Known for the carrier (Jio India: `405` / `856`) | 3 digits each |

## 2. Prepare the Pi

On Debian/DietPi:

```bash
sudo apt-get update
sudo apt-get install -y python3 openssh-client ca-certificates docker.io docker-cli
sudo systemctl enable --now docker
```

Verify Docker works and no other SIP service owns UDP 5060:

```bash
docker --version
sudo ss -lunp | grep ':5060 ' || true
```

Load the XFRM modules now and at boot (`xfrm.conf` contains `xfrm_user` and
`xfrm_interface`):

```bash
sudo cp deploy/pi/xfrm.conf /etc/modules-load.d/xfrm.conf
sudo modprobe xfrm_user xfrm_interface
lsmod | grep -E '^xfrm_(user|interface)'
```

## 3. Install the deployment files

Copy this repository's `deploy/pi/` contents to `/opt/gsm-sip-bridge` (or
another directory; the scripts resolve their own location, only the systemd
unit example assumes `/opt/gsm-sip-bridge`):

```bash
sudo mkdir -p /opt/gsm-sip-bridge
sudo cp -a deploy/pi/. /opt/gsm-sip-bridge/
sudo chown -R root:root /opt/gsm-sip-bridge
```

## 4. Create configuration from templates

```bash
cd /opt/gsm-sip-bridge

# Secrets used by gsm-sip-bridge config.toml
cp .env.example .env
chmod 600 .env

# ODU root password for at_proxy.py's SSH askpass
cp askpass.sh.example askpass.sh
chmod 700 askpass.sh

# Bridge runtime config
cp config.toml.example config.toml
chmod 600 config.toml

# Asterisk PJSIP config
cp asterisk/pjsip.conf.example asterisk/pjsip.conf
chmod 600 asterisk/pjsip.conf
```

Edit each file; see [configuration.md](configuration.md) for every field.
At minimum replace:

- `.env`: `CHANGE_ME_TRUNK_PASSWORD`, `CHANGE_ME_WEBUI_PASSWORD`
- `askpass.sh`: `CHANGE_ME_ODU_PASSWORD`
- `config.toml`: `YOUR_IMSI`, `YOUR_IMEI`, `YOUR_MSISDN` (MCC/MNC default to
  `405`/`856` for Jio India)
- `asterisk/pjsip.conf`: `YOUR_LAN_SUBNET`, `YOUR_PI_LAN_IP`,
  `CHANGE_ME_PHONE_PASSWORD`, `CHANGE_ME_TRUNK_PASSWORD` (must match `.env`'s
  `PBX_TRUNK_PASSWORD`).

Keep the same secret value in `.env` and `asterisk/pjsip.conf` for the trunk;
Asterisk does not read `.env`.

## 5. Install and start the AT proxy service

```bash
sudo cp gsm-at-proxy.service.example /etc/systemd/system/gsm-at-proxy.service
# If you did not deploy to /opt/gsm-sip-bridge, edit ExecStart and ODU_ASKPASS.
sudo systemctl daemon-reload
sudo systemctl enable --now gsm-at-proxy
systemctl status gsm-at-proxy --no-pager
ls -l /opt/gsm-sip-bridge/ttyODU
```

The unit runs `at_proxy.py` as a simple service with `Restart=always`. The
script defaults to `ODU_HOST=192.168.225.1`, `ODU_USER=root`, and
`ODU_ASKPASS=<script-dir>/askpass.sh`. Override with `Environment=` lines in
the unit if needed. Check the log if the PTY link does not appear:
`/opt/gsm-sip-bridge/logs/at_proxy.log`.

Quick functional test of the proxy without the container (optional):

```bash
python3 - <<'PY'
import os, select, time
fd = os.open('/opt/gsm-sip-bridge/ttyODU', os.O_RDWR | os.O_NOCTTY)
os.write(fd, b'ATI\r\n')
time.sleep(1)
print(os.read(fd, 4096).decode(errors='replace'))
os.close(fd)
PY
```

## 6. Start Asterisk

```bash
cd /opt/gsm-sip-bridge
./start_asterisk.sh
docker ps --filter name=asterisk
docker exec asterisk asterisk -rx 'pjsip show transports'
docker exec asterisk asterisk -rx 'pjsip show endpoints'
```

The first run builds `local/asterisk-pbx:22` from `asterisk/Dockerfile`
(downloads the pinned Asterisk 22.12.0 arm64 tarball) and starts the
`asterisk` container on host networking. Subsequent runs reuse the image.

## 7. Start the bridge

```bash
cd /opt/gsm-sip-bridge
./start_container.sh
docker ps --filter name=gsm-sip-bridge
docker logs --tail 100 gsm-sip-bridge
```

`start_container.sh` requires `ttyODU` (from the AT proxy) and `.env`; it
mounts `config.toml`, `vpcd.conf`, `container_entry.sh`, `data/`,
`/var/run/netns` (rshared), `/sys` (ro), `/dev/net/tun`, and the PTY. It starts
the upstream image with `--privileged --network host --init
--restart=unless-stopped` and `container_entry.sh` as entrypoint. If
`patched/gsm-sip-bridge` exists beside the script, it is bind-mounted over the
image binary (the shipped arm64 binary includes the Jio setup-time `UPDATE`
fix; see [troubleshooting.md](troubleshooting.md)).

Wait for the ePDG tunnel and IMS registration (first attempt can take a few
seconds; an early `vowifi-usim-bridge` failure before `pcscd` binds is
expected and retried by its loop). Check health:

```bash
docker ps --filter name=gsm-sip-bridge
docker exec gsm-sip-bridge gsm-sip-bridge --config /etc/gsm-sip-bridge/config.toml vowifi-plmn
docker logs --tail 200 gsm-sip-bridge
```

Expected: container `healthy`; PLMN `405 856`; strongSwan IKE/CHILD SAs in
netns `ims0`; IMS REGISTER `200 OK`; Agent A `Registered`.

## 7a. Optional SMS notification API

Asterisk is only needed for SIP phones. The bridge plus its built-in web UI
API can send/receive SMS without it. For an authenticated HTTP notification
endpoint, start the optional third container after the bridge:

```bash
cd /opt/gsm-sip-bridge
# set SMS_API_KEY (and optionally SMS_API_DEFAULT_TO, SMS_API_COUNTRY_CODE) in .env
./start_sms_api.sh
docker ps --filter name=sms-api
curl -sS http://127.0.0.1:8090/health
```

The API runs in its own container/image and talks to the bridge's local web
UI API; it does not depend on Asterisk. Example send:

```bash
curl -sS -X POST "http://<PI_LAN_IP>:${SMS_API_PORT:-8090}/sms" \
  -H "Authorization: Bearer ${SMS_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"to":"<10-digit-mobile>","text":"Notification"}'
```

`to` is optional when `SMS_API_DEFAULT_TO` is set. Use `./start_container.sh`,
`./start_asterisk.sh`, and `./start_sms_api.sh` independently to run only the
services you need. On bridge startup the container logs the web UI password
(`[entrypoint] Web UI password: ...`) when `WEBUI_PASSWORD` is set.

## 8. Verify end-to-end

See [verification.md](verification.md). Minimum checks:

1. Asterisk: `pjsip show contacts` lists both the `gsmbridge` trunk contact
   and the phone `1001` once registered.
2. Bridge web UI: `http://<PI_LAN_IP>:8080/` loads; log in with the password
   from `.env`; line status shows registered, tunnel up, health ok, PBX
   registered.
3. Register a PC softphone with extension `1001` and the phone password; it
   should get `200 OK`.
4. Place an outbound test call to a third-party mobile number and receive an
   inbound call to the SIM number.
5. Send/receive an SMS through the web UI.

## 9. ODU-side changes (optional, reversible)

See [odu-changes.md](odu-changes.md) for the complete record of what was
changed inside the ODU (exact CML values, commands, on-device backup, and
rollback). The reference deployment applied two CML changes and verified device
health:

- **C0 (ACS off):** `Device.ManagementServer.EnableCWMP=0`; URL left at
  `https://0.0.0.0`, `PeriodicInformEnable=0`, `X_SC_CWMP_Status=None`.
- **C1 (optional APN2 enable):** `Device.Cellular.AccessPoint.2.Enable=1` and
  `X_RJIL_PDP_Type=IPv4v6`, then saved. APN2 was not used by the final
  VoWiFi path (the bridge uses its own ePDG tunnel) and remains disconnected.

Both use `cml_client set ...` followed by `cml_client save`, which writes the
CML config on the ODU (`/data/oem/conf.tar.bz2`); no flash partitions are
erased or rewritten. Before any change, back up the current CML values
read-only. To revert:

```bash
# C0 revert (only if you want stock TR-069 behavior)
cml_client set Device.ManagementServer.EnableCWMP=1
cml_client save
# C1 revert
cml_client set Device.Cellular.AccessPoint.2.Enable=0
cml_client save
```

Do not change networking, VLAN, firewall, or APN1 settings.

## 10. Updates

- **Upstream bridge image:** `docker pull ghcr.io/selvakn/gsm-sip-bridge:latest`,
  keep `deploy/pi/patched/gsm-sip-bridge` in place unless upstream includes
  the setup-time `UPDATE` fix (see [troubleshooting.md](troubleshooting.md)),
  then rerun `start_container.sh` (graceful stop cleans up the netns).
- **Prebuilt patched image:** GitHub Actions publishes the arm64 image
  `ghcr.io/<github-owner>/jodu51642-sip-gsm-sip-bridge:latest`; run the start
  script with `GSM_IMAGE` set to it. See README "GitHub Actions packages".
- **Asterisk:** update the tarball URL/version in `asterisk/Dockerfile`
  deliberately, rebuild (`docker build -t local/asterisk-pbx:22 asterisk`),
  restart.
- **Config templates:** compare `.example` files and apply changes manually;
  do not copy placeholders over your rendered configs.

## 11. Rollback / removal

```bash
cd /opt/gsm-sip-bridge
docker stop gsm-sip-bridge asterisk
docker rm gsm-sip-bridge asterisk
sudo systemctl disable --now gsm-at-proxy
```

Remove `/opt/gsm-sip-bridge` if no data is needed (the `data/store.db` SMS
store and logs are inside). Optionally `docker rmi local/asterisk-pbx:22`.
No ODU dependency remains other than the AT proxy; ODU-side C0/C1 changes can
be reverted as shown above.
