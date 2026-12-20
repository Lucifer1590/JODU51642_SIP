# Privacy and public-repository hygiene

The repository is written to be safe for a public GitHub upload: **no
personally identifiable information (PII), customer secrets, device-unique
identifiers, or user-specific network values** are tracked.

## What is intentionally excluded

| Category | Examples | Why excluded |
|---|---|---|
| Subscriber identity | IMSI, MSISDN, ICCID, eSIM EID | Personal/subscriber identifiers |
| Device identity | IMEI, serial number, PCBA revision string, attestation IDs | Unique device identifiers |
| Network identifiers | MAC addresses (LAN/WAN/Wi-Fi/BLE), SSID/BSSID | Unique/potentially locating |
| Secrets | ODU root password, Pi SSH password, PBX phone/trunk passwords, web UI password, CML/TRX credentials, session tokens | Authentication secrets |
| Local addressing | LAN IPs, subnets, hostnames, WSL/Windows host paths or usernames | User/environment-specific |
| Local state | SMS contents, `data/store.db`, logs (`at_proxy.log`, bridge/Asterisk logs) | Runtime/private data |
| Raw backups | MTD/UBI images, firmware dumps, rootfs/data tarballs, full recon command logs | Large and contain device-specific config/identifiers |
| Other identifiers | Provisioning tokens, cookies, SIM/eSIM metadata not needed for setup | Not required publicly |

## What is included

Only technical, product/carrier-level facts needed to reproduce the build:

- ODU model (`JODU51642`), SoC/platform, firmware/kernel family, partition
  layout, generic hardware descriptions.
- Carrier-level PLMN (`405`/`856` = Jio India), ePDG FQDN pattern, codec names,
  IMS protocol details.
- Software names/versions and upstream URLs.
- Ports, file paths, service names, config keys, dialplan logic.
- Generic software-generated constants (e.g., USIM AID) where useful and not
  subscriber-specific.
- Placeholders such as `<ODU_LAN_IP>`, `<PI_LAN_IP>`, `<LAN_SUBNET>`,
  `<YOUR_IMSI>`, `<YOUR_IMEI>`, `<YOUR_MSISDN>`, `<CHANGE_ME_*>`.

## Placeholder conventions

- `YOUR_IMSI`, `YOUR_IMEI`, `YOUR_MSISDN`: replace with your SIM/ODU values.
- `YOUR_PI_LAN_IP`, `YOUR_LAN_SUBNET`: replace in `asterisk/pjsip.conf`.
- `CHANGE_ME_*`: replace with your chosen secrets in `.env`/`askpass.sh`/
  `asterisk/pjsip.conf`.
- `192.168.225.1` in code/docs is the ODU's factory LAN default, not a user's
  private address; override `ODU_HOST` if your ODU uses another address.

## Git-ignored generated files

The following are excluded via `.gitignore`; keep them local:

```text
.env
askpass.sh
config.toml
deploy/pi/config.toml
deploy/pi/asterisk/pjsip.conf
ttyODU
data/
logs/
*.log
*.pid
backup/
backups/
```

The committed files are templates only (`.env.example`, `askpass.sh.example`,
`config.toml.example`, `pjsip.conf.example`).

## Pre-publish checklist

Before pushing to a public remote:

1. `git status --short --ignored` — confirm no generated files are staged;
   only templates and docs should be tracked.
2. Search the staged tree for real values:
   ```bash
   git grep -nE '192\.168\.[0-9]+\.[0-9]+|CHANGE_ME|YOUR_' 
   ```
   Review every hit: `CHANGE_ME_*`/`YOUR_*` are intentional placeholders;
   remove any real private IP/hostname/path left by accident.
3. Search for 10–15 digit numbers (phone/IMEI/IMSI-like):
   ```bash
   git grep -nE '[0-9]{10,15}'
   ```
   Expected hits are technical constants/versions (e.g., AID, ports, build
   dates); there should be no phone number/IMEI/IMSI/ICCID.
4. Check passwords/names/usernames in templates: only `CHANGE_ME_*` should
   appear.
5. Confirm `data/`, `logs/`, `backup*/` are untracked and not committed.
6. If a real secret was ever committed, rotate it and rewrite history before
   publishing; deleting it in a later commit is not enough.

## Notes

- Public source URLs contain upstream authors' handles (GitHub usernames);
  these are public attribution, not private PII from this deployment.
- Keep your filled-in `.env`, `askpass.sh`, `config.toml`, and
  `asterisk/pjsip.conf` private; they contain the actual secrets/numbers.
- The ODU's own recon/backups and command logs remain local; only this
  sanitized documentation is public.
