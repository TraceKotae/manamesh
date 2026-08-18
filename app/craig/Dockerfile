# app/craig — self-hosted Craig (CraigChat/craig), the Discord voice-recording
# bot, BAKED at image build (Phase 8). Craig stays bog-standard upstream: the
# pinned ref + two substrate-only patches below; all deployment specifics land
# at boot via entrypoint.sh. This supersedes the bee1/talos-era shape where the
# image only carried a clone and upstream's install.sh re-ran node-download +
# yarn install + the full build on EVERY container start (minutes of boot lag);
# here a container boot is config-render + prisma migrate + pm2 (seconds).
#
# Pinned 2026-05-18 = CraigChat/craig HEAD at first onboarding; re-verified
# 2026-06-11: still upstream HEAD (zero drift). Bumping the pin is a deliberate
# follow-up, never implicit (ADR-0010 spirit; a git pin is bumped by hand).

# ---- builder: clone, patch, install, build everything config-independent ----
# Base = ubuntu 24.04 LTS (noble). Deliberate major migration 2026-06-26 (22.04→24.04 — a major is
# reviewed, never implicit, ADR-0010 spirit); CI-proven the Node 18.18.2 toolchain + apt deps still
# build (fdkaac is multiverse, on by default in the ubuntu image). The next major (26.04) stays
# held: a base major is reviewed and bumped deliberately, never implicitly (ADR-0073).
FROM ubuntu:24.04@sha256:561618e2c15bf2397621dd04f96926663a3b5616c189cf7e38db7e82f5c538ea AS builder
ENV DEBIAN_FRONTEND=noninteractive TZ=UTC
RUN apt-get update && apt-get install -y --no-install-recommends \
      git ca-certificates curl xz-utils \
      build-essential python3-setuptools \
      inkscape dbus-x11 \
    && rm -rf /var/lib/apt/lists/*

# Node pinned exactly as upstream's install.config (18.18.2) — official dist
# tarball instead of install.sh's nvm (same artifact, no shell tooling).
ENV NODE_VERSION=18.18.2
RUN curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz" \
      | tar -xJ -C /usr/local --strip-components=1 \
    && npm install -g yarn@1.22.22

WORKDIR /app
RUN git clone --recurse-submodules https://github.com/CraigChat/craig.git . && \
    git checkout b03e1f51e8844dda0b236656c3ca0b959da03256 && \
    git submodule update --init --recursive

# Substrate-only patch (NOT a redesign): the rec dir lives on NFS, where an
# exclusive flock() on a READ-ONLY fd returns EBADF — so the cook-ready probe
# in the download API (getReady) and the identical idiom in cook.sh itself
# would reject every cook ("already being processed") / produce 0-byte cooks.
# Open both probe fds read-write (9< -> 9<>); a no-op on local disk. The grep
# guards FAIL the build if upstream ever changes the idiom (forces re-review,
# never a silent no-op). Ported from the talos-era fix/craig-flock-nfs-rdwr.
RUN grep -q 'exec 9< "' apps/download/api/src/util/cook.ts && \
    sed -i 's/exec 9< "/exec 9<> "/' apps/download/api/src/util/cook.ts && \
    grep -q 'exec 9<> "' apps/download/api/src/util/cook.ts && \
    grep -q 'exec 9< "' cook.sh && \
    sed -i 's/exec 9< "/exec 9<> "/' cook.sh && \
    grep -q 'exec 9<> "' cook.sh

# Everything below is config-independent — with ONE asterisk: `next build`'s
# page-data collection EXECUTES the dashboard's module graph, whose
# validateEnv (utils/config.ts) throws if the env keys are absent. Both pages
# are getServerSideProps (nothing is baked); at `next start` the config
# re-initializes from the runtime .env the entrypoint renders — so the build
# gets THROWAWAY values, deleted right after. bot/tasks (tsc) and download
# (rollup) only compile, no execution — no env needed.
RUN printf '%s\n' \
      'CLIENT_ID=build-dummy' 'CLIENT_SECRET=build-dummy' \
      'PATREON_CLIENT_ID=build-dummy' 'PATREON_CLIENT_SECRET=build-dummy' \
      'PATRON_TIER_MAP={"00001":2,"0002":3}' 'PATREON_WEBHOOK_SECRET=build-dummy' \
      'GOOGLE_CLIENT_ID=build-dummy' 'GOOGLE_CLIENT_SECRET=build-dummy' \
      'MICROSOFT_CLIENT_ID=build-dummy' 'MICROSOFT_CLIENT_SECRET=build-dummy' \
      'DROPBOX_CLIENT_ID=build-dummy' 'DROPBOX_CLIENT_SECRET=build-dummy' \
      'APP_URI=http://localhost:3000' 'JWT_SECRET=build-dummy' \
      > apps/dashboard/.env && \
    yarn install --frozen-lockfile && \
    yarn prisma:generate && \
    yarn run build && \
    rm apps/dashboard/.env

# node-config: ship upstream's _default.js as the live default.js (build-time,
# config-independent — upstream's install.sh does the same cp, then sed-injects
# deploy values INTO it; we put those in config/local.js at boot instead, which
# node-config overlays cleanly).
RUN cp apps/bot/config/_default.js apps/bot/config/default.js && \
    cp apps/tasks/config/_default.js apps/tasks/config/default.js

# cook helpers: LOCAL gcc build of cook/*.c + inkscape SVG->PNG rasters.
# Deliberately NOT scripts/downloadCookBuilds.sh (fetches prebuilt binaries
# from an external blob host — non-deterministic, unauditable).
RUN bash scripts/buildCook.sh && mkdir -p rec

# ---- runtime: audio toolchain + node + the built tree, no compilers ---------
FROM ubuntu:24.04@sha256:561618e2c15bf2397621dd04f96926663a3b5616c189cf7e38db7e82f5c538ea
ENV DEBIAN_FRONTEND=noninteractive TZ=UTC LANG=C.UTF-8 NODE_ENV=production
# cook.sh's runtime toolchain (the bee1-proven set; 'at' is deliberately absent
# there and here — cook.sh's `| at 'now + 2 hours'` tmp-sweep degrades to its
# own end-of-run rm, proven on bee1) + curl for the container healthcheck.
RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg flac vorbis-tools opus-tools fdkaac lame zip unzip \
      curl ca-certificates coreutils \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /usr/local /usr/local
RUN npm install -g pm2@5.4.3
COPY --from=builder /app /app
WORKDIR /app

COPY entrypoint.sh /entrypoint.sh
COPY ecosystem.docker.config.js /app/ecosystem.docker.config.js
RUN chmod +x /entrypoint.sh

# dashboard :3000 + download API :5029 — pod-internal only; the pod's nginx
# terminates :443 (ADR-0012) and is the sole mesh-facing surface.
EXPOSE 3000 5029

# /health is the download app (Fastify). The bot has no HTTP surface — its
# Discord presence is verified manually after every deploy (the loop is blind
# to post-start app health; see app/craig/README.md).
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=120s \
  CMD curl -fsS http://127.0.0.1:5029/health || exit 1

ENTRYPOINT ["/entrypoint.sh"]
