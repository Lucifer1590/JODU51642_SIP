# ODU-side changes (what was changed inside the ODU)

This page is the authoritative record of every change made **inside the ODU**
during this project. Everything else was done on the Raspberry Pi or local host.
Values below are technical config values only; no device-unique identifiers or
PII are included.

## 1. Summary of changes

| ID | ODU CML URI / path | Before | After | Why | Persisted by |
|---|---|---|---|---|---|
| **C0** | `Device.ManagementServer.EnableCWMP` | `1` | `0` | Keep TR-069/ACS literally disabled; URL and periodic inform were already inert | `cml_client save` |
| **C1a** | `Device.Cellular.AccessPoint.2.Enable` | `0` | `1` | Enable the existing `ims` APN (optional; not used by final Pi VoWiFi/ePDG path) | `cml_client save` |
| **C1b** | `Device.Cellular.AccessPoint.2.X_RJIL_PDP_Type` | `IPv4` | `IPv4v6` | Dual-stack PDP for APN2 (OTA PDP type was already IPv4v6) | `cml_client save` |
| **FS-1** | `/systemrw/backup-20261220/data/` | absent | copy of `/systemrw/data` | On-device pre-change backup | filesystem |
| **FS-2** | `/data/oem/conf.tar.bz2` | previous CML config | updated CML config archive | Persist C0/C1 via `cml_client save` | `cml_client save` |

No other persistent ODU config was intentionally modified.

## 2. Exact commands applied on the ODU

```sh
# C0 - ACS off (URL/periodic inform left unchanged)
cml_client set Device.ManagementServer.EnableCWMP=0
cml_client save

# C1 - back up current /systemrw/data on-device, then enable APN2 / dual-stack
mkdir -p /systemrw/backup-20261220
cp -a /systemrw/data /systemrw/backup-20261220/data
cml_client set Device.Cellular.AccessPoint.2.Enable=1
cml_client set Device.Cellular.AccessPoint.2.X_RJIL_PDP_Type=IPv4v6
cml_client save
```

`cml_client save` writes the CML configuration archive
(`/data/oem/conf.tar.bz2`, UBIFS `/data`). No `flash_erase`, `nandwrite`,
`mtd_write`, format, factory reset, firstboot, or `sysupgrade` was run; no raw
MTD/UBI partition was written. No reboot was issued during C0/C1 or the Pi
deployment (the earlier `mtd2` backup probe caused resets during
reconnaissance; see [odu-reconnaissance.md](odu-reconnaissance.md)).

## 3. Verified CML values after the changes

Read-only verification (`cml_client get ...`) confirms:

| CML URI | Value | Status |
|---|---|---|
| `Device.ManagementServer.EnableCWMP` | `0` | changed by C0 |
| `Device.ManagementServer.URL` | `https://0.0.0.0` | unchanged (inert/placeholder ACS URL) |
| `Device.ManagementServer.PeriodicInformEnable` | `0` | unchanged |
| `Device.ManagementServer.PeriodicInformInterval` | `86400` | unchanged |
| `Device.ManagementServer.STUNEnable` | `0` | unchanged |
| `Device.ManagementServer.X_SC_CWMP_Status` | `None` | no ACS connection |
| `Device.Cellular.AccessPoint.1.Enable` | `1` | unchanged; APN1 `jionet` |
| `Device.Cellular.AccessPoint.2.Enable` | `1` | changed by C1a |
| `Device.Cellular.AccessPoint.2.APN` | `ims` | unchanged (name was already configured) |
| `Device.Cellular.AccessPoint.2.X_RJIL_PDP_Type` | `IPv4v6` | changed by C1b |
| `Device.Cellular.AccessPoint.2.X_RJIL_OTA_PDP_Type` | `IPv4v6` | unchanged |
| `Device.Cellular.AccessPoint.2.X_RJIL_CLAT_Enable` | `1` | unchanged |
| `Device.Cellular.AccessPoint.2.X_SC_InterfaceName` | `rmnet_data1` | configured/assigned |
| `Device.Cellular.X_RJIL_ActiveAccessPointNumber` | `1` | APN1 remains the active data APN |
| `Device.Cellular.X_RJIL_CurrentHandleProfile` | `1` | profile `jionet` |
| `Device.X_RJIL_SON.SelfDiagnostics.NetworkConnection` | `APN1(jionet):IPv4 Connected, IPv6 Connected; APN2(ims):IPv4 Disconnected, IPv6 Disconnected` | APN2 enabled but not active |

Operational verification after the changes:

