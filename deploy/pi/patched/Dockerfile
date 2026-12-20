# syntax=docker/dockerfile:1
# arm64 overlay image: upstream runtime + the patched gsm-sip-bridge binary
# in this directory (Jio setup-time UPDATE fix; see docs/troubleshooting.md).
# The binary is executable in git, so COPY preserves mode 755 and no RUN
# instruction (and buildx QEMU execution) is needed.
FROM ghcr.io/selvakn/gsm-sip-bridge:latest
COPY gsm-sip-bridge /usr/local/bin/gsm-sip-bridge
