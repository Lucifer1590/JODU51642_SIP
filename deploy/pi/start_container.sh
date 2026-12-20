#!/bin/bash
set -euo pipefail
BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PTY="$(readlink -f "$BASE_DIR/ttyODU" 2>/dev/null || true)"

if [ -z "$PTY" ] || [ ! -c "$PTY" ]; then
    echo "PTY $BASE_DIR/ttyODU missing; is at_proxy.py running?" >&2
    exit 1
fi
if [ ! -f "$BASE_DIR/.env" ]; then
    echo "Missing $BASE_DIR/.env; copy .env.example and fill it in." >&2
    exit 1
fi
if [ ! -f "$BASE_DIR/config.toml" ]; then
    echo "Missing $BASE_DIR/config.toml; copy config.toml.example and fill it in." >&2
    exit 1
fi

mkdir -p /var/run/netns "$BASE_DIR/data"

IMAGE="${GSM_IMAGE:-ghcr.io/selvakn/gsm-sip-bridge:latest}"

# Optional patched arm64 binary (Jio setup UPDATE fix; see docs/troubleshooting.md).
PATCH_MOUNT=()
PATCHED_BIN="$BASE_DIR/patched/gsm-sip-bridge"
if [ -f "$PATCHED_BIN" ]; then
    PATCH_MOUNT=(-v "$PATCHED_BIN:/usr/local/bin/gsm-sip-bridge:ro")
fi

docker rm -f gsm-sip-bridge >/dev/null 2>&1 || true
docker run -d --name gsm-sip-bridge \
    --privileged --network host --init --restart=unless-stopped \
    --env-file "$BASE_DIR/.env" \
    --device /dev/net/tun \
    -v "$BASE_DIR/config.toml:/etc/gsm-sip-bridge/config.toml:ro" \
    -v "$BASE_DIR/vpcd.conf:/etc/reader.conf.d/vpcd:ro" \
    -v "$BASE_DIR/data:/data:rw" \
    -v "$BASE_DIR/container_entry.sh:/container_entry.sh:ro" \
    -v /var/run/netns:/var/run/netns:rshared \
    -v /sys:/sys:ro \
    -v "$PTY:/dev/ttyODU:rw" \
    "${PATCH_MOUNT[@]}" \
    --entrypoint /container_entry.sh \
    "$IMAGE"
