# JODU51642 ODU reconnaissance (sanitized)

Read-only reconnaissance of the Jio AirFiber ODU used for this project.
Device-unique identifiers (serial, PCBA revision string, MAC addresses, IMEI,
IMSI, ICCID, eSIM EID, MSISDN) and local IPs/hostnames are deliberately
omitted; see [privacy.md](privacy.md).

## 1. Platform

| Field | Value |
|---|---|
| Model | `JODU51642` |
| ODM / customer | Sercomm / Reliance |
| SoC / modem | Qualcomm SDX65 (`SDXLEMUR`), single-core Cortex-A7, ARMv7 |
| Kernel / OS | Linux `5.4.242-perf` armv7l (QTI Linux, `ID=qti-distro-nogplv3-perf`; not OpenWrt) |
| RAM / swap | ~214 MiB RAM + ~107 MiB zram swap |
| Firmware | `JODU51642_REL_15_00_00_S` (build 2024-02-01), modem firmware `MPSS.DE.4.0.c1-00080-OLYMPIC_GENALL_PACK-1.45050.14` |
| Rootfs | Read-only UBIFS; writable data/persist volumes below |
| SELinux | Permissive |

Hardware notes:

- Modem integrated on-die (no USB modem/MHI device); no Wi-Fi hardware; no
  SD/eMMC. Realtek RTL8168 Gigabit Ethernet (one LAN port).
- Bluetooth Realtek RTL8761B on `ttyHS0`.
- Console `ttyMSM0`, USB gadget serial `ttyGS0`.
- ODU LAN runs a bridge (`bridge0`) with the Ethernet port; `rmnet_data0` is
  the 5G data bearer.

## 2. Flash map (512 MiB NAND, erase size 256 KiB)

| mtd | Name | Size | Notes |
|---|---|---|---|
| 0 | sbl | 2.5 MiB | bootloader (ELF) |
| 1 | mibib | 2.5 MiB | partition metadata |
| 2 | efs2 | 11 MiB | modem EFS2; **repeated raw reads reset the ODU — no raw backup** |
| 3 | tz | 1.75 MiB | TrustZone |
| 4 | tz_devcfg | 1 MiB | TrustZone config |
| 5 | ddr | 1.5 MiB | mostly zeros |
| 6 | apdp | 1 MiB | ELF |
| 7 | xbl_config | 1 MiB | ELF |
| 8 | xbl_ramdump | 1 MiB | ELF |
| 9 | multi_image | 1 MiB | ELF |
| 10 | multi_image_qti | 1 MiB | ELF |
| 11 | aop | 1 MiB | ELF |
| 12 | qhee | 1 MiB | ELF |
| 13 | abl | 1 MiB | ELF |
| 14 | uefi | 2.5 MiB | ELF |
| 15 | toolsfv | 1.5 MiB | mostly zeros |
| 16 | loader_sti | 1.5 MiB | mostly zeros |
| 17 | boot | 19 MiB | Android boot image |
| 18 | scrub | 1 MiB | mostly zeros |
| 19 | logfs | 1 MiB | mostly zeros |
| 20 | modem | 90.25 MiB | UBI `ubi1` → volume `modem` (85 MiB), mounted `/firmware` |
| 21 | misc | 1.75 MiB | UBI image |
| 22 | devinfo | 1.5 MiB | sparse device info |
| 23 | recovery | 19 MiB | recovery boot image |
| 24 | fota | 1.75 MiB | device tree/GPIO data |
| 25 | recoveryfs | 39.75 MiB | recovery filesystem UBI |
| 26 | sec | 1 MiB | attestation certificates |
| 27 | ipa_fw | 1 MiB | IPA firmware |
| 28 | usb_qti | 1 MiB | USB config |
| 29 | system | 300.25 MiB | UBI `ubi0` (1201 PEBs, 0 bad) with five UBIFS volumes |

`ubi0` volumes:

