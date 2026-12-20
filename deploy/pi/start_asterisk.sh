#!/bin/bash
set -euo pipefail
BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="${ASTERISK_IMAGE:-local/asterisk-pbx:22}"

for f in pjsip.conf extensions.conf logger.conf; do
    if [ ! -f "$BASE_DIR/asterisk/$f" ]; then
        echo "Missing $BASE_DIR/asterisk/$f; copy the .example template and edit it." >&2
        exit 1
    fi
done

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    docker build -t "$IMAGE" "$BASE_DIR/asterisk"
fi

docker rm -f asterisk >/dev/null 2>&1 || true
docker run -d --name asterisk \
    --network host --init --restart=unless-stopped \
    -v "$BASE_DIR/asterisk/pjsip.conf:/etc/asterisk/pjsip.conf:ro" \
    -v "$BASE_DIR/asterisk/extensions.conf:/etc/asterisk/extensions.conf:ro" \
    -v "$BASE_DIR/asterisk/logger.conf:/etc/asterisk/logger.conf:ro" \
    "$IMAGE"
