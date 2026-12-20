#!/bin/sh
set -u
BIN=/usr/local/bin/gsm-sip-bridge
CFG=/etc/gsm-sip-bridge/config.toml

# Show the Web UI credential once when the container starts so the first-time
# password can be read from docker logs without digging into .env/config.toml.
if [ -n "${WEBUI_PASSWORD:-}" ]; then
    echo "[entrypoint] Web UI password: ${WEBUI_PASSWORD}"
fi

# This line is configured as pcsc_reader (the ODU modem is not USB-enumerated),
# so `supervise` does not spawn vowifi-usim-bridge itself. Keep one alive
# against pcscd's custom-named vpcd slot; it retries until pcscd listens on
# port 15963. The first attempt before pcscd is ready fails and the loop
# retries after one second.
(
    while true; do
        "$BIN" --config "$CFG" vowifi-usim-bridge \
            --modem /dev/ttyODU --vpcd-host 127.0.0.1 --vpcd-port 15963
        sleep 1
    done
) &

exec "$BIN" --config "$CFG" supervise