- `cml_client changes` reports `10` service changes (`apn`, `nas`, `wwan`)
  after save — the same post-save service-change flags noted in the earlier
  implementation report; it did not prevent normal operation.
- APN1 `jionet` stayed the active data bearer; data connectivity worked
  (ICMP to `8.8.8.8` succeeded) and the ODU's SSH/LAN services remained
  reachable.
- APN2 `ims` is enabled but its IPv4/IPv6 status is Disconnected; it is not
  used by the final `gsm-sip-bridge` ePDG architecture.
- The active data interface name can be reassigned by the ODU across
  reconnects (e.g. `rmnet_data0` was seen at reconnaissance; `rmnet_data1` was
  the active APN1 interface at the later check). Treat the interface name as
  dynamic; the active APN/profile is the meaningful state.
- No ACS host was configured and `X_SC_CWMP_Status` stayed `None`; ACS remains
  effectively off.

## 4. Filesystem changes inside the ODU

| Path | Type | Notes |
|---|---|---|
| `/systemrw/backup-20261220/data/` | directory copy | On-device backup of `/systemrw/data` made during the change window; verified present. Keep for local rollback or delete manually if a zero-footprint ODU is desired. |
| `/data/oem/conf.tar.bz2` | file | Updated by `cml_client save`; contains the persisted CML config. It is device-local and not copied to this public repo. |
| `/tmp/mtdread*` | transient | Reconnaissance helper uploaded to tmpfs and cleared by the device resets; not persistent. |

Not changed by these actions:

- `/persist` contents, rootfs (mounted read-only), MTD/UBI partition layout.
- APN1 `jionet` definition, APN1 username/password, interface/VLAN/bridge
  config, firewall rules, routing config, SIM/modem settings.
- `Device.ManagementServer.URL` (`https://0.0.0.0`), periodic-inform flags,
  interval, STUN setting, and any ACS/TR-069 provisioning flags other than
  `EnableCWMP=0`. No ACS URL was ever set.
- No intentional reboot; no flash erase/format/raw write.

## 5. Files added/replaced to make SIP/VoWiFi work

The SIP/VoWiFi stack runs on the Raspberry Pi. No SIP binaries or new files
were uploaded inside the ODU; the ODU only supplies the USIM/AT path over SSH
(`/dev/smd11`). Inside the ODU, only the C0/C1 config changes and the backup /
config archive described above were made.

### 5.1 Runtime files on the Pi (reference deployment)

| Pi path | Repo template / source | Purpose |
|---|---|---|
| `/workspace/askpass.sh` | `deploy/pi/askpass.sh.example` | ODU SSH password helper for `at_proxy.py` (mode 700; git-ignored). |
| `/workspace/gsm-sip-bridge/at_proxy.py` | `deploy/pi/at_proxy.py` | PTY AT proxy: each command on `/dev/ttyODU` becomes one locked `atcli` call over SSH to the ODU. |
| `/workspace/gsm-sip-bridge/ttyODU` | generated by `at_proxy.py` | Symlink to the proxy PTY; bind-mounted at `/dev/ttyODU` inside the bridge container. |
| `/workspace/gsm-sip-bridge/config.toml` | `deploy/pi/config.toml.example` | Bridge config: SIP trunk to Asterisk (`127.0.0.1:5060`, user `gsmbridge`), VoWiFi/IMS line, `pcsc_reader`, IMSI/IMEI/MSISDN overrides, SMS, web UI. Real identity values live here, not in git. |
| `/workspace/gsm-sip-bridge/.env` | `deploy/pi/.env.example` | Secrets `PBX_TRUNK_PASSWORD`, `WEBUI_PASSWORD`; passed with `--env-file`. |
| `/workspace/gsm-sip-bridge/vpcd.conf` | `deploy/pi/vpcd.conf` | Custom PC/SC reader `Jio ODU SIM` (`libifdvpcd.so`, port 15963); mounted at `/etc/reader.conf.d/vpcd`. |
| `/workspace/gsm-sip-bridge/container_entry.sh` | `deploy/pi/container_entry.sh` | Container entrypoint: starts the standalone `vowifi-usim-bridge` retry loop, then `gsm-sip-bridge supervise`. |
| `/workspace/gsm-sip-bridge/start_container.sh` | `deploy/pi/start_container.sh` | Starts the `gsm-sip-bridge` Docker container with host networking, privileged mode, `/dev/net/tun`, `ttyODU`, config/env, netns and `/sys` mounts. |
| `/workspace/gsm-sip-bridge/data/` | runtime (git-ignored) | Bind-mounted at `/data`; holds `store.db` (SMS/bridge state). |
| `/workspace/gsm-sip-bridge/logs/` | runtime (git-ignored) | AT proxy log (`at_proxy.log`). |
| `/workspace/gsm-sip-bridge/asterisk/pjsip.conf` | `deploy/pi/asterisk/pjsip.conf.example` | Asterisk PJSIP transport and endpoints `1001` (softphone) and `gsmbridge` (bridge trunk), with passwords. |
| `/workspace/gsm-sip-bridge/asterisk/extensions.conf` | `deploy/pi/asterisk/extensions.conf` | Asterisk dialplan: phone outbound prefix normalization, bridge trunk outbound, inbound ring to `1001`. |
| `/workspace/gsm-sip-bridge/asterisk/logger.conf` | `deploy/pi/asterisk/logger.conf` | Asterisk logging config. |
| `/workspace/gsm-sip-bridge/asterisk-build/Dockerfile` | `deploy/pi/asterisk/Dockerfile` | Builds the `local/asterisk-pbx:22` image (Asterisk 22.12.0 arm64). |
| `/workspace/gsm-sip-bridge/gsm-at-proxy.service` (also installed at `/etc/systemd/system/gsm-at-proxy.service`) | `deploy/pi/gsm-at-proxy.service.example` | systemd unit that runs `/usr/bin/python3 /workspace/gsm-sip-bridge/at_proxy.py`; enabled and active. |
| `/workspace/gsm-sip-bridge/xfrm.conf` (also installed at `/etc/modules-load.d/xfrm.conf`) | `deploy/pi/xfrm.conf` | Loads `xfrm_user` and `xfrm_interface` for strongSwan ePDG; loaded at boot. |

