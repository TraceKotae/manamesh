# quartz-builder — CI-ONLY tool image (no pod, no compose, no sidecar). Bakes
# Quartz v5.0.0 + its npm deps + the ~42 default community plugins into
# /opt/quartz, so the v5 publish jobs (ci/quartz-publish-v5.yml) don't clone
# quartz / npm ci / plugin-install from github on EVERY build — turning ~42
# per-build github fetches into one pinned image layer, and a mutable
# `git clone -b v5.0.0` tag into a digest. Built rootless by the manamesh-ci
# runner per app/quartz-builder/.gitlab-ci.yml (ADR-0017); digest pinned in
# ci/quartz-publish-v5.yml. To move the estate's Quartz version, bump QUARTZ_REF,
# then write the rebuilt image's digest into ci/quartz-publish-v5.yml (manual until
# the one-press update job lands — ADR-0073).
#
# Node 24 (Quartz v5 requires >=22; upstream's own CI uses 24). Base is
# tag+digest pinned; bumps are manual until the one-press update job lands (ADR-0073).
FROM node:24-bookworm@sha256:934240a162082fd8b8a2f90cd5114446443f1eba1c5378f6687167ca405e6584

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