| Vol | Name | Size | Mount | Role |
|---|---|---|---|---|
| 0 | rootfs | 98.0 MiB | `/` (ro) | main rootfs |
| 1 | usrfs | 159.8 MiB | `/data` (rw) | writable data/logs/configs/OEM files |
| 2 | cachefs | 10.1 MiB | `/cache` (rw) | cache/recovery |
| 3 | systemrw | 6.0 MiB | `/systemrw` (rw) + bind mounts into `/etc/data/*`, `/etc/bluetooth`, `/etc/usb` | persistent writable config |
| 4 | persist | 6.0 MiB | `/persist` (rw) | calibration/OEM certificates |

Live config files are bind-mounted from `systemrw/data/` into `/etc/data`
(`default_all.cfg`, `dsi_config.xml`, `RIL.conf`, `netmgr_config.xml`,
`qmi_ip_cfg.xml`, `mobileap_cfg.xml`, `mobileap_firewall.xml`,
`dnsmasq.conf`, `qti_socksv5*`, `ipa/*`, `hosts`).

## 3. Network

- `bridge0` LAN gateway/DHCP/DNS/HTTPS/AT server; default factory address
  `192.168.225.1/24` (see `<ODU_LAN_IP>`).
- `rmnet_data0` (IPA): 5G SA data bearer, IPv4 + IPv6 + default routes; MTU
  locked around 1372/1400.
- `rmnet_data1` down (APN2 `ims` initially disabled; see C1 below).
- No VLANs or active tunnels.
- DNS resolved through the carrier; public IPv4/IPv6 connectivity verified
  during recon.
- Firewall: LAN-facing services only for SSH/HTTPS/AT; WAN SSH blocked.

### APN state at recon

- Modem profile 1: `jionet`, IPv4v6, active (CGACT 1,1); profiles 38/39
  `cv2x` inactive.
- CML APN1 `jionet`, enabled, IPv4+IPv6 connected on `rmnet_data0`.
- CML APN2 `ims`, initially **disabled**, unconfigured `rmnet_data1`; no
  separate `ims` profile in modem CGDCONT.
- `AT+CGCONTRDP=1` had empty P-CSCF fields (only `jionet` active).

## 4. Services and management surface

- PID 1 systemd, ~110 units; notable vendor daemons: `sercomm_cml` (data model),
  `sercomm_son`, `sercomm_cwmp`, `custom_at_server`, `crid`/`cricli` (radio/SMS
  interface), `QCMAP_ConnectionManager`, `netmgrd`, `atfwd_daemon`,
  `port_bridge`, `jio_hb_service`, `rjiledc`, dnsmasq, lighttpd.
- Useful listeners:
  - TCP 443 lighttpd web UI (HTTPS)
  - TCP 22 SSH (LAN)
  - TCP 6666 `custom_at_server` (unauthenticated LAN AT socket; limited verbs)
  - TCP 7547 TR-069 CWMP connection-request server
  - TCP/UDP 53, UDP 67/547 dnsmasq DHCP/DNS
  - loopback adb 5037
- SMS/AT interface: `/usr/scm_script/scm_atcli.sh` wraps `atcli` with
  `flock` + `timeout`. The modem AT device is `/dev/smd11`.
- CML CLI (`cml_client`) exposes the device data model; `cml_client get ...`
  is read-only, `set` + `save` updates `/data/oem/conf.tar.bz2`.

## 5. VoIP / IMS findings

- **No host SIP/VoLTE client** exists on the ODU: no asterisk/pjsip/JUICE/
  mediagw/voice app in binaries or process list.
- QCMAP exposes network-assigned P-CSCF/SIP-server info and a SIP ALG, but not
  a SIP UA.
- QRTR services include IMS settings (18), IMS application (33), Voice (9),
  WMS (5), CS videotelephony (29), UIM (11), AT (8); none consumed by a host
  IMS client.
- Modem MCFG contains IMS provisioning strings (IMS SIP config, SMS config,
  voice/SMS domain prefs, `vowifi.jio.com`, APN/DNN `jionet`, `ims`, `sos`).
