FROM debian:bookworm-slim

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl tar gzip \
        libxml2 libxslt1.1 libsqlite3-0 libssl3 liburiparser1 libuuid1 \
        libcrypt1 libsystemd0 libedit2 libstdc++6 libgcc-s1 libjansson4 \
        libopus0 libvorbis0a libvorbisenc2 libvorbisfile3 libspeex1 \
        libspeexdsp1 libgsm1 libspandsp2 libltdl7 libsrtp2-1 libportaudio2 \
        liblua5.4-0 unixodbc libcurl4 libicu72 \
    && rm -rf /var/lib/apt/lists/*

# Precompiled Asterisk 22 LTS arm64 build (from upstream Asterisk sources)
# published by slythel2/freepbx-arm64-install. The release is pinned; update
# both version and assets intentionally if upgrading.
RUN curl -fsSL -o /tmp/asterisk.tar.gz \
        https://github.com/slythel2/freepbx-arm64-install/releases/download/asterisk-22.12.0-build20/asterisk-22-current-arm64-debian12.tar.gz \
    && tar -xzf /tmp/asterisk.tar.gz -C / --keep-directory-symlink \
    && rm /tmp/asterisk.tar.gz

RUN useradd -r -U -d /var/lib/asterisk -s /usr/sbin/nologin asterisk \
    && mkdir -p /var/run/asterisk /var/log/asterisk /var/spool/asterisk /var/cache/asterisk /var/lib/asterisk \
    && chown -R asterisk:asterisk /etc/asterisk /var/lib/asterisk /var/log/asterisk /var/spool/asterisk /var/cache/asterisk /var/run/asterisk

EXPOSE 5060/udp
EXPOSE 10000-20000/udp

ENTRYPOINT ["/usr/sbin/asterisk", "-f", "-U", "asterisk", "-G", "asterisk", "-vvv"]