Runtime containers created from those files:

| Container | Image | Role |
|---|---|---|
| `gsm-sip-bridge` | `ghcr.io/selvakn/gsm-sip-bridge:latest` (upstream v8.29.0) | VoWiFi/ePDG, IMS-AKA, SIP trunk, media/SMS, web UI, pcscd/vpcd. |
| `asterisk` | `local/asterisk-pbx:22` (built from `asterisk-build/Dockerfile`) | SIP PBX/registrar; endpoints `1001`, `gsmbridge`. |

### 5.2 Files in this repository

All deployment/runtime templates are under `deploy/pi/`:

- `deploy/pi/at_proxy.py`
- `deploy/pi/askpass.sh.example`
- `deploy/pi/.env.example`
- `deploy/pi/config.toml.example`
- `deploy/pi/container_entry.sh`
- `deploy/pi/start_container.sh`
- `deploy/pi/start_asterisk.sh` (repository convenience script; the reference Pi deployment used equivalent manual `docker build`/`docker run` commands and did not have this file)
- `deploy/pi/vpcd.conf`
- `deploy/pi/xfrm.conf`
- `deploy/pi/gsm-at-proxy.service.example`
- `deploy/pi/asterisk/Dockerfile`
- `deploy/pi/asterisk/pjsip.conf.example`
- `deploy/pi/asterisk/extensions.conf`
- `deploy/pi/asterisk/logger.conf`
- `deploy/pi/README.md`

Documentation/metadata files (not required at runtime): `README.md`,
`LICENSE`, `.gitignore`, and `docs/*.md` (including this file).

## 6. Rollback

Individual rollback (read back after each step, no reboot required):

```sh
# Revert C1 (APN2 back to disabled, PDP type back to IPv4)
cml_client set Device.Cellular.AccessPoint.2.Enable=0
cml_client set Device.Cellular.AccessPoint.2.X_RJIL_PDP_Type=IPv4
cml_client save

# Revert C0 (restore stock EnableCWMP=1; only if you want stock TR-069 flag)
cml_client set Device.ManagementServer.EnableCWMP=1
cml_client save
```

- C1 revert restores the pre-change APN2 state; APN1 and the active data path
  are unaffected.
- C0 revert restores `EnableCWMP=1` while leaving the inert `URL=https://0.0.0.0`
  and `PeriodicInformEnable=0` settings untouched.
- For full-config restoration, the on-device backup
  `/systemrw/backup-20261220/data/` and external backups (kept locally, not in
  this repository) contain pre-change copies. Restore only with care; the
  targeted `cml_client` reverts above are sufficient for C0/C1.
- `/systemrw/backup-20261220` can be removed manually if you no longer want the
  on-device backup copy: `rm -rf /systemrw/backup-20261220` (optional; verify
  before deleting).
