# Build the Linux desktop app (AppImage and .deb) in a container, from a Mac, Windows or any Linux.
# From the repository root:
#   docker build -f scripts/linux-desktop.Dockerfile --output out/linux .
# The packages land in out/linux/ (ignored by git), for this computer's machine type: arm64 on an Apple-silicon Mac,
# x86_64 on most PCs (add --platform linux/amd64 for x86_64 from an arm64 Mac: much slower, emulated).
# Ubuntu 22.04: the oldest system the packages then run on (glibc 2.35: Ubuntu 22.04+, Debian 12+, Fedora 36+).
# Only app/, engine/, scripts/ and shared/ go in (linux-desktop.Dockerfile.dockerignore), never a farm file.
FROM ubuntu:22.04 AS build
ARG NODE_VERSION=24.24.0
ARG RUST_VERSION=stable
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8 APPIMAGE_EXTRACT_AND_RUN=1 NO_STRIP=0
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential ca-certificates curl file git patchelf pkg-config python3 xz-utils \
      libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev libssl-dev libxdo-dev \
 && rm -rf /var/lib/apt/lists/*
RUN arch="$(dpkg --print-architecture | sed 's/amd64/x64/')" \
 && curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-${arch}.tar.xz" \
    | tar -xJ -C /usr/local --strip-components=1
ENV RUSTUP_HOME=/usr/local/rustup CARGO_HOME=/usr/local/cargo PATH=/usr/local/cargo/bin:$PATH
RUN curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain "${RUST_VERSION}"

WORKDIR /src
COPY app/package.json app/package-lock.json app/
RUN cd app && npm ci
COPY engine engine
COPY scripts scripts
RUN python3 scripts/build_linux_engine.py
COPY shared shared
COPY app app
RUN cd app && npm run desktop:build:linux

FROM scratch
COPY --from=build /src/app/src-tauri/target/release/bundle/appimage/*.AppImage /
COPY --from=build /src/app/src-tauri/target/release/bundle/deb/*.deb /
