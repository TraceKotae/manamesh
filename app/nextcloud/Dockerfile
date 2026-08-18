# Custom Nextcloud image = upstream nextcloud:34-fpm + ffmpeg + one entrypoint hook.
#
# ffmpeg (ADR-0036): the OC\Preview\Movie provider shells out to it to extract one video
# frame (then the bundled imagick scales it) — that binary is NOT in the stock image, so
# VIDEO thumbnails need this. IMAGE previews already work on the stock image (imagick is
# present); we add ONLY ffmpeg. DELIBERATELY no ghostscript (no PDF previews) and no
# libreoffice (no office previews) — out of scope for the laptop-fleet thumbnail use case.
#
# The hook (ADR-0064) lets webhook_listeners deliver to MESH addresses, which Nextcloud's
# HTTP client refuses by default (100.64/10 classifies as local). Its own header carries
# the full reasoning — including why the global allow_local_remote_servers flag is not it.
#
# Built rootless by the manamesh-ci runner per app/nextcloud/.gitlab-ci.yml (ADR-0017)
# and digest-pinned in compose.yaml. The Nextcloud VERSION lives in the FROM digest
# below: bump it one major at a time (the in-place upgrade still steps majors,
# app/nextcloud/README.md §Image pinning) — manual until the one-press update job lands
# (ADR-0073). A FROM bump re-triggers the build; write the rebuilt image's digest into
# compose.yaml. app + cron share this one image (same digest).
FROM nextcloud:34-fpm@sha256:decd2851a30d8b94df6ee70e605a296080312674dde2337512cd02779a9e9902

# ffmpeg: video-preview frame extraction (OC\Preview\Movie). --no-install-recommends
# keeps the layer lean; drop the apt lists so the image carries no package cache.
RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Entrypoint hooks: the image's /entrypoint.sh runs `run_path before-starting` on every start, AFTER
# the /usr/src/nextcloud -> /var/www/html rsync that an install or version upgrade performs. That is
# the only place a patch to the LIVE app tree (the persistent bind mount, which is what actually
# executes) survives a Nextcloud major instead of being silently rsynced away.
# ⭐ chmod explicitly, and do NOT rely on the git file mode surviving the build context: run_path
# SKIPS a non-executable hook with a log line and carries on. A silently skipped patch is the exact
# failure this must never have — the doorbell would die while the daily backstop kept Gatus green.
COPY hooks/before-starting/ /docker-entrypoint-hooks.d/before-starting/
RUN chmod 0755 /docker-entrypoint-hooks.d/before-starting/*.sh