- Physical slot 0 USIM: READY, PIN1 disabled. USIM ISIM files (EF_IMPI,
  EF_IMPU, domain) are not present at the USIM path (`rc:20`), so Jio IMS
  authentication is via USIM AKA/EAP-AKA or derived credentials rather than
  stored IMPI/IMPU.
- EF_MSISDN record is present; IMSI/IMEI readable via AT (`AT+CIMI`,
  `AT+CGSN`/`ATI`) and `cricli`.
- SMS: `cricli get_msg_list 0/1` works; capacity SIM 10/10, NV 23/23.
  `AT+CMGF?` 0 (PDU), `AT+CGSMS?` 2 (packet). Outbound SMS from the ODU's own
  CRI path returned `rc=21` (NETWORK NOT READY) in earlier testing; the
  Pi bridge uses IMS SMS and was verified separately.
- eSIM stack present but inactive; unused for this deployment.

## 6. ACS / TR-069 state and changes

For the complete, authoritative list of changes made inside the ODU (exact
CML values, on-device backup, verified post-change state, rollback), see
[odu-changes.md](odu-changes.md).

At reconnaissance:

- `Device.ManagementServer.EnableCWMP=1`
- `URL=https://0.0.0.0` (unroutable/invalid)
- `PeriodicInformEnable=0`; `X_SC_CWMP_Status=None`
- CWMP process running, but no ACS registration connected.

Applied C0 (to keep ACS off while preserving URL/periodic settings):

```bash
cml_client set Device.ManagementServer.EnableCWMP=0
cml_client save
```

Verified after: `EnableCWMP=0`, URL `https://0.0.0.0`, `PeriodicInformEnable=0`,
`X_SC_CWMP_Status=None`.

Applied C1 (optional; enabled the existing IMS APN, later found unnecessary
for the Pi ePDG design but left saved):

```bash
cml_client set Device.Cellular.AccessPoint.2.Enable=1
cml_client set Device.Cellular.AccessPoint.2.X_RJIL_PDP_Type=IPv4v6
cml_client save
```

Verified after: APN2 enabled with PDP IPv4v6, still disconnected/unused;
APN1 `jionet` remained connected and the device operational. Revert C1 with
`Enable=0` (and PDP type back to IPv4 if desired) + `save` if a minimal config
is preferred.

No flash erase/format/write was performed. Only CML config persistence
(`/data/oem/conf.tar.bz2`) changed.

## 7. mtd2 `efs2` read anomaly

Reading `/dev/mtd2` (raw MTD EFS2, 11 MiB) returned no data and caused the ODU
to reset each time. Eight attempts were made; the ODU recorded eight resets,
then remained stable and operational. All other partitions (`mtd0,1,3–29`,
including the 300 MiB `mtd29`) were read cleanly. Raw backup for `mtd2` was
therefore not captured; the partition is marked as a known caveat rather than
retried indefinitely. The final state after recon was PS attached, NR5G_SA
registered, APN1 connected, SMS stores readable.

## 8. Backup artifacts (kept local, not in this public repo)

Backups were written under a local backup directory, never stored on the
ODU's flash:

- `raw/`: 29/30 MTD raw `.bin.gz` images (all except `mtd2`), gzip-tested,
  SHA-256 manifest (45 entries) all OK.
- `ubi/`: `ubireader_extract_images` logical volumes from `mtd29` (`ubi0`)
  and `mtd20` (`ubi1` modem).
- `files/`: extracted UBIFS trees (rootfs, data, cachefs, systemrw, persist,
  firmware).
- Tarballs: rootfs, `/etc`, persist, systemrw, data, firmware, cache —
  gzip-tested.

Raw backups and logs are **not** committed to this repository because they
contain device-unique identifiers and factory config strings. Store them
privately if needed for full-brick recovery.

## 9. Rollback notes

- C0/C1: reversible via `cml_client set ...` + `cml_client save` as above.
- Pre-change CML values were recorded read-only; keep private backups if you
  plan to restore exact vendor state.
- Pi bridge is independent and reversible by stopping containers + AT proxy
  service; no ODU runtime dependency remains except the optional AT proxy
  service.
