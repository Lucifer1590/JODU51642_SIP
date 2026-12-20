#!/bin/bash
set -euo pipefail
BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$BASE_DIR/.env"

if [ ! -f "$ENV_FILE" ]; then
    echo "Missing $ENV_FILE; copy .env.example and fill it in." >&2
    exit 1
fi

if ! grep -qE '^SMS_API_KEY=.+' "$ENV_FILE" || grep -qE '^SMS_API_KEY=CHANGE_ME' "$ENV_FILE"; then
    echo "Set SMS_API_KEY in $ENV_FILE before starting sms-api (see .env.example)." >&2
    exit 1
fi

IMAGE="${SMS_API_IMAGE:-ghcr.io/lucifer1590/jodu51642-sip-sms-api:latest}"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    if [ -f "$BASE_DIR/sms-api/Dockerfile" ]; then
        echo "Image $IMAGE not present; building it locally from $BASE_DIR/sms-api"
        docker build -t "$IMAGE" "$BASE_DIR/sms-api"
    else
        echo "Image $IMAGE not present and $BASE_DIR/sms-api not found." >&2
        exit 1
    fi
fi

docker rm -f sms-api >/dev/null 2>&1 || true
docker run -d --name sms-api \
    --network host --init --restart=unless-stopped \
    --env-file "$ENV_FILE" \
    "$IMAGE"
