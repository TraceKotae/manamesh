# quartz-builder — CI-ONLY tool image (no pod, no compose, no sidecar). Bakes
# Quartz v5.0.0 + its npm deps + the ~42 default community plugins into
# /opt/quartz, so the v5 publish jobs (ci/quartz-publish-v5.yml) don't clone
# quartz / npm ci / plugin-install from github on EVERY build — turning ~42
# per-build github fetches into one pinned image layer, and a mutable
# `git clone -b v5.0.0` tag into a digest. Built rootless by the manamesh-ci
# runner per app/quartz-builder/.gitlab-ci.yml (ADR-0017); digest pinned by the
# CI pin-bot (ADR-0031). To move the estate's Quartz version, bump QUARTZ_REF
# (the pin-bot then re-pins ci/quartz-publish-v5.yml).
#
# Node 24 (Quartz v5 requires >=22; upstream's own CI uses 24). Base is
# tag+digest pinned; Renovate bumps the digest (renovate.json docker manager).
FROM node:24-bookworm@sha256:19cd848a0e073d34bd8cd5545a1b6b4d28489b3e3b607366621ced442bd5f6b4

# git + git-lfs + rsync: `quartz plugin install` git-clones plugin repos; the
# publish job builds IN the content-repo checkout (git history -> accurate
# created/modified dates) and rsyncs the output. safe.directory '*' because the
# runner clones /builds as root and the publish job runs as root over it.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git git-lfs rsync ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system safe.directory '*'

# Bake Quartz + its node deps + the default plugin closure into /opt/quartz.
# `plugin install` reads the shipped quartz.lock.json (pinned plugin versions).
ARG QUARTZ_REF=v5.0.0
RUN git clone -q --depth 1 -b "$QUARTZ_REF" https://github.com/jackyzha0/quartz.git /opt/quartz
WORKDIR /opt/quartz
RUN cp quartz.config.default.yaml quartz.config.yaml \
    && npm ci --no-audit --no-fund --loglevel=error \
    && npx quartz plugin install

# The publish job overlays the content repo's config + baseUrl, then runs
# `npx quartz build -d <content> -o public`; plugins are already installed.
# No USER: the publish job writes the root-owned /var/lib/sites mount (must be root).
CMD ["npx", "quartz", "--help"]
