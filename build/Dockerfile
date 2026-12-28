# Everything build.sh needs, for computers that do not run Ubuntu. See README.md.
FROM ubuntu:26.04
RUN apt-get update && apt-get install -y --no-install-recommends \
        7zip ca-certificates cabextract curl dosfstools gcc git golang-go gpg gpgv \
        libc6-dev libmnl-dev libnetfilter-queue-dev libnss3-tools mmdebstrap mtools patch pkg-config \
        protobuf-compiler python3-websockets rsync squashfs-tools ubuntu-keyring \
        wimtools xdotool xorriso xvfb xz-utils \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
ENTRYPOINT ["./build.sh"]
