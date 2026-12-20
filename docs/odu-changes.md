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

## 5. Rollback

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
