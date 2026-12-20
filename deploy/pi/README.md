# Pi deployment files

This directory is the complete runtime bundle for the Raspberry Pi. See
[../../docs/deployment.md](../../docs/deployment.md) for the full walkthrough
and [../../docs/configuration.md](../../docs/configuration.md) for every
placeholder.

Files:

- `at_proxy.py` — PTY AT proxy for the ODU `/dev/smd11` port (systemd unit
  example: `gsm-at-proxy.service.example`).
- `askpass.sh.example` — copy to `askpass.sh` (chmod 700) with the ODU root
  password.
- `.env.example` — copy to `.env`; sets `PBX_TRUNK_PASSWORD` and
  `WEBUI_PASSWORD` (and documents `PHONE_PASSWORD` for Asterisk).
- `config.toml.example` — copy to `config.toml`; gsm-sip-bridge PBX-trunk
  configuration.
- `container_entry.sh` — container entrypoint: starts the standalone
  `vowifi-usim-bridge` loop and then `gsm-sip-bridge supervise`.
- `start_container.sh` — starts the `gsm-sip-bridge` Docker container.
- `start_asterisk.sh` — builds (if needed) and starts the `asterisk` container.
- `start_sms_api.sh` — starts the optional authenticated SMS API container
  (`sms-api/`: Python service + Dockerfile); requires `SMS_API_KEY` in `.env`.
  Run it only if you want HTTP notifications; it does not need Asterisk.
- `vpcd.conf` — custom PC/SC reader configuration (`Jio ODU SIM`).
- `xfrm.conf` — kernel modules loaded at boot (`xfrm_user`, `xfrm_interface`).
- `asterisk/` — Asterisk Dockerfile, PJSIP template, dialplan, logger config.

No generated state is tracked: `.env`, `askpass.sh`, `ttyODU`, `data/`, and
`logs/` are git-ignored.
